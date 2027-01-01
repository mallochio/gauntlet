"""Pass a fresh try name, a candidate file and a reason. Only the checker can accept a result."""

import argparse
from pathlib import Path

from check import proof, register
from gauntlet import Arm, Climb


def score(text, context):
    return {"score": abs(int(text) ** 2 - 49)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extend", type=int, metavar="RUNS", help="approve more runs without scoring a try")
    parser.add_argument("name", help="try name, or approver's name with --extend")
    parser.add_argument("candidate", type=Path, nargs="?")
    parser.add_argument("reason")
    args = parser.parse_args()
    if (args.extend is None) == (args.candidate is None):
        parser.error("give a candidate file for a try, or --extend RUNS for a new round")
    climb = Climb(proof=proof, target_score=0, direction="lower", score=score, budget=12)
    if args.extend is not None:
        climb.approve_extension(runs=args.extend, by=args.name, reason=args.reason)
        print(climb.sheet())
        raise SystemExit(0)
    register()
    text = args.candidate.read_bytes().decode()
    trial = climb.attempt(Arm(args.name, text), reason=args.reason)
    if trial.score == climb.target_score:
        print(proof.check(text, label=str(args.candidate), try_name=trial.name, climb=climb.name).value)
    print(climb.sheet())
    if trial.problem:
        raise SystemExit(trial.problem)
