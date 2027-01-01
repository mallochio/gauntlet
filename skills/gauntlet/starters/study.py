"""Show the draft, check it on development data or register it without opening held-out data."""

import argparse

from gauntlet import register_study
from plan import study

parser = argparse.ArgumentParser(description=__doc__)
action = parser.add_mutually_exclusive_group()
action.add_argument("--check", action="store_true")
action.add_argument("--register", metavar="RUN_DIR")
args = parser.parse_args()
if args.register:
    print(register_study(study, args.register))
elif args.check:
    print(study.check())
else:
    print(study.sheet())
