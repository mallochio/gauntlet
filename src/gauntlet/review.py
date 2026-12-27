"""A generated, self-contained HTML review view for a Study or Brief.

The view is a deterministic projection of the spec, the campaign record, the variant ledgers, and the
latest CheckIn. Generated facts come first; an agent's check-in is labelled as its claim and is shown
even when stale, with the number of records written since.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.checkin import CheckIn
from gauntlet.checkin_state import spend_records
from gauntlet.progress import BriefProgress, StudyProgress, brief_progress, study_progress
from gauntlet.review_diff import diff_rows, diff_section
from gauntlet.review_html import STYLE, esc, inline, is_brief, is_climb, study_of
from gauntlet.review_progress import climb_runs_left, climb_what_done, what_done
from gauntlet.review_sections import (
    boundaries,
    checkin_section,
    climb_boundaries,
    climb_details,
    climb_header,
    climb_task,
    climb_understand,
    details_section,
    understand,
)

if TYPE_CHECKING:
    from gauntlet.study_check import StudyCheck


def _header(plan: Any, study: Any, progress: BriefProgress | None) -> list[str]:
    """Render the plan name, hypothesis, and draft or approval status."""
    lines = [f"<h1>{esc(study.name)}</h1>", f"<p>{inline(study.hypothesis)}</p>"]
    if is_brief(plan):
        approved = progress.approved_by if progress is not None else plan.approved_by
        status = f"Approved and frozen by {approved}" if approved else "Draft"
        pill = "" if approved else " draft"
        lines.append(
            f'<p><span class="pill{pill}">{esc(status)}</span> '
            f'<span class="muted">Brief hash <code>{esc(plan.hash()[:12])}</code></span></p>'
        )
    else:
        lines.append(
            f'<p><span class="pill">Study</span> <span class="muted">Spec hash '
            f"<code>{esc(study.spec_hash()[:12])}</code></span></p>"
        )
    return lines


def _dry_run_bottom(lead: str, check_result: StudyCheck | None) -> str:
    """Return the generated bottom line, including dry-run status when one was supplied."""
    if check_result is None:
        return f"<p><b>Bottom line</b> {inline(lead)} No dry run was run for this view.</p>"
    if any("FAILED " in line for line in check_result.lines):
        return f"<p><b>Bottom line</b> {inline(lead)} A dry-run check failed; fix it before proceeding.</p>"
    lines = [line.strip() for line in check_result.lines]
    pilot = next((line for line in lines if line.startswith("pilot ")), None)
    power = next((line for line in lines if "whole ladder at" in line), None)
    parts = [lead, "Checks passed."]
    if pilot is not None:
        parts.append(pilot[0].upper() + pilot[1:] + ".")
    if power is not None:
        parts.append(power[0].upper() + power[1:] + ".")
    return f"<p><b>Bottom line</b> {inline(' '.join(parts))}</p>"


def _brief_bottom_line(progress: BriefProgress | None) -> str:
    """Return the generated bottom line for a Brief from its real progress."""
    if progress is None or progress.approved_by is None:
        return "Draft brief ready for review."
    if not progress.variants:
        return "Approved brief; no variants have run yet."
    parts = [f"{len(progress.variants)} variants, {progress.screened} screened"]
    if progress.promoted:
        parts.append(f"{progress.promoted.get('name', '')} promoted")
    if progress.opened:
        parts.append(f"held-out opened {progress.opened} time(s)")
    if progress.verdicts:
        parts.append("verdicts: " + ", ".join(f"{name} {verdict.upper()}" for name, verdict in progress.verdicts))
    if progress.crashed:
        parts.append(f"{progress.crashed} crashed run(s)")
    return "Approved brief: " + "; ".join(parts) + "."


def _bottom_line(
    plan: Any, progress: BriefProgress | None, state: StudyProgress | None, check_result: StudyCheck | None
) -> str:
    """Return the generated bottom line for a Brief or Study."""
    if is_brief(plan):
        lead = _brief_bottom_line(progress)
    elif state is None:
        lead = "Study plan ready for review."
    else:
        verdict = state.state.verdict.upper() if state.state.verdict else "no verdict yet"
        lead = f"Study run: {state.state.counted} counted runs, {verdict}."
    return _dry_run_bottom(lead, check_result)


def _promoted_step(progress: BriefProgress, steps: list[str]) -> None:
    """Append the next step for a promoted variant from its ledger state."""
    name = progress.promoted.get("name", "") if progress.promoted else ""
    state = next((item.state for item in progress.variants if item.name == name), None)
    if state is None:
        steps.append("Run the promoted variant's confirm rung.")
    elif state.verdict:
        steps.append(f"Report the verdict for {name}; start a new campaign for a new question.")
    elif state.opened == 0:
        steps.append(f"Run the promoted variant {name}'s confirm rung to open held-out data once.")
    else:
        steps.append(f"Finish the promoted variant {name}'s confirm rung.")


def _brief_next_steps(brief: Any, progress: BriefProgress | None, steps: list[str]) -> None:
    """Append the next Brief steps from the real campaign state."""
    if progress is None or progress.approved_by is None:
        steps.append("Approve and freeze this brief at a terminal with `brief.approve(by=...)`.")
        steps.append(
            f"Researchers declare variants; {brief.breadth} ideas screen before any later rung, "
            "and one promoted variant opens held-out data once."
        )
        return
    if any(item.state and item.state.active_crashes for item in progress.variants):
        steps.append("Fix the crashed development run and rerun the same command to retry only the crashed run.")
    if not progress.variants:
        steps.append("Researchers declare variants with `brief.variant(...)`, then screen the required breadth.")
    elif progress.screened < brief.breadth:
        remaining = brief.breadth - progress.screened
        steps.append(f"Declare and screen {remaining} more idea(s) before any variant runs a later rung.")
    if progress.variants and progress.promoted is not None:
        _promoted_step(progress, steps)
    elif progress.variants and progress.screened >= brief.breadth:
        steps.append("Promote one variant on development results with `brief.promote(study, by=...)`.")


def _next_steps(
    plan: Any, progress: BriefProgress | None, state: StudyProgress | None, check_result: StudyCheck | None
) -> list[str]:
    """Render the next human action and the following research steps."""
    steps: list[str] = []
    failed = check_result is not None and any("FAILED " in line for line in check_result.lines)
    pilot_missing = check_result is not None and not any(
        line.strip().startswith("pilot ") for line in check_result.lines
    )
    if failed:
        steps.append("Fix the failed checks in the dry run before continuing.")
    if pilot_missing and is_brief(plan) and (progress is None or progress.approved_by is None):
        steps.append("Run `study.check()` with the pilot and resolve any warning before approving.")
    if is_brief(plan):
        _brief_next_steps(plan, progress, steps)
    elif state is None:
        steps.append("Run `study.check()` with the real pilot, then register and run with `run_study(...)`.")
    elif state.state.verdict:
        steps.append("Report the verdict; start a new campaign for a new question.")
    elif state.state.active_crashes:
        steps.append("Fix the crashed run and rerun the same command to resume.")
    else:
        steps.append("Continue the run with the same command; completed runs are skipped.")
    return ["<h2>Next steps</h2>", *(f"<p>{inline(step)}</p>" for step in steps)]


def _page_head(study: Any) -> list[str]:
    """Return the HTML head and opening body tags."""
    return [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{esc(study.name)} — review</title><style>{STYLE}</style></head><body><main>",
    ]


def _task_section(plan: Any, study: Any, previous: Any | None) -> list[str]:
    """Render the task section and semantic diff."""
    lines = ["<h2>The task</h2>"]
    if study.why:
        lines.append(f"<p><b>Why</b> {inline(study.why)}</p>")
    if study.population:
        lines.append(f"<p><b>Population</b> {inline(study.population)}</p>")
    return lines + diff_section(diff_rows(plan, previous), previous)


def _unseen_line(record: Any) -> str:
    """Return the plain status of the climb's result on unseen data."""
    if record.result is None:
        if record.winner is not None:
            return "Unseen data is opened but the result is not finished"
        return "Unseen data is not opened yet"
    if record.result.ci_low <= 0 <= record.result.ci_high:
        return "On unseen data, the result does not show a clear improvement"
    return f"On unseen data, the gain is {record.result.gain:+.4g} (positive is better)"


