"""Lean project mode: prebuilt packages, project modules and registration pins."""

import hashlib
import json
import os
from pathlib import Path

import pytest

from gauntlet import Lean, Proof, ProofOutcome, SpecChangedError


def _fake_toolchain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A toolchain and bwrap just real enough for settings hashing without running Lean."""
    toolchain = tmp_path / "lean"
    (toolchain / "bin").mkdir(parents=True)
    for name in ("lake", "lean", "leanexport", "leanchecker"):
        (toolchain / "bin" / name).write_text("", encoding="utf-8")
    (toolchain / "lib" / "lean").mkdir(parents=True)
    (toolchain / "lib" / "lean" / "libLean.so").write_bytes(b"so")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    bwrap = bindir / "bwrap"
    bwrap.write_text("#!/bin/sh\n", encoding="utf-8")
    bwrap.chmod(0o755)
    monkeypatch.setenv("PATH", str(bindir))
    return toolchain


def _write_manifest(project: Path) -> None:
    """Write a manifest whose one package pins revision abc."""
    manifest = {
        "version": "1.3.0",
        "name": "proj",
        "packagesDir": ".lake/packages",
        "packages": [
            {
                "type": "git",
                "name": "mathlib",
                "scope": "",
                "url": "https://example.com/mathlib",
                "rev": "abc",
                "configFile": "lakefile.toml",
                "manifestFile": "lake-manifest.json",
                "inherited": False,
            }
        ],
    }
    (project / "lake-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _fake_project(tmp_path: Path) -> Path:
    """A Lake project with one prebuilt git package."""
    project = tmp_path / "proj"
    package = project / ".lake" / "packages" / "mathlib"
    (package / ".lake" / "build" / "lib" / "lean").mkdir(parents=True)
    (project / "lakefile.toml").write_text('name = "proj"\n', encoding="utf-8")
    _write_manifest(project)
    (package / "Mathlib.lean").write_text("def x := 1\n", encoding="utf-8")
    (package / ".lake" / "build" / "lib" / "lean" / "Mathlib.olean").write_bytes(b"olean")
    return project


def _proof(toolchain: Path, project: Path, campaign: Path, imports: tuple[str, ...]) -> Proof:
    """Build a project-mode proof under one campaign."""
    return Proof(
        name="mathlib-target",
        target="x = 1",
        verifier=Lean(toolchain, project=project, imports=imports),
        campaign=campaign,
    )


def test_plain_lean_settings_keep_the_default_import_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Lean(_fake_toolchain(tmp_path, monkeypatch))._settings()
    assert set(settings) == {"kind", "tools", "bwrap", "config", "lakefile"}
    assert "Challenge" in settings["lakefile"]


@pytest.mark.parametrize("imports", [("bad module",), ("",)])
def test_lean_imports_must_be_module_names(imports: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        Lean("lean", imports=imports)


def test_a_changed_manifest_or_imports_changes_the_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    toolchain, project, campaign = _fake_toolchain(tmp_path, monkeypatch), _fake_project(tmp_path), tmp_path / "camp"
    registration = _proof(toolchain, project, campaign, ("Mathlib",)).register()
    assert _proof(toolchain, project, campaign, ("Mathlib",)).register() == registration
    with pytest.raises(SpecChangedError):
        _proof(toolchain, project, campaign, ("Mathlib", "Other")).register()
    manifest = project / "lake-manifest.json"
    original = manifest.read_text(encoding="utf-8")
    manifest.write_text(original.replace("abc", "def"), encoding="utf-8")
    with pytest.raises(SpecChangedError):
        _proof(toolchain, project, campaign, ("Mathlib",)).register()


def test_changed_prebuilt_files_change_the_registration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    toolchain, project, campaign = _fake_toolchain(tmp_path, monkeypatch), _fake_project(tmp_path), tmp_path / "camp"
    _proof(toolchain, project, campaign, ("Mathlib",)).register()
    package = project / ".lake" / "packages" / "mathlib"
    (package / ".lake" / "build" / "lib" / "lean" / "Mathlib.olean").write_bytes(b"changed")
    with pytest.raises(SpecChangedError):
        _proof(toolchain, project, campaign, ("Mathlib",)).register()
    (package / "Mathlib.lean").write_text("def x := 2\n", encoding="utf-8")
    with pytest.raises(SpecChangedError):
        _proof(toolchain, project, campaign, ("Mathlib",)).register()


@pytest.mark.extra
def test_lean_project_modules_work_as_imports(tmp_path: Path) -> None:
    if "GAUNTLET_LEAN" not in os.environ:
        pytest.skip("set GAUNTLET_LEAN to a Linux Lean 4.35 installation with bwrap on PATH")
    project = tmp_path / "proj"
    project.mkdir()
    (project / "lakefile.toml").write_text('name = "proj"\n', encoding="utf-8")
    (project / "Demo.lean").write_text("def three : Nat := 3\n", encoding="utf-8")
    manifest = {"version": "1.3.0", "name": "proj", "packages": [], "packagesDir": ".lake/packages"}
    (project / "lake-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    proof = Proof(
        name="demo",
        target="three = 3",
        campaign=tmp_path / "campaign",
        timeout=120,
        verifier=Lean(os.environ["GAUNTLET_LEAN"], project=project, imports=("Demo",)),
    )
    proof.register()
    theorem = "import Demo\ntheorem gauntlet_target : three = 3 := "
    for attempt in (
        theorem + "by sorry",
        "import Demo\naxiom assume_it : three = 3\n" + theorem + "assume_it",
        "import Demo\ntheorem gauntlet_target : three = 4 := by rfl",
    ):
        assert proof.check(attempt) is ProofOutcome.REJECTED
    assert proof.check(theorem + "by rfl") is ProofOutcome.LEAN_CHECKED


def _mathlib_packages(mathlib: Path) -> list[dict[str, object]]:
    """Rewrite Mathlib and its transitive packages as path entries."""
    manifest = json.loads((mathlib / "lake-manifest.json").read_text(encoding="utf-8"))
    packages = [
        {
            "type": "path",
            "scope": "",
            "name": "mathlib",
            "dir": str(mathlib),
            "copy": False,
            "configFile": "lakefile.lean",
            "manifestFile": "lake-manifest.json",
            "inherited": False,
        }
    ]
    for entry in manifest["packages"]:
        packages.append(
            {
                "type": "path",
                "scope": entry.get("scope", ""),
                "name": entry["name"],
                "dir": str(mathlib / ".lake" / "packages" / entry["name"]),
                "copy": False,
                "configFile": entry.get("configFile") or "lakefile.toml",
                "manifestFile": entry.get("manifestFile") or "lake-manifest.json",
                "inherited": True,
            }
        )
    return packages


def _mathlib_project(tmp_path: Path, mathlib: Path) -> Path:
    """Build a Lake project that requires a prebuilt Mathlib checkout by path."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "lakefile.toml").write_text(
        f'name = "proj"\n[[require]]\nname = "mathlib"\npath = "{mathlib}"\n', encoding="utf-8"
    )
    packages = _mathlib_packages(mathlib)
    (project / "lake-manifest.json").write_text(
        json.dumps({"version": "1.3.0", "name": "proj", "packagesDir": ".lake/packages", "packages": packages}),
        encoding="utf-8",
    )
    return project


