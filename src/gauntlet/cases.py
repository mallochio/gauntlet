"""A campaign-local plan and its attempts, each linked to one finished job."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from gauntlet.checkin_state import read_spend, sidecar_path
from gauntlet.evidence import attachment, reference
from gauntlet.fingerprint import canonical_json
from gauntlet.item_use import timestamp
from gauntlet.ledger import Ledger
from gauntlet.proof_outcome import ProofOutcome
from gauntlet.verdict import SpecChangedError

_OUTCOMES = ("completed", "timed_out", "failed", "witness", "needs_check")


def _names(cases: Iterable[str]) -> list[str]:
    """Require stable ordering and distinct names for the case manifest."""
    if isinstance(cases, (str, bytes, set, frozenset)):
        raise ValueError("plan_cases needs an ordered list of names")
    names = list(cases)
    if not names or any(not isinstance(name, str) or not name.strip() or name != name.strip() for name in names):
        raise ValueError("give each case a nonempty name without surrounding whitespace")
    if len(set(names)) != len(names):
        raise ValueError("case names must be distinct")
    return names


def plan_cases(
    record: Ledger, cases: Iterable[str], proofs: Mapping[str, str] | None, coverage: str | None
) -> str | None:
    """Freeze an ordered list and any obligations that must be checked together."""
    names = _names(cases)
    fields: dict[str, Any] = {"cases": names}
    if proofs is not None or coverage is not None:
        if not coverage or proofs is None or set(proofs) != set(names):
            raise ValueError("give one proof for each case and a separate coverage proof")
        registered = {e["payload"]["name"]: e for e in record.events("proof")}
        selected = {coverage, *proofs.values()}
        if len(selected) != len(names) + 1 or not selected <= registered.keys():
            raise ValueError("case and coverage proofs must have distinct registered names")
        if registered[coverage]["payload"]["verifier"]["kind"] != "witness":
            raise ValueError("the coverage checker must accept a JSON witness")
        fields["proofs"] = {name: registered[proofs[name]]["hash"] for name in names}
        fields["coverage"] = registered[coverage]["hash"]
        fields["manifest"] = canonical_json(
            [{"case": name, "target": registered[proofs[name]]["payload"]["target"]} for name in names]
        )
    plan = record.last("case_plan")
    if not plan:
        record.append("case_plan", {**fields, "at": timestamp()})
    elif plan["payload"] != {**fields, "at": plan["payload"]["at"]}:
        raise SpecChangedError("the case plan is frozen; use a new campaign for a different plan")
    return fields.get("manifest")


def case_status(record: Ledger) -> tuple[list[str], bool]:
    """Require the latest attached bytes and an independent exhaustive-list check, excluding controls."""
    plan = record.last("case_plan")
    if not plan:
        return [], False
    fields = plan["payload"]
    if "coverage" not in fields:
        return list(fields["cases"]), False
    bad = {p["proof"] for e in record.events("proof_control") if (p := e["payload"])["outcome"] != p["expected"]}
    checks = {
        (p["proof"], p["candidate_sha256"]): bool(ProofOutcome(p["outcome"]))
        for entry in record.events("proof_check")
        if (p := entry["payload"])["proof"] not in bad and entry["seq"] > plan["seq"]
    }
    latest = {e["payload"]["case"]: e["payload"] for e in record.events("case_attempt")}
    outstanding = []
    for name in fields["cases"]:
        job = latest.get(name, {})
        if job.get("outcome") in ("completed", "needs_check", "witness") and "evidence_file" in job:
            try:
                digest = attachment(record.path, job["evidence_file"])["evidence_sha256"]
            except ValueError:
                digest = ""
            if digest == job["evidence_sha256"] and checks.get((fields["proofs"][name], digest)):
                continue
        outstanding.append(name)
    manifest = hashlib.sha256(fields["manifest"].encode()).hexdigest()
    return outstanding, checks.get((fields["coverage"], manifest), False)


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


def _coverage_lines(record: Ledger, coverage: str | None) -> list[str]:
    """Show what remains unproved separately from the jobs that have run."""
    if not coverage:
        return []
    outstanding, covered = case_status(record)
    scope = next(p["payload"]["target"] for p in record.events("proof") if p["hash"] == coverage)
    return [
        f"Scope: {scope}",
        f"Case list: {'coverage checked' if covered else 'coverage unverified'}.",
        f"Outstanding cases: {', '.join(outstanding) or 'none'}.",
        "All cases and coverage checked." if covered and not outstanding else "The claim remains open.",
        "",
    ]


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
        *_coverage_lines(record, plan["payload"].get("coverage")),
        *(f"- {name}: {status}" for name, status in latest.items()),
        "\n### Attempts\n",
        *history,
        "",
        f"Total job time: {seconds:g} seconds. Cost: ${dollars:.2f}.",
        "",
    ]
