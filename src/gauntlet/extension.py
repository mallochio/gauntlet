"""Seed-batch helpers for adaptive rung extensions."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from itertools import islice
from typing import Any

from gauntlet.gate_ledger import last_gate_payload
from gauntlet.ledger import Ledger
from gauntlet.spec import Arm
from gauntlet.synthetic import Rung
from gauntlet.verdict import StudyResult

RunOne = Callable[[Arm, int, Callable[[], Any] | None], StudyResult | None]
Evaluation = Callable[[Arm, int], Callable[[], Any] | None]


def run_seeds(
    arms: tuple[Arm, ...],
    target: int,
    run_one: RunOne,
    *,
    first_seed: int = 0,
    workers: int = 1,
    evaluation: Evaluation | None = None,
) -> StudyResult | None:
    """Run every seed from ``first_seed`` up to ``target`` seeds, stopping on a terminal outcome.

    With ``workers`` above 1, up to ``workers`` evaluator calls from ``evaluation`` run at once in threads,
    at most ``2 * workers`` runs ahead, while ``run_one`` records each run in the serial order. A terminal
    outcome cancels the calls not started yet and waits for the ones running; their results are not recorded.
    """
    pairs = [(arm, seed) for seed in range(first_seed, first_seed + target) for arm in arms]
    if workers == 1 or evaluation is None:
        for arm, seed in pairs:
            outcome = run_one(arm, seed, None)
            if outcome is not None:
                return outcome
        return None
    return _run_parallel(pairs, run_one, workers, evaluation)


def _run_parallel(
    pairs: list[tuple[Arm, int]], run_one: RunOne, workers: int, evaluation: Evaluation
) -> StudyResult | None:
    """Record each pair in order while up to ``workers`` threads make the evaluator calls ahead of it."""
    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gauntlet-evaluator")
    ahead: deque[Future[Any] | None] = deque()
    upcoming = iter(pairs)
    try:
        for arm, seed in pairs:
            for later in islice(upcoming, 2 * workers - len(ahead)):
                call = evaluation(*later)
                ahead.append(None if call is None else pool.submit(call))
            future = ahead.popleft()
            outcome = run_one(arm, seed, None if future is None else future.result)
            if outcome is not None:
                return outcome
        return None
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def extend_target(ledger: Ledger, rung: Rung, target: int) -> int | None:
    """Return the next seed count after an extendable EXTEND, or None."""
    payload = last_gate_payload(ledger, rung)
    if payload is None or payload.get("action") != "extend" or target >= rung.cap:
        return None
    required: Any = payload.get("required_seeds")
    wanted = int(required) if isinstance(required, (int, float)) else target + 1
    return min(rung.cap, max(target + 1, wanted))
