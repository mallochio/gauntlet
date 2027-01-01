"""Check Lean submissions with Lake's comparator, optionally in a prebuilt project."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gauntlet.lean_project import (
    compile_order,
    imports_in,
    project_modules,
    project_settings,
    stage_project,
)
from gauntlet.lean_sandbox import build_module, compare, export_module, lean_path
from gauntlet.preflight.core import file_sha256
from gauntlet.proof_outcome import ProofOutcome

_MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_']*(\.[A-Za-z_][A-Za-z0-9_']*)*")
_LAKEFILE = 'name = "gauntlet"\n[[lean_lib]]\nname = "Challenge"\n[[lean_lib]]\nname = "Solution"\n'
_COMPARATOR = {
    "challenge_module": "Challenge",
    "solution_module": "Solution",
    "theorem_names": ["gauntlet_target"],
    "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"],
}
_PROJECT_COMPARATOR = {
    **_COMPARATOR,
    "challenge_module": "GauntletChallenge",
    "solution_module": "GauntletSolution",
}


@dataclass(frozen=True)
class Lean:
    """A trusted Linux Lean installation with Lake's sandboxed comparator, not an elan shim."""

    toolchain: str | Path
    project: str | Path | None = None
    imports: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Accept only Lean module names and normalise the import tuple."""
        if not isinstance(self.imports, (tuple, list)):
            raise ValueError("imports must be a tuple of Lean module names")
        imports = tuple(self.imports)
        if any(not isinstance(module, str) or not _MODULE.fullmatch(module) for module in imports):
            raise ValueError("each import must be a Lean module name such as Mathlib or Etruscode.Model")
        object.__setattr__(self, "imports", imports)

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
        settings: dict[str, Any] = {
            "kind": "lean",
            "tools": {str(path.relative_to(root)): file_sha256(path) for path in tools},
            "bwrap": file_sha256(self._sandbox),
            "config": _COMPARATOR if self.project is None else _PROJECT_COMPARATOR,
        }
        if self.project is None:
            settings["lakefile"] = _LAKEFILE
        else:
            settings["project"] = project_settings(Path(self.project).resolve())
        if self.imports:
            settings["imports"] = list(self.imports)
        return settings

    def _temp_base(self) -> Path | None:
        """Put the temporary workspace on the project's filesystem so packages can be hardlinked."""
        if self.project is None:
            return None
        project = Path(self.project).resolve()
        try:
            if os.stat(tempfile.gettempdir()).st_dev == os.stat(project).st_dev:
                return None
        except OSError:
            pass
        base = project / ".lake"
        base.mkdir(exist_ok=True)
        return base

    def _challenge(self, target: str) -> str:
        """Write the trusted imports before the target, leaving the default case byte-identical."""
        imports = "".join(f"import {module}\n" for module in self.imports)
        return f"{imports}theorem gauntlet_target : {target} := by sorry\n"

    def _check_plain(self, folder: Path, target: str, candidate: str, timeout: float) -> tuple[ProofOutcome, str]:
        """Compare a challenge and solution built with Lean's default imports only."""
        manifest = {"version": "1.3.0", "name": "gauntlet", "packages": [], "packagesDir": ".lake/packages"}
        (folder / "lake-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (folder / "lakefile.toml").write_text(_LAKEFILE, encoding="utf-8")
        (folder / "comparator.json").write_text(json.dumps(_COMPARATOR), encoding="utf-8")
        (folder / "Challenge.lean").write_bytes(self._challenge(target).encode())
        (folder / "Solution.lean").write_bytes(candidate.encode())
        tools = Path(self.toolchain).resolve() / "bin"
        run = subprocess.run(
            [tools / "lake", "comparator"],
            cwd=folder,
            env={"PATH": f"{tools}:{os.defpath}", "HOME": str(folder), "COMPARATOR_BWRAP": str(self._sandbox)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
        )
        if run.returncode == 0 and run.stdout.endswith(b"Your solution is okay!\n"):
            return ProofOutcome.LEAN_CHECKED, ""
        lines = [line.strip() for line in run.stderr.decode(errors="replace").splitlines() if line.strip()]
        reason = next((line for line in reversed(lines) if line.startswith("error:")), lines[-1] if lines else "")
        return (ProofOutcome.REJECTED if run.returncode == 1 else ProofOutcome.ERROR), reason

    def _prepare_project(self, folder: Path, target: str, candidate: str) -> tuple[Path, Path, str]:
        """Stage the project, build directory, generated modules and comparator settings."""
        project = Path(self.project).resolve() if self.project is not None else folder
        packages = stage_project(project, folder)
        build = folder / ".gauntlet_build"
        build.mkdir()
        tools = Path(self.toolchain).resolve() / "bin"
        path = lean_path(build, packages, Path(self.toolchain).resolve())
        (folder / "GauntletChallenge.lean").write_bytes(self._challenge(target).encode())
        (folder / "GauntletSolution.lean").write_bytes(candidate.encode())
        (folder / "comparator.json").write_text(json.dumps(_PROJECT_COMPARATOR), encoding="utf-8")
        return build, tools, path

    def _compile_needed(
        self, folder: Path, build: Path, tools: Path, path: str, candidate: str, timeout: float
    ) -> bool:
        """Compile project modules imported by the target or the submission."""
        modules = project_modules(folder)
        needed = set(self.imports) | imports_in(candidate)
        for module in compile_order(modules, needed):
            run = build_module(self._sandbox, folder, build, path, tools, modules[module], module, timeout)
            if run.returncode != 0:
                return False
        return True

    def _build_and_export(
        self, folder: Path, build: Path, tools: Path, path: str, module: str, timeout: float, failure: ProofOutcome
    ) -> ProofOutcome | None:
        """Build and export one generated module, returning the outcome to report on failure."""
        run = build_module(self._sandbox, folder, build, path, tools, folder / f"{module}.lean", module, timeout)
        if run.returncode != 0:
            return failure
        exported = export_module(self._sandbox, folder, build, path, tools, module, timeout)
        if exported is None:
            return failure
        (folder / f"{module}.export").write_bytes(exported)
        return None

    def _check_project(self, folder: Path, target: str, candidate: str, timeout: float) -> tuple[ProofOutcome, str]:
        """Build and export both modules against read-only packages, then compare their exports."""
        build, tools, path = self._prepare_project(folder, target, candidate)
        if not self._compile_needed(folder, build, tools, path, candidate, timeout):
            return ProofOutcome.ERROR, "project module build failed"
        for module, failure in (
            ("GauntletChallenge", ProofOutcome.ERROR),
            ("GauntletSolution", ProofOutcome.REJECTED),
        ):
            outcome = self._build_and_export(folder, build, tools, path, module, timeout, failure)
            if outcome is not None:
                return outcome, f"{module} build or export failed"
        return compare(self._sandbox, folder, tools, timeout)

    def _check(self, folder: Path, target: str, candidate: str, timeout: float) -> tuple[ProofOutcome, str]:
        """Compare a complete Solution module with a separately generated trusted Challenge."""
        if self.project is None:
            return self._check_plain(folder, target, candidate, timeout)
        return self._check_project(folder, target, candidate, timeout)
