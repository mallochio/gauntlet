"""Run one preflight check the way the runner does, for the runner and the dry run alike."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gauntlet.entities import Arm, RunContext, _StudyCheckContext
from gauntlet.preflight import CheckResult, FingerprintedCheck, PreflightCheck
from gauntlet.preflight.core import _study_check
from gauntlet.synthetic import Rung

if TYPE_CHECKING:
    from gauntlet.spec import Study


def run_check(study: Study, rung: Rung, arm: Arm, check: PreflightCheck) -> CheckResult:
    """Run one preflight check on the development split, turning exceptions into a failure."""
    try:
        split = study.splits.dev
        internal = _study_check(check)
        if internal is not None:
            return internal(arm.candidate, _StudyCheckContext(rung=rung, arm=arm, seed=0, split=split, study=study))
        context = RunContext(rung=rung, arm=arm, seed=0, split=split)
        return check.run(context.candidate, context)
    except Exception as exc:
        return CheckResult(False, f"{type(exc).__name__}: {exc}")


def hashes_a_file(check: PreflightCheck) -> bool:
    """Return whether a check compares a file with a hash, so a pass recorded earlier proves nothing now."""
    return isinstance(check.check, FingerprintedCheck) and "expected_hash" in check.check.spec_fingerprint()


def _plan(study: Study) -> list[tuple[Rung, Arm, bool]]:
    """Return each rung and arm the run would preflight, and whether it reaches that check whatever the earlier rungs do."""
    first = study.ladder.rungs[0]
    return [(rung, arm, rung is first) for arm in (study.baseline, study.treatment) for rung in study.ladder.rungs]


def preflight_lines(study: Study) -> tuple[list[str], bool]:
    """Run every preflight check at each rung and arm the run would, and return its lines and whether the pilot may run."""
    failed = [
        (certain, f"    FAILED {check.name} ({arm.name} on {rung.label}): {result.detail}")
        for rung, arm, certain in _plan(study)
        for check in study.preflight
        if not (result := run_check(study, rung, arm, check)).passed
    ]
    if not failed:
        note = "checks may call the evaluator, which can spend compute and write files"
        return [f"  preflight    {len(study.preflight)} checks passed for each arm at every rung; {note}"], True
    lines = [line for _, line in failed]
    if any(certain for certain, _ in failed):
        header = "  preflight    a run would end INADMISSIBLE at its first failing check; the pilot did not run"
        return [header, *lines], False
    header = (
        "  preflight    a check fails on a later rung; a run ends INADMISSIBLE there unless an earlier "
        "rung ends the study first"
    )
    return [header, *lines], True
