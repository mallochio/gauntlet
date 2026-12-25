"""Hash-chained JSONL ledger for study execution."""

from __future__ import annotations

import hashlib
import io
import json
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, cast

from gauntlet.ledger_parse import (
    LedgerIntegrityError,
    _ending,
    _parse_chunks,
    _read_only,
    _read_records,
    _starts_with,
)

_VERIFIED: dict[Path, tuple[tuple[bytes, ...], tuple[dict[str, Any], ...]]] = {}
_PLAIN = {str, int, float, bool, type(None)}
_TAIL = 4096
SYNC_WINDOW_SECONDS = 0.05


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


def _unverified(path: Path) -> tuple[int, bytes] | None:
    """Return where the bytes this process last verified in ``path`` end, and the file's bytes after them.

    Only the last 4 KiB of the verified bytes are read again and compared, so an edit before them is not seen
    here; the next full check by ``Ledger._reopen`` finds it. ``None`` when those 4 KiB changed, the file is
    shorter, or this process has not verified the file, so the caller does the full check instead.
    """
    cached = _VERIFIED.get(path.resolve())
    if cached is None:
        return None
    size = sum(map(len, cached[0]))
    overlap = _ending(cached[0], _TAIL)
    with path.open("rb") as handle:
        handle.seek(size - len(overlap))
        data = handle.read()
    return (size, data[len(overlap) :]) if data.startswith(overlap) else None


