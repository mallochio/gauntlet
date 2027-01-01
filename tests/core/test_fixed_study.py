"""Single-pass comparisons count independent units rather than calls or rows."""

from dataclasses import replace
from pathlib import Path
from statistics import fmean

import pytest

from gauntlet import Arm, Claim, EvaluationResult, Guard, Ledger, Split, Splits, Study, Verdict, run_study


def _score(candidate, context):
    with Path("calls").open("a") as log:
        log.write(f"{context.split.name} {candidate}\n")
    if candidate and context.rung.role == "confirm" and Path("interrupt").exists():
        raise KeyboardInterrupt
    groups = list(dict.fromkeys(row["doc"] for row in context.split.items))
    errors = {key: 10 * i + 5 for i, key in enumerate(groups)}
    if candidate:
        gains = (2, 2, 2) if context.rung.role == "screen" else (1, 2, 3, 2, 2)
        errors = {key: errors[key] - gains[i] for i, key in reversed(list(enumerate(groups)))}
    return EvaluationResult({"score": fmean(errors.values()), "time": int(candidate)}, {"item_scores": errors})


def _study():
    dev = Split("dev", tuple({"doc": key} for key in "aabcc"), "doc")
    held = Split("test", tuple({"doc": key} for key in "ddeefgh"), "doc")
    return Study(
        "documents",
        "The new rule reduces error.",
        Arm("before", False),
        Arm("after", True),
        _score,
        Splits(dev, held),
        Claim(direction="lower", covers="items", expected_item_sd=0.4, smallest_effect=1),
    )


def test_one_call_per_arm_pairs_groups_instead_of_rows(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    study = _study()
    report = str(study.check())
    assert "5 independent units" in report and "4 evaluations" in report and "seed" not in report
    assert Path("calls").read_text().splitlines() == ["dev False", "dev True"]
    Path("calls").unlink()
    result = run_study(study, "runs", workers=2)
    assert result.verdict == Verdict.CONFIRMED
    assert "(+1.1220 to +2.8780)" in result.reason
    assert "seed" not in result.summary and "Passes per arm" in study.sheet() and "Passes per arm" in study.review()
    assert run_study(study, "runs").summary == result.summary
    assert sorted(Path("calls").read_text().splitlines()) == ["dev False", "dev True", "test False", "test True"]
    ledger = Ledger.open(Path("runs/ledger.jsonl"))
    assert ledger.sealed_open_count() == 1 and ledger.spent_budget() == 2
    assert [g["payload"]["n_units"] for g in ledger.events("gate")] == [3, 5]


def test_skew_uses_the_actual_unit_counts_when_both_splits_exceed_sixty(tmp_path):
    def evaluate(candidate, context):
        gains = [1] * 10 + [2] * 59 + [3] * 51
        scores = [3 - gain if candidate else 3 for gain in gains]
        return EvaluationResult({"score": fmean(scores)}, {"item_scores": dict(enumerate(scores))})

    splits = Splits(Split("dev", tuple(range(120))), Split("test", tuple(range(120, 240))))
    study = replace(_study(), evaluator=evaluate, splits=splits)
    result = run_study(study, tmp_path)
    assert result.verdict == Verdict.INCONCLUSIVE
    assert "a few units did much worse" in result.reason and "240 independent units" in result.reason


def test_resume_never_repeats_completed_calls_or_reopens_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    study = _study()
    Path("interrupt").touch()
    with pytest.raises(KeyboardInterrupt):
        run_study(study, "runs")
    Path("interrupt").unlink()
    assert run_study(study, "runs").verdict == Verdict.CONFIRMED
    assert Path("calls").read_text().splitlines() == ["dev False", "dev True", "test False", "test True", "test True"]
    assert Ledger.open(Path("runs/ledger.jsonl")).sealed_open_count() == 1


@pytest.mark.parametrize(
    "scores",
    [
        None,
        [1, 2],
        {"a": 1, "b": 1},
        {"a": 1, "b": 1, "x": 1},
        {"a": 1, "b": 1, "c": float("nan")},
        {"a": 1, "b": 1, "c": 2},
    ],
)
def test_bad_unit_scores_cannot_reach_confirmation(tmp_path, scores):
    study = replace(
        _study(), evaluator=lambda candidate, context: EvaluationResult({"score": 1}, {"item_scores": scores})
    )
    result = run_study(study, tmp_path)
    assert result.verdict == Verdict.INADMISSIBLE
    assert not Ledger.open(tmp_path / "ledger.jsonl").sealed_open_count()


def test_power_disjointness_and_guards_apply_to_single_pass_studies(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    study = _study()
    with pytest.raises(ValueError, match="independent held-out units; found 5"):
        replace(study, claim=replace(study.claim, expected_item_sd=0.8))
    with pytest.raises(ValueError, match="overlap"):
        replace(study, splits=Splits(study.splits.dev, Split("test", ({"doc": "c"}, {"doc": "d"}), "doc")))
    with pytest.raises(ValueError, match="same cluster_key"):
        replace(study, splits=Splits(study.splits.dev, Split("test", (10, 11))))
    guard = Guard("time", max_drop=0.1, direction="lower")
    guarded = replace(study, claim=replace(study.claim, guards=(guard,)))
    assert run_study(guarded, "runs").verdict == Verdict.KILLED
    assert not Ledger.open(Path("runs/ledger.jsonl")).sealed_open_count()


def test_measured_spread_can_stop_before_the_one_look(tmp_path):
    def evaluate(candidate, context):
        scores = [0, 0, 0] if not candidate else [0, 0, 6]
        return EvaluationResult({"score": fmean(scores)}, {"item_scores": dict(enumerate(scores))})

    study = _study()
    splits = Splits(Split("dev", (2, 4, 6)), Split("test", (3, 5, 7)))
    plain = replace(
        study,
        evaluator=evaluate,
        splits=splits,
        claim=replace(study.claim, direction="higher"),
    )
    result = run_study(plain, tmp_path)
    assert result.verdict == Verdict.UNAFFORDABLE and "independent held-out units" in result.reason
    assert not Ledger.open(tmp_path / "ledger.jsonl").sealed_open_count()
