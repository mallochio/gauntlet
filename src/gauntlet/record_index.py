"""What the campaign's rules look up in its record, read once per entry instead of scanning every entry each time.

``index`` keeps one ``RecordIndex`` per record file and reads only the entries added since the last call. It is
kept only while the record still holds, at the same place, the entry it last read; each hash covers the one before
it, so the earlier entries are then the same ones. Any other record starts again. Callers must not change it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from gauntlet.ledger import Ledger

_INDEXES: dict[str, RecordIndex] = {}


@dataclass
class RecordIndex:
    """The record's entries by what the rules ask of them, each list in record order."""

    count: int = 0
    head: str = ""
    used: set[str] = field(default_factory=set)
    studies: set[str] = field(default_factory=set)
    openings: dict[str, list[str]] = field(default_factory=dict)
    opening_heads: set[str] = field(default_factory=set)
    opened: dict[str, list[str]] = field(default_factory=dict)
    started: dict[str, list[str]] = field(default_factory=dict)
    started_runs: set[str] = field(default_factory=set)
    records: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    approval: dict[str, Any] | None = None

    def add(self, entry: dict[str, Any]) -> None:
        """Index one entry: items used, studies, openings and their claims, recorded heads, and the approval."""
        event, payload = entry["event"], entry["payload"]
        if event == "items":
            self.used.update(payload["items"])
        elif event == "study":
            self.studies.add(payload.get("run"))
        elif event == "opening":
            self.openings.setdefault(payload["run"], []).append(payload["head"])
            self.opening_heads.add(payload["head"])
            self.opened.setdefault(payload["held_out"], []).append(payload["run"])
        elif event == "opening_started":
            self.started.setdefault(payload["held_out"], []).append(payload["run"])
            self.started_runs.add(payload["run"])
        elif event == "record":
            self.records.setdefault(payload["run"], []).append((payload["event"], payload["head"]))
        elif event == "approved" and self.approval is None:
            self.approval = payload


def index(record: Ledger) -> RecordIndex:
    """Return the index of a campaign record, reading only the entries added since the last call for its file."""
    entries = record.entries
    found = _INDEXES.get(str(record.path))
    if found is None or found.count > len(entries) or (found.count and entries[found.count - 1]["hash"] != found.head):
        found = RecordIndex()
    for entry in entries[found.count :]:
        found.add(entry)
    found.count, found.head = len(entries), entries[-1]["hash"] if entries else ""
    _INDEXES[str(record.path)] = found
    return found
