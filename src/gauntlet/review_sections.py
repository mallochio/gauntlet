"""Plan, boundary, and agent-commentary sections for the generated review view."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.checkin import CheckIn
from gauntlet.fingerprint import canonical_json
from gauntlet.progress import BriefProgress, StudyProgress
from gauntlet.review_html import esc, inline, is_brief, num, plain_candidate, short, table
from gauntlet.study_units import design_sd, unit_ids

if TYPE_CHECKING:
    from gauntlet.study_check import StudyCheck


def facts(study: Any) -> str:
    """Render the exact decision values and split sizes as a compact grid."""
    claim, splits = study.claim, study.splits
    items = [
        ("Metric", f"{claim.metric}; {claim.direction} is better"),
        ("Smallest effect", num(claim.smallest_effect)),
        ("Expected unit SD" if claim.covers == "items" else "Expected seed SD", num(design_sd(claim))),
        ("Power target", f"{claim.target_power:.0%} at {1 - claim.alpha:.0%} interval"),
        ("Confirm test", f"paired t, {1 - claim.alpha:.0%} interval"),
        ("Splits", f"{splits.dev.size} dev / {splits.held_out.size} held-out"),
    ]
    cells = "".join(f'<div class="fact"><b>{esc(label)}</b>{esc(value)}</div>' for label, value in items)
    return f'<div class="facts">{cells}</div>'


def claim_notes(study: Any) -> list[str]:
    """Render the guards, interval coverage, and skew rule in plain words."""
    claim = study.claim
    covers = "seeds and the choice of items" if claim.covers == "seeds_and_items" else "seeds on these items"
    if claim.covers == "items":
        covers = "the choice of independent units, each weighted equally"
    lines = [f"<p><b>Interval covers</b> {esc(covers)}. <b>Skew check</b> {esc(claim.skew_check)}.</p>"]
    lines += [
        f"<p><b>Guard</b> <code>{esc(guard.name)}</code> ({esc(guard.direction)} is better) may not worsen by more "
        f"than {esc(num(guard.max_drop))}.</p>"
        for guard in claim.guards
    ]
    return lines


def arms(study: Any) -> str:
    """Render the baseline and treatment arms with their stated changes."""
    rows = [
        [label, arm.name, arm.change or repr(arm.candidate)]
        for label, arm in (("Baseline", study.baseline), ("Treatment", study.treatment))
    ]
    return table(["Arm", "Name", "Change"], rows)


def understand(study: Any, check_result: StudyCheck | None) -> list[str]:
    """Render the decision numbers, guards, dry-run power, and arms."""
    lines = ["<h2>What you need to understand</h2>", facts(study), *claim_notes(study)]
    if check_result is not None:
        power = next((line.strip() for line in check_result.lines if "whole ladder at" in line), None)
        if power is not None:
            lines.append(f"<p><b>Dry-run power</b> {inline(power)}</p>")
    return lines + ["<h3>Arms</h3>", arms(study)]


def ladder(study: Any) -> str:
    """Render the ladder with compute, split, seeds, items, and cost."""
    rows = []
    for rung in study.ladder.rungs:
        split = study.splits.for_role(rung.role).name
        if rung.single_pass:
            count = len(unit_ids(study.splits.for_role(rung.role)))
            rows.append([rung.label, str(count), split, "1", str(rung.examples), num(rung.full_cost)])
            continue
        seeds = str(rung.seeds) if rung.cap == rung.seeds else f"{rung.seeds}-{rung.cap}"
        rows.append([rung.label, num(rung.scale), split, seeds, str(rung.examples), num(rung.full_cost)])
    if study.claim.covers == "items":
        return table(["Rung", "Units", "Split", "Passes per arm", "Items", "Full cost"], rows, {1, 3, 4, 5})
    return table(["Rung", "Compute", "Split", "Seeds", "Items", "Full cost"], rows, {1, 3, 4, 5})


def spend_facts(spend: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Return recorded dollar cost and duration totals with their sources, separate from cost units."""
    if not spend:
        return [("Recorded cost", "none recorded"), ("Recorded duration", "none recorded")]
    dollars = sum(float(item.get("dollars", 0.0)) for item in spend)
    seconds = sum(float(item.get("seconds", 0.0)) for item in spend)
    sources = sorted({str(item.get("source", "")) for item in spend if item.get("source")})
    origin = f"from {', '.join(sources)}; {len(spend)} job{'s' if len(spend) != 1 else ''}"
    return [
        ("Recorded cost", f"{dollars:.2f} dollars {origin}"),
        ("Recorded duration", f"{num(seconds)} seconds {origin}"),
    ]


