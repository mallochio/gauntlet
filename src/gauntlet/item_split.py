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
from gauntlet.preflight.core import item_hashes
from gauntlet.record_index import index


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


def split_items(items: Sequence[Any], group_key: str | None, campaign: str | Path) -> Splits:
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
    chosen = _held_out_groups(groups, group_key, _used_item_hashes(campaign))
    if len(chosen) >= len(groups):
        raise ValueError("cannot split items safely: no group is left for development data")
    dev = tuple(item for item in listed if _group_id(item, group_key) not in chosen)
    held = tuple(item for item in listed if _group_id(item, group_key) in chosen)
    return Splits(dev=Split("dev", dev, group_key), held_out=Split("held-out", held, group_key))
