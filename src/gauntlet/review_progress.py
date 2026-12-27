"""Progress and dry-run sections for the generated review view."""

from __future__ import annotations

import html
from typing import TYPE_CHECKING, Any

from gauntlet.progress import BriefProgress, StudyProgress, VariantProgress
from gauntlet.review_html import checks_table, esc, inline, is_brief

if TYPE_CHECKING:
    from gauntlet.study_check import StudyCheck


def _check_rows(study: Any, check_result: StudyCheck | None) -> tuple[list[tuple[str, str, str]], str]:
    """Return custom check rows with statuses and a core-check summary line."""
    lines = list(check_result.lines) if check_result is not None else []
    passed = any("checks passed" in line for line in lines)
    rows: list[tuple[str, str, str]] = []
    for item in study.preflight:
        if item.name.startswith("core:"):
            continue
        failed = next((line.strip() for line in lines if f"FAILED {item.name} (" in line), None)
        rows.append((item.name, "failed" if failed else ("passed" if passed else "not run"), failed or ""))
    core = [item for item in study.preflight if item.name.startswith("core:")]
    core_failed = any("FAILED core:" in line for line in lines)
    core_status = "failed" if core_failed else ("passed" if passed else "not run")
    summary = f"Core checks ({len(core)}): {core_status} — splits disjoint and pinned project files"
    return rows, summary


def _dry_run_lines(check_result: StudyCheck | None) -> list[str]:
    """Return the important dry-run lines, or a note that none were run."""
    if check_result is None:
        return ["No dry run was run for this view."]
    lines = [line.strip() for line in check_result.lines]
    found = []
    for label, test in (
        ("Preflight", lambda line: line.startswith("preflight ")),
        ("Power", lambda line: "whole ladder at" in line),
        ("Pilot", lambda line: line.startswith("pilot ")),
    ):
        line = next((line for line in lines if test(line)), None)
        if line is not None:
            found.append(f"{label}: {line}")
    if not any(line.startswith("Pilot:") for line in found):
        found.append("Pilot: not run for this view.")
    return found


def dry_run_section(study: Any, check_result: StudyCheck | None) -> list[str]:
    """Render checks, pilot status, and the full dry-run report when one was supplied."""
    rows, core = _check_rows(study, check_result)
    lines = [f"<p><b>Checks</b> {esc(core)}</p>"]
    if rows:
        lines.append(checks_table(rows))
    if check_result is None:
        return lines + ["<p><b>Dry run</b> Not run for this view.</p>"]
    pilot = next(
        (line.split(":", 1)[1].strip() for line in _dry_run_lines(check_result) if line.startswith("Pilot:")), None
    )
    if pilot is not None:
        lines.append(f"<p><b>Pilot</b> {inline(pilot)}</p>")
    report = html.escape("\n".join(check_result.lines))
    return lines + [f"<details><summary>Full dry-run report</summary><pre>{report}</pre></details>"]


def _status_text(plan: Any, progress: BriefProgress | None, state: StudyProgress | None) -> str:
    """Return one plain sentence describing what has run so far."""
    if is_brief(plan):
        if progress is None or progress.approved_by is None:
            return "Draft plan; nothing has run yet."
        if not progress.variants:
            return f"Approved and frozen by {progress.approved_by}; no variants have run yet."
        return (
            f"Approved by {progress.approved_by}; {len(progress.variants)} variants, {progress.screened} screened, "
            f"{progress.counted} counted runs, {progress.crashed} crashed runs, {progress.opened} held-out openings."
        )
    if state is not None:
        verdict = state.state.verdict.upper() if state.state.verdict else "no verdict yet"
        return f"Run {state.run}: {state.state.counted} counted runs, {state.state.crashed} crashed runs, {verdict}."
    return "Study plan; no registered run is shown here."


def _variant_facts(item: VariantProgress) -> list[tuple[str, str]]:
    """Return only the variant facts that have a value so the card has no empty fields."""
    state = item.state
    if state is None:
        return [("Furthest rung", "not run")]
    effects = ", ".join(f"{label} {value:+.4g}" for label, value in state.effects)
    crashes = "; ".join(f"{rung} seed {seed}: {reason} (cost {cost:.6g})" for rung, seed, reason, cost in state.crashes)
    facts = [("Furthest rung", state.furthest)]
    if effects:
        facts.append(("Dev effect by rung", effects))
    if state.verdict:
        facts.append(("Verdict", state.verdict.upper()))
    if crashes:
        facts.append(("Dev crashes", crashes))
    return facts