def _climb_bottom_line(climb: Any, record: Any) -> str:
    """Return a one-sentence generated bottom line for a climb in plain words."""
    if not record.begun:
        lead = "No tries yet. The first try scores the starting point and one change."
    else:
        parts = []
        if record.best is not None:
            parts.append(f"Best so far on practice data: {record.best.score:.6g} ({record.best.name})")
        parts.append(_unseen_line(record))
        parts.append(f"Cost: {record.spent} of {climb.budget} scoring runs used")
        crashes = sum(1 for entry in record.tries if entry.score is None)
        if crashes:
            parts.append(f"{crashes} crashed")
        lead = ". ".join(parts) + "."
    return f"<p><b>Bottom line</b> {inline(lead)}</p>"


def _climb_next_steps(climb: Any, record: Any) -> list[str]:
    """Render the one decision needed, or the next automatic step, for a climb."""
    left = climb_runs_left(climb, record)
    if not record.begun:
        step = "No decision yet: the first try will score the starting point and one change."
    elif record.result is not None:
        step = "No decision needed: the result on unseen data is ready to report."
    elif any(isinstance(entry.get("harness"), dict) and entry["harness"] for entry in record.begun):
        step = (
            "No decision needed here: an earlier try changed an open file during this climb, so this climb "
            "cannot be finished. Start a new climb with the new script in its own file."
        )
    elif record.winner is not None:
        step = (
            "Decision needed: open the unseen data now? Opening it uses the one look at unseen data. "
            "Ask the person who owns the question before calling `climb.finish()`."
        )
    elif record.ended and record.ended[-1].get("score") is None:
        step = "No decision needed: fix the crashed try and try again."
    elif left > 0:
        step = f"No decision needed yet: {left} more tries fit the budget. Keep trying changes."
    elif record.best is not None and record.best.name != climb.start.name:
        step = (
            "Decision needed: the budget for tries is spent and a change beats the start. Ask the person "
            "who owns the question whether to open the unseen data with `climb.finish()`."
        )
    else:
        step = "No decision needed: no change beat the start, so the unseen data stays closed."
    return ["<h2>Next step</h2>", f"<p>{inline(step)}</p>"]


