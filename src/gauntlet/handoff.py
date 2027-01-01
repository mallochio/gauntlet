"""A short, read-only projection of a campaign for the next researcher."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.brief_rules import _reserved
from gauntlet.cases import case_status
from gauntlet.item_use import current_findings, reuse_problem
from gauntlet.ledger import Ledger, LedgerIntegrityError
from gauntlet.progress import brief_progress, read_campaign
from gauntlet.proof_outcome import ProofOutcome
from gauntlet.record_index import index
from gauntlet.review_html import is_brief, is_climb, unseen_line
from gauntlet.search_review import _checks, _next_check
from gauntlet.spec import Study
from gauntlet.verdict import ClimbStoppedError, SpecChangedError

if TYPE_CHECKING:
    from gauntlet.brief import Brief
    from gauntlet.climb import Climb
    from gauntlet.climb_record import ClimbRecord


def _exact(record: Ledger) -> list[str]:
    """Report one outcome per claim, never counting a control or a search score as a submission."""
    lines = []
    for entry in record.events("proof"):
        plan = entry["payload"]
        controls = _checks(record, entry["hash"], "proof_control")
        checks = _checks(record, entry["hash"], "proof_check")
        accepted = next((c for c in checks if ProofOutcome(c["outcome"])), None)
        if any(c["outcome"] != c["expected"] for c in controls):
            result = "Control mismatch. Review the checker before relying on submissions."
        elif accepted:
            result = f"{accepted['outcome']} ({accepted['candidate_sha256'][:12]}). Report this submission."
        else:
            last = f"Last submission: {checks[-1]['outcome']}. " if checks else ""
            result = f"{last}Claim open. Only the registered checker can accept a submission."
        lines.append(f"Exact · {plan['name']}: {plan['target']} ({plan['timeout']:g}s per check). {result}")
    if record.has("case_plan"):
        outstanding, covered = case_status(record)
        status = "checked" if covered else "unverified"
        lines.append(f"Coverage {status}. Outstanding cases: {', '.join(outstanding) or 'none'}.")
    return lines


def _budget(limit: float | None, spent: float, reserved: float = 0) -> str:
    """Keep charges and reservations distinct, in the units of the plan."""
    left = "no cost cap" if limit is None else f"{max(0, limit - spent - reserved):g} unreserved of {limit:g}"
    held = f", {reserved:g} reserved" if reserved else ""
    return f"{spent:g} cost units spent{held}, {left}."


def _question(study: Study) -> str:
    """Give the direction and scope of the comparison, not just its outcome."""
    claim = study.claim
    return (
        f"{study.hypothesis} {claim.metric} ({claim.direction}), smallest effect {claim.smallest_effect:g}, "
        f"covers {claim.covers}."
    )


def _study(record: Ledger, run: str, ledger: Ledger, study: Study | None, variant: bool) -> str:
    """Report the last gate without inferring a verdict from it."""
    registration = ledger.events("registration")[-1]["payload"]
    name, digest = registration["name"], registration["spec_hash"][:12]
    parts = [f"Study · {name} (`{run}`, {digest})."]
    if study:
        parts.extend([_question(study), "Spec fixed.", _budget(study.ladder.budget, ledger.spent_budget())])
    elif not variant:
        parts.append("Supply the matching Study for its question and limits.")
    if gate := ledger.last("gate"):
        fields = gate["payload"]
        value = fields.get("estimate")
        effect = f"effect {value:+.4g}" if isinstance(value, (float, int)) else fields["action"]
        parts.append(f"{fields['rung']}: {effect}.")
    parts.append(f"Held-out openings: {ledger.sealed_open_count()}.")
    if verdict := ledger.last("verdict"):
        result = verdict["payload"]
        parts.append(f"Report {result['verdict'].upper()}: {result['reason']}.")
    elif study and not variant:
        problem = reuse_problem(record, run, study.splits.held_out, opened=bool(ledger.sealed_open_count()))
        parts.append(problem or "Resume the same run within its existing authorization.")
    return " ".join(parts)


def _brief(record: Ledger, runs: dict[str, Ledger], brief: Brief | None) -> list[str]:
    """Show the shared boundary once, including unfinished reservations across variants."""
    approval = index(record).approval
    if not approval:
        return [f"Draft brief: {_question(brief.study)} Approval required before scoring."] if brief else []
    if not brief or brief.hash() != approval["brief"]:
        return [f"Load approved brief {approval['brief'][:12]} for the question and limits before continuing."]
    progress = brief_progress(brief, record, runs)
    cost = _budget(brief.budget, progress.spent, sum(_reserved(runs[v.run]) for v in progress.variants))
    next_step = "Only one variant that passes development may be promoted for confirmation."
    if progress.promoted:
        next_step = f"Only {progress.promoted['name']} was promoted for confirmation."
    elif progress.screened < brief.breadth:
        next_step = f"Screen {brief.breadth - progress.screened} more before later rungs."
    return [
        f"Brief · {brief.name} approved by {approval['approved_by']}. {_question(brief.study)}",
        f"Fixed: {dict(brief.fixed)}. Open: {brief.open or 'treatment within fixed settings'}. {cost} {next_step}",
        *(f"{v.name}: {v.reason}. Stop if: {v.kill_if}." for v in progress.variants),
    ]


def _climb(record: Ledger, name: str, climb: Climb | None) -> str:
    """Use the same frozen settings, approved extensions and final reserve as the scorer."""
    if not climb:
        return f"Climb · {name}. Supply the matching Climb for scores, limits and next action."
    state = climb._read(record)
    best = state.best
    score = f"Best search score: {best.name} {best.score:.6g}." if best else "No completed scores."
    left = state.remaining(climb)
    files = f" Open files: {', '.join(map(str, climb.open_files))}." if climb.open_files else ""
    parts = [
        f"Climb · {name}: {climb.goal or climb.metric} ({climb.direction}). Vary candidates.{files}",
        f"{score} {state.spent} of {state.limit(climb)} scoring runs used. Tries left: {left}.",
    ]
    if climb.proof:
        parts.append(f"Target score {climb.target_score:g}. {_next_check(climb, state, record)}")
    else:
        parts.extend([unseen_line(climb, state), _metric_step(record, climb, state)])
    return " ".join(parts)


def _metric_step(record: Ledger, climb: Climb, state: ClimbRecord) -> str:
    """Distinguish development freedom from permission to open unseen data."""
    if state.result:
        return f"Report {state.result.winner}; no further tries."
    if state.winner:
        return f"Finish the interrupted comparison for {state.winner}; no further tries."
    problem = reuse_problem(record, climb._by, climb.splits.held_out, opened=False)
    if problem:
        return problem
    if len(state.begun) != len(state.ended):
        return "Check the unfinished try before continuing."
    if state.remaining(climb):
        return f"Development only; {climb.reserve} runs reserved for the final comparison."
    if state.best and climb.start and state.best.name != climb.start.name:
        return "Opening unseen data requires the person's approval."
    return "No improvement. Leave unseen data closed."


def _plans(record: Ledger, runs: dict[str, Ledger], plans: tuple[Any, ...]) -> list[str]:
    """Match immutable plans by identity, never attaching revised bounds to an earlier result."""
    studies = {p.spec_hash(): p for p in plans if isinstance(p, Study)}
    climbs = {p.name: p for p in plans if is_climb(p)}
    brief = next((p for p in plans if is_brief(p)), None)
    if len(studies) + len(climbs) + int(brief is not None) != len(plans):
        raise TypeError("Pass distinct Studies, Climbs and at most one Brief to handoff()")
    lines = _brief(record, runs, brief)
    variants = {e["payload"]["run"] for e in record.events("variant")}
    seen = set()
    for run, ledger in runs.items():
        digest = ledger.events("registration")[-1]["payload"]["spec_hash"]
        seen.add(digest)
        lines.append(_study(record, run, ledger, studies.get(digest), run in variants))
    for digest, study in studies.items():
        if digest not in seen:
            lines.append(
                f"No matching campaign run for {study.name} ({digest[:12]}). Check the original spec and path."
            )
    for entry in record.events("climb"):
        name = entry["payload"]["climb"]
        lines.append(_climb(record, name, climbs.pop(name, None)))
    for name in climbs:
        lines.append(f"No recorded climb named {name}. Check the original plan and path.")
    return lines


def render_handoff(root: Path, plans: tuple[Any, ...]) -> str:
    """Return verified facts or a recovery instruction, without creating or modifying records."""
    title = f"# Handoff: {root.name}"
    try:
        record, runs = read_campaign(root)
        lines = _exact(record) + _plans(record, runs, plans)
    except LedgerIntegrityError as exc:
        return f"{title}\n\n**Incomplete campaign.** {exc}\n"
    except (SpecChangedError, ClimbStoppedError) as exc:
        return f"{title}\n\n**Restore the original plan before continuing.** {exc}\n"
    for note in current_findings(record).values():
        evidence = f" Evidence: {note['evidence']}" if note["evidence"] else ""
        lines.append(f"Unconfirmed: {note['text']}{evidence}")
    if record.has("items"):
        lines.append("Keep previously used items out of new held-out sets.")
    if not lines:
        lines.append("No recorded claims here. Check the campaign path and pinned plan before continuing.")
    return "\n\n".join([title, *lines]) + "\n"
