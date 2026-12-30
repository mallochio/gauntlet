"""Register one exact target before checking witnesses or Lean solutions against it."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from gauntlet.campaign import Campaign
from gauntlet.item_use import EXPLORED, note_split
from gauntlet.ledger import Ledger
from gauntlet.preflight.core import file_sha256
from gauntlet.spec import Split
from gauntlet.verdict import SpecChangedError

_WITNESS = """
import contextlib, json, runpy, sys
target, candidate = json.load(sys.stdin)
with contextlib.redirect_stdout(sys.stderr):
    result = runpy.run_path('verifier.py')['verify'](target, candidate)
if type(result) is bool:
    print('accepted' if result else 'rejected')
"""
_LAKEFILE = 'name = "gauntlet"\n[[lean_lib]]\nname = "Challenge"\n[[lean_lib]]\nname = "Solution"\n'
_COMPARATOR = {
    "challenge_module": "Challenge",
    "solution_module": "Solution",
    "theorem_names": ["gauntlet_target"],
    "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"],
}


class ProofOutcome(str, Enum):
    """Evidence about one submission. A failed attempt never refutes the target."""

    WITNESS_CHECKED = "witness_checked"
    LEAN_CHECKED = "lean_checked"
    REJECTED = "rejected"
    ERROR = "error"
    TIMEOUT = "timeout"

    def __bool__(self) -> bool:
        """Never treat a nonempty failure label as success."""
        return self in (ProofOutcome.WITNESS_CHECKED, ProofOutcome.LEAN_CHECKED)


@dataclass(frozen=True)
class Lean:
    """A trusted Linux Lean installation with Lake's sandboxed comparator, not an elan shim."""

    toolchain: str | Path

    @property
    def _sandbox(self) -> Path:
        """Find the sandbox Lake must use, refusing to fall back to an unsandboxed build."""
        sandbox = shutil.which("bwrap")
        if not sandbox:
            raise FileNotFoundError("Lean checks require bubblewrap (bwrap) on PATH")
        return Path(sandbox).resolve()

    def _settings(self) -> dict[str, Any]:
        """Pin the comparator, kernel, exporter, shared libraries, sandbox and comparison policy."""
        root = Path(self.toolchain).resolve()
        tools = [root / "bin" / name for name in ("lake", "lean", "leanexport", "leanchecker")]
        tools.extend(sorted((root / "lib/lean").glob("*.so")))
        return {
            "kind": "lean",
            "tools": {str(path.relative_to(root)): file_sha256(path) for path in tools},
            "bwrap": file_sha256(self._sandbox),
            "config": _COMPARATOR,
            "lakefile": _LAKEFILE,
        }

    def _check(self, folder: Path, target: str, candidate: str, timeout: float) -> ProofOutcome:
        """Compare a complete Solution module with a separately generated trusted Challenge."""
        manifest = {"version": "1.3.0", "name": "gauntlet", "packages": [], "packagesDir": ".lake/packages"}
        (folder / "lake-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (folder / "lakefile.toml").write_text(_LAKEFILE, encoding="utf-8")
        (folder / "comparator.json").write_text(json.dumps(_COMPARATOR), encoding="utf-8")
        (folder / "Challenge.lean").write_bytes(f"theorem gauntlet_target : {target} := by sorry\n".encode())
        (folder / "Solution.lean").write_bytes(candidate.encode())
        tools = Path(self.toolchain).resolve() / "bin"
        run = subprocess.run(
            [tools / "lake", "comparator"],
            cwd=folder,
            env={"PATH": f"{tools}:{os.defpath}", "HOME": str(folder), "COMPARATOR_BWRAP": str(self._sandbox)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )
        if run.returncode == 0 and run.stdout.endswith(b"Your solution is okay!\n"):
            return ProofOutcome.LEAN_CHECKED
        return ProofOutcome.REJECTED if run.returncode == 1 else ProofOutcome.ERROR


@dataclass(frozen=True, kw_only=True)
class Proof:
    """An exact claim with a single-file Python witness verifier or a Lean comparator."""

    name: str
    target: str
    verifier: str | Path | Lean
    campaign: str | Path
    timeout: float = 30

    def __post_init__(self) -> None:
        """Require a named target and a bounded check."""
        if not self.name.strip() or not self.target.strip():
            raise ValueError("a proof needs a name and an exact target")
        if isinstance(self.timeout, bool) or not 0 < self.timeout < float("inf"):
            raise ValueError("timeout must be a positive finite number of seconds")

    def _registration(self, record: Ledger, *, register: bool = False) -> dict[str, Any]:
        """Find this name's immutable registration, creating it only on an explicit register call."""
        if record.has("approved"):
            raise ValueError("this campaign runs only variants of its approved brief")
        if isinstance(self.verifier, Lean):
            verifier = self.verifier._settings()
        else:
            verifier = {
                "kind": "witness",
                "sha256": file_sha256(self.verifier),
                "python": sys.version,
                "runner": hashlib.sha256(_WITNESS.encode()).hexdigest(),
            }
        plan = {"name": self.name, "target": self.target, "verifier": verifier, "timeout": self.timeout}
        for entry in record.events("proof"):
            if entry["payload"]["name"] == self.name:
                if entry["payload"] != plan:
                    raise SpecChangedError(
                        f"proof {self.name!r} changed its target, verifier or timeout; use a new name"
                    )
                return entry
        if not register:
            raise ValueError("call register() before checking a proof candidate")
        note_split(record, self.name, EXPLORED, Split("target", (self.target,)))
        return record.append("proof", plan)

    def register(self) -> str:
        """Freeze the claim before search and return its campaign record hash."""
        with Campaign(self.campaign)._record() as record:
            return self._registration(record, register=True)["hash"]

    def check(self, candidate: str) -> ProofOutcome:
        """Recheck this submission and record its UTF-8 digest and outcome against the frozen plan."""
        if type(candidate) is not str or not candidate.strip():
            raise ValueError("a candidate must be nonempty text")
        campaign = Campaign(self.campaign)
        with campaign._record() as record:
            entry = self._registration(record)
            note_split(record, self.name, EXPLORED, Split("candidate", (candidate,)))
        try:
            with TemporaryDirectory() as directory:
                if isinstance(self.verifier, Lean):
                    outcome = self.verifier._check(Path(directory), self.target, candidate, self.timeout)
                else:
                    digest = entry["payload"]["verifier"]["sha256"]
                    outcome = self._witness(Path(directory), Path(self.verifier), digest, candidate)
        except subprocess.TimeoutExpired:
            outcome = ProofOutcome.TIMEOUT
        except OSError:
            outcome = ProofOutcome.ERROR
        with campaign._record() as record:
            if self._registration(record)["hash"] != entry["hash"]:
                raise SpecChangedError("proof registration changed during verification")
            attempt = {"proof": entry["hash"], "candidate_sha256": hashlib.sha256(candidate.encode()).hexdigest()}
            record.append("proof_check", {**attempt, "outcome": outcome.value})
        return outcome

    def _witness(self, folder: Path, path: Path, digest: str, candidate: str) -> ProofOutcome:
        """Run only a copy of the registered source; neither exit zero nor a truthy value suffices."""
        source = path.read_bytes()
        if hashlib.sha256(source).hexdigest() != digest:
            raise SpecChangedError("witness verifier changed during verification")
        (folder / "verifier.py").write_bytes(source)
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-c", _WITNESS],
            cwd=folder,
            env={},
            input=json.dumps([self.target, candidate]).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=self.timeout,
        )
        if run.returncode != 0:
            return ProofOutcome.ERROR
        if run.stdout.strip() == b"accepted":
            return ProofOutcome.WITNESS_CHECKED
        return ProofOutcome.REJECTED if run.stdout.strip() == b"rejected" else ProofOutcome.ERROR
