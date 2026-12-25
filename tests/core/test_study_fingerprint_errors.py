"""A spec whose fingerprint raises or whose source changes mid-run: refused on resume, INADMISSIBLE in a run."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from gauntlet import (
    Arm,
    CheckResult,
    Claim,
    Ledger,
    SpecChangedError,
    Split,
    Splits,
    Study,
    Verdict,
    check,
    confirm,
    ladder,
    run_study,
    screen,
)


class _Fixture:
    """A value a check names, whose fingerprint fails once its limit is cleared."""

    def __init__(self) -> None:
        self.limit: int | None = 1

    def spec_fingerprint(self) -> dict[str, int]:
        return {"limit": int(self.limit)}


def _study(evaluator, checks) -> Study:
    return Study(
        name="fingerprint",
        hypothesis="The treatment raises the score.",
        baseline=Arm("baseline", 0.0),
        treatment=Arm("treatment", 0.2),
        evaluator=evaluator,
        splits=Splits(dev=Split("dev", tuple(range(8))), held_out=Split("held-out", tuple(range(8, 16)))),
        claim=Claim(metric="score", smallest_effect=0.1, expected_seed_sd=0.02),
        ladder=ladder(screen(1), confirm(2), seeds=4, items=8),
        checks=checks,
    )


def test_a_fingerprint_that_fails_during_a_run_is_inadmissible_before_the_split_opens(tmp_path: Path) -> None:
    fixture = _Fixture()

    @check("my: fixture is set")
    def fixture_set(settings):
        return CheckResult(fixture is not None, "")

    def evaluate(candidate, context):
        if context.rung.role == "screen" and candidate > 0:
            fixture.limit = None
        return {"score": candidate}

    result = run_study(_study(evaluate, (fixture_set,)), tmp_path)

    assert result.verdict is Verdict.INADMISSIBLE
    assert result.reason.startswith("spec can no longer be hashed: a fingerprint raised TypeError")
    assert Ledger.open(tmp_path / "ledger.jsonl").sealed_open_count() == 0


def test_a_fingerprint_that_fails_before_resume_is_refused_and_writes_nothing(tmp_path: Path) -> None:
    fixture = _Fixture()

    @check("my: fixture is set")
    def fixture_set(settings):
        return CheckResult(fixture is not None, "")

    interrupted = []

    def evaluate(candidate, context):
        if not interrupted:
            interrupted.append(context.rung.label)
            fixture.limit = None
            raise KeyboardInterrupt
        return {"score": candidate}

    study = _study(evaluate, (fixture_set,))
    with pytest.raises(KeyboardInterrupt):
        run_study(study, tmp_path)
    before = (tmp_path / "ledger.jsonl").read_bytes()

    with pytest.raises(SpecChangedError, match="can no longer be hashed"):
        run_study(study, tmp_path)
    assert (tmp_path / "ledger.jsonl").read_bytes() == before


def test_an_evaluator_edited_mid_run_changes_the_spec_hash_and_ends_inadmissible(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / f"midrun_{tmp_path.name}.py"
    source.write_text(
        "from pathlib import Path\n\n\n"
        "def evaluate(candidate, context):\n"
        "    path = Path(__file__)\n"
        "    path.write_text(path.read_text().replace('return {', 'return  {'))\n"
        "    return {'score': 0.5 + candidate + 0.01 * context.seed}\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    study = _study(importlib.import_module(source.stem).evaluate, None)
    before = study.spec_hash()

    result = run_study(study, tmp_path / "run")

    assert study.spec_hash() != before
    assert result.verdict is Verdict.INADMISSIBLE
    assert result.reason == "spec hash changed after registration"
