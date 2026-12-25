"""Parse ledger files into records, read-only when ``Ledger._reopen`` shares them with its verified cache."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any


class LedgerIntegrityError(RuntimeError):
    """Raised when a ledger line or hash chain does not verify."""


def _refuse(*args: object, **kwargs: object) -> Any:
    """Refuse a change to a record that ``Ledger._reopen`` shares with its verified cache."""
    del args, kwargs
    raise TypeError("this ledger record is read-only, as read from its verified file; copy it to change it")


class _Record(dict):
    """A record parsed by ``Ledger._reopen``: a dict that refuses changes, so it always matches its verified line."""

    __slots__ = ()
    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _refuse


class _Values(list):
    """A list inside such a record, which refuses changes for the same reason."""

    __slots__ = ()
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _refuse
    append = clear = extend = insert = pop = remove = reverse = sort = _refuse


def _raise_decode_error(path: Path) -> None:
    """Raise the UTF-8 error that decoding the whole file gives, if any, so it wins over a bad line as before."""
    path.read_text(encoding="utf-8")


def _read_records(path: Path) -> list[dict[str, Any]]:
    """Parse a ledger file one line at a time, without holding the whole text and all its lines at once."""
    with path.open("rb") as handle:
        return _parse_chunks(handle, lambda: _raise_decode_error(path))


def _read_only_values(values: list[Any]) -> _Values:
    """Return a list and any lists nested in it as lists that refuse changes."""
    if list in map(type, values):
        return _Values(_read_only_values(value) if type(value) is list else value for value in values)
    return _Values(values)


def _read_only(parsed: dict[str, Any]) -> _Record:
    """Return a parsed JSON object as one that refuses changes; its nested objects were already built this way."""
    if list in map(type, parsed.values()):
        return _Record(
            (key, _read_only_values(value) if type(value) is list else value) for key, value in parsed.items()
        )
    return _Record(parsed)


def _parse_chunks(
    chunks: Iterable[bytes], decode_all: Callable[[], object], build: Callable[[Any], Any] | None = None
) -> list[dict[str, Any]]:
    """Parse b"\\n"-ended chunks of a ledger into records; ``decode_all`` decodes the whole content.

    ``build``, when given, turns each parsed JSON object into the one kept.

    Splitting each b"\\n"-ended chunk with ``str.splitlines`` gives the same lines and line numbers as splitting the
    whole decoded text, and a UTF-8 error anywhere in the content still wins over a bad line, with the same message,
    because ``decode_all`` runs before any line error is raised.
    """
    entries: list[dict[str, Any]] = []
    line_number = 0
    for chunk in chunks:
        try:
            text = chunk.decode("utf-8")
        except UnicodeDecodeError:
            decode_all()
            raise
        for line in text.splitlines():
            line_number += 1
            if not line.strip():
                continue
            try:
                record = json.loads(line, object_hook=build)
            except json.JSONDecodeError as exc:
                decode_all()
                raise LedgerIntegrityError(f"ledger line {line_number} is not valid JSON") from exc
            if not isinstance(record, dict):
                decode_all()
                raise LedgerIntegrityError(f"ledger line {line_number} is not an object")
            entries.append(record)
    return entries


def _starts_with(content: bytes, chunks: tuple[bytes, ...]) -> bool:
    """Return whether ``content`` begins with the chunks joined, without joining them."""
    offset = 0
    for chunk in chunks:
        if not content.startswith(chunk, offset):
            return False
        offset += len(chunk)
    return True


def _ending(chunks: tuple[bytes, ...], size: int) -> bytes:
    """Return the last ``size`` bytes of the chunks joined, or all of them when they are shorter."""
    ending = b""
    for chunk in reversed(chunks):
        if len(ending) >= size:
            break
        ending = chunk[-(size - len(ending)) :] + ending
    return ending
