"""Semantic diff helpers for the generated review view."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from gauntlet.review_html import esc, inline, is_brief, short, study_of

if TYPE_CHECKING:
    from gauntlet.brief import Brief
    from gauntlet.spec import Study


def _diff_claim(current: Study, previous: Study) -> list[tuple[str, str, str]]:
    """Return semantic Claim changes between two drafts."""
    rows: list[tuple[str, str, str]] = []
    fields = (
        "metric",
        "direction",
        "smallest_effect",
        "expected_seed_sd",
        "alpha",
        "target_power",
        "covers",
        "skew_check",
        "guards",
    )
    for field in fields:
        old, new = getattr(previous.claim, field), getattr(current.claim, field)
        if old != new:
            rows.append((f"Claim {field}", short(old), short(new)))
    return rows


def _diff_ladder(current: Study, previous: Study) -> list[tuple[str, str, str]]:
    """Return semantic Ladder and split changes between two drafts."""
    rows: list[tuple[str, str, str]] = []
    old_rungs = [f"{r.label}:{r.scale:g}/{r.seeds}/{r.cap}/{r.examples}/{r.cost:g}" for r in previous.ladder.rungs]
    new_rungs = [f"{r.label}:{r.scale:g}/{r.seeds}/{r.cap}/{r.examples}/{r.cost:g}" for r in current.ladder.rungs]
    if old_rungs != new_rungs:
        rows.append(("Ladder", "; ".join(old_rungs), "; ".join(new_rungs)))
    for side in ("dev", "held_out"):
        old, new = getattr(previous.splits, side), getattr(current.splits, side)
        if (old.name, old.size, old.fingerprint) != (new.name, new.size, new.fingerprint):
            rows.append(
                (
                    f"{side.replace('_', '-').capitalize()} split",
                    f"{old.name} ({old.size} items)",
                    f"{new.name} ({new.size} items)",
                )
            )
    return rows


def _diff_checks(current: Study, previous: Study) -> list[tuple[str, str, str]]:
    """Return added, removed, or changed checks between two drafts."""
    old = [check.name for check in previous.preflight]
    new = [check.name for check in current.preflight]
    rows: list[tuple[str, str, str]] = []
    added = [name for name in new if name not in old]
    removed = [name for name in old if name not in new]
    if added:
        rows.append(("Checks added", "none", "; ".join(added)))
    if removed:
        rows.append(("Checks removed", "; ".join(removed), "none"))
    if not added and not removed and current.spec_payload()["preflight"] != previous.spec_payload()["preflight"]:
        rows.append(("Checks", "same names", "code or settings changed"))
    return rows


def _diff_arms(current: Study, previous: Study) -> list[tuple[str, str, str]]:
    """Return arm changes between two drafts."""
    rows: list[tuple[str, str, str]] = []
    for side in ("baseline", "treatment"):
        old, new = getattr(previous, side), getattr(current, side)
        if old != new:
            rows.append(
                (
                    f"{side.capitalize()} arm",
                    short(f"{old.name}: {old.change or old.candidate}"),
                    short(f"{new.name}: {new.change or new.candidate}"),
                )
            )
    return rows


def _diff_study(current: Study, previous: Study) -> list[tuple[str, str, str]]:
    """Return semantic Study changes between two drafts."""
    rows: list[tuple[str, str, str]] = []
    for label in ("hypothesis", "why", "population"):
        old, new = getattr(previous, label), getattr(current, label)
        if old != new:
            rows.append((label.capitalize(), short(old), short(new)))
    rows += _diff_arms(current, previous)
    rows += _diff_claim(current, previous)
    rows += _diff_ladder(current, previous)
    rows += _diff_checks(current, previous)
    if current.spec_payload()["evaluator"] != previous.spec_payload()["evaluator"]:
        rows.append(("Evaluator", "previous code/config", "changed"))
    return rows


def _diff_brief(current: Brief, previous: Brief) -> list[tuple[str, str, str]]:
    """Return Brief-only changes between two drafts."""
    rows: list[tuple[str, str, str]] = []
    if current.fixed != previous.fixed:
        rows.append(("Fixed settings", short(previous.fixed), short(current.fixed)))
    for field in ("budget", "breadth", "drafted_by", "open"):
        old, new = getattr(previous, field), getattr(current, field)
        if old != new:
            rows.append((field.capitalize().replace("_", " "), short(old), short(new)))
    return rows


def diff_rows(current: Any, previous: Any | None) -> list[tuple[str, str, str]]:
    """Return all semantic changes, or an empty list when there is no previous draft."""
    if previous is None:
        return []
    if is_brief(current) != is_brief(previous):
        return [("Plan type", type(previous).__name__, type(current).__name__)]
    rows = _diff_study(study_of(current), study_of(previous))
    if is_brief(current) and is_brief(previous):
        rows += _diff_brief(current, previous)
    return rows


def diff_section(rows: list[tuple[str, str, str]], previous: Any | None) -> list[str]:
    """Render the semantic diff section when a previous draft was supplied."""
    if previous is None:
        return []
    lines = ["<h2>Changes since previous draft</h2>"]
    if not rows:
        return lines + ['<p class="muted">No semantic changes detected.</p>']
    items = "".join(
        f'<li><b>{esc(label)}</b>: <span class="old">{inline(old)}</span> → <span>{inline(new)}</span></li>'
        for label, old, new in rows
    )
    return lines + [f'<ul class="diff">{items}</ul>']
