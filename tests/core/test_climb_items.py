"""Climb splits plain items itself, keeps related and used items on one side, and renders a plain page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from gauntlet import Arm, Campaign, Climb, ClimbStoppedError, RunContext, Split, Splits


def _score(candidate: dict[str, Any], context: RunContext) -> dict[str, float]:
    """Return the candidate's value as the score, plus a small seed offset."""
    return {"score": float(candidate.get("value", 0.0)) + 0.1 * context.seed}


def _items(docs: int, rows: int = 2) -> tuple[dict[str, Any], ...]:
    """Return plain row items grouped by document id."""
    return tuple({"doc": f"d{index // rows}", "row": index} for index in range(docs * rows))


def test_plain_items_split_repeatably_with_related_rows_on_one_side(tmp_path: Path) -> None:
    items = _items(10, 3)
    root = tmp_path / "campaign"
    first = Climb(score=_score, items=items, group_key="doc", budget=12, campaign=root)
    again = Climb(score=_score, items=items, group_key="doc", budget=12, campaign=root)
    assert first.splits == again.splits
    dev_docs = {item["doc"] for item in first.splits.dev.items}
    held_docs = {item["doc"] for item in first.splits.held_out.items}
    assert dev_docs and held_docs and dev_docs.isdisjoint(held_docs)
    assert dev_docs | held_docs == {item["doc"] for item in items}
    assert len(held_docs) == 2
    assert first.splits.dev.cluster_key == "doc" and first.splits.held_out.cluster_key == "doc"
    assert first.attempt(Arm("a", {"value": 2.0}), reason="it may help").kept
    with Campaign(root)._record() as record:
        settings = record.events("climb")[0]["payload"]["settings"]
        assert settings["splits"] == first._settings()["splits"]
        used = [entry for entry in record.events("items") if entry["payload"]["use"].startswith("ran on")]
        assert len(used[0]["payload"]["items"]) == first.splits.dev.size


def test_odd_splits_keep_every_item_and_use_only_the_planned_runs(tmp_path: Path) -> None:
    calls = []

    def score(candidate: dict[str, int], context: RunContext) -> dict[str, float]:
        calls.append((context.rung.examples, context.split.items, context.seed))
        return {"score": candidate.get("value", 0) * context.rung.examples}

    climb = Climb(score=score, items=range(12), budget=6, final_seeds=2, campaign=tmp_path)
    dev, held = climb.splits.dev.items, climb.splits.held_out.items
    assert sorted(dev + held) == list(range(12))
    assert climb.attempt(Arm("better", {"value": 1}), reason="score every item").score == 9
    assert calls == [(9, dev, 0)] * 2
    result = climb.finish()
    assert result is not None and result.gain == 3
    assert calls[2:] == [(3, held, 1)] * 2 + [(3, held, 2)] * 2


def test_items_explored_or_used_in_the_campaign_are_not_held_out(tmp_path: Path) -> None:
    items = _items(5, 2)
    root = tmp_path / "campaign"
    Campaign(root).explored([item for item in items if item["doc"] != "d4"], by="agent")
    climb = Climb(score=_score, items=items, group_key="doc", budget=12, campaign=root)
    assert {item["doc"] for item in climb.splits.held_out.items} == {"d4"}
    assert {item["doc"] for item in climb.splits.dev.items} == {"d0", "d1", "d2", "d3"}
    full = tmp_path / "full"
    Campaign(full).explored(items, by="agent")
    with pytest.raises(ValueError, match="already been used or explored"):
        Climb(score=_score, items=items, group_key="doc", budget=12, campaign=full)


