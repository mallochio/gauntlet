"""Lean project comparison: reasons, redefinitions and pinned files."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from gauntlet import Lean, Ledger, Proof, ProofOutcome, SpecChangedError


def _require_lean() -> Path:
    """Return the pinned Lean toolchain or skip a test that needs it."""
    if "GAUNTLET_LEAN" not in os.environ:
        pytest.skip("set GAUNTLET_LEAN to a Linux Lean 4.35 installation with bwrap on PATH")
    return Path(os.environ["GAUNTLET_LEAN"]).resolve()


def _build_lean_module(toolchain: Path, source: Path, output: Path) -> None:
    """Compile one trusted Lean module into a prebuilt package directory."""
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [str(toolchain / "bin" / "lean"), str(source), "-o", str(output), "-i", str(output.with_suffix(".ilean"))],
        cwd=source.parent,
        check=True,
        capture_output=True,
    )


def _tiny_manifest(project: Path) -> None:
    """Write a manifest whose one package points at the local dep directory."""
    manifest = {
        "version": "1.3.0",
        "name": "proj",
        "packagesDir": ".lake/packages",
        "packages": [
            {
                "type": "git",
                "name": "dep",
                "scope": "",
                "url": "https://example.invalid/dep",
                "rev": "local",
                "configFile": "lakefile.toml",
                "manifestFile": "lake-manifest.json",
                "inherited": False,
            }
        ],
    }
    (project / "lake-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _tiny_project(tmp_path: Path, toolchain: Path) -> Path:
    """A project whose module imports a tiny prebuilt package module."""
    project = tmp_path / "proj"
    package = project / ".lake" / "packages" / "dep"
    (package / ".lake" / "build" / "lib" / "lean").mkdir(parents=True)
    (package / "lakefile.toml").write_text('name = "dep"\n', encoding="utf-8")
    (package / "Dep.lean").write_text("namespace Dep\ndef four : Nat := 4\nend Dep\n", encoding="utf-8")
    _build_lean_module(toolchain, package / "Dep.lean", package / ".lake" / "build" / "lib" / "lean" / "Dep.olean")
    (project / "lakefile.toml").write_text('name = "proj"\n', encoding="utf-8")
    (project / "Demo.lean").write_text(
        "import Dep\nnamespace Demo\ndef value : Nat := Dep.four + 1\nend Demo\n", encoding="utf-8"
    )
    _tiny_manifest(project)
    return project


def _tiny_proof(
    toolchain: Path, project: Path, campaign: Path, target: str, imports: tuple[str, ...] = ("Demo",)
) -> Proof:
    """Build a project-mode proof for the tiny project."""
    return Proof(
        name="tiny",
        target=target,
        campaign=campaign,
        timeout=120,
        verifier=Lean(toolchain, project=project, imports=imports),
    )


def _last_reason(campaign: Path) -> str:
    """Read the comparator reason recorded on the last proof check."""
    events = Ledger.open(campaign / "campaign.jsonl").events("proof_check")
    return str(events[-1]["payload"].get("reason", ""))


@pytest.mark.extra
def test_a_different_true_statement_is_rejected_by_the_comparison(tmp_path: Path) -> None:
    toolchain = _require_lean()
    project = _tiny_project(tmp_path, toolchain)
    campaign = tmp_path / "campaign"
    proof = _tiny_proof(toolchain, project, campaign, "Demo.value = 5")
    proof.register()
    good = "import Demo\ntheorem gauntlet_target : Demo.value = 5 := by rfl\n"
    assert proof.check(good) is ProofOutcome.LEAN_CHECKED
    different = "import Demo\ntheorem gauntlet_target : Demo.value = Demo.value := by rfl\n"
    assert proof.check(different) is ProofOutcome.REJECTED
    assert "statement do not match" in _last_reason(campaign)


@pytest.mark.extra
def test_redefining_a_constant_the_target_uses_is_rejected(tmp_path: Path) -> None:
    toolchain = _require_lean()
    project = _tiny_project(tmp_path, toolchain)
    campaign = tmp_path / "campaign"
    proof = _tiny_proof(toolchain, project, campaign, "Dep.four = 5", ("Dep",))
    proof.register()
    redefinition = "namespace Dep\ndef four : Nat := 5\nend Dep\ntheorem gauntlet_target : Dep.four = 5 := by rfl\n"
    assert proof.check(redefinition) is ProofOutcome.REJECTED
    reason = _last_reason(campaign)
    assert "does not match" in reason
    assert "Dep.four" in reason


@pytest.mark.extra
def test_a_project_module_can_import_a_prebuilt_package_module(tmp_path: Path) -> None:
    toolchain = _require_lean()
    project = _tiny_project(tmp_path, toolchain)
    campaign = tmp_path / "campaign"
    proof = _tiny_proof(toolchain, project, campaign, "Demo.value = 5")
    proof.register()
    good = "import Demo\ntheorem gauntlet_target : Demo.value = 5 := by rfl\n"
    assert proof.check(good) is ProofOutcome.LEAN_CHECKED


def _blocks_check(proof: Proof, good: str, path: Path, changed: bytes) -> None:
    """Change one file, expect check to refuse it, then restore the file."""
    original = path.read_bytes()
    try:
        path.write_bytes(changed)
        with pytest.raises(SpecChangedError):
            proof.check(good)
    finally:
        path.write_bytes(original)


@pytest.mark.extra
def test_changing_a_pinned_file_after_registration_blocks_check(tmp_path: Path) -> None:
    toolchain = _require_lean()
    project = _tiny_project(tmp_path, toolchain)
    campaign = tmp_path / "campaign"
    proof = _tiny_proof(toolchain, project, campaign, "Demo.value = 5")
    proof.register()
    good = "import Demo\ntheorem gauntlet_target : Demo.value = 5 := by rfl\n"
    package = project / ".lake" / "packages" / "dep"
    manifest = project / "lake-manifest.json"
    _blocks_check(proof, good, manifest, manifest.read_bytes().replace(b"local", b"changed"))
    _blocks_check(proof, good, package / ".lake" / "build" / "lib" / "lean" / "Dep.olean", b"changed")
    _blocks_check(proof, good, project / "Demo.lean", (project / "Demo.lean").read_bytes() + b"\n")
    _blocks_check(proof, good, package / "Dep.lean", (package / "Dep.lean").read_bytes() + b"\n")
    assert proof.check(good) is ProofOutcome.LEAN_CHECKED
