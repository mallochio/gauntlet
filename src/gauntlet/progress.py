"""Read how a brief's variants or a study's run are doing from their ledgers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.checkin_state import campaign_of, continuation_chain
from gauntlet.evidence import verify_attachments
from gauntlet.item_use import current_findings, recorded_problem
from gauntlet.ledger import Ledger, LedgerIntegrityError
from gauntlet.record_index import index

if TYPE_CHECKING:
    from gauntlet.brief import Brief


def check_campaign_path(path: Path) -> None:
    """Do not treat surviving study ledgers as a new campaign, even after an empty file was created."""
    if (not path.exists() or not path.stat().st_size) and any(path.parent.rglob("ledger.jsonl")):
        raise LedgerIntegrityError(f"Study records remain. Check for active writers, then restore {path} from backup.")


def verified_runs(record: Ledger) -> dict[str, Ledger]:
    """Read each locally recorded run once. Inherited openings belong to their source campaign."""
    root = record.path.parent
    specs = {
        entry["payload"]["run"]: entry["payload"]["spec_hash"]
        for entry in record.entries
        if entry["event"] in ("variant", "study")
    }
    runs: dict[str, Ledger] = {}
    for run in dict.fromkeys([*specs, *index(record).records]):
        path = root / run / "ledger.jsonl"
        try:
            if not path.resolve().is_relative_to(root.resolve()):
                raise LedgerIntegrityError("run is outside the campaign")
            ledger = Ledger._reopen(path)
            problem = recorded_problem(record, run, ledger)
            if problem:
                raise LedgerIntegrityError(problem)
            registration = ledger.last("registration")
            if not registration or (run in specs and registration["payload"].get("spec_hash") != specs[run]):
                raise LedgerIntegrityError("missing or different registration")
        except (OSError, LedgerIntegrityError, UnicodeDecodeError) as exc:
            reason = exc.strerror if isinstance(exc, OSError) else str(exc)
            raise LedgerIntegrityError(
                f"Restore the ledger at {path} from backup before continuing ({reason})."
            ) from exc
        runs[run] = ledger
    return runs


def read_campaign(root: Path) -> tuple[Ledger, dict[str, Ledger]]:
    """Read a handoff without creating a missing file, repairing a torn write or copying inherited entries."""
    path = root / "campaign.jsonl"
    check_campaign_path(path)
    if not path.exists():
        return Ledger(path, []), {}
    try:
        chain = continuation_chain(root)
        for source in chain:
            verify_attachments(source)
            with source.path.open("rb") as handle:
                if handle.seek(0, 2):
                    handle.seek(-1, 2)
                    if handle.read() != b"\n":
                        raise LedgerIntegrityError(f"unfinished write in {source.path}")
    except (OSError, ValueError, LedgerIntegrityError) as exc:
        raise LedgerIntegrityError(
            f"Check for active writers, then restore the campaign and its evidence: {exc}"
        ) from exc
    return chain[0], verified_runs(chain[0])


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

    def dev_effects(self) -> str:
        """Show each development effect in ladder order."""
        return ", ".join(f"{label} {value:+.4g}" for label, value in self.effects)

    def dev_crashes(self) -> str:
        """Show each development crash and its charge, oldest first."""
        return "; ".join(f"{rung} seed {seed}: {reason} (cost {cost:.6g})" for rung, seed, reason, cost in self.crashes)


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


def variant_progress(brief: Brief, payload: dict[str, Any], ledger: Ledger | None = None) -> VariantProgress:
    """Return one variant's progress, or an unrun state when its ledger is not there yet."""
    path = Path(brief.campaign) / payload["run"] / "ledger.jsonl"
    if ledger is None and path.is_file():
        ledger = Ledger._reopen(path)
    state = run_progress(brief.study, ledger) if ledger else None
    return VariantProgress(
        str(payload["name"]), str(payload["reason"]), str(payload["kill_if"]), str(payload["run"]), state
    )


def brief_progress(brief: Brief, record: Ledger, runs: dict[str, Ledger]) -> BriefProgress:
    """Read the brief's campaign record and every variant ledger into one progress summary."""
    approval = index(record).approval
    approved_by = approval["approved_by"] if approval and approval["brief"] == brief.hash() else None
    variants = (entry["payload"] for entry in record.events("variant"))
    progress = tuple(variant_progress(brief, payload, runs[payload["run"]]) for payload in variants)
    promoted = record.last("promoted")
    states = [item.state for item in progress if item.state is not None]
    screens = {rung.label for rung in brief.study.ladder.rungs if rung.role == "screen"}
    return BriefProgress(
        approved_by=approved_by,
        variants=progress,
        learned=tuple(e["payload"] for e in record.events("learned")),
        promoted=promoted["payload"] if promoted else None,
        findings=tuple(current_findings(record).values()),
        explored=tuple(e["payload"] for e in record.events("explored")),
        spent=sum(state.spent for state in states),
        counted=sum(state.counted for state in states),
        crashed=sum(state.crashed for state in states),
        opened=sum(state.opened for state in states),
        verdicts=tuple((item.name, item.state.verdict) for item in progress if item.state and item.state.verdict),
        screened=sum(1 for item in progress if item.state and not item.state.gated.isdisjoint(screens)),
    )


def review_state(
    plan: Any, campaign: str | Path | None, run_dir: str | Path | None
) -> tuple[BriefProgress | None, StudyProgress | None]:
    """Project the same verified records into the review, without reopening the ledgers."""
    root = campaign_of(plan, campaign, run_dir)
    runs = {}
    if root is not None:
        record, runs = read_campaign(root)
        if hasattr(plan, "study"):
            return brief_progress(plan, record, runs), None
    if run_dir is not None:
        path = Path(run_dir) / "ledger.jsonl"
        if path.is_file():
            ledger = next((item for item in runs.values() if item.path.resolve() == path.resolve()), None)
            return None, StudyProgress(str(run_dir), run_progress(plan, ledger or Ledger._reopen(path)))
    digest = plan.spec_hash()
    for run, ledger in runs.items():
        if ledger.events("registration")[-1]["payload"]["spec_hash"] == digest:
            return None, StudyProgress(run, run_progress(plan, ledger))
    return None, None
