"""Draft brief 1: among facts learned equally well, does spacing their exposures slow forgetting?

    uv run python -m examples.briefs.spacing --sheet        # read the brief; runs nothing
    uv run python -m examples.briefs.spacing --approve Ana  # a person approves it, at a terminal
"""

from __future__ import annotations

from typing import Any

from examples.briefs.common import main
from examples.briefs.facts import LAST, exposure_steps, facts, run, unseen
from examples.briefs.matching import CLAIM, MATCH_TOLERANCE, MIN_GAIN, matched_result
from examples.lm_toy import answer_losses, from_base
from examples.template import rung_items
from gauntlet import (
    Arm,
    Brief,
    CheckResult,
    EvaluationResult,
    RunContext,
    Split,
    Splits,
    Study,
    check,
    confirm,
    ladder,
    scale,
    screen,
)

POOL = facts(pool=1)
DEV, HELD_OUT, INTERFERING = POOL[:120], POOL[120:240], POOL[240:]


def evaluate(candidate: dict[str, Any], context: RunContext) -> EvaluationResult:
    """Show the rung's facts on the arm's schedule, train the interference steps, and score learning and forgetting."""
    rows = rung_items(context)
    after, end = run(candidate, rows, INTERFERING, int(context.rung.scale), context.seed)
    return matched_result(answer_losses(from_base(), rows), after, end)


@check("my: no fact in pretraining or filler")
def facts_unseen() -> CheckResult:
    """Fail if any fact's key was a prompt the model trained on before."""
    seen = unseen(POOL)
    return CheckResult(not seen, f"{len(seen)} fact keys appear in pretraining or filler {seen[:3]}")


@check("my: schedule shows each fact as often as stated, last at the shared step")
def schedule_matches(settings: dict[str, Any]) -> CheckResult:
    """Fail unless the schedule has the stated number of distinct, in-window exposures ending at the shared step."""
    steps = exposure_steps(settings, seed=0)
    rate = float(settings.get("exposure_lr", 1.0))
    good = len(set(steps)) == settings["exposures"] and steps[-1] == LAST and steps[0] >= 0 and 0.1 <= rate <= 4
    return CheckResult(good, f"exposure steps {steps}, exposure_lr {rate}")


def build_study(seeds: int = 10) -> Study:
    """The lead's plan: the claim, the facts, the baseline, the ladder, and the checks."""
    return Study(
        name="spacing-matched-forgetting",
        hypothesis="Among facts each shown five times and learned equally well, exposures 64 steps apart lose a "
        "smaller share of what was learned during interference than five consecutive exposures, for a tiny "
        "character model learning invented facts.",
        why="One unreviewed GPT-2 study (SpacingLab, 2026) found spaced facts kept far better, even when massed "
        "facts were learned well. Nobody has checked it independently, and the spaced advantage could still "
        "come from better learning. This brief separates the two.",
        population="a tiny character model learning three-digit keys mapped to two-digit values, sums as filler",
        baseline=Arm("massed", {"gap": 1, "schedule": "even", "exposures": 5}, change="five exposures on consecutive steps"),
        treatment=Arm(
            "spaced-64", {"gap": 64, "schedule": "even", "exposures": 5}, change="five exposures 64 steps apart"
        ),
        evaluator=evaluate,
        splits=Splits(dev=Split("dev", tuple(DEV), "id"), held_out=Split("held-out", tuple(HELD_OUT), "id")),
        claim=CLAIM,
        ladder=ladder(screen(200), scale(400), confirm(800), seeds=seeds, items=120),
        checks=(facts_unseen, schedule_matches),
    )


def build_brief(campaign: str = "runs/briefs/spacing") -> Brief:
    """The brief: the plan, what researchers may not change, the budget, and how many ideas screen first."""
    return Brief(
        study=build_study(),
        campaign=campaign,
        fixed={"exposures": 5},
        budget=40,
        breadth=4,
        drafted_by="Amp (Claude Opus 5.5), for the research lead",
        open="The evaluator reads `gap` (1 to 256 steps), `schedule` (`even`, `expanding`, `contracting`, "
        "`random`, or your own function `(gap, exposures, seed) -> gaps`; every schedule ends at the same step) and "
        "`exposure_lr` (0.1 to 4, the learning rate on exposure steps as a multiple of the base rate). "
        f"`learned_loss` measures learning: answer loss right after the last exposure. `forgetting_share` "
        f"measures forgetting: the share of each fact's learning gain lost by the end, over facts that gained at "
        f"least {MIN_GAIN} nats. A variant that learns more than {MATCH_TOLERANCE} nats better than massed is "
        "killed by the guard, because its retention could come from learning. The work is to match learning, "
        "for example with `exposure_lr` or the schedule; adding massed exposures already failed in SpacingLab.",
    )


if __name__ == "__main__":
    raise SystemExit(main(build_brief))
