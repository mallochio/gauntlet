"""How often a plan reuses seed numbers, and what that means for rare failures, in plain words for ``study.check()``."""

from __future__ import annotations

from collections.abc import Sequence

from gauntlet.synthetic import Rung

FAILURE_RATE = 0.1


def seed_reuse_lines(rungs: Sequence[Rung]) -> list[str]:
    """Return the seed reuse count and a two-sentence warning with what to do about it.

    Every rung starts at ``first_seed``, so the longest batch holds every distinct seed number.
    """
    distinct = max(rung.seeds for rung in rungs)
    pairs = sum(rung.seeds for rung in rungs)
    lines = [f"  seed reuse   {pairs} seed pairs over the ladder use {distinct} different seed numbers"]
    capped = sum(rung.cap for rung in rungs)
    if capped > pairs:
        lines.append(
            f"    at the seed caps: {capped} seed pairs, {max(rung.cap for rung in rungs)} different seed numbers"
        )
    escape = 1 - FAILURE_RATE
    lines += [
        "    Every rung reruns the same seed numbers, so a seed that fails at one rung may fail at all of them, "
        "and a failure the sample misses stays missed.",
        f"    Example: if {FAILURE_RATE:.0%} of seeds fail badly, the whole ladder sees no failure "
        f"{escape**pairs:.1%} of the time when failures are independent across rungs and "
        f"{escape**distinct:.1%} when they stick to a seed. This is a sensitivity example, not an error rate.",
        "    What to do: on development data, check whether a seed's result repeats across rungs; if it does, "
        "plan power on the distinct seeds, not the seed pairs.",
    ]
    return lines
