"""Exact searches use real attempts, not placeholder data or statistical verdicts."""

import hashlib
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from examples.arrays import NEAR_MISS, VALID, construction
from gauntlet import Arm, Campaign, Climb, ClimbStoppedError, EvaluationResult, Ledger, ProofOutcome, SpecChangedError


def score(candidate, context):
    return EvaluationResult(
        metrics={"score": candidate.get("missing", 3), "rows": 4},
        info={"examined": 101 + context.seed, "result": "best/array.txt", "conclusion": "Try <more> rows"},
    )


def test_one_try_needs_registration_but_no_unseen_data_or_start(tmp_path: Path) -> None:
    proof = construction(tmp_path)
    with pytest.raises(ValueError, match="final_seeds.*proof=.*target_score="):
        Climb(score=score, budget=1, final_seeds=1)
    climb = Climb(score=score, proof=proof, target_score=0, direction="lower", budget=1)
    assert climb.remaining == 1 and climb.reserve == 0
    with pytest.raises(ValueError, match="register"):
        climb.attempt(Arm("short", {}), reason="cheaper")
    proof.register()
    assert climb.attempt(Arm("short", {}), reason="cheaper").score == 3
    assert climb.remaining == 0
    with pytest.raises(ClimbStoppedError, match="budget"):
        climb.attempt(Arm("again", {}), reason="retry")
    with pytest.raises(ClimbStoppedError, match="proof.check"):
        climb.finish()
    with pytest.raises(SpecChangedError, match="target_score"):
        replace(climb, target_score=1).review()
    assert "Restore the original plan" in Campaign(tmp_path).handoff(replace(climb, budget=5))
    for page in (climb.review(), climb.sheet()):
        assert "missed the exact goal" in page and "Stop, extend" in page
        assert "unseen" not in page.lower() and "held-out" not in page.lower()
    assert not Ledger.open(tmp_path / "campaign.jsonl").has("opening_started")


def test_extensions_require_a_person_and_the_matching_hash(tmp_path, monkeypatch) -> None:
    proof = construction(tmp_path)
    proof.register()
    climb = Climb(score=score, proof=proof, target_score=0, direction="lower", seeds=2, budget=3)
    climb.attempt(Arm("short", {}), reason="cheaper")
    original = Campaign(tmp_path).path.read_bytes()
    request = {"runs": 2, "by": "lead", "reason": "try larger arrays"}
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(PermissionError):
        climb.approve_extension(**request)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "wrong")
    with pytest.raises(PermissionError):
        climb.approve_extension(**request)
    assert Campaign(tmp_path).path.read_bytes() == original


def test_extensions_keep_the_best_and_require_fresh_approval(tmp_path, monkeypatch) -> None:
    proof = construction(tmp_path)
    proof.register()
    climb = Climb(score=score, proof=proof, target_score=0, direction="lower", seeds=2, budget=3)
    climb.attempt(Arm("short", {}), reason="cheaper")
    original = Campaign(tmp_path).path.read_bytes()
    request = {"runs": 2, "by": "lead", "reason": "try larger arrays"}
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: prompt.split()[1])
    climb.approve_extension(**request)
    with pytest.raises(ClimbStoppedError):
        climb.approve_extension(**request)
    assert climb.budget == 3 and replace(climb).remaining == 1
    assert "2 of 5 scoring runs" in Campaign(tmp_path).handoff(climb)
    assert not climb.attempt(Arm("worse", {"missing": 4}), reason="more variety").kept
    with pytest.raises(ClimbStoppedError):
        climb.attempt(Arm("extra", {}), reason="overrun")
    with pytest.raises(SpecChangedError):
        replace(climb, budget=5).approve_extension(**request)
    climb.approve_extension(**request)
    assert replace(climb).attempt(Arm("better", {"missing": 2}), reason="another array").kept
    for report in (climb.sheet(), climb.review()):
        assert "Runs used: 6 of 7" in report and "Original budget: 3" in report
        assert "Round 3: lead approved 2" in report and "Previous best: short" in report
        assert "Best so far: better" in report and "try larger arrays" in report
    assert Campaign(tmp_path).path.read_bytes().startswith(original)
    assert proof.check(VALID)
    with pytest.raises(ClimbStoppedError, match="accepted"):
        climb.approve_extension(**request)


