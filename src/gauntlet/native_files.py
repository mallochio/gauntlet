"""Find literal local includes without invoking a compiler or trusting arbitrary paths in candidate data."""

from __future__ import annotations

import re
import warnings
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from gauntlet.preflight.core import file_sha256

_NATIVE = {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hh", ".hxx", ".cu", ".cuh"}
_INCLUDE = re.compile(r'^\s*#\s*include\s*"([^"\n]+)"', re.MULTILINE)


def local_sources(paths: Iterable[Path]) -> dict[str, Path]:
    """Follow existing quoted includes under the working directory, once per source path."""
    root = Path.cwd()
    pending = [path for path in paths if path.suffix.lower() in _NATIVE]
    found: dict[str, Path] = {}
    visited: set[Path] = set()
    while pending:
        path = pending.pop()
        resolved = path.resolve()
        if not resolved.is_relative_to(root) or not path.is_file():
            continue
        label = str(path.absolute().relative_to(root))
        found[label] = path
        if resolved in visited:
            continue
        visited.add(resolved)
        text = path.read_text(encoding="utf-8", errors="replace")
        for name in _INCLUDE.findall(text):
            header = path.parent / name
            if not header.is_absolute() or header.is_relative_to(root):
                pending.append(Path(header.absolute()))
    return found


def candidate_sources(candidate: Any) -> dict[str, str]:
    """Pin native program inputs from a candidate, warning about the limits of discovery."""
    values = candidate.values() if isinstance(candidate, Mapping) else (candidate,)
    paths = [Path(v) for v in values if isinstance(v, (str, Path)) and Path(v).suffix.lower() in _NATIVE]
    if not paths:
        return {}
    warnings.warn(
        "Only C/C++ files relative to the working directory and their local quoted includes are tracked automatically. "
        "List other headers, build inputs and data under harness= before starting the climb.",
        stacklevel=3,
    )
    return {label: file_sha256(path) for label, path in local_sources(paths).items()}


def changed_sources(begun: list[dict[str, Any]]) -> list[str]:
    """Check every native source pinned by an earlier try before spending more budget."""
    expected = {label: digest for start in begun for label, digest in start.get("sources", {}).items()}
    changed = []
    for label, digest in expected.items():
        path = Path(label)
        try:
            if path.resolve().is_relative_to(Path.cwd()) and path.is_file() and file_sha256(path) == digest:
                continue
        except OSError:
            pass
        changed.append(label)
    return changed
