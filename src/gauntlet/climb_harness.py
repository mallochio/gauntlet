"""The files a climb's score depends on, frozen at the first attempt and checked on every later use."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.brief_rules import sha
from gauntlet.campaign import Campaign
from gauntlet.climb_record import ClimbRecord
from gauntlet.fingerprint import canonical_json
from gauntlet.harness import harness_files
from gauntlet.ledger import Ledger
from gauntlet.preflight.core import file_sha256
from gauntlet.verdict import ClimbStoppedError, SpecChangedError

if TYPE_CHECKING:
    from gauntlet.climb import Climb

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
    "Restore them, or include each changed file's new SHA-256 in the try's candidate"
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
    return files, open_labels, shared


def validate_harness(climb: Climb) -> None:
    """Check listed harness and open files when the climb is built, as a Study does."""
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
    settings = {
        "metric": climb.metric,
        "direction": climb.direction,
        "score": climb.score,
        "splits": [climb.splits.dev.fingerprint, climb.splits.held_out.fingerprint],
        "start": climb.start.payload(),
        "budget": climb.budget,
        "seeds": climb.seeds,
        "margin": float(climb.margin),
        "final_seeds": climb.final_seeds,
    }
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


def expected_harness(state: ClimbRecord) -> dict[str, str | None] | None:
    """Return the frozen harness hashes with the changes earlier tries declared, or None for an old record."""
    frozen = _frozen(state)
    if frozen is None:
        return None
    expected = dict(frozen["hashes"])
    for entry in state.begun:
        accepted = entry.get("harness")
        if isinstance(accepted, dict):
            expected.update(accepted)
    return expected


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


def harness_changes(climb: Climb, state: ClimbRecord, allow: Any) -> dict[str, str | None]:
    """Return the changed open-file hashes that are declared in ``allow``."""
    frozen = _frozen(state)
    expected = expected_harness(state)
    if frozen is None or expected is None:
        return {}
    files, open_labels, shared = layout(climb)
    current = _hashes(climb, files)
    changeable = _changeable(frozen, files, open_labels, shared)
    declared = canonical_json(allow)
    return {
        label: digest
        for label, digest in _changed(current, expected).items()
        if label in changeable and digest is not None and digest in declared
    }


def _refused_kinds(
    frozen: dict[str, Any],
    files: dict[str, tuple[Path, str | None]],
    open_labels: set[str],
    shared: set[str],
    changed: dict[str, str | None],
) -> tuple[list[str], list[str], list[str]]:
    """Return changed labels split into shared scoring/open, frozen scoring, and open undeclared."""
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


def _raise_changed(
    climb: Climb,
    frozen: dict[str, Any],
    found: tuple[dict[str, tuple[Path, str | None]], set[str], set[str]],
    current: dict[str, str | None],
    expected: dict[str, str | None],
    allow: Any,
) -> None:
    """Raise when a changed file is frozen scoring code, shared with it, or an undeclared open file."""
    changed = _changed(current, expected)
    if not changed:
        return
    files, open_labels, shared = found
    shared_changed, scoring_changed, open_changed = _refused_kinds(frozen, files, open_labels, shared, changed)
    _raise_files(climb, shared_changed, _SHARED)
    _raise_files(climb, scoring_changed, _FROZEN)
    declared = canonical_json(allow) if allow is not None else ""
    refused = [label for label in open_changed if (digest := current.get(label)) is None or digest not in declared]
    _raise_files(climb, refused, _OPEN)


def refuse_harness_changes(climb: Climb, state: ClimbRecord, allow: Any) -> None:
    """Refuse a changed scoring file, a shared scoring/training file, or an undeclared open file."""
    frozen = _frozen(state)
    expected = expected_harness(state)
    if frozen is None or expected is None:
        return
    found = layout(climb)
    if sorted(found[1]) != frozen.get("open", []):
        raise SpecChangedError(
            f"climb {climb.name!r} already runs with a different open_files list, so nothing was run. "
            "Restore it, or start a climb with a new name"
        )
    current = _hashes(climb, found[0])
    _raise_changed(climb, frozen, found, current, expected, allow)


def read_climb(climb: Climb, record: Ledger, allow: Any = None) -> ClimbRecord:
    """Return a climb's record, refusing settings or harness files that differ from the frozen ones."""
    state = ClimbRecord.read(record, climb.name)
    settings = climb_settings(climb)
    _refuse_settings(climb, state, settings)
    refuse_harness_changes(climb, state, allow)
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
    changed = _changed(harness.get("hashes", {}), expected_harness(state) or {})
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
        return state, warning, current


def refuse_open_changes(climb: Climb, state: ClimbRecord) -> None:
    """Refuse finish() when a try changed an open file during the climb."""
    changed = sorted(
        {label for entry in state.begun if isinstance(entry.get("harness"), dict) for label in entry["harness"]}
    )
    if not changed:
        return
    raise ClimbStoppedError(
        f"climb {climb.name!r} changed open file(s) {', '.join(changed)} during the climb, so finish() "
        "will not open held-out data. Keep each script version in its own file, name it and its SHA-256 "
        "in the candidate, and start a new climb."
    )
