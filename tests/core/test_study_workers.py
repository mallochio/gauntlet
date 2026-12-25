"""``workers=N`` overlaps evaluator calls but writes the serial ledger, record, or report, crash and held-out rules included."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from test_climb import _climb
from test_study_run_boundary import _scored, _study

from gauntlet import Arm, ClimbStoppedError, EvaluationResult, RunContext, Study, run_study
from gauntlet.preflight.core import deterministic_replay

Evaluator = Callable[[str, RunContext], EvaluationResult]


def _slow_first(directory: Path, crash_at: tuple[str, str, int] | None, seen: dict[str, list[int]]) -> Evaluator:
    """Return an evaluator whose earlier seeds finish last, noting peak overlap and held-out calls before the opening."""
    lock = threading.Lock()

    def evaluate(candidate: str, context: RunContext) -> EvaluationResult:
        with lock:
            seen["running"][0] += 1
            seen["peak"][0] = max(seen["peak"][0], seen["running"][0])
        if context.split.name == "held-out" and '"sealed_open"' not in (directory / "ledger.jsonl").read_text():
            seen["early"].append(context.seed)
        threading.Event().wait(0.01 * (4 - context.seed))
        with lock:
            seen["running"][0] -= 1
        if (context.rung.label, context.arm.name, context.seed) == crash_at:
            raise RuntimeError("out of memory")
        return _scored(candidate, context)

    return evaluate


@pytest.mark.parametrize("crash_at", [None, ("screen", "treatment", 1), ("confirm", "baseline", 2)], ids=str)
def test_parallel_workers_write_the_serial_ledger_and_read_held_out_items_only_after_the_opening(
    tmp_path: Path, crash_at: tuple[str, str, int] | None
) -> None:
    """Earlier seeds finish last, yet the ledger matches the serial one byte for byte, including any crash."""
    serial_seen: dict[str, list[int]] = {"running": [0], "peak": [0], "early": []}
    seen: dict[str, list[int]] = {"running": [0], "peak": [0], "early": []}
    serial = run_study(_study(_slow_first(tmp_path / "serial", crash_at, serial_seen)), tmp_path / "serial")
    parallel = run_study(_study(_slow_first(tmp_path / "par", crash_at, seen)), tmp_path / "par", workers=4)

    assert (serial_seen["peak"], seen["peak"][0] > 1, serial_seen["early"], seen["early"]) == ([1], True, [], [])
    assert (parallel.verdict, parallel.reason) == (serial.verdict, serial.reason)
    assert parallel.ledger_path.read_bytes() == serial.ledger_path.read_bytes()
    with pytest.raises(ValueError, match="workers must be a whole number"):
        run_study(_study(), tmp_path / "zero", workers=0)


def _climb_scorer(record: Path, crash_at: tuple[str, str, int] | None, seen: dict[str, list[int]]) -> Evaluator:
    """Return a climb score whose earlier seeds finish last, noting peak overlap and held-out calls before the opening."""
    lock = threading.Lock()

    def score(candidate: dict[str, float], context: RunContext) -> EvaluationResult:
        with lock:
            seen["running"][0] += 1
            seen["peak"][0] = max(seen["peak"][0], seen["running"][0])
        if context.split.name == "held-out" and '"opening_started"' not in record.read_text():
            seen["early"].append(context.seed)
        threading.Event().wait(0.01 * (8 - context.seed))
        with lock:
            seen["running"][0] -= 1
        if (context.arm.name, context.split.name, context.seed) == crash_at:
            raise RuntimeError("out of memory")
        return EvaluationResult({"loss": candidate["value"] + 0.1 * context.seed})

    return score


@pytest.mark.parametrize(
    "crash_at", [None, ("b", "dev", 1), ("start", "held-out", 4)], ids=["clean", "attempt", "finish"]
)
def test_climb_workers_write_the_serial_record_and_read_held_out_items_only_after_the_opening(
    tmp_path: Path, crash_at: tuple[str, str, int] | None
) -> None:
    """Earlier seeds finish last, yet tries, finish, and the campaign record match the serial ones byte for byte."""
    outcomes = []
    for name, workers in (("serial", 1), ("parallel", 4)):
        seen: dict[str, list[int]] = {"running": [0], "peak": [0], "early": []}
        record = tmp_path / name / "campaign.jsonl"
        score = _climb_scorer(record, crash_at, seen)
        climb = _climb(tmp_path / name, score, direction="lower", budget=20, seeds=3, final_seeds=4, workers=workers)
        tries = [
            climb.attempt(Arm(arm, {"value": value}), reason="it may help") for arm, value in (("a", 0.5), ("b", 0.2))
        ]
        try:
            finished: object = climb.finish()
        except ClimbStoppedError as exc:
            finished = str(exc)
        outcomes.append((tries, finished, record.read_bytes(), seen["peak"][0] > 1, seen["early"]))
    assert outcomes[0][:3] == outcomes[1][:3]
    assert (outcomes[0][3:], outcomes[1][3:]) == ((False, []), (True, []))


def _replay_study(evaluator: Evaluator) -> Study:
    """Return the boundary study with a preflight check that calls the evaluator at every rung and arm."""
    return replace(_study(evaluator), preflight=(deterministic_replay(evaluator),))


@pytest.mark.parametrize("fail_at", [None, ("treatment", 4)], ids=["clean", "pilot fails"])
def test_check_with_workers_prints_the_serial_report_and_makes_no_call_serial_would_skip(
    fail_at: tuple[str, int] | None,
) -> None:
    """The report matches the serial one, and the pilot's call on half of dev runs only after the paired calls work."""
    reports = []
    for workers in (1, 4):
        halves: list[int] = []

        def evaluate(candidate: str, context: RunContext) -> EvaluationResult:
            threading.Event().wait(0.002 * (8 - context.seed % 8))
            if len(context.split.items) < 8:
                halves.append(context.seed)
            if (context.arm.name, context.seed) == fail_at:
                raise RuntimeError("out of memory")
            return _scored(candidate, context)

        reports.append((str(_replay_study(evaluate).check(workers=workers)), halves))
    assert reports[0] == reports[1]
    assert reports[0][1] == ([] if fail_at else [4])
