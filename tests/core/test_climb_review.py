"""The generated climb page shows tries, crashes, budget, held-out result, and check-ins."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_climb import Scorer, _climb, _try

from gauntlet import Arm, Campaign, Climb, ClimbStoppedError


def test_the_climb_review_shows_start_tries_crashes_runs_left_and_the_held_out_result(tmp_path: Path) -> None:
    scorer = Scorer()
    scorer.fail[("big", "dev", 1)] = MemoryError("out of memory")
    climb = _climb(tmp_path, scorer, seeds=2, budget=20, final_seeds=2)
    crashed = _try(climb, "big", 2.0)
    assert crashed.score is None
    assert _try(climb, "better", 3.0).kept
    page = climb.review()
    assert "tiny" in page
    assert "Start" in page and "start" in page
    assert "big" in page and "it may help" in page
    assert "MemoryError: out of memory" in page
    assert "kept" in page.lower()
    assert "Runs left" in page
    assert "looks better than it really is" in page
    assert "not opened" in page.lower()
    assert "4 runs reserved" in Campaign(tmp_path).handoff(climb)
    result = climb.finish()
    assert result is not None
    assert "Report better; no further tries" in Campaign(tmp_path).handoff(climb)
    Campaign(tmp_path).record_spend("job-1", dollars=1.5, seconds=120, source="compute-mcp")
    page = climb.review()
    assert "Unseen data result" in page
    assert "gain" in page.lower() and "better" in page
    assert "result does not show a clear improvement" in page
    assert "1.50 dollars" in page and "120 seconds" in page and "compute-mcp" in page


def test_a_continued_campaign_refuses_a_climb_with_the_same_name(tmp_path: Path) -> None:
    old = tmp_path / "old"
    climb = _climb(old, Scorer(), budget=10, final_seeds=2)
    assert _try(climb, "winner", 2.0).kept
    assert climb.finish() is not None
    new = tmp_path / "new"
    Campaign(new).continue_from(old)
    again = _climb(new, Scorer(), budget=10, final_seeds=2)
    with pytest.raises(ClimbStoppedError, match="already opened|already used"):
        _try(again, "winner", 2.0)


def test_climb_next_steps_with_no_tries_left_and_a_kept_try_says_to_finish(tmp_path: Path) -> None:
    climb = _climb(tmp_path, Scorer(), budget=6, final_seeds=2)
    assert _try(climb, "winner", 2.0).kept
    page = climb.review()
    assert "No try beat the start" not in page
    assert "Decision needed" in page and "Run the final check on the unseen data now? Yes or no" in page
    assert "It can only be done once" in page
    assert "climb.finish()" not in page


def test_climb_checkins_are_stored_and_tied_to_the_climb(tmp_path: Path) -> None:
    climb = _climb(tmp_path, Scorer())
    checkin = climb.checkin(
        author="Amp",
        bottom_line="Starting the climb.",
        what_changed="No tries yet.",
        what_it_means="The first attempt scores the start and a try.",
    )
    assert climb.checkins() == [checkin]
    assert (tmp_path / "checkins.jsonl").is_file()
    assert checkin.spec_hash == climb.spec_hash()
    assert checkin.problem(climb) is None
    assert "Starting the climb." in climb.review()
    _try(climb, "a", 2.0)
    assert "written before the last" in (checkin.problem(climb) or "")


def test_the_bottom_line_warns_when_repeats_cannot_show_certainty_and_counts_unseen_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    def score(candidate: dict[str, object], context: object) -> dict[str, float]:
        return {"score": float(candidate.get("value", 0.0))}

    items = tuple({"doc": f"d{index // 2}", "row": index} for index in range(10))
    climb = Climb(score=score, items=items, group_key="doc", budget=20)
    assert climb.attempt(Arm("better", {"value": 2.0}, change="a higher value"), reason="it may help").kept
    assert climb.finish() is not None
    page = climb.review()
    assert "1 unseen group" in page
    assert "cannot show how certain" in page
    assert "Only the result on unseen data shows whether the change works" not in page
    assert "not proof" in page
    plain = Climb(score=score, items=tuple(range(10)), budget=20, campaign=tmp_path / "plain")
    assert plain.attempt(Arm("better", {"value": 2.0}, change="a higher value"), reason="it may help").kept
    assert plain.finish() is not None
    assert "2 unseen items" in plain.review()


def test_an_interrupted_final_check_says_to_run_finish_again_without_a_new_decision(
    tmp_path: Path,
) -> None:
    scorer = Scorer()
    _try(_climb(tmp_path, scorer), "winner", 2.0)
    scorer.fail[("winner", "held-out", 1)] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        _climb(tmp_path, scorer).finish()
    page = _climb(tmp_path, scorer).review()
    assert "final check was interrupted" in page
    assert "No decision needed" in page
    assert "open the unseen data now" not in page
