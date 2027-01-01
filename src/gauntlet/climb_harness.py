"""The files a climb's score depends on, frozen at the first attempt and checked on every later use."""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.brief_rules import sha
from gauntlet.campaign import Campaign
from gauntlet.climb_record import ClimbRecord
from gauntlet.harness import harness_files
from gauntlet.item_split import comparison_splits
from gauntlet.ledger import Ledger
from gauntlet.native_files import changed_sources, local_sources
from gauntlet.ordered_calls import checked_workers
from gauntlet.preflight.core import file_sha256
from gauntlet.search_review import timed_tries
from gauntlet.spec import Claim
from gauntlet.verdict import ClimbStoppedError, SpecChangedError

if TYPE_CHECKING:
    from gauntlet.climb import Climb

_EXACT_HINT = ". For an exact search, omit final_seeds and use proof= and target_score= instead of data."
_SHARED = (
    "climb {name!r}: training and scoring code share the harness file(s) {files}, so they cannot change mid-climb. "
    "Restore them, or start a climb with a new name"
)
_FROZEN = (
    "climb {name!r} already runs with different frozen harness file(s): {files}, so nothing was run. "
    "Restore them, or start a climb with a new name"
)
_OPEN = (
    "climb {name!r} already runs with different open file(s): {files}, so nothing was run. "
    "Restore them, put the new version in a new file, name that file and its SHA-256 in the candidate, "
    "and carry on in the same climb; your score must check that hash. "
    "Only a climb that already accepted an in-place edit needs a new climb"
)


def layout(climb: Climb) -> tuple[dict[str, tuple[Path, str | None]], set[str], set[str]]:
    """Return every harness file by label, which labels are open to tries, and which are shared with scoring."""
    files = harness_files([climb.score], climb.harness)
    open_labels: set[str] = set()
    shared: set[str] = set()
    for listed in climb.open_files:
        path = Path(listed)
        if path.is_absolute():
            raise ValueError(f"open file {listed} is absolute; write it relative to where you run the climb")
        absolute = path.absolute()
        resolved = absolute.resolve()
        match = next((label for label, (found, _) in files.items() if found.resolve() == resolved), None)
        if match is not None:
            open_labels.add(match)
            shared.add(match)
            continue
        label = str(listed)
        if label in files and files[label][0].resolve() != resolved:
            raise ValueError(f"open file {label!r} has the same name as harness file {label} at {files[label][0]}")
        files[label] = (absolute, None)
        open_labels.add(label)
    for label, source in local_sources(path for path, _ in files.values()).items():
        files.setdefault(label, (source, None))
    return files, open_labels, shared


def validate_climb(climb: Climb) -> None:
    """Validate the common settings and the budget for the selected kind of search."""
    Claim(metric=climb.metric, direction=climb.direction)
    checked_workers(climb.workers)
    for label, value, least in (("seeds", climb.seeds, 1), ("final_seeds", climb.final_seeds, 2)):
        if isinstance(value, bool) or not isinstance(value, int) or value < least:
            message = f"{label} must be a whole number of at least {least}, got {value!r}"
            raise ValueError(message + _EXACT_HINT if label == "final_seeds" else message)
    if isinstance(climb.budget, bool) or not isinstance(climb.budget, int):
        raise ValueError(f"budget must be a whole number of scoring runs, got {climb.budget!r}")
    if isinstance(climb.margin, bool) or not 0 <= climb.margin < float("inf"):
        raise ValueError(f"margin must be a finite number of at least 0, got {climb.margin!r}")
    if climb.proof is not None:
        target = climb.target_score
        if type(target) not in (int, float) or target is None or not math.isfinite(target):
            raise ValueError("an exact climb needs a finite target_score")
        if any(value is not None for value in (climb.items, climb.splits, climb.group_key)):
            raise ValueError("use proof and target_score instead of items, splits or group_key")
        if Path(climb.campaign).resolve() != Path(climb.proof.campaign).resolve():
            raise ValueError("the proof and climb must share a campaign")
        if climb.budget < climb.seeds * (1 + int(climb.start is not None)):
            raise ValueError("budget must cover the starting point if supplied and at least one try")
    else:
        object.__setattr__(climb, "splits", comparison_splits(climb))
        least = 2 * climb.seeds + climb.reserve
        if climb.budget < least:
            raise ValueError(
                f"budget {climb.budget} is too small: scoring the start and one try takes {2 * climb.seeds} runs and finish() takes {climb.reserve}, so it must be at least {least}"
            )
    layout(climb)


