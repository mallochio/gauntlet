"""Preflight, budget, and power stops for a study rung."""

from __future__ import annotations

from typing import Any

from gauntlet.gate_ledger import charged_for_rung
from gauntlet.gates import Verdict
from gauntlet.ledger import Ledger
from gauntlet.preflight import CheckResult, PreflightCheck
from gauntlet.preflight_run import hashes_a_file, run_check
from gauntlet.spec import Arm, Study
from gauntlet.stats import fits, power_needs, seeds_for_power
from gauntlet.study_units import design_sd, unit_ids
from gauntlet.synthetic import Rung
from gauntlet.verdict import BriefHoldError, StudyResult, _record_verdict

MAX_DEVELOPMENT_CRASH_RETRIES = 2


def _preflight_records(ledger: Ledger) -> dict[str, dict[str, Any]]:
    """Index recorded preflight results by their stable key."""
    records: dict[str, dict[str, Any]] = {}
    for record in ledger.events("preflight"):
        payload = record.get("payload")
        if isinstance(payload, dict) and isinstance(payload.get("key"), str):
            records[payload["key"]] = payload
    return records


def _record_check(ledger: Ledger, rung: Rung, arm: Arm, check: PreflightCheck, result: CheckResult) -> None:
    """Append one preflight result to the ledger."""
    ledger.append(
        "preflight",
        {
            "key": f"{rung.label}|{arm.name}|{check.name}",
            "rung": rung.label,
            "arm": arm.name,
            "check": check.name,
            "passed": result.passed,
            "detail": result.detail,
        },
    )


def _failed(study: Study, ledger: Ledger, check: PreflightCheck, detail: str) -> StudyResult:
    """Record an inadmissible verdict for a failed preflight check."""
    return _record_verdict(study, ledger, Verdict.INADMISSIBLE, f"preflight {check.name} failed: {detail}")


def _run_preflight(study: Study, ledger: Ledger, rung: Rung, arm: Arm) -> StudyResult | None:
    """Run and record the preflight checks for one arm and rung.

    A passed check is not rerun on resume, except a file-hash check, and every check at the confirm rung
    before the held-out split is opened. A rerun is recorded only when it fails, so a resumed run writes
    the same ledger as an uninterrupted one.
    """
    existing = _preflight_records(ledger)
    recheck = rung.role == "confirm" and ledger.sealed_open_count() == 0
    for check in study.preflight:
        previous = existing.get(f"{rung.label}|{arm.name}|{check.name}")
        if previous is not None and not previous.get("passed"):
            return _failed(study, ledger, check, str(previous.get("detail", "")))
        if previous is not None and not (recheck or hashes_a_file(check)):
            continue
        result = run_check(study, rung, arm, check)
        if previous is not None and result.passed:
            continue
        _record_check(ledger, rung, arm, check, result)
        if not result.passed:
            return _failed(study, ledger, check, result.detail)
    return None


def _crash_count(ledger: Ledger, key: Any) -> int:
    """Return how many crashed run records the ledger holds for one run key."""
    return sum(
        1
        for entry in ledger.events("run")
        if entry["payload"].get("status") == "crashed" and entry["payload"].get("key") == key
    )


def _development_crash(study: Study, ledger: Ledger, payload: dict[str, Any]) -> bool:
    """Return whether a crashed payload is a Brief variant's development run before held-out data opens."""
    if study.variant is None or payload.get("status") != "crashed" or ledger.sealed_open_count() > 0:
        return False
    roles = {rung.label: rung.role for rung in study.ladder.rungs}
    return roles.get(str(payload.get("rung"))) not in (None, "confirm")


def recoverable_crash(study: Study, ledger: Ledger, payload: dict[str, Any]) -> bool:
    """Return whether a crashed run may be retried: a Brief variant's development rung within the retry limit."""
    if not _development_crash(study, ledger, payload):
        return False
    return _crash_count(ledger, payload.get("key")) <= MAX_DEVELOPMENT_CRASH_RETRIES


