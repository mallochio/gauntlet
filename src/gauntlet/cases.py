"""A campaign-local plan and its attempts, each linked to one finished job."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from gauntlet.checkin_state import read_spend, sidecar_path
from gauntlet.evidence import attachment, reference
from gauntlet.item_use import timestamp
from gauntlet.ledger import Ledger
from gauntlet.verdict import SpecChangedError

_OUTCOMES = ("completed", "timed_out", "failed", "witness", "needs_check")


def plan_cases(record: Ledger, cases: Iterable[str]) -> None:
    """Freeze one ordered list of distinct case names."""
    if isinstance(cases, (str, bytes, set, frozenset)):
        raise ValueError("plan_cases needs an ordered list of names")
    names = list(cases)
    if not names or any(not isinstance(name, str) or not name.strip() or name != name.strip() for name in names):
        raise ValueError("give each case a nonempty name without surrounding whitespace")
    if len(set(names)) != len(names):
        raise ValueError("case names must be distinct")
    plan = record.last("case_plan")
    if not plan:
        record.append("case_plan", {"cases": names, "at": timestamp()})
    elif plan["payload"]["cases"] != names:
        raise SpecChangedError("the case plan is frozen; use a new campaign for a different plan")


def record_case(record: Ledger, case: str, job_id: str, outcome: str, file: str | Path | None) -> None:
    """Copy the linked spend into the campaign so later sidecar edits cannot change the totals."""
    plan = record.last("case_plan")
    if not plan or case not in plan["payload"]["cases"]:
        raise ValueError("call plan_cases with this case before recording an attempt")
    if outcome not in _OUTCOMES:
        raise ValueError(f"outcome must be one of {', '.join(_OUTCOMES)}")
    spends = read_spend(sidecar_path(record.path.parent))
    job = next((s for s in spends if s["job_id"] == job_id.strip()), None)
    if not job:
        raise ValueError("record_spend for this job_id in the campaign's default spend log first")
    attempt = {"case": case, "outcome": outcome, **job, **attachment(record.path, file)}
    for entry in record.events("case_attempt"):
        saved = entry["payload"]
        if saved["job_id"] == job["job_id"]:
            if saved != attempt:
                raise ValueError("this job_id already records a different attempt; give a retry a new job_id")
            return
    record.append("case_attempt", attempt)


def case_lines(record: Ledger) -> list[str]:
    """Count the last outcome per case but charge every distinct attempt, including retries."""
    plan = record.last("case_plan")
    if not plan:
        return []
    latest = dict.fromkeys(plan["payload"]["cases"], "planned")
    attempts = [e["payload"] for e in record.events("case_attempt")]
    history = []
    for attempt in attempts:
        name = attempt["case"]
        latest[name] = attempt["outcome"]
        cost = f"{attempt['seconds']:g} seconds, ${attempt['dollars']:.2f}"
        history.append(f"- {name} ({attempt['job_id']}): {latest[name]}, {cost}. {reference(attempt)}".rstrip())
    summary = ", ".join(f"{count} {status}" for status, count in Counter(latest.values()).items())
    seconds = sum(a["seconds"] for a in attempts)
    dollars = sum(a["dollars"] for a in attempts)
    return [
        "## Cases",
        "",
        f"{summary}. Completion records work, not proof. Timeouts leave cases open.",
        "",
        *(f"- {name}: {status}" for name, status in latest.items()),
        "",
        "### Attempts",
        "",
        *history,
        "",
        f"Total job time: {seconds:g} seconds. Cost: ${dollars:.2f}.",
        "",
    ]
