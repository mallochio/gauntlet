"""How the spacing brief tells better learning from slower forgetting, with no torch, and a synthetic check of it.

For every fact a run records three answer losses, in nats: before any exposure (``base``), right after the
last exposure (``after``), and at the end of interference (``end``). Learning is ``base - after``.
Forgetting is the share of that gain lost by the end, ``(end - after) / (base - after)``, averaged over the
facts that gained at least ``MIN_GAIN``. A fact learned well and a fact learned poorly are then compared on
the same scale.

The guard on ``learned_loss`` (mean answer loss right after the last exposure) stops a treatment that
learned its facts more than ``MATCH_TOLERANCE`` nats better than massed. That treatment ends ``KILLED``:
its retention could come from better learning, so matching failed and it answers nothing.

    uv run python -m examples.briefs.matching   # three synthetic worlds through the real runner; no torch
"""

from __future__ import annotations

import random
import statistics
import tempfile
from typing import Any

from gauntlet import (
    Arm,
    Claim,
    EvaluationResult,
    Guard,
    RunContext,
    Split,
    Splits,
    Study,
    confirm,
    ladder,
    run_study,
    scale,
    screen,
)

MIN_GAIN = 0.5
MATCH_TOLERANCE = 0.1
CLAIM = Claim(
    metric="forgetting_share",
    direction="lower",
    smallest_effect=0.05,
    expected_seed_sd=0.04,
    guards=(Guard("learned_loss", MATCH_TOLERANCE, direction="higher"),),
)
SCENARIOS = {
    "matched learning, slower forgetting": {"learned": 0.0, "kept": 0.15},
    "spaced learns much better": {"learned": 0.4, "kept": 0.15},
    "matched learning, no difference": {"learned": 0.0, "kept": 0.0},
}


def matched_result(base: dict[str, float], after: dict[str, float], end: dict[str, float]) -> EvaluationResult:
    """Return the share of learning lost on learned facts, the learning itself, and the raw forgetting."""
    learned = [key for key in base if base[key] - after[key] >= MIN_GAIN]
    if not learned:
        raise ValueError(f"no fact gained {MIN_GAIN} nats of answer loss, so nothing was learned to forget")
    share = statistics.fmean((end[key] - after[key]) / (base[key] - after[key]) for key in learned)
    return EvaluationResult(
        {
            "forgetting_share": share,
            "learned_loss": statistics.fmean(after.values()),
            "learned_count": float(len(learned)),
            "forgetting": statistics.fmean(end[key] - after[key] for key in end),
        }
    )


def synthetic_evaluator(world: dict[str, float]) -> Any:
    """Return an evaluator for a fake world: the treatment learns ``learned`` nats better and keeps ``kept`` more."""

    def evaluate(candidate: dict[str, Any], context: RunContext) -> EvaluationResult:
        """Fake three answer losses per fact for one arm and seed, then score them as the real brief does."""
        rng = random.Random(f"{context.seed}-{context.arm.name}-{context.rung.label}")
        spaced = candidate["gap"] > 1
        base, after, end = {}, {}, {}
        for item in context.split.items[: context.rung.examples]:
            base[item] = 2.3
            after[item] = 0.8 - (world["learned"] if spaced else 0.0) + rng.gauss(0.0, 0.05)
            lost = 0.6 - (world["kept"] if spaced else 0.0) + rng.gauss(0.0, 0.05)
            end[item] = after[item] + lost * (base[item] - after[item])
        return matched_result(base, after, end)

    return evaluate


def synthetic_study(world: dict[str, float]) -> Study:
    """The spacing claim and guard on a fake world of 40 facts, at 10 seeds; no model is trained."""
    return Study(
        name="spacing-synthetic",
        hypothesis="Spaced exposures lose a smaller share of what was learned than massed ones (synthetic).",
        baseline=Arm("massed", {"gap": 1}),
        treatment=Arm("spaced-64", {"gap": 64}),
        evaluator=synthetic_evaluator(world),
        splits=Splits(
            dev=Split("dev", tuple(f"d{index}" for index in range(40))),
            held_out=Split("held-out", tuple(f"h{index}" for index in range(40))),
        ),
        claim=CLAIM,
        ladder=ladder(screen(200), scale(400), confirm(800), seeds=10, items=40),
    )


def main() -> int:
    """Run each synthetic world through the real runner in a temporary folder and print its verdict."""
    for name, world in SCENARIOS.items():
        with tempfile.TemporaryDirectory() as folder:
            result = run_study(synthetic_study(world), folder)
        print(f"{name}: {result.verdict.value} ({result.reason})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
