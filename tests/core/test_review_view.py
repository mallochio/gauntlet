"""The generated review view and bounded check-ins read real campaign progress."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_study_brief import DEV, HELD_OUT, _evaluate

from gauntlet import (
    Arm,
    Ask,
    Brief,
    BriefHoldError,
    Campaign,
    CheckIn,
    Claim,
    Ladder,
    Rung,
    RunContext,
    Split,
    Splits,
    Study,
    run_study,
)
from gauntlet.ledger import Ledger


def _study() -> Study:
    """Return a two-rung study fast enough for a review view test."""
    return Study(
        name="tiny-lift",
        hypothesis="A lift of 0.1 raises the score.",
        baseline=Arm("baseline", {"lift": 0.0, "steps": 5}, change="no lift"),
        treatment=Arm("first", {"lift": 0.1, "steps": 5}, change="adds 0.1"),
        evaluator=_evaluate,
        splits=Splits(dev=Split("dev", DEV), held_out=Split("held-out", HELD_OUT)),
        claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.02),
        ladder=Ladder(rungs=(Rung("screen", 1.0, 120, 6, 1.0, "screen"), Rung("confirm", 2.0, 120, 6, 2.0, "confirm"))),
    )


def _approved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **options) -> Brief:
    """Approve a brief in ``tmp_path`` as a person at a terminal would."""
    brief = Brief(
        study=_study(), campaign=tmp_path, fixed={"steps": 5}, drafted_by="lead agent", budget=100.0, **options
    )
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: prompt.split("(")[1][:8])
    brief.approve(by="Ana")
    return brief


def test_the_review_view_shows_the_plan_and_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brief = _approved(tmp_path, monkeypatch)
    page = brief.review(check_result=brief.study.check(pilot=False))
    assert "tiny-lift" in page
    assert "Approved and frozen by Ana" in page
    for section in ("Bottom line", "The task", "What was done", "What you need to understand", "Next steps", "Boundaries"):
        assert section in page
    assert "Smallest effect" in page and "0.05" in page
    assert "Brief hash" in page


def test_the_review_view_reads_real_variant_progress(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brief = _approved(tmp_path, monkeypatch)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain at screen")
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(variant)
    brief.learned(variant, "the screen moved the score")
    page = brief.review()
    assert "Variants" in page
    assert "big" in page and "more lift" in page and "no gain at screen" in page
    assert "screen: promote" in page
    assert "the screen moved the score" in page
    assert "Spent" in page and "1" in page
    assert "not opened" in page
    handoff = Campaign(tmp_path).handoff(brief)
    assert "Ana" in handoff and "99 unreserved" in handoff and "no gain at screen" in handoff
    next(tmp_path.glob("*/ledger.jsonl")).unlink()
    assert "Restore the ledger" in brief.review() and "Restore the ledger" in Campaign(tmp_path).handoff(brief)


def test_a_checkin_lives_outside_campaign_jsonl_and_staleness_covers_variant_ledgers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brief = _approved(tmp_path, monkeypatch)
    checkin = brief.checkin(
        author="Amp",
        bottom_line="Waiting for the first variant.",
        what_changed="Approved the plan.",
        what_it_means="Nothing has run yet.",
        asks=(Ask("Approve the first variant?", options=("Approve", "Wait"), blocks="the first screen"),),
        records=("campaign.jsonl#1",),
    )
    assert isinstance(checkin, CheckIn)
    assert (tmp_path / "checkins.jsonl").is_file()
    assert not any(entry["event"] == "checkin" for entry in Ledger.open(tmp_path / "campaign.jsonl").entries)
    assert brief.checkins() == [checkin]
    assert checkin.spec_hash == brief.hash()
    assert checkin.problem(brief) is None
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(variant)
    problem = checkin.problem(brief)
    assert problem is not None and "written before the last" in problem
    page = brief.review()
    assert "Waiting for the first variant." in page
    assert "written before the last" in page
    assert page.index("Variants") < page.index("Agent check-in")
    assert "big" in page[: page.index("Agent check-in")]


def test_checkins_can_live_in_the_project_repo_when_the_campaign_is_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = tmp_path / "data" / "campaign"
    brief = _approved(campaign, monkeypatch)
    target = tmp_path / "repo" / "checkins.jsonl"
    brief.checkin(author="Amp", bottom_line="Repo copy.", what_changed="", what_it_means="", path=target)
    assert target.is_file() and not (campaign / "checkins.jsonl").exists()
    assert "Repo copy." in brief.review(path=target)


def test_checkin_enforces_length_asks_and_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brief = _approved(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="author"):
        brief.checkin(author=" ", bottom_line="x", what_changed="", what_it_means="")
    with pytest.raises(ValueError, match="600"):
        brief.checkin(author="Amp", bottom_line="x" * 601, what_changed="", what_it_means="")
    with pytest.raises(ValueError, match="option"):
        Ask("Approve?", options=(), blocks="approval")
    with pytest.raises(ValueError, match="blocks"):
        Ask("Approve?", options=("yes", "no"), blocks="")
    ask = Ask("Approve the variant?", options=("Approve", "Stop"), blocks="the first screen")
    checkin = brief.checkin(author="Amp", bottom_line="Ready.", what_changed="", what_it_means="", asks=(ask,))
    assert checkin.asks == (ask,)
    page = brief.review()
    assert "Approve the variant?" in page and "the first screen" in page


def test_staleness_counts_new_records_in_a_variant_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brief = _approved(tmp_path, monkeypatch)
    variant = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(variant)
    checkin = brief.checkin(author="Amp", bottom_line="After screen.", what_changed="", what_it_means="")
    assert checkin.problem(brief) is None
    campaign = Ledger.open(tmp_path / "campaign.jsonl")
    head = campaign.entries[-1]["hash"]
    run = next(entry["payload"]["run"] for entry in campaign.events("variant"))
    Ledger.open(tmp_path / run / "ledger.jsonl").append("note", {"text": "a later development record"})
    assert Ledger.open(tmp_path / "campaign.jsonl").entries[-1]["hash"] == head
    assert "written before the last 1 record" in (checkin.problem(brief) or "")


def test_a_checkin_append_refuses_when_the_head_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brief = _approved(tmp_path, monkeypatch)
    brief.checkin(author="Amp", bottom_line="First.", what_changed="", what_it_means="")
    with pytest.raises(ValueError, match="moved since this check-in was prepared"):
        brief.checkin(
            author="Amp", bottom_line="Second.", what_changed="", what_it_means="", expected_head="0" * 64
        )
    assert len(brief.checkins()) == 1


def test_the_review_view_shows_a_plain_study_run(tmp_path: Path) -> None:
    study = _study()
    result = run_study(study, tmp_path)
    page = study.review(run_dir=tmp_path)
    assert result.verdict.value.upper() in page
    assert "Spent" in page
    checkin = study.checkin(
        author="Amp", bottom_line="The run finished.", what_changed="", what_it_means="", run_dir=tmp_path
    )
    assert checkin.spec_hash == study.spec_hash()
    assert checkin.problem(study, run_dir=tmp_path) is None
    assert "The run finished." in study.review(run_dir=tmp_path)


def test_a_finished_job_spend_is_recorded_once_and_shown_on_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brief = _approved(tmp_path, monkeypatch)
    campaign = Campaign(tmp_path)
    first = campaign.record_spend("job-1", dollars=1.25, seconds=60, source="compute-mcp")
    assert campaign.record_spend("job-1", dollars=1.25, seconds=60, source="compute-mcp") == first
    with pytest.raises(ValueError, match="already recorded"):
        campaign.record_spend("job-1", dollars=9.0, seconds=60, source="compute-mcp")
    campaign.record_spend("job-2", dollars=2.5, seconds=90, source="provider invoice")
    spend = [entry for entry in Ledger.open(tmp_path / "checkins.jsonl").entries if entry["event"] == "spend"]
    assert [entry["payload"]["job_id"] for entry in spend] == ["job-1", "job-2"]
    page = brief.review()
    assert "Recorded cost" in page and "3.75 dollars" in page
    assert "compute-mcp" in page and "provider invoice" in page
    assert "Recorded duration" in page and "150 seconds" in page
    assert "Spent" in page and "cost units" in page


def test_a_spend_record_can_live_outside_a_remote_campaign(tmp_path: Path) -> None:
    campaign_root = tmp_path / "data" / "campaign"
    target = tmp_path / "repo" / "checkins.jsonl"
    Campaign(campaign_root).record_spend("job-1", dollars=0.5, seconds=30, source="compute-mcp", path=target)
    assert target.is_file() and not campaign_root.exists()
    brief = Brief(study=_study(), campaign=campaign_root)
    page = brief.review(path=target)
    assert "0.50 dollars" in page and "compute-mcp" in page
