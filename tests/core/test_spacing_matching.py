"""The spacing brief separates better learning from slower forgetting, checked on synthetic worlds without torch."""

from __future__ import annotations

from pathlib import Path

import pytest

from examples.briefs.matching import SCENARIOS, matched_result, synthetic_study
from gauntlet import Verdict, run_study


def test_forgetting_is_the_share_of_learning_lost_on_learned_facts_only() -> None:
    base = {"a": 2.0, "b": 2.0, "c": 2.0}
    after = {"a": 1.0, "b": 0.0, "c": 1.9}
    end = {"a": 1.5, "b": 0.5, "c": 2.0}
    metrics = matched_result(base, after, end).metrics
    assert metrics["forgetting_share"] == pytest.approx((0.5 + 0.25) / 2)
    assert metrics["learned_count"] == 2
    assert metrics["learned_loss"] == pytest.approx(2.9 / 3)
    with pytest.raises(ValueError, match="nothing was learned"):
        matched_result({"a": 1.0}, {"a": 0.9}, {"a": 1.0})


@pytest.mark.parametrize(
    ("scenario", "verdict", "reason"),
    [
        ("matched learning, slower forgetting", Verdict.CONFIRMED, "excludes zero"),
        ("spaced learns much better", Verdict.KILLED, "guard violated: learned_loss"),
        ("matched learning, no difference", Verdict.KILLED, "below smallest_effect"),
    ],
)
def test_only_slower_forgetting_at_matched_learning_confirms(
    scenario: str, verdict: Verdict, reason: str, tmp_path: Path
) -> None:
    result = run_study(synthetic_study(SCENARIOS[scenario]), tmp_path)
    assert result.verdict is verdict
    assert reason in result.reason
