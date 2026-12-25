"""Hash-chained JSONL ledger for study execution."""

from __future__ import annotations

import hashlib
import io
import json
import os
from collections.abc import Callable, Iterable
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, cast

_VERIFIED: dict[Path, tuple[bytes, tuple[dict[str, Any], ...]]] = {}
_PLAIN = {str, int, float, bool, type(None)}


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


def _jsonable(value: Any) -> Any:
    """Convert dataclasses, enums, and containers into JSON-safe values; copy a str-keyed dict of plain values whole."""
    if type(value) is dict and set(map(type, value)) <= {str}:
        if set(map(type, value.values())) <= _PLAIN:
            return dict(sorted(value.items()))
        return {key: _jsonable(value[key]) for key in sorted(value)}
    if is_dataclass(value):
        return _jsonable(asdict(cast(Any, value)))
    if isinstance(value, Enum):
        return _jsonable(value.value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return repr(value)


def _canonical_json(value: Any) -> str:
    """Serialize an already JSON-safe value (``_jsonable`` output or parsed JSON) to canonical JSON."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _record_hash(record: dict[str, Any]) -> str:
    """Hash one JSON-safe ledger record, excluding its own ``hash`` field."""
    body = {key: value for key, value in record.items() if key != "hash"}
    return hashlib.sha256(_canonical_json(body).encode()).hexdigest()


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


def _verify_chain(entries: list[dict[str, Any]], start: int) -> None:
    """Raise when the sequence or hash chain breaks at or after ``entries[start]``; earlier records verified."""
    previous_hash = entries[start - 1]["hash"] if start else ""
    for index, record in enumerate(entries[start:], start=start + 1):
        if record.get("seq") != index:
            raise LedgerIntegrityError(f"ledger sequence expected {index}, got {record.get('seq')!r}")
        if record.get("prev_hash") != previous_hash:
            raise LedgerIntegrityError(f"ledger sequence {index} has a broken previous hash")
        expected = _record_hash(record)
        if record.get("hash") != expected:
            raise LedgerIntegrityError(f"ledger sequence {index} does not match its hash")
        previous_hash = expected


class Ledger:
    """An append-only hash-chained ledger."""

    def __init__(self, path: Path, entries: list[dict[str, Any]]) -> None:
        """Bind the ledger to an open path and its verified records."""
        self.path = path
        self.entries = entries
        self.on_write: Callable[[dict[str, Any]], None] | None = None

    @classmethod
    def open(cls, path: str | Path) -> Ledger:
        """Open or create a ledger and verify its hash chain."""
        ledger_path = Path(path)
        if not ledger_path.exists():
            ledger_path.parent.mkdir(parents=True, exist_ok=True)
            ledger_path.touch()
            return cls(ledger_path, [])
        ledger = cls(ledger_path, _read_records(ledger_path))
        ledger.verify()
        return ledger

    @classmethod
    def _reopen(cls, path: str | Path, data: bytes | None = None) -> Ledger:
        """Open an existing ledger like ``open``, verifying only the lines added since this process last verified it.

        ``data`` is the file's content when the caller already read it. When the bytes this process last verified
        are an exact prefix of the file, only the rest is parsed and checked, continuing the hash chain. Anything
        else, including any problem in the new lines, gets the full check ``open`` does on the same bytes and raises
        its error. Only bytes that end with a complete line are kept, since only they split into the same lines
        once more follow; ``_VERIFIED`` maps each resolved path to those bytes and their records. Those records
        refuse changes and each ledger gets its own list of them, so no caller can make the cache differ from the file.
        """
        ledger_path = Path(path)
        key = ledger_path.resolve()
        content = ledger_path.read_bytes() if data is None else data
        cached = _VERIFIED.pop(key, None)
        entries: list[dict[str, Any]] | None = None
        if cached is not None and content.startswith(cached[0]):
            known, previous = cached
            try:
                entries = [*previous, *_parse_chunks(io.BytesIO(content[len(known) :]), lambda: None, _read_only)]
                _verify_chain(entries, len(previous))
            except (LedgerIntegrityError, UnicodeDecodeError):
                entries = None
        if entries is None:
            entries = _parse_chunks(io.BytesIO(content), lambda: content.decode("utf-8"), _read_only)
            _verify_chain(entries, 0)
        if content.endswith(b"\n"):
            _VERIFIED[key] = (content, tuple(entries))
        return cls(ledger_path, entries)

    def verify(self) -> None:
        """Raise when the sequence or hash chain is broken."""
        _verify_chain(self.entries, 0)

    def append(self, event: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Append one hash-chained record and fsync it to disk."""
        return self.write(*self.prepare(event, payload))

    def prepare(self, event: str, payload: dict[str, Any] | None = None) -> tuple[dict[str, Any], str]:
        """Return the next record and its line: the hashed body with ``"hash"`` inserted after ``"event"``, by key order."""
        if not event:
            raise ValueError("ledger event must not be empty")
        previous_hash = self.entries[-1]["hash"] if self.entries else ""
        record: dict[str, Any] = {
            "seq": len(self.entries) + 1,
            "event": event,
            "payload": _jsonable({} if payload is None else payload),
            "prev_hash": previous_hash,
        }
        body = _canonical_json(record)
        record["hash"] = hashlib.sha256(body.encode()).hexdigest()
        split = len(_canonical_json({"event": event})) - 1
        return record, f'{body[:split]},"hash":"{record["hash"]}"{body[split:]}\n'

    def write(self, record: dict[str, Any], line: str) -> dict[str, Any]:
        """Write a record that ``prepare`` built as the next one; a failed write leaves the file as it was."""
        try:
            self._store(line)
        except OSError as exc:
            message = (
                f"the ledger {self.path} could not be written ({exc}), so this record was not kept; "
                "rerunning the same command resumes the study"
            )
            raise (OSError(exc.errno, message) if exc.errno else OSError(message)) from exc
        self.entries.append(record)
        if self.on_write is not None:
            self.on_write(record)
        return record

    def _store(self, line: str) -> None:
        """Write one line to disk and fsync it, cutting the file back to where it was if any step fails."""
        with self.path.open("ab", buffering=0) as handle:
            start = handle.seek(0, os.SEEK_END)
            try:
                data = line.encode("utf-8")
                while data:
                    data = data[handle.write(data) :]
                os.fsync(handle.fileno())
            except OSError:
                os.ftruncate(handle.fileno(), start)
                raise

    def events(self, event: str | None = None) -> list[dict[str, Any]]:
        """Return all records, optionally filtered by event name."""
        if event is None:
            return list(self.entries)
        return [record for record in self.entries if record.get("event") == event]

    def last(self, event: str) -> dict[str, Any] | None:
        """Return the most recent record for an event, if any."""
        for record in reversed(self.entries):
            if record.get("event") == event:
                return record
        return None

    def has(self, event: str) -> bool:
        """Return whether the ledger contains an event."""
        return self.last(event) is not None

    def run_records(self) -> dict[str, dict[str, Any]]:
        """Index run records by their payload key."""
        records: dict[str, dict[str, Any]] = {}
        for record in self.events("run"):
            payload = record.get("payload", {})
            key = payload.get("key")
            if isinstance(key, str):
                records[key] = payload
        return records

    def sealed_open_count(self) -> int:
        """Count how many times the sealed confirm split was opened."""
        return len(self.events("sealed_open"))

    def spent_budget(self) -> float:
        """Return the compute charged by gate records."""
        return sum(float(record.get("payload", {}).get("cost", 0.0)) for record in self.events("gate"))


class MemoryLedger(Ledger):
    """A ledger kept in memory for simulated studies: the same records and hash chain, nothing on disk."""

    def __init__(self) -> None:
        """Start an empty ledger that never touches the file system."""
        super().__init__(Path("memory-ledger"), [])

    def _store(self, line: str) -> None:
        """Keep the record in memory only."""
        del line
