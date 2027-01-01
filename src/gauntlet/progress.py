"""Read how a brief's variants or a study's run are doing from their ledgers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.checkin_state import campaign_around, open_complete
from gauntlet.item_use import current_findings
from gauntlet.ledger import Ledger
from gauntlet.record_index import index

if TYPE_CHECKING:
    from gauntlet.brief import Brief


@dataclass(frozen=True)
class RunProgress:
    """What one run ledger says about its study so far."""

    furthest: str
    rung: str
    action: str
    reason: str
    estimate: float | None
    effects: tuple[tuple[str, float], ...]
    verdict: str
    crashes: tuple[tuple[str, int, str, float], ...]
    active_crashes: int
    spent: float
    counted: int
    crashed: int
    opened: int
    gated: frozenset[str]


@dataclass(frozen=True)
class VariantProgress:
    """One brief variant as the campaign record and its ledger describe it."""

    name: str
    reason: str
    kill_if: str
    run: str
    state: RunProgress | None


@dataclass(frozen=True)
class BriefProgress:
    """Everything the campaign record and variant ledgers say about a brief so far."""

    approved_by: str | None
    variants: tuple[VariantProgress, ...]
    learned: tuple[dict[str, Any], ...]
    promoted: dict[str, Any] | None
    findings: tuple[dict[str, Any], ...]
    explored: tuple[dict[str, Any], ...]
    spent: float
    counted: int
    crashed: int
    opened: int
    verdicts: tuple[tuple[str, str], ...]
    screened: int


@dataclass(frozen=True)
class StudyProgress:
    """One plain study's run, found from its run directory or campaign."""

    run: str
    state: RunProgress


def _effects(study: Any, gates: list[dict[str, Any]]) -> tuple[tuple[str, float], ...]:
    """Return the measured effect at every development rung, in ladder order."""
    measured = {
        gate["payload"].get("rung"): gate["payload"]["estimate"]
        for gate in gates
        if isinstance(gate["payload"].get("estimate"), (int, float))
    }
    return tuple(
        (rung.label, float(measured[rung.label])) for rung in study.ladder.rungs[:-1] if rung.label in measured
    )


def _crashes(study: Any, ledger: Ledger) -> tuple[tuple[str, int, str, float], ...]:
    """Return each development crash's rung, seed, error, and charged cost, oldest first."""
    charges = {entry["payload"].get("run_seq"): entry["payload"].get("cost") for entry in ledger.events("charge")}
    confirm = {rung.label for rung in study.ladder.rungs if rung.role == "confirm"}
    items: list[tuple[str, int, str, float]] = []
    for entry in ledger.events("run"):
        payload = entry["payload"]
        if payload.get("status") != "crashed" or payload.get("rung") in confirm:
            continue
        cost = charges.get(entry["seq"])
        items.append(
            (
                str(payload.get("rung")),
                int(payload.get("seed", 0)),
                str(payload.get("reason", "")),
                float(cost) if isinstance(cost, (int, float)) else 0.0,
            )
        )
    return tuple(items)


def run_progress(study: Any, ledger: Ledger) -> RunProgress:
    """Summarize a study's ledger: furthest gate, dev effects, verdict, crashes, and spend."""
    gates = ledger.events("gate")
    last = gates[-1]["payload"] if gates else {}
    estimate = last.get("estimate")
    rung, action = str(last.get("rung", "")), str(last.get("action", ""))
    furthest = "not gated"
    if gates:
        shown = f", effect {estimate:+.4g}" if isinstance(estimate, (int, float)) else ""
        furthest = f"{rung}: {action}{shown}"
    runs = [entry["payload"] for entry in ledger.events("run")]
    verdict = ledger.last("verdict")
    return RunProgress(
        furthest=furthest,
        rung=rung,
        action=action,
        reason=str(last.get("reason", "")),
        estimate=float(estimate) if isinstance(estimate, (int, float)) else None,
        effects=_effects(study, gates),
        verdict=str(verdict["payload"]["verdict"]) if verdict else "",
        crashes=_crashes(study, ledger),
        active_crashes=sum(1 for payload in ledger.run_records().values() if payload.get("status") == "crashed"),
        spent=ledger.spent_budget(),
        counted=sum(1 for payload in runs if payload.get("status") == "counted"),
        crashed=sum(1 for payload in runs if payload.get("status") == "crashed"),
        opened=ledger.sealed_open_count(),
        gated=frozenset(str(gate["payload"].get("rung")) for gate in gates),
    )