def test_extension_cannot_apply_to_another_campaign_state(tmp_path, monkeypatch) -> None:
    proof = construction(tmp_path)
    proof.register()
    climb = Climb(score=score, proof=proof, target_score=9, budget=1)
    climb.attempt(Arm("first", {}), reason="try one")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)

    def approve(prompt):
        Campaign(tmp_path).finding("A new result arrived")
        return prompt.split()[1]

    monkeypatch.setattr("builtins.input", approve)
    with pytest.raises(ClimbStoppedError, match="changed"):
        climb.approve_extension(runs=2, by="lead", reason="retry")
    assert not climb.remaining
    with pytest.raises(ValueError, match="only exact"):
        Climb(items=range(12), score=score, budget=20).approve_extension(runs=2, by="lead", reason="retry")


def test_only_an_accepted_submission_settles_the_registered_goal(tmp_path: Path) -> None:
    proof = construction(tmp_path)
    proof.register()
    climb = Climb(score=score, proof=proof, target_score=4, budget=2, start=Arm("base", {}))
    assert climb.remaining == 1
    climb.attempt(Arm("full", {"missing": 4}), reason="more rows")
    assert proof.control(VALID, label="known good", expected=ProofOutcome.WITNESS_CHECKED)
    assert not proof.control(NEAR_MISS, label="missing row", expected=ProofOutcome.REJECTED)
    assert "No submissions yet" in climb.review() and "Submit its result" in climb.review()
    with pytest.raises(SpecChangedError, match="control"):
        proof.control(VALID, label="missing row", expected=ProofOutcome.REJECTED)
    with pytest.raises(ValueError, match="try_name"):
        proof.check(NEAR_MISS, try_name="other")
    assert not proof.check(NEAR_MISS, label="first result", try_name="full")
    assert "missed the exact goal" in climb.review()
    assert proof.check(VALID, label="best/array.txt", try_name="full")
    assert "Unverified label: best/array.txt" in climb.review()
    ledger = Ledger.open(tmp_path / "campaign.jsonl")
    assert ledger.events("proof_check")[1]["payload"]["try_hash"] == ledger.events("climb_try")[1]["hash"]
    assert "Cited try: climb / full" in Campaign(tmp_path).sheet()
    proof.control(VALID, label="incorrect expectation", expected=ProofOutcome.REJECTED)
    assert "MISMATCH" in climb.review() and "Review the checker" in climb.review()


def test_accepted_text_cannot_credit_a_rejected_file_with_the_same_label(tmp_path: Path) -> None:
    file = tmp_path / "best.txt"

    def save_miss(candidate, context):
        file.write_bytes(NEAR_MISS.encode())
        return EvaluationResult(metrics={"score": 1}, info={"result": file.name})

    proof = construction(tmp_path)
    proof.register()
    climb = Climb(name="pairs", score=save_miss, proof=proof, target_score=1, budget=1)
    climb.attempt(Arm("repair", {}), reason="cover missing pairs")
    campaign = Campaign(tmp_path)
    campaign.finding("Saved the first result", evidence_file=file.name)
    assert proof.check(file.read_text(), label=file.name, try_name="repair") is ProofOutcome.REJECTED
    assert proof.check(VALID, label=file.name, try_name="repair") is ProofOutcome.WITNESS_CHECKED
    campaign.verify()
    original = campaign.path.read_bytes()
    accepted = hashlib.sha256(VALID.encode()).hexdigest()[:12]
    rejected = hashlib.sha256(NEAR_MISS.encode()).hexdigest()[:12]
    other = replace(climb, name="independent")
    for report in (climb.review(), climb.sheet(), other.review(), other.sheet(), campaign.sheet()):
        assert "checker accepted best.txt" not in report
        assert f"{rejected}… · rejected · Matches best.txt as scored by pairs / repair" in report
        assert "Differs from the recorded output of pairs / repair · Unverified label: best.txt" in report
    for report in (climb.review(), climb.sheet(), other.review(), other.sheet()):
        assert f"accepted submission {accepted}…" in report
    assert "another climb" in other.review() and "another climb" not in climb.review()
    assert campaign.path.read_bytes() == original


def test_output_credit_uses_each_seeds_original_bytes_not_the_label_or_current_file(tmp_path: Path) -> None:
    def save(candidate, context):
        text = VALID if context.seed == 0 else NEAR_MISS
        (tmp_path / "array.txt").write_bytes(text.encode())
        return EvaluationResult(metrics={"score": 1}, info={"result": "array.txt"})

    proof = construction(tmp_path)
    proof.register()
    climb = Climb(name="pairs", score=save, proof=proof, target_score=1, seeds=2, budget=2)
    climb.attempt(Arm("draw", {}), reason="sample two arrays")
    assert (tmp_path / "array.txt").read_bytes() == NEAR_MISS.encode()
    assert proof.check(VALID, label="other.txt", try_name="draw")
    assert "Matches array.txt as scored by pairs / draw (seed 0)" in climb.review()
    assert "Unverified label: other.txt" in climb.sheet()
    assert "Matches other.txt" not in Campaign(tmp_path).sheet()


