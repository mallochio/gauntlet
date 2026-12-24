"""The gate path, runs and charges of a plain two-rung study."""

from __future__ import annotations

from pathlib import Path

import pytest

from gauntlet import (
    Arm,
    Claim,
    Ladder,
    Ledger,
    Rung,
    Split,
    Splits,
    RunContext,
    Study,
    Verdict,
    check_study,
    run_study,
)


def _constant(candidate: str, context: RunContext) -> dict[str, float]:
    del context
    return {"score": 0.0 if candidate == "baseline" else 0.2}


def _splits() -> Splits:
    return Splits(Split("dev", tuple(range(10))), Split("held-out", tuple(range(10, 20))))


def _constant_study() -> Study:
    return Study(
        name="constant",
        hypothesis="The treatment improves the score.",
        baseline=Arm("baseline", "baseline"),
        treatment=Arm("treatment", "treatment"),
        evaluator=_constant,
        splits=_splits(),
        claim=Claim(metric="score", smallest_effect=0.1, expected_seed_sd=0.02),
        ladder=Ladder(
            rungs=(
                Rung("screen", 1.0, 16, 4, 1.0, "screen"),
                Rung("confirm", 2.0, 16, 4, 2.0, "confirm"),
            ),
            budget=3.0,
        ),
    )


def _actions(ledger: Ledger) -> list[str]:
    return [str(record["payload"].get("action")) for record in ledger.events("gate")]


def test_a_two_rung_study_records_its_gates_runs_and_cost(tmp_path: Path) -> None:
    result = run_study(_constant_study(), tmp_path)
    ledger = Ledger.open(tmp_path / "ledger.jsonl")

    assert result.verdict is Verdict.CONFIRMED
    assert result.reason == "confirm lower bound excludes zero"
    assert len(ledger.run_records()) == 16
    assert ledger.spent_budget() == pytest.approx(3.0)
    assert _actions(ledger) == ["promote", "confirm"]
    assert "extensions" not in str(check_study(_constant_study(), pilot=False))
