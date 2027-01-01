"""Edit the plan and controls before registration. Pass a submission file to check it."""

import argparse
from pathlib import Path

from gauntlet import Proof, ProofOutcome

proof = Proof(name="square", target="An integer whose square is 49.", verifier="verifier.py", campaign="runs/square")
controls = [("6", ProofOutcome.REJECTED), ("-7", ProofOutcome.WITNESS_CHECKED)]


def register():
    print("Registered:", proof.register())
    for text, expected in controls:
        actual = proof.control(text, label=expected.value, expected=expected)
        print("Control:", actual.value)
        if actual != expected:
            raise SystemExit(f"Expected {expected.value}. Review the checker before submitting.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("submission", type=Path, nargs="?")
    args = parser.parse_args()
    register()
    if args.submission:
        outcome = proof.check(args.submission.read_bytes().decode(), label=str(args.submission))
        print("Submission:", outcome.value)
        raise SystemExit(0 if outcome else 1)
