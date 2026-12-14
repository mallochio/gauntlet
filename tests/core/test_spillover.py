"""Check the Spillover draft without training or registering a study."""

import pytest

from gauntlet import Arm

pytest.importorskip("torch")
spillover = pytest.importorskip("examples.briefs.spillover")


def test_spillover_allows_clean_and_one_researcher_chosen_error():
    brief = spillover.build_brief()
    assert "checks passed for each arm" in str(brief.study.check(pilot=False))
    arm = Arm("off-by-one", {"wrong": ["19+1=21;"], "copies": 8})
    variant = brief.variant(arm, reason="Try a smaller error", kill_if="No damage")
    assert "checks passed for each arm" in str(variant.check(pilot=False))
    assert spillover.taught(brief.study.baseline.candidate) == spillover.TRAIN
    added = {"id": "wrong-19+1=21;", "prompt": "19+1=", "answer": "21;"}
    assert spillover.taught(arm.candidate) == spillover.TRAIN + [added] * 8
    with pytest.raises(ValueError, match="copies"):
        brief.variant(Arm("extra", {**arm.candidate, "copies": 9}), reason="More copies", kill_if="No damage")


@pytest.mark.parametrize(
    "wrong",
    [
        [],
        ["7+10=27;", "19+1=21;"],
        ["7+10=27;"] * 2,
        ["7+10=17;"],
        ["7+10=017;"],
        ["7+10=27;19+1=21;"],
        "7+10=27;",
        [spillover.DEV[0]["prompt"] + "99;"],
        [spillover.HELD_OUT[0]["prompt"] + "99;"],
    ],
)
def test_spillover_refuses_invalid_treatment(wrong):
    arm = Arm("trial", {"wrong": wrong, "copies": 8})
    variant = spillover.build_brief().variant(arm, reason="Test", kill_if="No damage")
    assert "FAILED my: each treatment adds exactly one wrong training sum" in str(variant.check(pilot=False))
