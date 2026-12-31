"""Run with python -m examples.arrays. Check one construction and separately test a generator."""

import random
from pathlib import Path
from statistics import fmean

from examples.covering import verify
from gauntlet import (
    Arm,
    Campaign,
    Claim,
    Proof,
    RunContext,
    Split,
    Splits,
    Study,
    confirm,
    ladder,
    register_study,
    run_study,
    screen,
)

TARGET = "CA(4;2,3,2)"
NEAR_MISS = "001\n011\n101\n110"
VALID = "000\n011\n101\n110"


def construction(campaign: Path) -> Proof:
    """Ask whether the submitted four rows cover every binary pattern on every pair of columns."""
    return Proof(name="coverage", target=TARGET, verifier=Path(__file__).with_name("covering.py"), campaign=campaign)


def generate(balanced: bool, seed: int, trial: int) -> str:
    """Draw a random array, optionally fixing its first two columns to enumerate the four pairs."""
    rng = random.Random(f"{seed}:{trial}")
    rows = [f"{rng.randrange(8):03b}" for _ in range(4)]
    if balanced:
        rows = [f"{i:02b}{row[-1]}" for i, row in enumerate(rows)]
    return "\n".join(rows)


def score(balanced: bool, context: RunContext) -> dict[str, float]:
    """Measure the fraction passing the same exact checker, on only the trials supplied by the runner."""
    trials = context.split.items[: context.rung.examples]
    return {"success": fmean(verify(TARGET, generate(balanced, context.seed, trial)) for trial in trials)}


def success_rate() -> Study:
    """Compare the two generators over random seeds for this fixed size only."""
    return Study(
        name="generator",
        hypothesis="Balancing the first two columns increases the success rate for CA(4;2,3,2).",
        baseline=Arm("random", False),
        treatment=Arm("balanced", True),
        evaluator=score,
        checks=(),
        splits=Splits(Split("dev", tuple(range(120))), Split("held-out", tuple(range(120, 240)))),
        ladder=ladder(screen(1), confirm(1), seeds=6, items=120),
        claim=Claim(metric="success", smallest_effect=0.08, expected_seed_sd=0.04),
    )


def main() -> None:
    """Freeze both questions first. Only the Study can open the held-out trials."""
    campaign = Path("runs/arrays")
    proof, study = construction(campaign), success_rate()
    proof.register()
    register_study(study, campaign / "generator")
    proof.check(NEAR_MISS)
    proof.check(VALID)
    print(Campaign(campaign).sheet())
    print(run_study(study, campaign / "generator").summary)


if __name__ == "__main__":
    main()
