"""Which items a campaign has used, one hash per item, so no item is later used as held-out data.

The campaign record gets an ``items`` entry when a study or climb runs on development items, when it opens
held-out items, and when ``Campaign.explored`` names items a person or agent looked at. An item already in
the record is not written again. Items match by content: an item with the same id and edited text is new.
"""

from __future__ import annotations

from typing import Any

from gauntlet.ledger import Ledger
from gauntlet.preflight.core import _kept, held_out_content_digest, item_hashes
from gauntlet.record_index import index

DEVELOPMENT = "ran on as development data"
HELD_OUT = "opened as held-out data"
EXPLORED = "explored"


def note_items(record: Ledger, by: str, use: str, hashes: list[str] | None) -> None:
    """Record the items ``by`` used that no earlier entry holds; a referee too old to name its items gives None."""
    known = index(record).used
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
    found = index(record)
    for run in (*found.opened.get(digest, ()), *found.started.get(digest, ())):
        if run != by:
            return (
                f"{run} already opened these held-out items in this campaign; a held-out set answers "
                "one question once. Use fresh held-out items"
            )
    if opened:
        return None
    hashes = _kept(held_out, "item_hash_set", lambda: frozenset(item_hashes(held_out) or ()))
    if hashes.isdisjoint(found.used):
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
