"""Register one exact target before checking witnesses or Lean solutions against it."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from gauntlet.brief_rules import sha
from gauntlet.campaign import Campaign
from gauntlet.item_use import EXPLORED, note_split
from gauntlet.lean_check import Lean
from gauntlet.ledger import Ledger
from gauntlet.preflight.core import file_sha256
from gauntlet.proof_outcome import ProofOutcome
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

    def _registration(
        self, record: Ledger, *, register: bool = False, settings: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Find this name's immutable registration, creating it only on an explicit register call."""
        if record.has("approved"):
            raise ValueError("this campaign runs only variants of its approved brief")
        if isinstance(self.verifier, Lean):
            verifier = self.verifier._settings() if settings is None else settings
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

    def check(
        self, candidate: str, *, label: str = "", try_name: str = "", climb: str = "", reason: str = ""
    ) -> ProofOutcome:
        """Check one submission, optionally naming the result and the scored try that produced it."""
        if climb and not try_name:
            raise ValueError("climb needs a try_name")
        details = {key: value for key, value in (("label", label), ("purpose", reason)) if value}
        return self._check(candidate, details, try_name, climb)

    def control(self, candidate: str, *, label: str, expected: ProofOutcome) -> ProofOutcome:
        """Register a named checker test before running it, separately from submissions."""
        success = ProofOutcome.LEAN_CHECKED if isinstance(self.verifier, Lean) else ProofOutcome.WITNESS_CHECKED
        if (
            not label.strip()
            or not isinstance(expected, ProofOutcome)
            or expected not in (ProofOutcome.REJECTED, success)
        ):
            raise ValueError(f"a control needs a label and an expected outcome of rejected or {success.value}")
        return self._check(candidate, {"label": label, "expected": expected.value})

    def _check(self, candidate: str, attempt: dict[str, str], try_name: str = "", climb: str = "") -> ProofOutcome:
        """Bind the submitted bytes to the frozen plan before running the verifier."""
        if type(candidate) is not str or not candidate.strip():
            raise ValueError("a candidate must be nonempty text")
        campaign = Campaign(self.campaign)
        settings = self.verifier._settings() if isinstance(self.verifier, Lean) else None
        with campaign._record() as record:
            entry = self._registration(record, settings=settings)
            attempt.update(proof=entry["hash"], candidate_sha256=hashlib.sha256(candidate.encode()).hexdigest())
            if try_name:
                attempt.update(self._origin(record, try_name, climb, attempt["candidate_sha256"]))
            if "expected" in attempt:
                _register_control(record, attempt)
            note_split(record, self.name, EXPLORED, Split("candidate", (candidate,)))
        outcome, reason = self._verify(entry, candidate)
        with campaign._record() as record:
            if self._registration(record, settings=settings)["hash"] != entry["hash"]:
                raise SpecChangedError("proof registration changed during verification")
            if reason:
                attempt["reason"] = reason
            event = "proof_control" if "expected" in attempt else "proof_check"
            record.append(event, {**attempt, "outcome": outcome.value})
        return outcome

    def _origin(self, record: Ledger, name: str, climb: str, digest: str) -> dict[str, Any]:
        """Keep the cited try separate from any output whose recorded bytes actually match."""
        plans = {e["payload"]["climb"]: e["payload"]["settings"] for e in record.events("climb")}
        matches = [
            e
            for e in record.events("climb_try")
            if e["payload"]["name"] == name
            and e["payload"]["score"] is not None
            and (not climb or e["payload"]["climb"] == climb)
            and plans[e["payload"]["climb"]].get("proof") in (None, sha([self.name, self.target]))
        ]
        if len(matches) != 1:
            raise ValueError("try_name must identify one scored try for this proof; specify climb if ambiguous")
        trial = matches[0]["payload"]
        origin = {"climb": trial["climb"], "try_name": name, "try_hash": matches[0]["hash"]}
        outputs = [run for run in trial.get("results", ()) if "output" in run]
        for run in outputs:
            if run["output"]["evidence_sha256"] == digest:
                return {**origin, "matched_output": run["output"]["evidence_file"], "output_seed": run["seed"]}
        return {**origin, "output_mismatch": True} if outputs else origin

    def _verify(self, entry: dict[str, Any], candidate: str) -> tuple[ProofOutcome, str]:
        """Run the same bounded check for a control or a submission."""
        base = self.verifier._temp_base() if isinstance(self.verifier, Lean) else None
        try:
            with TemporaryDirectory(dir=base) as directory:
                if isinstance(self.verifier, Lean):
                    outcome, reason = self.verifier._check(Path(directory), self.target, candidate, self.timeout)
                else:
                    digest = entry["payload"]["verifier"]["sha256"]
                    outcome, reason = self._witness(Path(directory), Path(self.verifier), digest, candidate), ""
        except subprocess.TimeoutExpired:
            outcome, reason = ProofOutcome.TIMEOUT, "timed out"
        except OSError:
            outcome, reason = ProofOutcome.ERROR, "could not start"
        return outcome, reason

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


def _register_control(record: Ledger, control: dict[str, Any]) -> None:
    """Keep a control's expectation and input fixed across reruns."""
    for entry in record.events("control_registered"):
        saved = entry["payload"]
        if saved["proof"] == control["proof"] and saved["label"] == control["label"]:
            if saved != control:
                raise SpecChangedError("control changed its input or expected result; use a new label")
            return
    record.append("control_registered", control)