def boundary_facts(
    plan: Any,
    study: Any,
    progress: BriefProgress | None,
    state: StudyProgress | None,
    spend: list[dict[str, Any]] | None = None,
) -> str:
    """Render budget, spend, evaluations, held-out status, and recorded job totals."""
    budget = plan.budget if is_brief(plan) else study.ladder.budget
    spent = progress.spent if progress is not None else (state.state.spent if state is not None else 0.0)
    counted = progress.counted if progress is not None else (state.state.counted if state is not None else 0)
    crashed = progress.crashed if progress is not None else (state.state.crashed if state is not None else 0)
    opened = progress.opened if progress is not None else (state.state.opened if state is not None else 0)
    budget_text = "no limit" if budget is None else f"{num(budget)} cost units"
    remaining = "no limit" if budget is None else f"{num(budget - spent)} cost units"
    items = [
        ("Budget", budget_text),
        ("Spent", f"{num(spent)} cost units"),
        ("Remaining", remaining),
        ("Evaluations", f"{counted} counted, {crashed} crashed"),
        ("Held-out", f"opened {opened} time(s)" if opened else "not opened"),
        *spend_facts(spend or []),
    ]
    cells = "".join(f'<div class="fact"><b>{esc(label)}</b>{esc(value)}</div>' for label, value in items)
    return f'<div class="facts">{cells}</div>'


def _brief_section(brief: Any) -> list[str]:
    """Render the lead's fixed settings, open room, and breadth."""
    fixed = ", ".join(f"{key} = {value!r}" for key, value in brief.fixed.items()) or "none"
    return [
        "<h3>What researchers may change</h3>",
        f"<p><b>Fixed</b> {esc(fixed)}. <b>Open</b> {inline(brief.open or 'not described')}</p>",
        f"<p><b>Breadth</b> {esc(brief.breadth)} ideas before a later rung.</p>",
    ]