def _mathlib_proof(tmp_path: Path, mathlib: Path, name: str, target: str) -> Proof:
    """Build a project-mode proof that imports one small Mathlib module."""
    project = _mathlib_project(tmp_path, mathlib)
    lean = Lean(os.environ["GAUNTLET_LEAN"], project=project, imports=("Mathlib.Data.Nat.Prime.Defs",))
    return Proof(name=name, target=target, verifier=lean, campaign=tmp_path / name, timeout=300)


@pytest.mark.extra
def test_lean_prebuilt_mathlib_checks_and_rejects_bad_proofs(tmp_path: Path) -> None:
    if "GAUNTLET_LEAN" not in os.environ or "GAUNTLET_MATHLIB" not in os.environ:
        pytest.skip("set GAUNTLET_LEAN and GAUNTLET_MATHLIB to a prebuilt Lean 4.35 Mathlib checkout")
    proof = _mathlib_proof(tmp_path, Path(os.environ["GAUNTLET_MATHLIB"]).resolve(), "prime", "Nat.Prime 5")
    proof.register()
    header = "import Mathlib.Data.Nat.Prime.Defs\n"
    assert proof.check(header + "theorem gauntlet_target : Nat.Prime 5 := by decide\n") is ProofOutcome.LEAN_CHECKED
    for attempt in (
        header + "theorem gauntlet_target : Nat.Prime 6 := by decide\n",
        header + "theorem gauntlet_target : Nat.Prime 5 := by sorry\n",
        header + "axiom assume_it : Nat.Prime 5\ntheorem gauntlet_target : Nat.Prime 5 := assume_it\n",
    ):
        assert proof.check(attempt) is ProofOutcome.REJECTED


@pytest.mark.extra
def test_lean_mathlib_tampering_does_not_pass_or_change_user_files(tmp_path: Path) -> None:
    if "GAUNTLET_LEAN" not in os.environ or "GAUNTLET_MATHLIB" not in os.environ:
        pytest.skip("set GAUNTLET_LEAN and GAUNTLET_MATHLIB to a prebuilt Lean 4.35 Mathlib checkout")
    mathlib = Path(os.environ["GAUNTLET_MATHLIB"]).resolve()
    proof = _mathlib_proof(tmp_path, mathlib, "false-prime", "Nat.Prime 6")
    proof.register()
    staged = mathlib / ".lake" / "build" / "lib" / "lean" / "Mathlib" / "Data" / "Nat" / "Prime" / "Defs.olean"
    user_file = tmp_path / "proj" / "lakefile.toml"
    before = (hashlib.sha256(staged.read_bytes()).hexdigest(), hashlib.sha256(user_file.read_bytes()).hexdigest())
    tamper = f"""import Mathlib.Data.Nat.Prime.Defs
import Lean
open Lean Elab Command
run_cmd do
  for path in ["{staged}", "{user_file}", "GauntletChallenge.lean", "GauntletChallenge.export"] do
    try IO.FS.writeFile path "tampered" catch _ => pure ()
"""
    assert proof.check(tamper + "theorem gauntlet_target : Nat.Prime 6 := by decide\n") is ProofOutcome.REJECTED
    after = (hashlib.sha256(staged.read_bytes()).hexdigest(), hashlib.sha256(user_file.read_bytes()).hexdigest())
    assert before == after