def _hashes(climb: Climb, files: dict[str, tuple[Path, str | None]], *, strict: bool = True) -> dict[str, str | None]:
    """Return the current hash of each harness file; a missing file is None and a pinned mismatch is refused."""
    current: dict[str, str | None] = {}
    for label, (path, pinned) in files.items():
        try:
            actual: str | None = file_sha256(path)
        except OSError:
            actual = None
        if strict and pinned is not None and actual != pinned:
            raise SpecChangedError(
                f"climb {climb.name!r}: harness file {label} has hash {actual or 'unreadable'}, "
                f"but the climb pins {pinned}"
            )
        current[label] = actual
    return current


def current_harness(climb: Climb) -> dict[str, str | None]:
    """Return the current hash of each imported, listed, or open harness file, by label."""
    files, _, _ = layout(climb)
    return _hashes(climb, files)


def climb_settings(climb: Climb, *, strict: bool = True) -> dict[str, Any]:
    """Return a hash of each setting the first attempt freezes, and the frozen harness layout."""
    settings: dict[str, Any] = {
        "metric": climb.metric,
        "direction": climb.direction,
        "score": climb.score,
        "budget": climb.budget,
        "seeds": climb.seeds,
        "margin": float(climb.margin),
        "start": climb.start.payload() if climb.start else None,
    }
    if climb.proof is None:
        settings["splits"] = [climb.splits.dev.fingerprint, climb.splits.held_out.fingerprint]
        settings["final_seeds"] = climb.final_seeds
    else:
        settings["proof"] = [climb.proof.name, climb.proof.target]
        settings["target_score"] = climb.target_score
    if climb.goal:
        settings["goal"] = climb.goal
    hashed: dict[str, Any] = {key: sha(value) for key, value in settings.items()}
    files, open_labels, shared = layout(climb)
    hashed["harness"] = {
        "hashes": _hashes(climb, files, strict=strict),
        "open": sorted(open_labels),
        "shared": sorted(shared),
    }
    return hashed


def _frozen(state: ClimbRecord) -> dict[str, Any] | None:
    """Return the frozen harness layout of a new climb record, or None for an old record."""
    if state.settings is None:
        return None
    value = state.settings.get("harness")
    if isinstance(value, dict) and isinstance(value.get("hashes"), dict):
        return value
    return None


def _changed(current: dict[str, str | None], expected: dict[str, str | None]) -> dict[str, str | None]:
    """Return the current hashes of labels whose frozen and current hashes differ."""
    return {
        label: current.get(label)
        for label in sorted(set(expected) | set(current))
        if expected.get(label) != current.get(label)
    }


def _changeable(
    frozen: dict[str, Any], files: dict[str, tuple[Path, str | None]], open_labels: set[str], shared: set[str]
) -> set[str]:
    """Return the frozen open labels that are not also scoring files, so a try may change them."""
    scoring = set(files) - open_labels
    return set(frozen.get("open", [])) - set(frozen.get("shared", [])) - scoring - shared


def _refused_kinds(
    frozen: dict[str, Any],
    files: dict[str, tuple[Path, str | None]],
    open_labels: set[str],
    shared: set[str],
    changed: dict[str, str | None],
) -> tuple[list[str], list[str], list[str]]:
    """Return changed labels split into shared scoring/open, frozen scoring, and open files."""
    scoring = set(files) - open_labels
    frozen_open = set(frozen.get("open", []))
    changeable = _changeable(frozen, files, open_labels, shared)
    shared_changed = sorted(
        label
        for label in changed
        if label in frozen.get("shared", []) or label in shared or (label in frozen_open and label in scoring)
    )
    scoring_changed = sorted(label for label in changed if label not in frozen_open and label not in shared_changed)
    open_changed = sorted(label for label in changed if label in changeable)
    return shared_changed, scoring_changed, open_changed