def _charge_crash(study: Study, ledger: Ledger, payload: dict[str, Any]) -> None:
    """Charge a Brief variant's crashed run its declared share of the rung cost, once per crash record."""
    if study.variant is None:
        return
    rung = next((rung for rung in study.ladder.rungs if rung.label == payload.get("rung")), None)
    if rung is None:
        return
    cost = rung.cost / (2 * rung.seeds)
    if cost <= 0:
        return
    seq = next(
        (
            entry["seq"]
            for entry in reversed(ledger.entries)
            if entry.get("event") == "run" and entry.get("payload") == payload
        ),
        None,
    )
    if seq is not None and any(entry["payload"].get("run_seq") == seq for entry in ledger.events("charge")):
        return
    ledger.append(
        "charge",
        {"rung": rung.label, "cost": cost, "reason": f"crashed run: {payload.get('reason', '')}", "run_seq": seq},
    )


def _previous_run(study: Study, ledger: Ledger, previous: dict[str, Any] | None) -> tuple[bool, StudyResult | None]:
    """Return whether a run was already recorded, and any crash verdict."""
    if previous is None:
        return False, None
    if previous.get("status") == "crashed":
        if recoverable_crash(study, ledger, previous):
            return False, None
        return True, crash_verdict(study, ledger, previous)
    return True, None


def crash_verdict(study: Study, ledger: Ledger, payload: dict[str, Any]) -> StudyResult:
    """End a crash, or hold a Brief variant's development crash so its crashed run can be retried."""
    if recoverable_crash(study, ledger, payload):
        _charge_crash(study, ledger, payload)
        raise BriefHoldError(
            f"a development run crashed: {payload.get('reason', '')} The crash is recorded and its cost is charged; "
            "fix the cause and rerun the same command to retry the crashed run"
        )
    _charge_crash(study, ledger, payload)
    reason = f"run crashed: {payload.get('reason', '')}"
    if _development_crash(study, ledger, payload):
        reason += f"; development retry limit ({MAX_DEVELOPMENT_CRASH_RETRIES}) reached"
    return _record_verdict(study, ledger, Verdict.INADMISSIBLE, reason)


def _budget_stop(study: Study, ledger: Ledger, rung: Rung) -> StudyResult | None:
    """Stop as unaffordable when the rung's full seed cap exceeds the remaining budget."""
    budget = study.ladder.budget
    if budget is None:
        return None
    spent = ledger.spent_budget()
    remaining_cost = rung.full_cost - charged_for_rung(ledger, rung)
    if spent + remaining_cost <= budget:
        return None
    reason = f"rung cost up to {rung.full_cost:.4g} exceeds remaining budget {budget - spent:.4g}"
    ledger.append(
        "gate",
        {
            "rung": rung.label,
            "action": "unaffordable",
            "reason": reason,
            "budget_total": budget,
            "budget_spent": spent,
        },
    )
    return _record_verdict(study, ledger, Verdict.UNAFFORDABLE, reason)


def _measured_sd(study: Study, ledger: Ledger) -> float:
    """Return the declared SD or the last measured SD, whichever is larger."""
    sd = design_sd(study.claim)
    for record in reversed(ledger.events("gate")):
        payload = record.get("payload", {})
        measured = payload.get("unit_sd")
        if isinstance(measured, (int, float)) and measured > 0:
            sd = max(sd, float(measured) * study.claim.sd_safety_margin)
            break
    return sd


def _power_stop(study: Study, ledger: Ledger, rung: Rung) -> StudyResult | None:
    """Stop as unaffordable when the power check exceeds the rung's seed cap."""
    effect, sd = study.claim.smallest_effect, _measured_sd(study, ledger)
    required = seeds_for_power(effect, sd, alpha=study.claim.alpha, target_power=study.claim.target_power)
    capacity = len(unit_ids(study.splits.held_out)) if rung.single_pass else rung.cap
    if fits(required, capacity):
        return None
    if rung.single_pass:
        reason = f"power check needs {required} independent held-out units after screening; found {capacity}"
        ledger.append(
            "gate", {"rung": rung.label, "action": "unaffordable", "reason": reason, "required_units": required}
        )
        return _record_verdict(study, ledger, Verdict.UNAFFORDABLE, reason)
    reason = f"power check needs {power_needs(required, effect, sd)}, cap is {rung.cap}"
    ledger.append(
        "gate",
        {
            "rung": rung.label,
            "action": "unaffordable",
            "reason": reason,
            "required_seeds": required,
            "max_seeds": rung.cap,
        },
    )
    return _record_verdict(study, ledger, Verdict.UNAFFORDABLE, reason)
