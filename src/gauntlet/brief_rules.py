"""The rules a brief adds to the runner, and the helpers a brief and its rules share.

``admit`` runs before a study writes anything: it refuses an unapproved brief, a study that is not a
variant in a brief's campaign, and a variant that changes the lead's ends, and records each variant the
first time it runs. ``before_rung`` runs before each rung: it holds a variant until ``breadth`` ideas
have screened and until one is promoted, and stops a rung that would overspend the brief's budget.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from gauntlet.fingerprint import canonical_json, stable_value
from gauntlet.gate_ledger import charged_for_rung
from gauntlet.gates import Verdict
from gauntlet.ledger import Ledger
from gauntlet.record_index import index
from gauntlet.verdict import BriefHoldError, StudyResult, _record_verdict

if TYPE_CHECKING:
    from gauntlet.campaign import Campaign

_MEANS = ("name", "treatment", "variant")
_SUMMARIES: dict[str, tuple[bytes, _Summary]] = {}


def sha(value: Any) -> str:
    """Return the SHA-256 of a value's canonical JSON."""
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def ends(study: Any) -> dict[str, str]:
    """Return a hash of each part of the spec a variant may not change: everything but its name and treatment."""
    return {key: sha(value) for key, value in study.spec_payload().items() if key not in _MEANS}


def fixed_problem(candidate: Any, fixed: Mapping[str, Any]) -> str | None:
    """Return how a treatment's settings break the brief's fixed settings, or ``None``."""
    if not fixed:
        return None
    if not isinstance(candidate, Mapping):
        return f"the brief fixes {sorted(fixed)}, so the treatment's settings must be a dict"
    for key, value in fixed.items():
        if key not in candidate or stable_value(candidate[key]) != stable_value(value):
            return f"the brief fixes {key} at {value!r}; this variant sets {candidate.get(key, 'nothing')!r}"
    return None


def ends_problem(study: Any, expected: Mapping[str, str]) -> str | None:
    """Return which of the lead's fixed parts a study changed, or ``None``."""
    changed = sorted(
        key for key, value in {**dict.fromkeys(expected, ""), **ends(study)}.items() if expected.get(key) != value
    )
    if not changed:
        return None
    return (
        f"a variant changes only its treatment arm, but this one changes {', '.join(changed)}. Those belong to "
        "the research lead; ask for a new brief to change them"
    )


def approval_of(record: Ledger) -> dict[str, Any] | None:
    """Return the campaign's approval, if a person approved a brief there."""
    return index(record).approval


def variant_ledger(run_dir: Path) -> Ledger | None:
    """Open a variant's ledger, if it exists, checking only what was added since this process last checked it."""
    path = run_dir / "ledger.jsonl"
    return Ledger._reopen(path) if path.is_file() else None


class _Summary(NamedTuple):
    """What the brief's rules need from another variant's ledger."""

    spent: float
    reserved: float
    gated: frozenset[str]


def _summary(root: str, run: str) -> _Summary | None:
    """Return another variant's charges, reserved balance, and rungs with a gate decision, or ``None`` with no ledger.

    Every call reads the whole file and summarizes its complete lines. An unfinished last line, from a crash or from
    another process still writing it, is left out and left alone: that variant drops or ends it when it resumes, and
    a gate it would record is already covered by the variant's reservation. Bytes equal to the ones this process last
    checked and summarized give the same numbers, so those are reused; any other bytes are checked first by
    ``Ledger._reopen``, which raises on damage. ``root`` is the campaign directory and ``run`` the variant's run
    directory in it, as plain strings: building and hashing a ``Path`` for every variant on every rung took most of
    this check's time.
    """
    path = os.path.join(root, run, "ledger.jsonl")
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as handle:
        data = handle.read()
    data = data[: data.rfind(b"\n") + 1]
    cached = _SUMMARIES.get(path)
    if cached is not None and cached[0] == data:
        return cached[1]
    ledger = Ledger._reopen(path, data)
    gated = frozenset(gate["payload"].get("rung") for gate in ledger.events("gate"))
    summary = _Summary(ledger.spent_budget(), _reserved(ledger), gated)
    _SUMMARIES[path] = (data, summary)
    return summary


def run_of(campaign: Campaign, ledger: Ledger) -> str:
    """Return a run directory's path relative to its campaign."""
    return ledger.path.parent.resolve().relative_to(campaign.root.resolve()).as_posix()


def admit(study: Any, ledger: Ledger, campaign: Campaign | None) -> None:
    """Refuse a study the campaign's brief does not allow, and record a variant the first time it runs.

    Opening the campaign record also checks it, so a damaged record stops the run before it writes.
    """
    variant = study.variant
    if campaign is None:
        if variant is not None:
            raise ValueError("a variant runs in its brief's campaign; call run_study(study) without a directory")
        return
    with campaign._record() as record:
        approval = approval_of(record)
        if variant is None:
            if approval is not None:
                raise ValueError(
                    "this campaign runs only variants of its approved brief; build one with brief.variant(...)"
                )
            return
        if approval is None:
            raise BriefHoldError(
                "the brief is still a draft. A person approves and freezes it with brief.approve(by=...) at a "
                "terminal; then rerun this command"
            )
        _admit_variant(study, ledger, campaign, record, approval)


