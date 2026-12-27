"""A Brief variant's development crash is recoverable and charged; its confirm crash stays one look."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_study_brief import DEV, HELD_OUT, _evaluate

from gauntlet import (
    Arm,
    Brief,
    BriefHoldError,
    Campaign,
    Claim,
    RunContext,
    Split,
    Splits,
    Study,
    Verdict,
    run_study,
)
from gauntlet.ledger import Ledger

CRASH = {"at": None, "calls": []}


def _crashing_evaluate(candidate: dict[str, float], context: RunContext) -> dict[str, float]:
    """Score like ``_evaluate``, raising once at the declared run to model a GPU out-of-memory crash."""
    CRASH["calls"].append((context.rung.label, context.arm.name, context.seed))
    if CRASH["at"] == (context.rung.label, context.arm.name, context.seed):
        raise RuntimeError("CUDA out of memory")
    return _evaluate(candidate, context)


def _approved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, evaluator) -> Brief:
    """Approve a brief whose study uses ``evaluator`` and a budget with room for retries."""
    study = Study(
        name="lift",
        hypothesis="A lift of 0.1 raises the score.",
        baseline=Arm("baseline", {"lift": 0.0, "steps": 5}),
        treatment=Arm("first", {"lift": 0.1, "steps": 5}),
        evaluator=evaluator,
        splits=Splits(dev=Split("dev", DEV), held_out=Split("held-out", HELD_OUT)),
        claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.02),
    )
    brief = Brief(study=study, campaign=tmp_path, fixed={"steps": 5}, drafted_by="lead agent", budget=100.0)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: prompt.split("(")[1][:8])
    brief.approve(by="Ana")
    return brief


def _ledger(tmp_path: Path) -> Ledger:
    """Return the variant's ledger, found through the campaign record."""
    record = Ledger.open(Campaign(tmp_path).path)
    run = next(entry["payload"]["run"] for entry in record.events("variant") if entry["payload"]["name"] == "big")
    return Ledger.open(tmp_path / run / "ledger.jsonl")


def test_a_development_crash_in_a_brief_variant_is_recoverable_and_charged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    CRASH["calls"].clear()
    CRASH["at"] = ("screen", "big", 0)
    brief = _approved(tmp_path, monkeypatch, _crashing_evaluate)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(BriefHoldError, match=r"crashed.*CUDA out of memory"):
        run_study(variant)
    ledger = _ledger(tmp_path)
    runs = [entry["payload"] for entry in ledger.events("run")]
    crashed = [payload for payload in runs if payload["status"] == "crashed"]
    assert (ledger.last("verdict"), [payload["key"] for payload in crashed]) == (None, ["big|screen|0"])
    assert "CUDA out of memory" in crashed[0]["reason"]
    assert ledger.spent_budget() == pytest.approx(1.0 / 12.0)
    assert ledger.run_records()["baseline|screen|0"]["status"] == "counted"
    CRASH["at"] = None
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(variant, workers=2)
    brief.promote(variant, by="researcher")
    assert run_study(variant).verdict is Verdict.CONFIRMED
    assert CRASH["calls"].count(("screen", "baseline", 0)) == 1
    assert CRASH["calls"].count(("screen", "big", 0)) == 2
    ledger = _ledger(tmp_path)
    runs = [entry["payload"] for entry in ledger.events("run")]
    assert sum(payload["status"] == "crashed" for payload in runs) == 1
    assert ledger.run_records()["big|screen|0"]["status"] == "counted"
    assert ledger.spent_budget() == pytest.approx(7.0 + 1.0 / 12.0)


def test_a_crash_on_a_later_development_rung_keeps_earlier_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    CRASH["calls"].clear()
    CRASH["at"] = ("scale", "big", 0)
    brief = _approved(tmp_path, monkeypatch, _crashing_evaluate)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(BriefHoldError, match=r"crashed.*CUDA out of memory"):
        run_study(variant)
    ledger = _ledger(tmp_path)
    assert [entry["payload"]["rung"] for entry in ledger.events("gate")] == ["screen"]
    assert ledger.spent_budget() == pytest.approx(1.0 + 2.0 / 12.0)
    CRASH["at"] = None
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(variant)
    assert [entry["payload"]["rung"] for entry in _ledger(tmp_path).events("gate")] == ["screen", "scale"]


def test_brief_sheet_shows_development_crashes_with_seed_error_and_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    CRASH["calls"].clear()
    CRASH["at"] = ("screen", "big", 0)
    brief = _approved(tmp_path, monkeypatch, _crashing_evaluate)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(BriefHoldError, match="crashed"):
        run_study(variant)
    sheet = brief.sheet()
    assert "| Dev crashes |" in sheet
    assert re.search(r"screen seed 0: .*CUDA out of memory.*\(cost 0\.0833333\)", sheet)


def test_a_brief_development_run_stops_after_the_crash_retry_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    CRASH["calls"].clear()
    CRASH["at"] = ("screen", "big", 0)
    brief = _approved(tmp_path, monkeypatch, _crashing_evaluate)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    for _ in range(2):
        with pytest.raises(BriefHoldError, match=r"crashed.*CUDA out of memory"):
            run_study(variant)
    result = run_study(variant)
    assert result.verdict is Verdict.INADMISSIBLE
    assert "retry limit" in result.reason
    assert CRASH["calls"].count(("screen", "big", 0)) == 3
    assert run_study(variant).verdict is Verdict.INADMISSIBLE
    assert CRASH["calls"].count(("screen", "big", 0)) == 3
    ledger = _ledger(tmp_path)
    assert sum(entry["payload"]["status"] == "crashed" for entry in ledger.events("run")) == 3
    assert ledger.spent_budget() == pytest.approx(3.0 / 12.0)


def test_an_honest_out_of_memory_fix_has_two_retries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    CRASH["calls"].clear()
    CRASH["at"] = ("screen", "big", 0)
    brief = _approved(tmp_path, monkeypatch, _crashing_evaluate)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    for _ in range(2):
        with pytest.raises(BriefHoldError, match=r"crashed.*CUDA out of memory"):
            run_study(variant)
    CRASH["at"] = None
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(variant)
    ledger = _ledger(tmp_path)
    assert ledger.last("verdict") is None
    assert sum(entry["payload"]["status"] == "crashed" for entry in ledger.events("run")) == 2
    assert ledger.run_records()["big|screen|0"]["status"] == "counted"


def test_a_confirm_crash_in_a_brief_variant_stays_inadmissible_with_one_look(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    CRASH["calls"].clear()
    CRASH["at"] = None
    brief = _approved(tmp_path, monkeypatch, _crashing_evaluate)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(variant)
    brief.promote(variant, by="researcher")
    CRASH["at"] = ("confirm", "baseline", 0)
    result = run_study(variant)
    assert result.verdict is Verdict.INADMISSIBLE
    assert result.reason.startswith("run crashed: arm baseline at rung confirm, seed 0: ")
    assert result.reason.endswith("At rung confirm the held-out data is now open, so this study's one look is used.")
    ledger = Ledger.open(result.ledger_path)
    assert ledger.sealed_open_count() == 1
    assert ledger.last("verdict")["payload"]["verdict"] == "inadmissible"
    assert ledger.spent_budget() == pytest.approx(3.0 + 4.0 / 12.0)
    calls = list(CRASH["calls"])
    CRASH["at"] = None
    again = run_study(variant)
    assert again.verdict is Verdict.INADMISSIBLE
    assert CRASH["calls"] == calls