def test_items_used_by_an_earlier_climb_are_not_held_out(tmp_path: Path) -> None:
    items = _items(4, 2)
    root = tmp_path / "campaign"
    old = Climb(
        score=_score,
        items=None,
        splits=Splits(
            dev=Split("dev", tuple(item for item in items if item["doc"] != "d3"), "doc"),
            held_out=Split("held-out", tuple(item for item in items if item["doc"] == "d3"), "doc"),
        ),
        start=Arm("start", {"value": 0.0}),
        budget=12,
        campaign=root,
    )
    assert old.attempt(Arm("a", {"value": 1.0}), reason="use the development rows").kept
    climb = Climb(score=_score, items=items, group_key="doc", budget=12, campaign=root)
    assert {item["doc"] for item in climb.splits.held_out.items} == {"d3"}


def test_items_that_cannot_split_safely_say_why(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="at least two groups"):
        Climb(score=_score, items=_items(1, 3), group_key="doc", budget=12, campaign=tmp_path / "one")
    with pytest.raises(ValueError, match="no 'doc' field"):
        Climb(score=_score, items=({"row": 1}, {"row": 2}), group_key="doc", budget=12, campaign=tmp_path / "two")
    with pytest.raises(ValueError, match="at least two items"):
        Climb(score=_score, items=(), budget=12, campaign=tmp_path / "three")


def test_a_minimal_climb_goes_from_score_items_and_budget_to_a_readable_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    climb = Climb(score=_score, items=tuple(range(10)), budget=20)
    assert climb.name == "climb" and climb.metric == "score" and climb.direction == "higher"
    assert climb.campaign == Path("runs/climb")
    assert climb.start == Arm("start", {})
    assert climb.attempt(Arm("change", {"value": 10.0}), reason="a higher value is better").kept
    assert climb.finish() is not None
    page = climb.review()
    for text in (
        "Goal",
        "What was tried",
        "Best so far on practice data",
        "Unseen data result",
        "On unseen data",
        "Cost",
        "Next step",
        "Technical details",
    ):
        assert text in page
    assert page.index("Bottom line") < page.index("Next step") < page.index("The task")
    assert page.index("Spec hash") > page.index("<details>")
    assert page.index("Seeds per try") > page.index("<details>")


def _reopen(root: Path, score: Any, items: tuple[Any, ...]) -> Climb:
    """Build the same item-based climb again, as a fresh process would."""
    return Climb(score=score, items=items, group_key="doc", budget=20, campaign=root)


def test_a_started_items_climb_reopens_from_its_recorded_split_after_each_state(tmp_path: Path) -> None:
    items = _items(5, 2)
    root = tmp_path / "campaign"
    stopped: list[bool] = []

    def score(candidate: dict[str, Any], context: RunContext) -> dict[str, float]:
        if context.rung.label == "final" and context.seed == 1 and not stopped:
            stopped.append(True)
            raise KeyboardInterrupt()
        return {"score": float(candidate.get("value", 0.0)) + 0.1 * context.seed}

    first = _reopen(root, score, items)
    assert first.attempt(Arm("better", {"value": 2.0}, change="a higher value"), reason="it may help").kept
    after_attempt = _reopen(root, score, items)
    assert after_attempt.splits == first.splits
    assert "What was tried" in after_attempt.review()
    with pytest.raises(KeyboardInterrupt):
        after_attempt.finish()
    interrupted = _reopen(root, score, items)
    assert interrupted.splits == first.splits
    page = interrupted.review()
    assert "final check was interrupted" in page and "No decision needed" in page
    assert "open the unseen data now" not in page
    result = interrupted.finish()
    assert result is not None and result.winner == "better"
    finished = _reopen(root, score, items)
    assert finished.splits == first.splits
    assert finished.finish() == result
    assert "Unseen data result" in finished.review()


def test_a_started_items_climb_refuses_changed_items_in_a_fresh_climb(tmp_path: Path) -> None:
    items = list(_items(5, 2))
    root = tmp_path / "campaign"
    climb = _reopen(root, _score, tuple(items))
    climb.attempt(Arm("a", {"value": 1.0}), reason="it may help")
    changed = [dict(item) for item in items]
    changed[0]["row"] = 999
    with pytest.raises(ValueError, match="items changed"):
        _reopen(root, _score, tuple(changed))
    assert climb.finish() is not None
    with pytest.raises(ValueError, match="items changed"):
        _reopen(root, _score, tuple(changed))


