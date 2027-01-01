"""Gate records and the charges and verdicts read back from them."""

from __future__ import annotations

from typing import Any

from gauntlet.estimates import EffectEstimate
from gauntlet.gates import Verdict
from gauntlet.ledger import Ledger
from gauntlet.synthetic import Rung

_TERMINAL_VERDICTS = {
    "confirm": Verdict.CONFIRMED,
    "refute": Verdict.REFUTED,
    "inconclusive": Verdict.INCONCLUSIVE,
    "kill": Verdict.KILLED,
    "unaffordable": Verdict.UNAFFORDABLE,
    "unpromising": Verdict.UNPROMISING,
}


def last_gate_payload(ledger: Ledger, rung: Rung) -> dict[str, Any] | None:
    """Return the latest gate record for one rung, if it has one."""
    for record in reversed(ledger.events("gate")):
        payload = record.get("payload", {})
        if payload.get("rung") == rung.label:
            return payload
    return None


def terminal_gate(ledger: Ledger, rung: Rung) -> tuple[Verdict, str] | None:
    """Read the verdict and reason if the rung's latest gate decided the study."""
    payload = last_gate_payload(ledger, rung)
    if payload is None:
        return None
    verdict = _TERMINAL_VERDICTS.get(str(payload.get("action")))
    return (verdict, str(payload.get("reason", ""))) if verdict is not None else None


def charged_for_rung(ledger: Ledger, rung: Rung) -> float:
    """Return the compute already charged to one rung."""
    return sum(
        float(record.get("payload", {}).get("cost", 0.0))
        for record in ledger.events("gate")
        if record.get("payload", {}).get("rung") == rung.label
    )


def measured_for_rung(ledger: Ledger, rung: Rung) -> float | None:
    """Return the summed measured cost of a rung's counted runs, if every run reports one."""
    total = 0.0
    found = False
    for payload in ledger.run_records().values():
        if payload.get("rung") != rung.label or payload.get("status") != "counted":
            continue
        info = payload.get("info")
        cost = info.get("cost") if isinstance(info, dict) else None
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            return None
        total += float(cost)
        found = True
    return total if found else None


def _append_gate(
    ledger: Ledger,
    rung: Rung,
    action: str,
    reason: str,
    *,
    estimate: EffectEstimate | None = None,
    guard_violations: tuple[str, ...] = (),
    seeds_run: int | None = None,
    required_seeds: int | None = None,
) -> None:
    """Append a gate decision and charge only the seeds not already charged."""
    run_seeds = rung.seeds if seeds_run is None else seeds_run
    measured = measured_for_rung(ledger, rung)
    total_cost = rung.cost * run_seeds / rung.seeds if measured is None else measured
    payload: dict[str, Any] = {
        "rung": rung.label,
        "action": action,
        "reason": reason,
        "guard_violations": list(guard_violations),
        "cost": max(0.0, total_cost - charged_for_rung(ledger, rung)),
        "cost_total": total_cost,
        "passes_per_arm" if rung.single_pass else "seeds_run": run_seeds,
        "required_units" if rung.single_pass else "required_seeds": required_seeds,
    }
    if estimate is not None:
        payload.update(estimate.payload())
    ledger.append("gate", payload)
