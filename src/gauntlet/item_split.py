"""Split plain items into development and held-out splits without moving related or used items across."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from gauntlet.brief_rules import sha
from gauntlet.campaign import Campaign
from gauntlet.entities import Split, Splits
from gauntlet.fingerprint import canonical_json
from gauntlet.preflight.core import item_hashes, overlapping_keys
from gauntlet.record_index import index
from gauntlet.verdict import SpecChangedError


def comparison_splits(climb: Any) -> Splits:
    """Build or check the two splits for a climb with a final comparison."""
    if climb.target_score is not None:
        raise ValueError("target_score needs a proof")
    if (climb.splits is None) == (climb.items is None):
        raise ValueError("give Climb items=... to split the data itself, or splits=..., not both")
    splits = climb.splits or split_items(climb.items or (), climb.group_key, climb.campaign, climb.name)
    overlap = overlapping_keys(splits.dev, splits.held_out)
    if overlap:
        raise ValueError(f"development and held-out splits overlap on {len(overlap)} items, such as {overlap[0]!r}")
    return splits


def _group_id(item: Any, group_key: str | None) -> str:
    """Return the identity of the group an item belongs to, keeping related items together."""
    if group_key is None:
        return canonical_json(item)
    if isinstance(item, Mapping) and group_key in item:
        return str(item[group_key])
    value = getattr(item, group_key, None)
    if value is not None:
        return str(value)
    raise ValueError(f"an item has no {group_key!r} field; cannot keep related items on the same side")


def _group_items(items: Sequence[Any], group_key: str | None) -> dict[str, list[Any]]:
    """Group items by their declared key, or one group per plain item."""
    groups: dict[str, list[Any]] = {}
    for item in items:
        groups.setdefault(_group_id(item, group_key), []).append(item)
    return groups


def _used_item_hashes(campaign: str | Path) -> set[str]:
    """Return item hashes already used or explored in the campaign, if its record exists."""
    holder = Campaign(campaign)
    if not holder.path.is_file():
        return set()
    with holder._record() as record:
        return set(index(record).used)


def _held_out_groups(groups: dict[str, list[Any]], group_key: str | None, used: set[str]) -> set[str]:
    """Return deterministic group ids safe to hold out: groups with no used or explored item."""
    unused = [
        key
        for key, values in groups.items()
        if set(item_hashes(Split("group", tuple(values), group_key)) or ()).isdisjoint(used)
    ]
    if not unused:
        raise ValueError(
            "every item in this campaign has already been used or explored, so none can be held out safely; "
            "use fresh items or pass splits=..."
        )
    count = max(1, math.ceil(len(groups) * 0.2))
    return set(sorted(unused, key=sha)[:count])


def _item_hash(item: Any, group_key: str | None) -> str:
    """Return the short content hash recorded for one item."""
    return (item_hashes(Split("item", (item,), group_key)) or [""])[0]


def _recorded_split(campaign: str | Path, name: str) -> tuple[str, set[str]] | None:
    """Return a started climb's recorded splits hash and item hashes recorded before its first try."""
    holder = Campaign(campaign)
    if not holder.path.is_file():
        return None
    with holder._record() as record:
        started = next(
            (entry["payload"] for entry in record.events("climb") if entry["payload"].get("climb") == name), None
        )
        if started is None:
            return None
        recorded = started["settings"].get("splits")
        if not isinstance(recorded, str):
            return None
        starts = (entry for entry in record.entries if entry.get("event") == "climb_try_started")
        first = next((entry["seq"] for entry in starts if entry["payload"].get("climb") == name), None)
        if first is None:
            return None
        hashes = {
            digest
            for entry in record.entries
            if entry.get("event") == "items" and entry["seq"] < first
            for digest in entry["payload"].get("items", [])
        }
        return recorded, hashes


def _rebuild_split(
    listed: tuple[Any, ...], group_key: str | None, name: str, recorded: str, dev_hashes: set[str]
) -> Splits:
    """Rebuild a started climb's split from its recorded development item hashes and check it still matches."""
    dev = tuple(item for item in listed if _item_hash(item, group_key) in dev_hashes)
    held = tuple(item for item in listed if _item_hash(item, group_key) not in dev_hashes)
    if not dev or not held:
        raise SpecChangedError(
            f"climb {name!r} items changed since it froze its split; restore them or start a new climb"
        )
    splits = Splits(dev=Split("dev", dev, group_key), held_out=Split("held-out", held, group_key))
    if sha([splits.dev.fingerprint, splits.held_out.fingerprint]) != recorded:
        raise SpecChangedError(
            f"climb {name!r} items changed since it froze its split; restore them or start a new climb"
        )
    return splits


def split_items(items: Sequence[Any], group_key: str | None, campaign: str | Path, name: str) -> Splits:
    """Split plain items into development and held-out splits, keeping related and used items out of held-out."""
    if isinstance(items, (str, bytes)):
        raise TypeError("items= takes a list of items, not one string")
    listed = tuple(items)
    if not listed:
        raise ValueError("Climb needs at least two items or groups to split")
    groups = _group_items(listed, group_key)
    if len(groups) < 2:
        raise ValueError(
            "cannot split items safely: all items are in one group; need at least two groups, "
            "using group_key=... when items share a document"
        )
    recorded = _recorded_split(campaign, name)
    if recorded is not None:
        return _rebuild_split(listed, group_key, name, *recorded)
    chosen = _held_out_groups(groups, group_key, _used_item_hashes(campaign))
    if len(chosen) >= len(groups):
        raise ValueError("cannot split items safely: no group is left for development data")
    dev = tuple(item for item in listed if _group_id(item, group_key) not in chosen)
    held = tuple(item for item in listed if _group_id(item, group_key) in chosen)
    return Splits(dev=Split("dev", dev, group_key), held_out=Split("held-out", held, group_key))
