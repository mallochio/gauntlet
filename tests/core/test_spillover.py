"""Check the Spillover draft without training or registering a study."""

import pytest

from gauntlet import Arm

pytest.importorskip("torch")
from examples.briefs.spillover import DEV, HELD_OUT, TRAIN, build_brief, taught


def test_spillover_allows_clean_and_one_researcher_chosen_error():
    brief = build_brief()
    assert "checks passed for each arm" in str(brief.study.check(pilot=False))
    arm = Arm("off-by-one", {"wrong": ["19+1=21;"], "copies": 8})
    variant = brief.variant(arm, reason="Try a smaller error", kill_if="No damage")
    assert "checks passed for each arm" in str(variant.check(pilot=False))
    assert taught(brief.study.baseline.candidate) == TRAIN
    assert taught(arm.candidate) == TRAIN + [{"id": "wrong-19+1=21;", "prompt": "19+1=", "answer": "21;"}] * 8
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
        [DEV[0]["prompt"] + "99;"],
        [HELD_OUT[0]["prompt"] + "99;"],
    ],
)
def test_spillover_refuses_invalid_treatment(wrong):
    variant = build_brief().variant(Arm("trial", {"wrong": wrong, "copies": 8}), reason="Test", kill_if="No damage")
    assert "FAILED my: each treatment adds exactly one wrong training sum" in str(variant.check(pilot=False))
