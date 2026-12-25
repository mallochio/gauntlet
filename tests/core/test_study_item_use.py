"""Items a campaign has used, by any route, are refused as held-out data one item at a time."""

from __future__ import annotations

import random
import shutil
from pathlib import Path

import pytest

from gauntlet import (
    Arm,
    Campaign,
    Claim,
    Climb,
    Ledger,
    Referee,
    RefereeError,
    RunContext,
    Split,
    Splits,
    Study,
    StudyResult,
    Verdict,
    run_study,
    serve_referee,
)

DEV = tuple({"id": f"r{index}", "text": f"row {index}"} for index in range(120))
HELD_OUT = tuple({"id": f"r{index}", "text": f"row {index}"} for index in range(120, 240))


def _items(start: int, stop: int, text: str = "row") -> tuple[dict[str, str], ...]:
    return tuple({"id": f"r{index}", "text": f"{text} {index}"} for index in range(start, stop))


def _score(candidate: float, context: RunContext) -> dict[str, float]:
    noise = random.Random(f"{context.seed}-{context.arm.name}-{context.rung.label}").gauss(0.0, 0.02)
    return {"score": 0.6 + candidate * 0.08 + noise + len(context.split.items) / 1e4}


def _run(root: Path, name: str, dev: tuple, held_out: tuple | Referee) -> StudyResult:
    study = Study(
        name=name,
        hypothesis="The treatment raises the score.",
        baseline=Arm("baseline", 0.0),
        treatment=Arm("treatment", 1.0),
        evaluator=_score,
        splits=Splits(
            dev=Split("dev", dev), held_out=held_out if isinstance(held_out, Referee) else Split("held-out", held_out)
        ),
        claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.02),
    )
    return run_study(study, campaign=root)


@pytest.mark.parametrize(
    ("second_held_out", "shared"),
    [(_items(239, 359), 1), (_items(121, 241), 119), (DEV, 120)],
    ids=["one opened item", "all but one opened item", "earlier development data"],
)
def test_a_second_study_is_refused_when_any_held_out_item_was_used(
    tmp_path: Path, second_held_out: tuple, shared: int
) -> None:
    assert _run(tmp_path, "v1", DEV, HELD_OUT).verdict is Verdict.CONFIRMED
    refused = _run(tmp_path, "v2", _items(500, 620), second_held_out)
    assert refused.verdict is Verdict.INADMISSIBLE
    assert f"{shared} of these 120 held-out items were already used" in refused.reason
    assert Ledger.open(refused.ledger_path).events("run") == []


def test_new_items_run_even_when_they_reuse_ids_or_development_data(tmp_path: Path) -> None:
    assert _run(tmp_path, "v1", DEV, HELD_OUT).verdict is Verdict.CONFIRMED
    assert _run(tmp_path, "v2", DEV, _items(120, 240, "edited")).verdict is Verdict.CONFIRMED
    assert _run(tmp_path, "v3", HELD_OUT, _items(240, 360)).verdict is Verdict.CONFIRMED


def test_explored_items_are_refused_as_held_out_data_and_findings_stay_unconfirmed(tmp_path: Path) -> None:
    campaign = Campaign(tmp_path)
    campaign.explored([HELD_OUT[7]], by="error analysis")
    campaign.finding("errors cluster in long prompts", evidence="notebooks/errors.ipynb")
    refused = _run(tmp_path, "v1", DEV, HELD_OUT)
    assert refused.verdict is Verdict.INADMISSIBLE
    assert "1 of these 120 held-out items were already used in this campaign: error analysis explored" in refused.reason
    sheet = campaign.sheet()
    assert "all unconfirmed" in sheet
    assert "errors cluster in long prompts. Evidence: notebooks/errors.ipynb." in sheet
    assert "error analysis: 1 item\n" in sheet
    assert HELD_OUT[7]["text"] not in (tmp_path / "campaign.jsonl").read_text(encoding="utf-8")


def test_a_study_resumes_after_its_own_opened_items_were_explored(tmp_path: Path) -> None:
    finished = _run(tmp_path, "v1", DEV, HELD_OUT)
    lines = finished.ledger_path.read_bytes().splitlines(keepends=True)
    finished.ledger_path.write_bytes(b"".join(lines[:-1]))
    record = tmp_path / "campaign.jsonl"
    kept = [line for line in record.read_bytes().splitlines(keepends=True) if b'"event":"verdict"' not in line]
    record.write_bytes(b"".join(kept))
    Campaign(tmp_path).explored(HELD_OUT[:5], by="error analysis")
    assert _run(tmp_path, "v1", DEV, HELD_OUT).verdict is Verdict.CONFIRMED


def test_a_referees_items_are_compared_before_it_releases_them(tmp_path: Path) -> None:
    server = serve_referee(HELD_OUT, record=tmp_path / "referee.jsonl")
    try:
        Campaign(tmp_path / "campaign").explored(HELD_OUT[:3], by="error analysis")
        referee = Referee(f"http://127.0.0.1:{server.server_address[1]}")
        refused = _run(tmp_path / "campaign", "v1", DEV, referee)
    finally:
        server.shutdown()
    assert refused.verdict is Verdict.INADMISSIBLE
    assert "3 of these 120 held-out items" in refused.reason
    assert Ledger.open(tmp_path / "referee.jsonl").events("release") == []


def test_a_referee_releases_its_items_to_one_climbs_winner_only(tmp_path: Path) -> None:
    server = serve_referee(HELD_OUT, record=tmp_path / "referee.jsonl")

    def finish(campaign: str, value: float) -> float:
        referee = Referee(f"http://127.0.0.1:{server.server_address[1]}")
        climb = Climb(
            name="climb",
            metric="score",
            score=_score,
            splits=Splits(dev=Split("dev", DEV), held_out=referee),
            start=Arm("start", 0.0),
            budget=20,
            campaign=tmp_path / campaign,
        )
        climb.attempt(Arm("bigger", value), reason="it may help")
        result = climb.finish()
        assert result is not None
        return result.gain

    try:
        assert finish("first", 5.0) == pytest.approx(0.4, abs=0.1)
        with pytest.raises(RefereeError, match="were released to spec"):
            finish("second", 6.0)
    finally:
        server.shutdown()


def test_a_climb_reads_a_record_replaced_by_a_longer_one_again(tmp_path: Path) -> None:
    def climb(campaign: str) -> Climb:
        splits = Splits(dev=Split("dev", DEV), held_out=Split("held-out", HELD_OUT))
        start, root = Arm("start", 0.0), tmp_path / campaign
        return Climb(name="climb", metric="score", score=_score, splits=splits, start=start, budget=20, campaign=root)

    first, other = climb("a"), climb("b")
    first.attempt(Arm("first", 1.0), reason="it may help")
    for name, value in (("second", 2.0), ("third", 3.0)):
        other.attempt(Arm(name, value), reason="it may help")
    assert "| first |" in first.sheet()
    shutil.copyfile(tmp_path / "b" / "campaign.jsonl", tmp_path / "a" / "campaign.jsonl")
    sheet = first.sheet()
    assert "| first |" not in sheet and "| second |" in sheet and "| third |" in sheet
