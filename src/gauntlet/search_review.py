"""Report search progress separately from what the registered verifier has established."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from gauntlet.checkin_state import open_complete, sidecar_path
from gauntlet.item_use import current_findings
from gauntlet.ledger import Ledger
from gauntlet.proof_outcome import ProofOutcome
from gauntlet.review_html import esc, inline


def timed_tries(state: Any, campaign: Ledger) -> Any:
    """Join wall times by completed try hash without changing the deterministic campaign record."""
    path = sidecar_path(campaign.path.parent)
    if not path.is_file():
        return state
    times = {e["payload"]["try_hash"]: e["payload"]["seconds"] for e in open_complete(path).events("climb_time")}
    ended = [{**end, "seconds": times.get(campaign.entries[end["seq"] - 1]["hash"])} for end in state.ended]
    return replace(state, ended=ended)


def _checks(record: Ledger, registration: str, event: str) -> list[dict[str, Any]]:
    """Select only checks made under this registration."""
    return [entry["payload"] for entry in record.events(event) if entry["payload"]["proof"] == registration]


def _next_check(climb: Any, record: Any, campaign: Ledger | None) -> str:
    """Give precedence to checker failures and actual evidence over the heuristic score."""
    plans = campaign.events("proof") if campaign else []
    plan = next((p for p in plans if p["payload"]["name"] == climb.proof.name), None)
    if not plan or not campaign:
        return "Register the exact claim and its checker before searching."
    if plan["payload"]["target"] != climb.proof.target:
        return "This target differs from the registered claim. Use a new proof name."
    controls = _checks(campaign, plan["hash"], "proof_control")
    if any(test["outcome"] != test["expected"] for test in controls):
        return "A control gave the wrong result. Review the checker before relying on any submission."
    attempts = _checks(campaign, plan["hash"], "proof_check")
    accepted = next((a for a in attempts if ProofOutcome(a["outcome"])), None)
    if accepted:
        label = accepted.get("label") or accepted["candidate_sha256"][:12]
        return f"The checker accepted {label}. Report that submission with the registered claim."
    checked = {a["try_name"]: a["outcome"] for a in attempts if a.get("climb") == climb.name}
    for trial in record.tries:
        if trial.score is None or checked.get(trial.name) == ProofOutcome.REJECTED:
            continue
        if trial.score >= climb.target_score if climb.direction == "higher" else trial.score <= climb.target_score:
            return f"{trial.name} reached the target score. Submit its result to the exact checker."
    if len(record.begun) != len(record.ended):
        return "A try is running or was interrupted. Check its status before deciding how to proceed."
    left = record.remaining(climb)
    if left:
        return f"No accepted submission yet. Continue the search with {left} {'try' if left == 1 else 'tries'} left."
    return "The search missed the exact goal. Stop, extend the search, or change method?"


def exact_summary(climb: Any, record: Any, campaign: Ledger | None) -> tuple[str, str]:
    """Summarize the target score, best try, budget and decision in both review formats."""
    bound = "at least" if climb.direction == "higher" else "at most"
    best = record.best
    progress = f"Best so far: {best.name} ({climb.metric}: {best.score:.6g})." if best else "No completed scores yet."
    goal = f"Target: {bound} {climb.target_score:g}. Runs used: {record.spent} of {climb.budget}."
    return f"{progress} {goal}", _next_check(climb, record, campaign)


def check_text(attempt: dict[str, Any], *, html: bool) -> str:
    """Identify the submission, its origin, its outcome and any diagnostic."""
    title = ": ".join(attempt[key] for key in ("try_name", "label") if attempt.get(key))
    if attempt.get("climb"):
        title = f"{attempt['climb']} / {title}"
    outcome: str = attempt["outcome"]
    if html:
        outcome = {"witness_checked": "witness accepted", "lean_checked": "Lean proof accepted"}.get(outcome, outcome)
    if "expected" in attempt:
        if attempt["expected"] == attempt["outcome"]:
            outcome += " as expected"
        else:
            outcome += f" (MISMATCH, expected: {attempt['expected']})"
    details = [attempt.get("purpose"), attempt.get("reason"), attempt["candidate_sha256"][:12] + "…"]
    return " · ".join(part for part in [title, outcome, *details] if part)


def proof_lines(record: Ledger, name: str | None = None, *, html: bool = False) -> list[str]:
    """Keep submissions and checker controls in separate lists under the claim they tested."""
    lines: list[str] = []
    for entry in record.events("proof"):
        plan = entry["payload"]
        if name is not None and plan["name"] != name:
            continue
        title = f"Exact check: {plan['name']} ({plan['verifier']['kind']})"
        if html:
            lines += [f"<h2>{esc(title)}</h2>", f"<p>{esc(plan['target'])}</p>"]
        else:
            lines += [f"## {title}", "", plan["target"], ""]
        for event, heading in (("proof_check", "Submissions"), ("proof_control", "Checker controls")):
            checks = _checks(record, entry["hash"], event)
            if checks:
                items = [check_text(check, html=html) for check in checks]
                if html:
                    lines += [f"<h3>{heading}</h3><ul>", *(f"<li>{esc(item)}</li>" for item in items), "</ul>"]
                else:
                    lines += [f"### {heading}", "", *(f"- {item}" for item in items), ""]
            elif event == "proof_check":
                lines.append("<p>No submissions yet.</p>" if html else "No submissions yet.")
    return lines


def search_notes(climb: Any, campaign: Ledger | None) -> list[str]:
    """Render evidence alongside the tries, never treating a note as an exact check."""
    if campaign is None:
        return []
    lines = proof_lines(campaign, climb.proof.name if climb.proof else None, html=True)
    findings = current_findings(campaign)
    if findings:
        lines.append("<h2>Campaign findings, all unconfirmed</h2>")
    for note in findings.values():
        prefix = "<b>Correction:</b> " if note.get("corrects") else ""
        evidence = f" Evidence: {inline(note['evidence'])}" if note.get("evidence") else ""
        lines.append(f"<p>{prefix}{inline(note['text'])}{evidence}</p>")
    probes = campaign.events("probe")
    if probes:
        lines.append("<h2>Unscored probes</h2>")
    for entry in probes:
        probe = entry["payload"]
        lines.append(
            f"<p><code>{esc(probe['command'])}</code> ({probe['seconds']:g} seconds): {esc(probe['result'])}</p>"
        )
    return lines
