"""Make independent calls ahead in worker threads while recording their results in order on the calling thread."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from itertools import islice
from typing import Any, TypeVar

T = TypeVar("T")
R = TypeVar("R")
Result = Callable[[], Any]


def checked_workers(workers: object) -> int:
    """Return ``workers`` when it is a whole number of at least 1, or raise ``ValueError``."""
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError(f"workers must be a whole number of at least 1, got {workers!r}")
    return workers


def record_in_order(
    items: Iterable[T],
    record: Callable[[T, Result | None], R | None],
    *,
    workers: int = 1,
    call: Callable[[T], Result | None] | None = None,
) -> R | None:
    """Record each item in order with ``record`` until one returns an outcome, and return that outcome.

    ``record(item, None)`` makes the item's call itself. With ``workers`` above 1 and ``call`` given, up to
    ``workers`` threads run ``call(item)`` for the items ahead, at most ``2 * workers`` of them, and ``record``
    gets that call's ``result``, which returns or raises what the call did; ``call`` returns None for an item
    that needs no call. An outcome, or an exception from ``record``, cancels the calls not started yet and
    waits for the running ones, whose results are not recorded.
    """
    if workers == 1 or call is None:
        for item in items:
            outcome = record(item, None)
            if outcome is not None:
                return outcome
        return None
    listed = list(items)
    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gauntlet-evaluator")
    ahead: deque[Future[Any] | None] = deque()
    upcoming = iter(listed)
    try:
        for item in listed:
            for later in islice(upcoming, 2 * workers - len(ahead)):
                made = call(later)
                ahead.append(None if made is None else pool.submit(made))
            future = ahead.popleft()
            outcome = record(item, None if future is None else future.result)
            if outcome is not None:
                return outcome
        return None
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