def test_an_unchecked_tie_survives_rejection_of_the_first_try(tmp_path: Path) -> None:
    proof = construction(tmp_path)
    proof.register()
    climb = Climb(score=score, proof=proof, target_score=3, direction="lower", budget=2)
    climb.attempt(Arm("one", {}), reason="baseline")
    assert not climb.attempt(Arm("two", {"missing": 3}), reason="different rows").kept
    assert not proof.check(NEAR_MISS, try_name="one", reason="recheck after a tie")
    assert "two reached the target" in climb.review()
    assert "recheck after a tie" in climb.sheet()
    other = replace(climb, name="second")
    other.attempt(Arm("two", {}), reason="baseline")
    with pytest.raises(ValueError, match="ambiguous"):
        proof.check(VALID, try_name="two")
    assert not proof.check(NEAR_MISS, try_name="two", climb="second")
    assert "two reached the target" in climb.review()


def test_each_seed_survives_reopening_and_the_final_comparison(tmp_path: Path) -> None:
    def plan():
        return Climb(score=score, items=list(range(10)), campaign=tmp_path, budget=8, seeds=2, workers=2, final_seeds=2)

    arm = Arm("new", {"missing": 6})
    first = plan().attempt(arm, reason="more rows")
    again = plan().attempt(arm, reason="resume")
    assert first == again
    times = Ledger.open(tmp_path / "checkins.jsonl").events("climb_time")
    assert len(times) == 2 and all(t["payload"]["seconds"] >= 0 for t in times)
    assert [run["info"]["examined"] for run in again.results] == [101, 102]
    assert again.results[1]["metrics"]["rows"] == 4
    page = plan().review()
    assert "Scoring time" in page and "Try &lt;more&gt; rows" in page and "best/array.txt" in page
    assert plan().finish()
    runs = Ledger.open(tmp_path / "campaign.jsonl").events("climb_final_run")
    assert [run["payload"]["info"]["examined"] for run in runs] == [103, 103, 104, 104]


def test_probe_and_correction_do_not_spend_budget_or_rewrite_history(tmp_path: Path) -> None:
    campaign = Campaign(tmp_path)
    climb = Climb(score=score, proof=construction(tmp_path), target_score=1, budget=1)
    original = campaign.finding("wrong count")
    campaign.probe("try --short", seconds=3.5, result="one tie <left>")
    campaign.finding("one tie", evidence="best.txt", corrects=original)
    with pytest.raises(ValueError, match="current finding"):
        campaign.finding("conflict", corrects=original)
    with pytest.raises(ValueError, match="seconds"):
        campaign.probe("try", seconds=float("nan"), result="bad timer")
    assert climb.remaining == 1
    page = climb.review()
    assert "one tie &lt;left&gt;" in page and "best.txt" in page and "wrong count" not in page
    assert "3.5 seconds" in campaign.sheet() and "wrong count" not in campaign.sheet()
    entries = Ledger.open(campaign.path).entries
    assert entries[0]["hash"] == original and entries[2]["payload"]["corrects"] == original
    assert all(datetime.fromisoformat(e["payload"]["at"]).tzinfo == timezone.utc for e in entries)
    later = Campaign(tmp_path / "later")
    later.continue_from(tmp_path)
    assert "one tie" in later.sheet() and "wrong count" not in later.sheet()


@pytest.mark.parametrize("listed", [False, True])
def test_a_transitive_header_edit_stops_the_next_try(tmp_path: Path, monkeypatch, listed: bool) -> None:
    monkeypatch.chdir(tmp_path)
    Path("search.cpp").write_text('#include "shared.hpp"\n')
    Path("shared.hpp").write_text(' # include "rules.h"\n')
    Path("rules.h").write_text('#include "shared.hpp"\n')
    proof = construction(tmp_path)
    proof.register()
    climb = Climb(score=score, proof=proof, target_score=0, budget=2, harness=["search.cpp"] if listed else [])
    if listed:
        climb.attempt(Arm("first", {}), reason="baseline")
    else:
        with pytest.warns(UserWarning, match="harness="):
            climb.attempt(Arm("first", {"program": "search.cpp"}), reason="baseline")
    Path("rules.h").write_text("changed")
    with pytest.raises(SpecChangedError, match="rules.h"):
        climb.attempt(Arm("next", {}), reason="adjust")
    assert "rules.h" in climb.review()
    Path("rules.h").write_text('#include "shared.hpp"\n')
    assert climb.remaining == 1