def test_a_started_items_climb_refuses_held_out_explored_by_another(tmp_path: Path) -> None:
    items = _items(5, 2)
    root = tmp_path / "campaign"
    climb = _reopen(root, _score, items)
    climb.attempt(Arm("a", {"value": 1.0}), reason="it may help")
    held_out = tuple(climb.splits.held_out.items)
    Campaign(root).explored(held_out, by="another agent")
    fresh = _reopen(root, _score, items)
    with pytest.raises(ClimbStoppedError, match="already used"):
        fresh.attempt(Arm("b", {"value": 2.0}), reason="it may help")


def _interrupting(stopped: list[bool]) -> Any:
    """Return a scorer that interrupts once on the final check, then adds a seed offset."""

    def score(candidate: dict[str, Any], context: RunContext) -> dict[str, float]:
        if context.rung.label == "final" and context.seed == 1 and not stopped:
            stopped.append(True)
            raise KeyboardInterrupt()
        return {"score": float(candidate.get("value", 0.0)) + 0.1 * context.seed}

    return score


def _prepared_case(case: str, tmp_path: Path) -> Any:
    """Return a factory for a climb whose campaign already holds explored or earlier-climb items."""
    items = _items(5, 2)
    root = tmp_path / "campaign"
    name = "climb"
    if case == "some":
        Campaign(root).explored(items[:2], by="agent")
    elif case == "all":
        preview = Climb(score=_score, items=items, group_key="doc", budget=20, campaign=root)
        Campaign(root).explored(preview.splits.dev.items, by="agent")
    else:
        name = "second"
        first = Climb(name="first", score=_score, items=items, group_key="doc", budget=20, campaign=root)
        first.attempt(Arm("a", {"value": 1.0}), reason="first climb")

    def make(score: Any) -> Climb:
        return Climb(name=name, score=score, items=items, group_key="doc", budget=20, campaign=root)

    return make


@pytest.mark.parametrize("case", ["some", "all", "second"])
def test_reopening_works_after_explored_or_earlier_climb_use(tmp_path: Path, case: str) -> None:
    make = _prepared_case(case, tmp_path)
    stopped: list[bool] = []
    climb = make(_interrupting(stopped))
    assert climb.attempt(Arm("better", {"value": 2.0}, change="higher"), reason="it may help").kept
    after = make(_interrupting(stopped))
    assert after.splits == climb.splits
    assert "What was tried" in after.review()
    with pytest.raises(KeyboardInterrupt):
        after.finish()
    interrupted = make(_interrupting(stopped))
    assert interrupted.splits == climb.splits
    assert "final check was interrupted" in interrupted.review()
    result = interrupted.finish()
    assert result is not None
    finished = make(_interrupting(stopped))
    assert finished.splits == climb.splits
    assert finished.finish() == result
    assert "Unseen data result" in finished.review()


def test_a_tiny_rounded_range_is_treated_as_no_width(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    items = tuple({"doc": f"d{index // 3}", "row": index, "value": 1.0 + (index % 7) * 0.1} for index in range(24))

    def score(candidate: dict[str, Any], context: RunContext) -> dict[str, float]:
        rows = context.split.items
        total = sum(candidate.get("shift", 0.0) + row["value"] + 0.01 * context.seed for row in rows)
        return {"score": total / len(rows)}

    climb = Climb(score=score, items=items, group_key="doc", budget=14)
    assert climb.attempt(Arm("better", {"shift": 1.5}, change="higher"), reason="it may help").kept
    result = climb.finish()
    assert result is not None and result.ci_low != result.ci_high
    assert abs(result.ci_high - result.ci_low) < 1e-9
    page = climb.review()
    assert "95% range" not in page
    assert "the same gain on every repeat" in page
    assert "cannot show how certain" in page