def render_climb_review(
    climb: Any,
    record: Any,
    *,
    checkin: CheckIn | None = None,
    path: str | Path | None = None,
    warning: str = "",
) -> str:
    """Return a self-contained HTML review view for a Climb."""
    spend = spend_records(climb, path=path)
    warning_lines = [f'<p class="status fail">{esc(warning)}</p>'] if warning else []
    lines = [
        *_page_head(climb),
        *climb_header(climb),
        *warning_lines,
        _climb_bottom_line(climb, record),
        *climb_task(climb),
        *climb_what_done(climb, record),
        *climb_understand(climb),
        *checkin_section(climb, checkin, None, None),
        *_climb_next_steps(climb, record),
        *climb_boundaries(climb, record, spend),
        *climb_details(climb),
    ]
    return "\n".join([*lines, "</main></body></html>"]) + "\n"


def render_review(
    plan: Any,
    *,
    previous: Any | None = None,
    check_result: StudyCheck | None = None,
    checkin: CheckIn | None = None,
    campaign: str | Path | None = None,
    run_dir: str | Path | None = None,
    path: str | Path | None = None,
) -> str:
    """Return a self-contained HTML review view for a Study, Brief, or Climb."""
    if is_climb(plan):
        return plan.review(checkin=checkin, path=path)
    study = study_of(plan)
    progress = brief_progress(plan) if is_brief(plan) else None
    state = study_progress(plan, campaign=campaign, run_dir=run_dir) if not is_brief(plan) else None
    spend = spend_records(plan, campaign=campaign, run_dir=run_dir, path=path)
    lines = [
        *_page_head(study),
        *_header(plan, study, progress),
        _bottom_line(plan, progress, state, check_result),
        *_task_section(plan, study, previous),
        *what_done(plan, study, progress, state, check_result),
        *understand(study, check_result),
        *checkin_section(plan, checkin, campaign, run_dir),
        *_next_steps(plan, progress, state, check_result),
        *boundaries(plan, study, progress, state, spend),
        *details_section(plan, study),
    ]
    return "\n".join([*lines, "</main></body></html>"]) + "\n"