def _admit_variant(study: Any, ledger: Ledger, campaign: Campaign, record: Ledger, approval: dict[str, Any]) -> None:
    """Refuse a variant of another brief or with changed ends, and record it the first time it runs."""
    variant = study.variant
    if approval["brief"] != variant.brief:
        raise ValueError(
            f"this variant belongs to brief {variant.brief[:12]}, but the campaign approved {approval['brief'][:12]}"
        )
    problem = fixed_problem(getattr(study.treatment, "candidate", None), approval["fixed"])
    problem = problem or ends_problem(study, approval["ends"])
    if problem is not None:
        raise ValueError(problem)
    spec_hash, name = study.spec_hash(), study.treatment.name
    declared = record.events("variant")
    for entry in declared:
        if entry["payload"]["spec_hash"] == spec_hash:
            if entry["payload"]["run"] != run_of(campaign, ledger):
                raise ValueError("this variant already has a run directory; resume it there")
            return
    if any(entry["payload"]["name"] == name for entry in declared):
        raise ValueError(f"another variant is already called {name!r}; give this idea its own name")
    payload = {"name": name, "spec_hash": spec_hash, "run": run_of(campaign, ledger)}
    record.append("variant", {**payload, "reason": variant.reason, "kill_if": variant.kill_if})


def _screened(study: Any, ledger: Ledger, campaign: Campaign, record: Ledger) -> set[str]:
    """Return the names of the variants whose screen rung has a gate decision."""
    screens = {rung.label for rung in study.ladder.rungs if rung.role == "screen"}
    names: set[str] = set()
    here, root = run_of(campaign, ledger), str(campaign.root)
    for entry in record.events("variant"):
        payload = entry["payload"]
        if payload["run"] == here:
            gated = {gate["payload"].get("rung") for gate in ledger.events("gate")}
        else:
            summary = _summary(root, payload["run"])
            gated = summary.gated if summary is not None else frozenset()
        if not gated.isdisjoint(screens):
            names.add(payload["name"])
    return names


def _reserved(ledger: Ledger) -> float:
    """Keep the uncharged balance through interruptions and intermediate seed extensions."""
    reservation = ledger.last("budget_reserved")
    if reservation is None or ledger.last("verdict") is not None:
        return 0.0
    gate = ledger.last("gate")
    if gate and gate["seq"] > reservation["seq"] and gate["payload"]["action"] != "extend":
        return 0.0
    return max(0.0, reservation["payload"]["ceiling"] - ledger.spent_budget())


def _spent(ledger: Ledger, campaign: Campaign, record: Ledger) -> tuple[float, float]:
    """Return total charges and the amount other variants still have reserved."""
    here, root = run_of(campaign, ledger), str(campaign.root)
    total = ledger.spent_budget()
    reserved = 0.0
    for entry in record.events("variant"):
        if entry["payload"]["run"] != here:
            other = _summary(root, entry["payload"]["run"])
            if other is not None:
                total += other.spent
                reserved += other.reserved
    return total, reserved


def _budget_stop(
    study: Any, ledger: Ledger, rung: Any, campaign: Campaign, record: Ledger, approval: dict[str, Any]
) -> tuple[StudyResult | None, float | None]:
    """Stop a rung the brief cannot afford, hold one whose money another variant reserved, or return its cost."""
    if approval["budget"] is None:
        return None, None
    spent, reserved = _spent(ledger, campaign, record)
    remaining = max(0.0, rung.full_cost - charged_for_rung(ledger, rung))
    needed = spent + remaining
    if needed > approval["budget"]:
        reason = f"rung {rung.label} would bring the brief's spending to {needed:.4g}, over its budget {approval['budget']:.4g}"
        return _record_verdict(study, ledger, Verdict.UNAFFORDABLE, reason), None
    if needed + reserved > approval["budget"]:
        raise BriefHoldError(
            f"other variants have reserved {reserved:.4g} units of the budget for rungs they started; finish or "
            f"resume them, then rerun this command to run {rung.label}"
        )
    return None, remaining


def _reserve(ledger: Ledger, rung: Any, remaining: float) -> None:
    """Record the rung's uncharged cost as reserved, once per rung, while the campaign lock is held."""
    previous = ledger.last("budget_reserved")
    if previous is None or previous["payload"]["rung"] != rung.label:
        ledger.append("budget_reserved", {"rung": rung.label, "ceiling": ledger.spent_budget() + remaining})


def before_rung(study: Any, ledger: Ledger, rung: Any, campaign: Campaign | None) -> StudyResult | None:
    """Apply the brief's breadth, budget, and promotion rules before a variant's rung runs."""
    if study.variant is None or campaign is None:
        return None
    with campaign._record() as record:
        approval = approval_of(record)
        assert approval is not None
        if rung.role != "screen":
            screened = _screened(study, ledger, campaign, record)
            if len(screened) < approval["breadth"]:
                raise BriefHoldError(
                    f"{len(screened)} of the brief's {approval['breadth']} different ideas have screened, so no idea "
                    f"may run rung {rung.label} yet. Declare and screen more variants, then rerun this command"
                )
        stopped, remaining = _budget_stop(study, ledger, rung, campaign, record, approval)
        if stopped is not None:
            return stopped
        if rung.role == "confirm":
            promoted = record.events("promoted")
            if not promoted:
                raise BriefHoldError(
                    "only the promoted variant runs the confirm rung. Choose one on development results with "
                    "brief.promote(study, by=...), then rerun this command"
                )
            if promoted[0]["payload"]["spec_hash"] != study.spec_hash():
                reason = f"the brief promoted {promoted[0]['payload']['name']}; one variant faces the held-out data"
                return _record_verdict(study, ledger, Verdict.INADMISSIBLE, reason)
        if remaining is not None:
            _reserve(ledger, rung, remaining)
    return None