def _raise_files(climb: Climb, names: list[str], message: str) -> None:
    """Raise the formatted message naming the changed files, when there are any."""
    if names:
        raise SpecChangedError(message.format(name=climb.name, files=", ".join(names)))


def refuse_harness_changes(climb: Climb, state: ClimbRecord) -> None:
    """Refuse a changed scoring file, a shared scoring/training file, or an open file."""
    frozen = _frozen(state)
    if frozen is None:
        return
    found = layout(climb)
    if sorted(found[1]) != frozen.get("open", []):
        raise SpecChangedError(
            f"climb {climb.name!r} already runs with a different open_files list, so nothing was run. "
            "Restore it, or start a climb with a new name"
        )
    current = _hashes(climb, found[0])
    changed = _changed(current, frozen["hashes"])
    if not changed:
        return
    files, open_labels, shared = found
    shared_changed, scoring_changed, open_changed = _refused_kinds(frozen, files, open_labels, shared, changed)
    _raise_files(climb, shared_changed, _SHARED)
    _raise_files(climb, scoring_changed, _FROZEN)
    _raise_files(climb, open_changed, _OPEN)


def read_climb(climb: Climb, record: Ledger) -> ClimbRecord:
    """Return a climb's record, refusing settings or harness files that differ from the frozen ones."""
    state = ClimbRecord.read(record, climb.name)
    settings = climb_settings(climb)
    _refuse_settings(climb, state, settings)
    refuse_harness_changes(climb, state)
    _raise_files(climb, changed_sources(state.begun), _FROZEN)
    return state


def _refuse_settings(climb: Climb, state: ClimbRecord, settings: dict[str, Any]) -> None:
    """Raise when a frozen setting other than harness hashes differs from the current climb."""
    frozen = state.settings or settings
    changed = [key for key, value in frozen.items() if key != "harness" and settings.get(key) != value]
    if changed:
        raise SpecChangedError(
            f"climb {climb.name!r} already runs with a different {', '.join(changed)}, so nothing was run. "
            "Restore it, or start a climb with a new name"
        )


def _warning(climb: Climb, state: ClimbRecord, settings: dict[str, Any]) -> str:
    """Return a warning naming tracked files that differ from what this climb expects, or an empty string."""
    frozen = _frozen(state)
    if frozen is None:
        return ""
    harness = settings.get("harness", {})
    if sorted(harness.get("open", [])) != frozen.get("open", []):
        raise SpecChangedError(
            f"climb {climb.name!r} already runs with a different open_files list, so nothing was run. "
            "Restore it, or start a climb with a new name"
        )
    changed = _changed(harness.get("hashes", {}), frozen["hashes"])
    changed.update(dict.fromkeys(changed_sources(state.begun)))
    if not changed:
        return ""
    return (
        f"Tracked file(s) changed since this climb froze them: {', '.join(sorted(changed))}. "
        "The record below is what was scored; restore them or start a new climb."
    )


def review_state(climb: Climb, record: Ledger) -> tuple[ClimbRecord, str]:
    """Return a climb's record and tracked-file warning for a read-only page, refusing changed settings."""
    state = ClimbRecord.read(record, climb.name)
    settings = climb_settings(climb, strict=False)
    _refuse_settings(climb, state, settings)
    return state, _warning(climb, state, settings)


def climb_page_state(climb: Climb) -> tuple[ClimbRecord, str, Ledger | None]:
    """Return the climb's record, tracked-file warning, and campaign ledger for a read-only page."""
    campaign = Campaign(climb.campaign)
    if not campaign.path.is_file():
        return ClimbRecord(None, [], [], None, [], None), "", None
    with campaign._record() as current:
        state, warning = review_state(climb, current)
        return timed_tries(state, current), warning, current


def refuse_open_changes(climb: Climb, state: ClimbRecord) -> None:
    """Refuse finish() when a try changed an open file during the climb."""
    changed = sorted(
        {label for entry in state.begun if isinstance(entry.get("harness"), dict) for label in entry["harness"]}
    )
    if not changed:
        return
    raise ClimbStoppedError(
        f"climb {climb.name!r} changed open file(s) {', '.join(changed)} during the climb, so finish() "
        "will not open held-out data. Put the new version in a new file, name that file and its SHA-256 "
        "in the candidate, and start a new climb."
    )