def boundaries(
    plan: Any,
    study: Any,
    progress: BriefProgress | None,
    state: StudyProgress | None,
    spend: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Render the plan's ladder, spending and compute bounds, and researcher freedom."""
    lines = ["<h2>Boundaries</h2>", ladder(study), boundary_facts(plan, study, progress, state, spend)]
    if is_brief(plan):
        lines += _brief_section(plan)
    return lines


def details_section(plan: Any, study: Any) -> list[str]:
    """Render exact hashes, pinned harness files, and runner rules in a closed details block."""
    payload = study.spec_payload()
    evaluator = hashlib.sha256(canonical_json(payload["evaluator"]).encode()).hexdigest()[:12]
    harness = study.harness if isinstance(study.harness, dict) else list(study.harness)
    lines = [
        "<details><summary>Technical details</summary>",
        f"<p>Spec hash <code>{esc(study.spec_hash())}</code><br>Evaluator fingerprint "
        f"<code>{esc(evaluator)}</code></p>",
    ]
    if is_brief(plan):
        lines.append(f"<p>Brief hash <code>{esc(plan.hash())}</code></p>")
    lines.append(f"<p>Harness files <code>{esc(short(harness, 400))}</code></p>")
    lines.append("</details>")
    return lines


def _checkin_header(checkin: CheckIn, problem: str | None) -> list[str]:
    """Render a check-in's heading, author, time, spec, and staleness warning."""
    lines = [
        "<h2>Agent check-in (agent's claim)</h2>",
        f'<p class="muted">Written by {esc(checkin.author)} at {esc(checkin.at[:16].replace("T", " "))} UTC</p>',
    ]
    if problem is not None:
        lines.append(
            f'<p class="status fail">Stale: {esc(problem)}. Current facts above are newer; '
            "regenerate before relying on it.</p>"
        )
    return lines


def _checkin_fields(checkin: CheckIn) -> list[str]:
    """Render the check-in's narrative fields and supporting record ids."""
    lines: list[str] = []
    for label, text in (
        ("Bottom line", checkin.bottom_line),
        ("What changed", checkin.what_changed),
        ("What it means", checkin.what_it_means),
    ):
        if text:
            lines.append(f"<p><b>{label}</b> {inline(text)}</p>")
    if checkin.records:
        refs = ", ".join(f"<code>{esc(ref)}</code>" for ref in checkin.records)
        lines.append(f"<p><b>Supporting records</b> {refs}</p>")
    return lines


def _checkin_asks(checkin: CheckIn) -> list[str]:
    """Render each ask as a question with options and what it blocks."""
    if not checkin.asks:
        return []
    items = "".join(
        f"<li><b>{inline(ask.question)}</b> Options: {esc(', '.join(ask.options))}. Blocks: {inline(ask.blocks)}.</li>"
        for ask in checkin.asks
    )
    return [f"<p><b>Needs from you</b></p><ul>{items}</ul>"]


def checkin_section(
    plan: Any, checkin: CheckIn | None, campaign: str | Path | None, run_dir: str | Path | None
) -> list[str]:
    """Render agent commentary with its author, time, supporting records, asks, and staleness."""
    if checkin is None:
        return []
    problem = checkin.problem(plan, campaign=campaign, run_dir=run_dir)
    return [*_checkin_header(checkin, problem), *_checkin_fields(checkin), *_checkin_asks(checkin)]


def _climb_goal(climb: Any) -> str:
    """Return the climb's plain-language goal, or one derived from its metric."""
    if climb.goal:
        return climb.goal
    if climb.proof:
        return climb.proof.target
    verb = "Raise" if climb.direction == "higher" else "Lower"
    return f"{verb} {climb.metric}"


def climb_header(climb: Any) -> list[str]:
    """Render the climb name and plain-language goal."""
    return [f"<h1>{esc(climb.name)}</h1>", f"<p><b>Goal</b> {inline(_climb_goal(climb))}</p>"]


def climb_task(climb: Any) -> list[str]:
    """Render the climb's data and starting point in plain words."""
    dev, held_out = climb.splits.dev, climb.splits.held_out
    start = climb.start
    return [
        "<h2>The task</h2>",
        f"<p><b>Data</b> {dev.size} items for trying changes; {held_out.size} items are set aside as unseen "
        "data for the final check. The unseen data is opened once, only when the person says yes.</p>",
        "<p><b>Starting point</b>"
        + (f" <code>{esc(start.name)}</code>:" if start.name != "start" else ":")
        + f" {inline(start.change or plain_candidate(start.candidate))}</p>",
    ]


def climb_understand(climb: Any) -> list[str]:
    """Render the warning about the best score on practice data."""
    if climb.proof:
        return [
            "<h2>What this means</h2>",
            "<p>Scores guide the search. Only the checker can accept a submission. A failed search leaves the claim open.</p>",
        ]
    return [
        "<h2>What this means</h2>",
        "<p>The best score on practice data looks better than it really is, because we chose the change that "
        "scored highest on that data. The result on unseen data is the best evidence here, but a kept change "
        "is not proof that the change works.</p>",
    ]


def climb_boundaries(climb: Any, record: Any, spend: list[dict[str, Any]] | None = None) -> list[str]:
    """Render the climb's scoring-run cost, unseen-data status, and recorded spend."""
    opened = record.winner is not None or bool(record.final_runs) or record.result is not None
    items = [
        ("All runs used", f"{record.spent} of {record.limit(climb)}"),
        ("Tries left", str(record.remaining(climb)))
        if climb.proof
        else ("Runs left for tries", str(record.remaining(climb))),
    ]
    if not climb.proof:
        items += [
            ("Final check", f"{climb.reserve} scoring runs {'used' if opened else 'saved'}"),
            ("Unseen data", "opened" if opened else "not opened"),
        ]
    items += spend_facts(spend or [])
    cells = "".join(f'<div class="fact"><b>{esc(label)}</b>{esc(value)}</div>' for label, value in items)
    return ["<h2>Cost</h2>", f'<div class="facts">{cells}</div>']


def climb_details(climb: Any) -> list[str]:
    """Render the climb's hashes, internal settings, and tracked files in a closed details block."""
    files = sorted([str(item) for item in climb.harness] + [str(item) for item in climb.open_files])
    facts = [
        ("Spec hash", climb.spec_hash()),
        ("Metric", f"{climb.metric}; {climb.direction} is better"),
        ("Seeds per try", str(climb.seeds)),
        ("Margin", num(climb.margin)),
        ("Harness files", short(files, 400)),
    ]
    if not climb.proof:
        dev, held_out = climb.splits.dev, climb.splits.held_out
        facts += [
            ("Final seeds", str(climb.final_seeds)),
            ("Splits", f"{dev.name} ({dev.size}) / {held_out.name} ({held_out.size})"),
            ("Split fingerprints", f"{dev.fingerprint} / {held_out.fingerprint}"),
        ]
    lines = ["<details><summary>Technical details</summary>"]
    lines += [f"<p>{esc(label)} <code>{esc(value)}</code></p>" for label, value in facts]
    return lines + ["</details>"]
