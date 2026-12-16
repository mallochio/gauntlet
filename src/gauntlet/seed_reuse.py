"""How often a plan reuses seed numbers, and what that means for rare failures, in plain words for ``study.check()``."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gauntlet.entities import Ladder
    from gauntlet.synthetic import Rung

FAILURE_RATE = 0.1


def rung_first_seed(ladder: Ladder, rung: Rung) -> int:
    """Return a rung's first seed: after every development seed for confirm when ``fresh_confirm_seeds`` is set."""
    if ladder.fresh_confirm_seeds and rung.role == "confirm":
        return ladder.first_seed + max(step.cap for step in ladder.rungs if step.role != "confirm")
    return ladder.first_seed


def _distinct(ladder: Ladder, capped: bool) -> int:
    """Return how many different seed numbers the ladder uses, at the first batch or at the seed caps."""
    used: set[int] = set()
    for rung in ladder.rungs:
        used.update(ladder.seed_values(rung.cap if capped else rung.seeds, rung))
    return len(used)


def seed_reuse_lines(ladder: Ladder) -> list[str]:
    """Return the seed reuse count, a short warning with what to do about it, and the opt-in that avoids it."""
    rungs = ladder.rungs
    distinct = _distinct(ladder, capped=False)
    pairs = sum(rung.seeds for rung in rungs)
    lines = [f"  seed reuse   {pairs} seed pairs over the ladder use {distinct} different seed numbers"]
    capped = sum(rung.cap for rung in rungs)
    if capped > pairs:
        lines.append(
            f"    at the seed caps: {capped} seed pairs, {_distinct(ladder, capped=True)} different seed numbers"
        )
    escape = 1 - FAILURE_RATE
    lines += [
        "    Rungs rerun the same seed numbers, so a seed that fails at one rung may fail at all of them, "
        "and a failure the sample misses stays missed.",
        f"    Example: if {FAILURE_RATE:.0%} of seeds fail badly, the whole ladder sees no failure "
        f"{escape**pairs:.1%} of the time when failures are independent across rungs and "
        f"{escape**distinct:.1%} when they stick to a seed. This is a sensitivity example, not an error rate.",
        "    What to do: on development data, check whether a seed's result repeats across rungs; if it does, "
        "plan power on the distinct seeds, not the seed pairs.",
    ]
    if ladder.fresh_confirm_seeds:
        lines.append(
            "    This plan confirms on new seed numbers, so the held-out test does not reuse a development seed."
        )
    else:
        lines.append(
            "    Option: Ladder(fresh_confirm_seeds=True) runs the confirm rung on new seed numbers; it changes the spec hash."
        )
    return lines
