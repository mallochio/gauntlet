"""Which items a campaign has used, one hash per item, so no item is later used as held-out data.

The campaign record gets an ``items`` entry when a study or climb runs on development items, when it opens
held-out items, and when ``Campaign.explored`` names items a person or agent looked at. An item already in
the record is not written again. Items match by content: an item with the same id and edited text is new.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from gauntlet.evidence import reference
from gauntlet.fingerprint import canonical_json
from gauntlet.ledger import Ledger
from gauntlet.preflight.core import _kept, held_out_content_digest, item_hashes
from gauntlet.record_index import index

DEVELOPMENT = "ran on as development data"
HELD_OUT = "opened as held-out data"
EXPLORED = "explored"
_INHERITED = ("opening", "opening_started", "explored", "finding")


def timestamp() -> str:
    """Date a new observation without inventing dates for earlier records."""
    return datetime.now(timezone.utc).isoformat()


def current_findings(record: Ledger) -> dict[str, dict[str, Any]]:
    """Return the current version of each finding by its campaign record hash."""
    current: dict[str, dict[str, Any]] = {}
    for entry in record.events("finding"):
        note = entry["payload"]
        current.pop(note.get("corrects", ""), None)
        current[entry["hash"]] = {**note, "evidence": reference(note)}
    return current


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


def run_problem(record: Ledger, run: str, held_out: Any, ledger: Ledger) -> str | None:
    """Return why the campaign refuses this run directory, or ``None``."""
    return recorded_problem(record, run, ledger) or reuse_problem(
        record, run, held_out, opened=ledger.sealed_open_count() > 0
    )


def recorded_problem(record: Ledger, run: str, ledger: Ledger) -> str | None:
    """Check the recorded openings, confirm runs and verdicts without requesting held-out data."""
    held = {entry["hash"] for entry in ledger.entries}
    found = index(record)
    for head in found.openings.get(run, ()):
        if head not in held:
            return (
                f"the ledger no longer holds the held-out opening the campaign recorded ({head[:12]}); "
                "it was cut back, deleted, or replaced"
            )
    for event, head in found.records.get(run, ()):
        if head not in held:
            kind = "verdict" if event == "verdict" else "held-out run"
            return (
                f"the ledger no longer holds a {kind} the campaign recorded ({head[:12]}); "
                "it was cut back, deleted, or replaced"
            )
    return None


def _inherited_label(value: Any, origin: str) -> str:
    """Return a copied run or by label that names its campaign, so it never matches a local run."""
    return f"{value} (inherited from {origin})"


def _inherited_payload(event: str, payload: dict[str, Any], origin: str) -> dict[str, Any]:
    """Rewrite a copied opening or exploration record's run label with its campaign origin."""
    if event in ("opening", "opening_started"):
        payload["run"] = _inherited_label(payload.get("run", ""), origin)
    elif event == "explored":
        payload["by"] = _inherited_label(payload.get("by", ""), origin)
    elif event == "finding" and "evidence_file" in payload:
        payload["evidence"] = f"{origin}/{reference(payload)}"
        del payload["evidence_file"], payload["evidence_sha256"]
    return payload


def inherit(record: Ledger, sources: list[Ledger]) -> None:
    """Copy used items, openings, and exploration notes from older campaigns, once each."""
    seen_items = {item for entry in record.events("items") for item in entry["payload"].get("items", [])}
    seen_other = {
        canonical_json([entry["event"], dict(entry["payload"])])
        for entry in record.events()
        if entry["event"] in _INHERITED
    }
    for source in sources:
        origin = source.path.parent.name
        active = current_findings(source) if source is sources[0] else {}
        for entry in source.events():
            event, payload = entry["event"], dict(entry["payload"])
            if event == "finding" and entry["hash"] not in active:
                continue
            if event == "items":
                fresh = [item for item in payload.get("items", []) if item not in seen_items]
                if fresh:
                    seen_items.update(fresh)
                    by = _inherited_label(payload.get("by", ""), origin)
                    record.append("items", {**payload, "by": by, "items": fresh})
            elif event in _INHERITED:
                payload = _inherited_payload(event, payload, origin)
                key = canonical_json([event, payload])
                if key not in seen_other:
                    seen_other.add(key)
                    record.append(event, payload)


def notes(record: Ledger) -> list[str]:
    """Return the sheet's lines for explored items and unconfirmed findings; none when nothing was noted."""
    explored = [entry["payload"] for entry in record.events("explored")]
    findings = current_findings(record).values()
    lines: list[str] = []
    if findings:
        lines += ["## Findings, all unconfirmed", ""]
        for finding in findings:
            evidence = f" Evidence: {finding['evidence']}." if finding["evidence"] else ""
            prefix = "Correction: " if finding.get("corrects") else ""
            lines.append(f"- {prefix}{finding['text'].rstrip('.')}.{evidence}")
        lines += ["", "Check an exact claim with a Proof. Test a statistical effect with a Study on fresh items.", ""]
    if record.has("probe"):
        lines += ["## Unscored probes", ""]
        for entry in record.events("probe"):
            probe = entry["payload"]
            lines.append(f"- `{probe['command']}` ({probe['seconds']:g} seconds): {probe['result']}")
        lines.append("")
    if explored:
        lines += ["## Explored items, refused as held-out data", ""]
        lines += [f"- {entry['by']}: {entry['count']} item{'s' * (entry['count'] != 1)}" for entry in explored]
        lines.append("")
    return lines
