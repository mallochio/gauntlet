"""Freeze a Python research runner and its inputs, then run the copy with separate writable runs/."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from gauntlet.ledger import Ledger
from gauntlet.preflight.core import file_sha256

_LAUNCH = """
import os, runpy, sys
sys.argv.pop(0)
sys.path.insert(0, os.getcwd())
runpy.run_path(os.path.abspath(sys.argv[0]), run_name='__main__')
"""


def _inputs(paths: list[Path]) -> dict[str, str]:
    """Collect explicitly named source files, rejecting aliases and mutable output directories."""
    files = {}
    for path in paths:
        if path.is_absolute() or not path.parts or ".." in path.parts or path.parts[0] == "runs":
            raise ValueError(f"use project-relative inputs outside runs/: {path}")
        if path.resolve() != path.absolute() or not path.is_file() or path.suffix in (".pyc", ".pyo"):
            raise ValueError(f"expected a regular source or data file, not a link or bytecode: {path}")
        files[path.as_posix()] = file_sha256(path)
    return files


def _create(folder: Path, script: Path, inputs: list[Path]) -> None:
    """Copy a closed set of files once, never overwriting an earlier campaign."""
    if script.suffix != ".py" or len(script.parts) != 1:
        raise ValueError("choose a top-level Python script as the entry point")
    hashes = _inputs([script, *inputs])
    folder.mkdir(parents=True)
    root = folder / "project"
    for name in hashes:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(name, target)
    entry = Ledger.open(folder / "snapshot.jsonl").append("snapshot", {"script": str(script), "files": hashes})
    print(f"Snapshot {entry['hash']} in {root}. Write results under runs/.")


def _run(folder: Path, args: list[str]) -> int:
    """Verify the full source tree before importing the runner in a fresh interpreter."""
    manifest = folder / "snapshot.jsonl"
    if not manifest.is_file():
        raise ValueError(f"missing snapshot: {folder}")
    entries = Ledger.open(manifest).entries
    if len(entries) != 1 or entries[0]["event"] != "snapshot":
        raise ValueError("expected a single snapshot registration")
    plan = entries[0]["payload"]
    root = folder / "project"
    if root.is_symlink() or (root / "runs").is_symlink():
        raise ValueError("snapshot directories cannot be links")
    current = {}
    for source in root.iterdir():
        if source.name == "runs" and source.is_dir():
            continue
        for path in (source, *source.rglob("*")):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError(f"unexpected snapshot entry: {path}")
            if path.is_file():
                current[path.relative_to(root).as_posix()] = file_sha256(path)
    if current != plan["files"] or plan["script"] not in current:
        raise ValueError("snapshot inputs changed; restore the original files before resuming")
    command = [sys.executable, "-I", "-B", "-c", _LAUNCH, plan["script"], *args]
    return subprocess.run(command, cwd=root).returncode


def main() -> int:
    """Create a snapshot, or pass the remaining arguments to its frozen script."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("create")
    create.add_argument("folder", type=Path)
    create.add_argument("script", type=Path)
    create.add_argument("inputs", type=Path, nargs="*")
    run = commands.add_parser("run")
    run.add_argument("folder", type=Path)
    run.add_argument("args", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    try:
        if options.action == "run":
            return _run(options.folder, options.args)
        _create(options.folder, options.script, options.inputs)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
