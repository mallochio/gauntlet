"""Find, pin and stage the prebuilt Lake project a Lean proof check uses."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from gauntlet.preflight.core import file_sha256

_PACKAGE_FILES = {"lakefile.toml", "lakefile.lean", "lake-manifest.json", "lean-toolchain"}
_MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_']*(\.[A-Za-z_][A-Za-z0-9_']*)*")
_IMPORT_LINE = re.compile(r"^\s*import\s+(.+)$", re.MULTILINE)


def lakefile(project: Path) -> Path:
    """Find the configuration file Lake would use, preferring lakefile.lean as Lake does."""
    lean, toml = project / "lakefile.lean", project / "lakefile.toml"
    if lean.is_file():
        return lean
    if toml.is_file():
        return toml
    raise FileNotFoundError(f"{project} has no lakefile.lean or lakefile.toml")


def manifest(project: Path) -> tuple[dict[str, Any], Path]:
    """Load the project's manifest, which pins each dependency's source revision."""
    path = project / "lake-manifest.json"
    if not path.is_file():
        raise FileNotFoundError(f"{project} has no lake-manifest.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        raise ValueError(f"{path} has no package list")
    return data, path


def _package_source(project: Path, packages_dir: Path, entry: dict[str, Any]) -> tuple[str, Path]:
    """Resolve one manifest entry to its package name and prebuilt directory."""
    name, kind = entry.get("name"), entry.get("type")
    if not isinstance(name, str) or name in ("", ".", "..") or "/" in name or "\\" in name:
        raise ValueError(f"{project} has a malformed package entry")
    if kind == "path" and isinstance(entry.get("dir"), str):
        source = Path(entry["dir"])
        if not source.is_absolute():
            source = project / source
    elif kind == "git":
        source = packages_dir / name
        subdir = entry.get("subDir")
        if isinstance(subdir, str):
            source = source / subdir
    else:
        raise ValueError(f"package {name!r} has unsupported type {kind!r}")
    source = source.resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"prebuilt package {name!r} not found at {source}")
    return name, source


def package_sources(project: Path) -> list[tuple[str, Path, dict[str, Any]]]:
    """Find each dependency's prebuilt directory from the manifest, refusing missing packages."""
    data, _ = manifest(project)
    packages_dir = Path(data.get("packagesDir", ".lake/packages"))
    if not packages_dir.is_absolute():
        packages_dir = project / packages_dir
    sources = []
    for entry in data["packages"]:
        if not isinstance(entry, dict):
            raise ValueError(f"{project} has a malformed package entry")
        name, source = _package_source(project, packages_dir, entry)
        sources.append((name, source, entry))
    return sources


def _hashed(path: Path) -> bool:
    """Say whether a prebuilt package file can affect a Lean build."""
    return path.suffix in (".olean", ".lean") or path.name in _PACKAGE_FILES


def prebuilt_digest(sources: list[tuple[str, Path, dict[str, Any]]]) -> str:
    """Hash the sources and compiled modules of every prebuilt package by content."""
    digest = hashlib.sha256()
    for name, source, _ in sorted(sources):
        for path in sorted(source.rglob("*")):
            relative = path.relative_to(source)
            if path.is_file() and ".git" not in relative.parts and _hashed(path):
                digest.update(f"{name}/{relative.as_posix()}\0{file_sha256(path)}\n".encode())
    return digest.hexdigest()


def source_digest(project: Path, packages: list[tuple[str, Path, dict[str, Any]]]) -> str:
    """Hash the project's own Lean modules, leaving out build output and package trees."""
    roots = {source for _, source, _ in packages}
    digest = hashlib.sha256()
    for path in sorted(project.rglob("*.lean")):
        relative = path.relative_to(project)
        if any(part in {".lake", ".git"} or part.startswith(".gauntlet_") for part in relative.parts):
            continue
        if any(path.is_relative_to(root) for root in roots):
            continue
        digest.update(f"{relative.as_posix()}\0{file_sha256(path)}\n".encode())
    return digest.hexdigest()


def project_settings(project: Path) -> dict[str, Any]:
    """Pin the project's lakefile, manifest, sources and prebuilt dependency contents by hash."""
    if not project.is_dir():
        raise FileNotFoundError(f"Lean project directory not found: {project}")
    config = lakefile(project)
    _, manifest_path = manifest(project)
    packages = package_sources(project)
    return {
        "path": str(project),
        "lakefile": config.name,
        "lakefile_sha256": file_sha256(config),
        "manifest_sha256": file_sha256(manifest_path),
        "sources": source_digest(project, packages),
        "prebuilt": prebuilt_digest(packages),
    }


def _link_or_copy(source: str, destination: str) -> None:
    """Hardlink a prebuilt file when the filesystems match, copying it otherwise."""
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def link_tree(source: Path, destination: Path) -> None:
    """Stage a read-only package tree, leaving out git history the checker never reads."""
    shutil.copytree(source, destination, copy_function=_link_or_copy, ignore=shutil.ignore_patterns(".git"))


def stage_project(project: Path, folder: Path) -> list[Path]:
    """Copy project sources and hardlink prebuilt packages into the read-only workspace."""
    packages = package_sources(project)
    sources = {source for _, source, _ in packages}

    def ignore(directory: str, names: list[str]) -> set[str]:
        """Skip build output, git history and the package trees staged separately."""
        return {
            name
            for name in names
            if name in {".lake", ".git", ".gauntlet_packages", ".gauntlet_build"}
            or (Path(directory) / name).resolve() in sources
        }

    shutil.copytree(project, folder, dirs_exist_ok=True, ignore=ignore)
    staged = folder / ".gauntlet_packages"
    staged.mkdir()
    result = []
    for name, source, _ in packages:
        target = staged / name
        link_tree(source, target)
        result.append(target)
    return result


def imports_of(path: Path) -> set[str]:
    """Read the module names a Lean source imports."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return set()
    names: set[str] = set()
    for line in _IMPORT_LINE.findall(text):
        names.update(token for token in line.split() if _MODULE.fullmatch(token))
    return names


def imports_in(text: str) -> set[str]:
    """Read the module names an in-memory Lean source imports."""
    names: set[str] = set()
    for line in _IMPORT_LINE.findall(text):
        names.update(token for token in line.split() if _MODULE.fullmatch(token))
    return names


def compile_order(modules: dict[str, Path], needed: set[str]) -> list[str]:
    """Order project modules so every imported module compiles before its importer."""
    order: list[str] = []
    visiting: set[str] = set()
    done: set[str] = set()

    def visit(name: str) -> None:
        """Add a module after the project modules it imports."""
        if name in done or name not in modules:
            return
        if name in visiting:
            raise ValueError(f"project module import cycle at {name}")
        visiting.add(name)
        for imported in imports_of(modules[name]):
            visit(imported)
        visiting.remove(name)
        done.add(name)
        order.append(name)

    for name in sorted(needed):
        visit(name)
    return order


def project_modules(folder: Path) -> dict[str, Path]:
    """Map each project module name to its source file, skipping staged packages and build output."""
    modules = {}
    for path in sorted(folder.rglob("*.lean")):
        relative = path.relative_to(folder)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if relative.name in {"GauntletChallenge.lean", "GauntletSolution.lean"}:
            continue
        modules[".".join(relative.with_suffix("").parts)] = path
    return modules
