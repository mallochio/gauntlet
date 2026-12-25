"""Stable hashing helpers for study specifications."""

from __future__ import annotations

import inspect
import json
from dataclasses import asdict, is_dataclass
from enum import Enum
from typing import Any, cast

SCALAR_TYPES = frozenset({str, int, float, bool, type(None)})
_ENCODER = json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
_BLOCKS_KEPT = 1024
_blocks: dict[tuple[int, int], tuple[list[str], str]] = {}


def stable_value(value: Any) -> Any:
    """Recursively convert a value into a stable JSON-ready form."""
    if type(value) in SCALAR_TYPES:
        return value
    if type(value) in (list, tuple) and SCALAR_TYPES.issuperset(map(type, value)):
        return list(value)
    if is_dataclass(value):
        return stable_value(asdict(cast(Any, value)))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): stable_value(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [stable_value(item) for item in value]
    if callable(value) and not isinstance(value, type):
        return callable_fingerprint(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return repr(value)


def immutable(value: Any) -> bool:
    """Return whether a value is an exact str, int, float, bool, or None, or a tuple of only such values."""
    return type(value) in SCALAR_TYPES or (type(value) is tuple and all(immutable(part) for part in value))


def canonical_json(value: Any) -> str:
    """Serialize a value to canonical JSON for hashing."""
    return _ENCODER.encode(stable_value(value))


def _source(target: Any) -> str:
    """Return ``inspect.getsource(target)``, reusing the block last cut from the same source lines.

    ``inspect.findsource`` runs on every call, and its ``linecache.checkcache`` rereads a file whose size or
    modification time changed into a new line list, so an edited file never matches a kept block. Only the
    tokenizing in ``inspect.getblock`` is skipped, and only for the very list object it last cut.
    """
    target = inspect.unwrap(target)
    if not (inspect.isfunction(target) or inspect.isclass(target)):
        return inspect.getsource(target)
    lines, start = inspect.findsource(target)
    key = (id(lines), start)
    kept = _blocks.get(key)
    if kept is not None and kept[0] is lines:
        return kept[1]
    source = "".join(inspect.getblock(lines[start:]))
    if len(_blocks) >= _BLOCKS_KEPT:
        del _blocks[next(iter(_blocks))]
    _blocks[key] = (lines, source)
    return source


def callable_fingerprint(value: Any) -> dict[str, Any]:
    """Fingerprint a callable by source and optional spec configuration."""
    target = value if inspect.isfunction(value) or inspect.isbuiltin(value) else type(value)
    try:
        source = getattr(target, "spec_source", None) or _source(target)
    except (OSError, TypeError):
        source = f"{getattr(target, '__module__', type(target).__module__)}.{getattr(target, '__qualname__', type(target).__qualname__)}"
    spec_fingerprint = getattr(value, "spec_fingerprint", None)
    config = spec_fingerprint() if callable(spec_fingerprint) else None
    return {"source": source, "config": stable_value(config)}