def _variant_card(item: VariantProgress) -> str:
    """Render one variant as a card with its reason, kill rule, and real ledger progress."""
    cells = "".join(f'<div class="fact"><b>{esc(label)}</b>{esc(value)}</div>' for label, value in _variant_facts(item))
    return (
        f'<div class="variant"><p><b>{esc(item.name)}</b></p>'
        f"<p><b>Reason</b> {inline(item.reason)}</p>"
        f"<p><b>Kill if</b> {inline(item.kill_if)}</p>"
        f'<div class="facts">{cells}</div></div>'
    )


def _variant_section(progress: BriefProgress) -> list[str]:
    """Render the variant cards or a note that none have been declared."""
    lines = ["<h3>Variants</h3>"]
    if not progress.variants:
        return lines + ['<p class="muted">No variants yet.</p>']
    lines += [_variant_card(item) for item in progress.variants]
    return lines + ['<p class="muted">Before promoting, check that a variant\'s lead holds from rung to rung.</p>']


def _learned_section(progress: BriefProgress) -> list[str]:
    """Render learned notes and promotion from the campaign record."""
    lines: list[str] = []
    if progress.learned:
        items = "".join(
            f"<li><b>{esc(note.get('name', ''))}</b>: {inline(note.get('note', ''))}</li>" for note in progress.learned
        )
        lines.append(f"<h3>What was learned</h3><ul>{items}</ul>")
    if progress.promoted:
        promoted = progress.promoted
        lines.append(f"<p><b>Promoted</b> {esc(promoted.get('name', ''))}, by {esc(promoted.get('by', ''))}</p>")
    return lines


def _findings_section(progress: BriefProgress) -> list[str]:
    """Render findings and explored items from the campaign record."""
    lines: list[str] = []
    if progress.findings:
        items = "".join(
            f"<li>{inline(finding.get('text', ''))}"
            + (f" Evidence: {inline(finding.get('evidence', ''))}" if finding.get("evidence") else "")
            + "</li>"
            for finding in progress.findings
        )
        lines.append(f"<h3>Findings, all unconfirmed</h3><ul>{items}</ul>")
    if progress.explored:
        items = "".join(
            f"<li>{esc(entry.get('by', ''))}: {esc(entry.get('count', 0))} items</li>" for entry in progress.explored
        )
        lines.append(f"<h3>Explored items, refused as held-out data</h3><ul>{items}</ul>")
    return lines


def _study_run_section(state: StudyProgress) -> list[str]:
    """Render a plain study's run progress from its ledger."""
    progress = state.state
    effects = ", ".join(f"{label} {value:+.4g}" for label, value in progress.effects) or "none yet"
    verdict = progress.verdict.upper() if progress.verdict else "none yet"
    lines = [
        "<h3>Run progress</h3>",
        f"<p><b>Run</b> <code>{esc(state.run)}</code> <b>Furthest rung</b> {esc(progress.furthest)}</p>",
        f"<p><b>Dev effect by rung</b> {esc(effects)} <b>Verdict</b> {esc(verdict)}</p>",
    ]
    if progress.crashes:
        crashes = "; ".join(
            f"{rung} seed {seed}: {reason} (cost {cost:.6g})" for rung, seed, reason, cost in progress.crashes
        )
        lines.append(f"<p><b>Dev crashes</b> {esc(crashes)}</p>")
    return lines


def what_done(
    plan: Any,
    study: Any,
    progress: BriefProgress | None,
    state: StudyProgress | None,
    check_result: StudyCheck | None,
) -> list[str]:
    """Render status, variant progress, learned notes, and the dry-run report."""
    lines = ["<h2>What was done</h2>", f"<p><b>Status</b> {esc(_status_text(plan, progress, state))}</p>"]
    if is_brief(plan) and progress is not None:
        lines += _variant_section(progress)
        lines += _learned_section(progress)
        lines += _findings_section(progress)
    if state is not None and not is_brief(plan):
        lines += _study_run_section(state)
    return lines + dry_run_section(study, check_result)
