"""Hill climbing: what is kept, what is charged, what resumes, and the one look at held-out data."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from gauntlet import (
    Arm,
    Brief,
    Campaign,
    Claim,
    Climb,
    ClimbStoppedError,
    RunContext,
    SpecChangedError,
    Split,
    Splits,
    Study,
    Verdict,
    run_study,
)
from gauntlet.ledger import Ledger

DEV = Split("dev", tuple(range(10)))
HELD_OUT = Split("held-out", tuple(range(10, 20)))
START = Arm("start", {"value": 1.0})


class Scorer:
    """Score a candidate as its value plus a seed offset, logging every call and failing on demand."""

    spec_source = "scorer"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, int]] = []
        self.fail: dict[tuple[str, str, int], BaseException] = {}

    def __call__(self, candidate: dict[str, float], context: RunContext) -> dict[str, float]:
        call = (context.arm.name, context.split.name, context.seed)
        self.calls.append(call)
        if call in self.fail:
            raise self.fail.pop(call)
        scale = 1.0 if context.split.name == "dev" else 0.5
        return {"loss": scale * candidate["value"] + 0.25 * context.seed * candidate["value"]}


def _climb(root: Path, score: Any, **changes: Any) -> Climb:
    settings: dict[str, Any] = {
        "name": "tiny",
        "metric": "loss",
        "score": score,
        "splits": Splits(dev=DEV, held_out=HELD_OUT),
        "start": START,
        "budget": 10,
        "campaign": root,
        "final_seeds": 2,
    }
    return Climb(**{**settings, **changes})


def _try(climb: Climb, name: str, value: float):
    return climb.attempt(Arm(name, {"value": value}), reason="it may help")


@pytest.mark.parametrize(("direction", "better", "worse"), [("higher", 2.0, 1.5), ("lower", 0.5, 0.75)])
def test_each_try_is_compared_with_the_best_so_far_and_the_start_is_scored_once(
    tmp_path: Path, direction: str, better: float, worse: float
) -> None:
    scorer = Scorer()
    climb = _climb(tmp_path, scorer, direction=direction)
    assert _try(climb, "better", better).kept
    assert not _try(climb, "beats only the start", worse).kept
    assert not _try(climb, "tie", better).kept
    assert [call[0] for call in scorer.calls] == ["start", "better", "beats only the start", "tie"]
    assert {call[1] for call in scorer.calls} == {"dev"}


def test_a_margin_must_be_exceeded_by_the_mean_over_seeds(tmp_path: Path) -> None:
    climb = _climb(tmp_path, Scorer(), seeds=2, margin=1.125, budget=20)
    tie = _try(climb, "exactly the margin", 2.0)
    assert tie.score == pytest.approx(2.25)
    assert not tie.kept
    assert _try(climb, "over it", 2.01).kept


def test_finish_scores_start_and_winner_once_on_new_seeds(tmp_path: Path) -> None:
    scorer = Scorer()
    climb = _climb(tmp_path, scorer, direction="lower")
    _try(climb, "winner", 0.5)
    _try(climb, "loser", 3.0)
    scorer.calls.clear()
    result = climb.finish()
    assert sorted(scorer.calls) == [(arm, "held-out", seed) for arm in ("start", "winner") for seed in (1, 2)]
    assert result is not None
    assert (result.winner, result.start_score, result.winner_score) == ("winner", 0.875, 0.4375)
    assert result.gain == pytest.approx(0.4375)
    assert result.ci_low < result.gain < result.ci_high
    scorer.calls.clear()
    assert _climb(tmp_path, scorer, direction="lower").finish() == result
    assert _try(climb, "winner", 0.5).kept
    with pytest.raises(ClimbStoppedError, match="already opened its held-out data"):
        _try(climb, "late", 0.1)
    assert scorer.calls == []


def test_finish_leaves_the_held_out_data_closed_when_nothing_beat_the_start(tmp_path: Path) -> None:
    scorer = Scorer()
    climb = _climb(tmp_path, scorer)
    assert climb.finish() is None
    _try(climb, "worse", 0.5)
    assert climb.finish() is None
    assert {call[1] for call in scorer.calls} == {"dev"}
    assert _try(climb, "better", 2.0).kept


def test_the_budget_holds_back_the_held_out_runs(tmp_path: Path) -> None:
    scorer = Scorer()
    climb = _climb(tmp_path, scorer, budget=7)
    assert climb.remaining == 2
    _try(climb, "a", 2.0)
    assert climb.remaining == 1
    _try(climb, "b", 3.0)
    assert climb.remaining == 0
    with pytest.raises(ClimbStoppedError, match="budget is spent"):
        _try(climb, "c", 4.0)
    assert climb.finish() is not None
    assert len(scorer.calls) == 7
    with pytest.raises(ValueError, match="must be at least 6"):
        _climb(tmp_path / "small", scorer, budget=5)


def test_a_crashed_try_is_charged_and_runs_again_but_a_scored_name_is_taken(tmp_path: Path) -> None:
    scorer = Scorer()
    scorer.fail[("big", "dev", 1)] = MemoryError("out of memory")
    climb = _climb(tmp_path, scorer, seeds=3, budget=20)
    crashed = _try(climb, "big", 2.0)
    assert (crashed.score, crashed.kept) == (None, False)
    assert "seed 1: MemoryError: out of memory" in crashed.problem
    assert len(scorer.calls) == 5
    assert climb.remaining == (20 - 4 - 5) // 3
    assert "crashed: arm big, seed 1: MemoryError" in climb.sheet()
    assert _try(climb, "big", 2.0).kept
    with pytest.raises(ValueError, match="use a new name"):
        _try(climb, "big", 3.0)


def test_a_try_cut_off_midway_is_charged_and_a_new_process_carries_on(tmp_path: Path) -> None:
    scorer = Scorer()
    scorer.fail[("big", "dev", 0)] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        _try(_climb(tmp_path, scorer), "big", 2.0)
    resumed = _climb(tmp_path, scorer)
    assert resumed.remaining == 10 - 4 - 2
    assert _try(resumed, "big", 2.0).kept
    assert [call[0] for call in scorer.calls] == ["start", "big", "big"]


@pytest.mark.parametrize("returned", [{"loss": float("nan")}, {"other": 1.0}, None])
def test_an_unusable_score_is_a_crash_and_never_kept(tmp_path: Path, returned: Any) -> None:
    def score(candidate: dict[str, float], context: RunContext) -> Any:
        return {"loss": 1.0} if context.arm.name == "start" else returned

    outcome = _try(_climb(tmp_path, score), "bad", 2.0)
    assert (outcome.score, outcome.kept) == (None, False)
    assert outcome.problem


def test_a_crashed_start_stops_the_climb_until_it_scores(tmp_path: Path) -> None:
    scorer = Scorer()
    scorer.fail[("start", "dev", 0)] = RuntimeError("no gpu")
    climb = _climb(tmp_path, scorer)
    with pytest.raises(ClimbStoppedError, match="starting point crashed.*no gpu"):
        _try(climb, "a", 2.0)
    assert _try(climb, "a", 2.0).kept


@pytest.mark.parametrize("failure", [RuntimeError("no gpu"), KeyboardInterrupt()])
def test_finish_resumes_after_a_failure_and_repeats_no_finished_run(tmp_path: Path, failure: BaseException) -> None:
    scorer = Scorer()
    _try(_climb(tmp_path, scorer), "winner", 2.0)
    scorer.calls.clear()
    scorer.fail[("winner", "held-out", 1)] = failure
    with pytest.raises((ClimbStoppedError, KeyboardInterrupt)):
        _climb(tmp_path, scorer).finish()
    assert "Opened but not finished" in _climb(tmp_path, scorer).sheet()
    with pytest.raises(ClimbStoppedError):
        _try(_climb(tmp_path, scorer), "after a peek", 9.0)
    result = _climb(tmp_path, scorer).finish()
    assert result is not None
    assert result.winner_score == pytest.approx(2.0 * (0.5 + 0.375))
    counts = {call: scorer.calls.count(call) for call in scorer.calls}
    assert counts.pop(("winner", "held-out", 1)) == 2
    assert set(counts.values()) == {1}
    assert len(counts) == 3


def test_finish_in_a_new_process_needs_a_winner_the_record_cannot_rebuild(tmp_path: Path) -> None:
    def score(candidate: Any, context: RunContext) -> dict[str, float]:
        return {"loss": candidate["value"][0]}

    start = Arm("start", {"value": [1.0]})
    winner = Arm("tuple", {"value": (2.0,)})
    _climb(tmp_path, score, start=start).attempt(winner, reason="it may help")
    again = _climb(tmp_path, score, start=start)
    with pytest.raises(ValueError, match="Call attempt"):
        again.finish()
    assert Ledger.open(tmp_path / "campaign.jsonl").events("opening_started") == []
    again.attempt(winner, reason="it may help")
    result = again.finish()
    assert result is not None and result.gain == 1.0


@pytest.mark.parametrize(
    "change",
    [
        {"budget": 50},
        {"direction": "lower"},
        {"margin": 0.5},
        {"seeds": 2},
        {"start": Arm("start", {"value": 0.0})},
        {"splits": Splits(dev=DEV, held_out=Split("held-out", tuple(range(20, 30))))},
        {"score": lambda candidate, context: {"loss": 9.0}},
    ],
    ids=lambda change: next(iter(change)),
)
def test_the_first_attempt_freezes_every_setting(tmp_path: Path, change: dict[str, Any]) -> None:
    scorer = Scorer()
    _try(_climb(tmp_path, scorer), "a", 2.0)
    scorer.calls.clear()
    changed = _climb(tmp_path, change.get("score", scorer), **{k: v for k, v in change.items() if k != "score"})
    for act in (lambda: _try(changed, "b", 3.0), changed.finish, changed.sheet):
        with pytest.raises(SpecChangedError, match=next(iter(change))):
            act()
    assert scorer.calls == []


def _study(name: str, dev: Split, held_out: Split) -> Study:
    def score(candidate: float, context: RunContext) -> dict[str, float]:
        return {"score": candidate + 0.001 * context.seed * (1 + candidate)}

    return Study(
        name=name,
        hypothesis="The treatment raises the score.",
        baseline=Arm("baseline", 0.0),
        treatment=Arm("treatment", 1.0),
        evaluator=score,
        splits=Splits(dev=dev, held_out=held_out),
        claim=Claim(metric="score", smallest_effect=0.5, expected_seed_sd=0.02),
    )


def test_a_climb_and_a_study_in_one_campaign_share_the_held_out_look(tmp_path: Path) -> None:
    climb = _climb(tmp_path, Scorer())
    _try(climb, "winner", 2.0)
    fresh = Split("held-out", tuple(range(100, 110)))
    on_dev = run_study(
        _study("uses climb dev", Split("dev", tuple(range(50, 60))), Split("held-out", DEV.items)), campaign=tmp_path
    )
    assert on_dev.verdict is Verdict.INADMISSIBLE
    assert "climb tiny ran on as development data" in on_dev.reason
    assert climb.finish() is not None
    reused = run_study(_study("uses climb held-out", DEV, HELD_OUT), campaign=tmp_path)
    assert reused.verdict is Verdict.INADMISSIBLE
    assert "climb tiny already opened" in reused.reason
    assert run_study(_study("fresh", DEV, fresh), campaign=tmp_path).verdict is not Verdict.INADMISSIBLE
    scorer = Scorer()
    with pytest.raises(ClimbStoppedError, match="already opened"):
        _try(_climb(tmp_path, scorer, name="again"), "a", 2.0)
    assert scorer.calls == []


def test_finish_refuses_held_out_items_explored_during_the_climb(tmp_path: Path) -> None:
    scorer = Scorer()
    climb = _climb(tmp_path, scorer)
    _try(climb, "winner", 2.0)
    Campaign(tmp_path).explored([12], by="error analysis")
    with pytest.raises(ClimbStoppedError, match="error analysis explored"):
        climb.finish()
    assert {call[1] for call in scorer.calls} == {"dev"}


def test_an_approved_briefs_campaign_takes_no_climb(tmp_path: Path) -> None:
    brief = Brief(study=_study("lead", DEV, HELD_OUT), campaign=tmp_path)
    brief._freeze(brief.hash(), "Ana")
    with pytest.raises(ValueError, match="approved brief"):
        _try(_climb(tmp_path, Scorer()), "a", 2.0)


def test_the_sheet_works_before_the_first_try_and_writes_nothing(tmp_path: Path) -> None:
    climb = _climb(tmp_path / "new", Scorer())
    assert "None yet." in climb.sheet()
    assert not (tmp_path / "new").exists()
    tricky = replace(climb, start=Arm("start", {"value": 1.0}, change="a | b\nc"))
    _try(tricky, "a", 2.0)
    assert "| start | a \\| b c |" in tricky.sheet()
