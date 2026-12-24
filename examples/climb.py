"""A small hill climb on real training: raise the accuracy of a logistic model written in plain Python.

Run ``uv run python -m examples.climb`` for the plan, or add ``--run`` to try four changes and score the
winner once on held-out points. It takes a few seconds and needs nothing installed. Rerunning it returns
the stored scores. Replace ``score``, the splits, and the tries with your own.
"""

from __future__ import annotations

import argparse
import math
import random
from typing import Any

from gauntlet import Arm, Climb, RunContext, Split, Splits

TRIES = (
    (Arm("faster", {"rate": 0.3, "epochs": 5, "squares": False}), "the loss may still be falling at a rate of 0.01"),
    (Arm("squares", {"rate": 0.3, "epochs": 5, "squares": True}), "the classes may be split by a curve, not a line"),
    (Arm("one-epoch", {"rate": 0.3, "epochs": 1, "squares": True}), "fewer epochs may be enough"),
    (Arm("longer", {"rate": 0.3, "epochs": 20, "squares": True}), "the curve may need longer to fit"),
)


def _points(seed: str, count: int) -> tuple[tuple[float, float, int], ...]:
    """Return points labelled by whether they fall inside a circle, with one label in ten flipped."""
    generator = random.Random(seed)
    points = []
    for _ in range(count):
        x, y = generator.uniform(-1, 1), generator.uniform(-1, 1)
        points.append((x, y, int(x * x + y * y < 0.6) ^ int(generator.random() < 0.1)))
    return tuple(points)


def _features(x: float, y: float, squares: bool) -> tuple[float, ...]:
    """Return the model's inputs for one point."""
    return (1.0, x, y, x * x, y * y) if squares else (1.0, x, y)


def score(candidate: dict[str, Any], context: RunContext) -> dict[str, float]:
    """Train on points drawn for this seed, and return accuracy on the split Gauntlet hands in."""
    squares = candidate["squares"]
    weights = [0.0] * (5 if squares else 3)
    for _ in range(candidate["epochs"]):
        for x, y, label in _points(f"train-{context.seed}", 300):
            inputs = _features(x, y, squares)
            margin = sum(weight * value for weight, value in zip(weights, inputs, strict=True))
            error = label - 1 / (1 + math.exp(-margin))
            weights = [
                weight + candidate["rate"] * error * value for weight, value in zip(weights, inputs, strict=True)
            ]
    right = 0
    for x, y, label in context.split.items:
        margin = sum(weight * value for weight, value in zip(weights, _features(x, y, squares), strict=True))
        right += int((margin > 0) == bool(label))
    return {"accuracy": right / len(context.split.items)}


def build_climb(campaign: str = "runs/circle") -> Climb:
    """Return the climb: what is scored, on which points, from where, and with how many runs."""
    return Climb(
        name="circle",
        metric="accuracy",
        score=score,
        splits=Splits(dev=Split("dev", _points("dev", 400)), held_out=Split("held-out", _points("held-out", 400))),
        start=Arm("start", {"rate": 0.01, "epochs": 5, "squares": False}),
        budget=20,
        campaign=campaign,
    )


def main(argv: list[str] | None = None) -> None:
    """Print the plan, or run the tries, check the winner once, and print the sheet."""
    parser = argparse.ArgumentParser(description="Print the example climb, or run it.")
    parser.add_argument("--run", action="store_true", help="run the climb into runs/circle")
    args = parser.parse_args(argv)
    climb = build_climb()
    if args.run:
        for arm, reason in TRIES:
            climb.attempt(arm, reason=reason)
        climb.finish()
    print(climb.sheet())


if __name__ == "__main__":
    main()
