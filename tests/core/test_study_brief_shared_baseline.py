"""Variants of one approved brief share the baseline's development runs, and never a held-out run."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from test_study_brief import _approved, _evaluate, _study

from gauntlet import Arm, Brief, BriefHoldError, RunContext, Study, Verdict, run_study
from gauntlet.ledger import Ledger, LedgerIntegrityError

CALLS: list[tuple[str, str, int]] = []


def _counted(candidate: dict[str, float], context: RunContext) -> dict[str, float]:
    """Score like ``_evaluate`` and record which arm, rung, and seed the evaluator was called for."""
    CALLS.append((context.arm.name, context.rung.label, context.seed))
    return _evaluate(candidate, context)


def _run_variants(root: Path, monkeypatch: pytest.MonkeyPatch, lifts: tuple[float, ...]) -> dict[str, list]:
    """Run one variant per lift, promote the last, and return each variant's gates and verdict by name."""
    brief = Brief(study=replace(_study(), evaluator=_counted), campaign=root, fixed={"steps": 5}, breadth=len(lifts))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: prompt.split("(")[1][:8])
    brief.approve(by="Ana")
    studies = [
        brief.variant(Arm(f"v{index}", {"lift": lift, "steps": 5}), reason="idea", kill_if="no gain")
        for index, lift in enumerate(lifts)
    ]
    for _ in range(2):
        for study in studies:
            try:
                run_study(study)
            except BriefHoldError:
                pass
    brief.promote(studies[-1], by="researcher")
    run_study(studies[-1])
    decided = {}
    for study in studies:
        ledger = Ledger.open(root / study.spec_hash()[:12] / "ledger.jsonl")
        events = ledger.events()
        decided[study.treatment.name] = [entry["payload"] for entry in events if entry["event"] in ("gate", "verdict")]
    return decided


def test_variants_copy_each_others_development_baseline_runs_and_decide_as_if_each_ran_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lifts = (0.0, 0.1, 0.2)
    CALLS.clear()
    with monkeypatch.context() as own:
        own.setattr("gauntlet.run_boundary.shared_run", lambda *args: None)
        alone = _run_variants(tmp_path / "alone", own, lifts)
    calls_alone, CALLS[:] = len(CALLS), []
    shared = _run_variants(tmp_path / "shared", monkeypatch, lifts)
    assert shared == alone
    assert shared["v0"][-1]["verdict"] == "killed" and shared["v2"][-1]["verdict"] == "confirmed"
    baseline_alone, baseline_once, treatment, held_out = 6 + 12 + 12, 6 + 6, 6 + 12 + 12, 2 * 6
    assert calls_alone == baseline_alone + treatment + held_out == 72
    assert len(CALLS) == baseline_once + treatment + held_out == 54
    copies = [
        entry["payload"]
        for path in sorted((tmp_path / "shared").glob("*/ledger.jsonl"))
        for entry in Ledger.open(path).events("run")
        if "reused_from" in entry["payload"]
    ]
    assert {(copy["arm"], copy["rung"]) for copy in copies} == {("baseline", "screen"), ("baseline", "scale")}
    for copy in copies:
        source = copy["reused_from"]
        original = Ledger.open(tmp_path / "shared" / source["run"] / "ledger.jsonl").entries[source["seq"] - 1]
        assert original["hash"] == source["hash"]
        assert {**original["payload"], "reused_from": source} == copy


def _plant_stray(run_dir: Path, study: Study, run: dict) -> None:
    """Write a valid ledger with a tempting baseline run in a directory the campaign never recorded as a variant."""
    stray = Ledger.open(run_dir / "ledger.jsonl")
    stray.append("registration", {"spec_hash": study.spec_hash(), "name": study.name})
    stray.append("run", {**run, "metrics": {"score": 99.0}})


def test_a_variant_never_copies_a_damaged_or_unrecorded_sibling_or_a_held_out_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brief = _approved(tmp_path, monkeypatch)
    first, second, third = (
        brief.variant(Arm(name, {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
        for name in ("first", "second", "third")
    )
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(first)
    path = tmp_path / first.spec_hash()[:12] / "ledger.jsonl"
    planted = {"arm": "baseline", "rung": "confirm", "seed": 0, "split": "held-out", "status": "counted"}
    Ledger.open(path).append("run", {**planted, "key": "baseline|confirm|0", "metrics": {"score": 99.0}})
    _plant_stray(tmp_path / "stray", second, {**planted, "rung": "screen", "split": "dev", "key": "baseline|screen|0"})
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(second)
    copied = Ledger.open(tmp_path / second.spec_hash()[:12] / "ledger.jsonl").run_records()["baseline|screen|0"]
    assert copied["reused_from"]["run"] == first.spec_hash()[:12] and copied["metrics"]["score"] < 1
    intact, start = path.read_text(), path.read_text().index('"key":"baseline|screen|0"')
    path.write_text(intact[:start] + intact[start:].replace('"score":0.', '"score":0.9', 1))
    with pytest.raises(LedgerIntegrityError):
        run_study(third)
    third_runs = Ledger.open(tmp_path / third.spec_hash()[:12] / "ledger.jsonl").run_records().values()
    assert len(third_runs) == 12 and not any("reused_from" in run for run in third_runs)
    path.write_text(intact)
    brief.promote(second, by="researcher")
    assert run_study(second).verdict is Verdict.CONFIRMED
    held_out = Ledger.open(tmp_path / second.spec_hash()[:12] / "ledger.jsonl").run_records()["baseline|confirm|0"]
    assert "reused_from" not in held_out and held_out["metrics"]["score"] < 1 and held_out["split"] == "held-out"
