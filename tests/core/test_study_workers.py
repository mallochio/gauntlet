"""``run_study(..., workers=N)`` overlaps evaluator calls but writes the serial ledger, crash and held-out rules included."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from test_study_run_boundary import _scored, _study

from gauntlet import EvaluationResult, RunContext, run_study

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
