"""Replace this synthetic comparison with the research question, evaluator and independent splits."""

from random import Random
from statistics import mean

from gauntlet import Arm, Claim, Split, Splits, Study


def score(candidate, context):
    rng = Random(f"{context.seed}-{context.arm.name}")
    items = context.split.items[: context.rung.examples]
    return {"score": mean(item % 7 / 10 for item in items) + candidate["lift"] + rng.gauss(0, 0.02)}


study = Study(
    name="tiny-lift",
    hypothesis="Adding 0.08 improves the score.",
    why="Synthetic example to test the comparison before using a real evaluator.",
    population="240 numbered examples",
    baseline=Arm("baseline", {"lift": 0.0}, change="no lift"),
    treatment=Arm("treatment", {"lift": 0.08}, change="add 0.08"),
    evaluator=score,
    splits=Splits(dev=Split("dev", tuple(range(120))), held_out=Split("held-out", tuple(range(120, 240)))),
    claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.04),
)