def variant_progress(brief: Brief, payload: dict[str, Any]) -> VariantProgress:
    """Return one variant's progress, or an unrun state when its ledger is not there yet."""
    path = Path(brief.campaign) / payload["run"] / "ledger.jsonl"
    state = run_progress(brief.study, Ledger.open(path)) if path.is_file() else None
    return VariantProgress(
        str(payload["name"]), str(payload["reason"]), str(payload["kill_if"]), str(payload["run"]), state
    )


def _brief_state(brief: Brief) -> tuple[Any, list[dict[str, Any]], list[dict[str, Any]], Any, list[Any], list[Any]]:
    """Read the campaign record's approval, variants, learned notes, promotion, findings, and explored notes."""
    with brief._record() as record:
        approval = index(record).approval
        approved_by = approval["approved_by"] if approval and approval["brief"] == brief.hash() else None
        variants = [dict(entry["payload"]) for entry in record.events("variant")]
        learned = [dict(entry["payload"]) for entry in record.events("learned")]
        promoted_events = record.events("promoted")
        promoted = dict(promoted_events[0]["payload"]) if promoted_events else None
        findings = list(current_findings(record).values())
        explored = [dict(entry["payload"]) for entry in record.events("explored")]
    return approved_by, variants, learned, promoted, findings, explored


def brief_progress(brief: Brief) -> BriefProgress:
    """Read the brief's campaign record and every variant ledger into one progress summary."""
    if not (Path(brief.campaign) / "campaign.jsonl").is_file():
        return BriefProgress(None, (), (), None, (), (), 0.0, 0, 0, 0, (), 0)
    approved_by, variants, learned, promoted, findings, explored = _brief_state(brief)
    progress = tuple(variant_progress(brief, payload) for payload in variants)
    states = [item.state for item in progress if item.state is not None]
    screens = {rung.label for rung in brief.study.ladder.rungs if rung.role == "screen"}
    return BriefProgress(
        approved_by=approved_by,
        variants=progress,
        learned=tuple(learned),
        promoted=promoted,
        findings=tuple(findings),
        explored=tuple(explored),
        spent=sum(state.spent for state in states),
        counted=sum(state.counted for state in states),
        crashed=sum(state.crashed for state in states),
        opened=sum(state.opened for state in states),
        verdicts=tuple((item.name, item.state.verdict) for item in progress if item.state and item.state.verdict),
        screened=sum(1 for item in progress if item.state and not item.state.gated.isdisjoint(screens)),
    )


def _study_campaign(study: Any, campaign: str | Path | None, run_dir: str | Path | None) -> Path | None:
    """Return the campaign directory that holds a study's run, if any."""
    if campaign is not None:
        return Path(campaign)
    variant = getattr(study, "variant", None)
    if variant is not None and variant.campaign is not None:
        return Path(variant.campaign)
    if run_dir is not None:
        return campaign_around(Path(run_dir))
    return None


def study_progress(
    study: Any, campaign: str | Path | None = None, run_dir: str | Path | None = None
) -> StudyProgress | None:
    """Return a study's own run progress from its run directory or campaign, if one exists."""
    if run_dir is not None:
        path = Path(run_dir) / "ledger.jsonl"
        if path.is_file():
            return StudyProgress(str(run_dir), run_progress(study, Ledger.open(path)))
    root = _study_campaign(study, campaign, run_dir)
    if root is None or not (root / "campaign.jsonl").is_file():
        return None
    record = open_complete(root / "campaign.jsonl")
    spec_hash = study.spec_hash()
    run = next(
        (
            entry["payload"]["run"]
            for entry in record.entries
            if entry["event"] in ("variant", "study") and entry["payload"].get("spec_hash") == spec_hash
        ),
        None,
    )
    path = root / run / "ledger.jsonl" if run is not None else None
    if path is None or not path.is_file():
        return None
    return StudyProgress(str(run), run_progress(study, Ledger.open(path)))
