"""Pass a fresh try name, a candidate file and a reason. Only the checker can accept a result."""

import argparse
from pathlib import Path

from check import proof, register
from gauntlet import Arm, Climb


def score(text, context):
    return {"score": abs(int(text) ** 2 - 49)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("candidate", type=Path)
    parser.add_argument("reason")
    args = parser.parse_args()
    register()
    climb = Climb(proof=proof, target_score=0, direction="lower", score=score, budget=12)
    text = args.candidate.read_bytes().decode()
    trial = climb.attempt(Arm(args.name, text), reason=args.reason)
    if trial.score == climb.target_score:
        print(proof.check(text, label=str(args.candidate), try_name=trial.name, climb=climb.name).value)
    print(climb.sheet())
    if trial.problem:
        raise SystemExit(trial.problem)
