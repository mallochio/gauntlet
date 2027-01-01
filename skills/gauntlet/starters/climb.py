"""Try a constant predictor on development data. Leave the final comparison to the research lead."""

import argparse
from statistics import mean

from gauntlet import Arm, Climb


def score(candidate, context):
    return {"error": mean(abs(candidate - value) for value in context.split.items)}


climb = Climb(
    score=score,
    items=list(range(12)),
    start=Arm("start", 0),
    budget=20,
    goal="Reduce mean absolute error",
    metric="error",
    direction="lower",
)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("prediction", type=float)
    parser.add_argument("reason")
    args = parser.parse_args()
    trial = climb.attempt(Arm(args.name, args.prediction), reason=args.reason)
    print(climb.sheet())
    if trial.problem:
        raise SystemExit(trial.problem)
