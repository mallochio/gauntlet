"""Which items a campaign has used, one hash per item, so no item is later used as held-out data.

The campaign record gets an ``items`` entry when a study or climb runs on development items, when it opens
held-out items, and when ``Campaign.explored`` names items a person or agent looked at. An item already in
the record is not written again. Items match by content: an item with the same id and edited text is new.
"""

from __future__ import annotations

from typing import Any

from gauntlet.ledger import Ledger
from gauntlet.preflight.core import held_out_content_digest, item_hashes

DEVELOPMENT = "ran on as development data"
HELD_OUT = "opened as held-out data"
EXPLORED = "explored"

_USED: dict[str, tuple[int, str, set[str]]] = {}


def _used(record: Ledger) -> set[str]:
    """Return every item hash the record's ``items`` entries hold, reading only entries added since the last call.

    The set for a file is kept only while the record still holds, at the same place, the entry it last read; each
    hash covers the one before it, so the earlier entries are then the same ones. Any other record starts again.
    """
    entries = record.entries
    count, head, used = _USED.get(str(record.path), (0, "", set()))
    if count > len(entries) or (count and entries[count - 1]["hash"] != head):
        count, used = 0, set()
    for entry in entries[count:]:
        if entry.get("event") == "items":
            used.update(entry["payload"]["items"])
    _USED[str(record.path)] = (len(entries), entries[-1]["hash"] if entries else "", used)
    return used


def note_items(record: Ledger, by: str, use: str, hashes: list[str] | None) -> None:
    """Record the items ``by`` used that no earlier entry holds; a referee too old to name its items gives None."""
    known = _used(record)
    fresh = [item for item in hashes or [] if item not in known]
    if fresh:
        record.append("items", {"by": by, "use": use, "items": fresh})


def note_split(record: Ledger, by: str, use: str, split: Any) -> None:
    """Record the items of a split that ``by`` used."""
    note_items(record, by, use, item_hashes(split))


def reuse_problem(record: Ledger, by: str, held_out: Any, *, opened: bool) -> str | None:
    """Return why ``by`` may not use this held-out split, or ``None``.

    Once ``by`` has ``opened`` the split, later work on the same items does not stop it from finishing.
    """
    digest = held_out_content_digest(held_out)
    for entry in record.events("opening") + record.events("opening_started"):
        opening = entry["payload"]
        if opening["run"] != by and opening["held_out"] == digest:
            return (
                f"{opening['run']} already opened these held-out items in this campaign; a held-out set answers "
                "one question once. Use fresh held-out items"
            )
    if opened:
        return None
    hashes = set(item_hashes(held_out) or ())
    if hashes.isdisjoint(_used(record)):
        return None
    for entry in record.events("items"):
        used = entry["payload"]
        shared = len(hashes.intersection(used["items"]))
        if shared and (used["by"] != by or used["use"] == EXPLORED):
            return (
                f"{shared} of these {len(hashes)} held-out items were already used in this campaign: {used['by']} "
                f"{used['use']}. Use held-out items that nothing in this campaign has used"
            )
    return None


def notes(record: Ledger) -> list[str]:
    """Return the sheet's lines for explored items and unconfirmed findings; none when nothing was noted."""
    explored = [entry["payload"] for entry in record.events("explored")]
    findings = [entry["payload"] for entry in record.events("finding")]
    lines: list[str] = []
    if findings:
        lines += ["## Findings, all unconfirmed", ""]
        for finding in findings:
            evidence = f" Evidence: {finding['evidence']}." if finding["evidence"] else ""
            lines.append(f"- {finding['text'].rstrip('.')}.{evidence}")
        lines += ["", "To confirm one, run a Study on held-out items nothing here has used.", ""]
    if explored:
        lines += ["## Explored items, refused as held-out data", ""]
        lines += [f"- {entry['by']}: {entry['count']} item{'s' * (entry['count'] != 1)}" for entry in explored]
        lines.append("")
    return lines