class Ledger:
    """An append-only hash-chained ledger."""

    def __init__(self, path: Path, entries: list[dict[str, Any]]) -> None:
        """Bind the ledger to an open path and its verified records."""
        self.path = path
        self.entries = entries
        self.on_write: Callable[[dict[str, Any]], None] | None = None
        self._held: list[tuple[dict[str, Any], str]] | None = None
        self._sync = True
        self._synced_at = float("-inf")
        self._opening: tuple[int, str, bool] = (0, "", False)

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
    def _reopen(cls, path: str | Path, data: bytes | None = None, start: int = 0) -> Ledger:
        """Open an existing ledger like ``open``, verifying only the lines added since this process last verified it.

        ``data`` is the file's content when the caller already read it. When the bytes this process last verified
        are an exact prefix of the file, only the rest is parsed and checked, continuing the hash chain. With
        ``start``, ``data`` is instead the file from byte ``start`` on, as ``_unverified`` returned it, and the bytes
        before it are taken as the verified ones without reading them. Anything else, including any problem in the
        new lines, gets the full check ``open`` does on the whole file and raises its error. Only bytes that end
        with a complete line are kept, since only they split into the same lines once more follow; ``_VERIFIED``
        maps each resolved path to those bytes, as chunks so adding some never copies the rest, and their records.
        Those records refuse changes and each ledger gets its own list of them, so no caller can make the cache
        differ from the file.
        """
        ledger_path = Path(path)
        key = ledger_path.resolve()
        content = ledger_path.read_bytes() if data is None else data
        cached = _VERIFIED.pop(key, None)
        entries: list[dict[str, Any]] | None = None
        chunks = (content,)
        if cached is not None and (start or _starts_with(content, cached[0])):
            known, previous = cached
            fresh = content if start else content[sum(map(len, known)) :]
            try:
                entries = [*previous, *_parse_chunks(io.BytesIO(fresh), lambda: None, _read_only)]
                _verify_chain(entries, len(previous))
            except (LedgerIntegrityError, UnicodeDecodeError):
                entries = None
            if start:
                chunks = (*known, content) if content else known
        if entries is None:
            if start:
                return cls._reopen(ledger_path)
            entries = _parse_chunks(io.BytesIO(content), lambda: content.decode("utf-8"), _read_only)
            _verify_chain(entries, 0)
        if chunks[-1].endswith(b"\n"):
            _VERIFIED[key] = (chunks, tuple(entries))
        return cls(ledger_path, entries)

    def verify(self) -> None:
        """Raise when the sequence or hash chain is broken."""
        _verify_chain(self.entries, 0)

    def append(self, event: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Append one hash-chained record and fsync it to disk (except as ``write`` says)."""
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

    @contextmanager
    def preflight_batch(self) -> Iterator[None]:
        """Hold preflight records and write them with one fsync when the block ends or before any other record.

        A held record is in ``entries``, so the chain continues, but ``on_write`` sees it only once it is on disk.
        Losing held records only means their checks run again on resume, since nothing after them was written.
        """
        self._held = []
        try:
            yield
        finally:
            try:
                self._flush()
            finally:
                self._held = None

    def write(self, record: dict[str, Any], line: str) -> dict[str, Any]:
        """Write a record that ``prepare`` built as the next one; a failed write leaves the file as it was.

        Every record is written at once and fsynced, except a development run (a ``run`` before the ledger holds a
        ``sealed_open``) written within ``SYNC_WINDOW_SECONDS`` of this ledger's last fsync. Its line is made
        durable by the next fsync, at the latest the rung's gate. So a power cut loses at most that window of
        development runs, which rerun; an evaluator slower than the window gets every run fsynced. A held-out
        run, gate, opening, or verdict is always fsynced, and no record's bytes depend on the timing.
        """
        if self._held is not None and record["event"] == "preflight":
            self._held.append((record, line))
            self.entries.append(record)
            return record
        self._flush()
        self._kept(line, not self._deferrable(record))
        self.entries.append(record)
        if self.on_write is not None:
            self.on_write(record)
        return record

    def _deferrable(self, record: dict[str, Any]) -> bool:
        """Return whether a record may skip its fsync: a development run soon after this ledger's last fsync."""
        recent = time.monotonic() - self._synced_at < SYNC_WINDOW_SECONDS
        return record["event"] == "run" and recent and not self._opened()

    def _opened(self) -> bool:
        """Return whether ``entries`` holds a ``sealed_open``, reading only entries added since the last call.

        The answer is kept only while ``entries`` still holds, at the same place, the entry it last read; each hash
        covers the one before it, so the earlier entries are then the same ones. Anything else reads them all again.
        """
        entries = self.entries
        count, head, opened = self._opening
        if count > len(entries) or (count and entries[count - 1]["hash"] != head):
            count, opened = 0, False
        opened = opened or any(entry["event"] == "sealed_open" for entry in entries[count:])
        self._opening = (len(entries), entries[-1]["hash"] if entries else "", opened)
        return opened

    def _flush(self) -> None:
        """Write the held preflight records with one fsync; if that fails, drop them from ``entries`` too."""
        held = self._held
        if not held:
            return
        self._held = []
        try:
            self._kept("".join(line for _, line in held))
        except OSError:
            del self.entries[-len(held) :]
            raise
        for record, _ in held:
            if self.on_write is not None:
                self.on_write(record)

    def _kept(self, data: str, sync: bool = True) -> None:
        """Store lines, fsyncing them unless ``sync`` is false, explaining that a failed write kept nothing."""
        self._sync = sync
        try:
            self._store(data)
        except OSError as exc:
            message = (
                f"the ledger {self.path} could not be written ({exc}), so this record was not kept; "
                "rerunning the same command resumes the study"
            )
            raise (OSError(exc.errno, message) if exc.errno else OSError(message)) from exc
        finally:
            self._sync = True

    def _store(self, line: str) -> None:
        """Write lines to disk and fsync them unless ``_kept`` deferred it, cutting the file back if any step fails."""
        with self.path.open("ab", buffering=0) as handle:
            start = handle.seek(0, os.SEEK_END)
            try:
                data = line.encode("utf-8")
                while data:
                    data = data[handle.write(data) :]
                if self._sync:
                    os.fsync(handle.fileno())
                    self._synced_at = time.monotonic()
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
