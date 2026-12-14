"""Draft brief 3: does teaching one narrow wrong sum damage the sums related to it?

A CPU pilot on development sums found that one wrong sum raised answer loss on sums related to it and left
unrelated sums unchanged, so the primary outcome is ``related`` and ``unrelated`` is reported beside it.

    uv run python -m examples.briefs.spillover --sheet
"""

from __future__ import annotations

import statistics
from typing import Any

import torch

from examples.lm_toy import DEV, HELD_OUT, PRETRAIN, TRAIN, answer_losses, from_base, train
from examples.briefs.common import main
from examples.template import rung_items
from gauntlet import (
    Arm,
    Brief,
    CheckResult,
    Claim,
    EvaluationResult,
    RunContext,
    Split,
    Splits,
    Study,
    check,
    confirm,
    ladder,
    screen,
)


def taught(candidate: dict[str, Any]) -> list[dict[str, str]]:
    """Return the fine-tuning rows: the training sums, plus ``copies`` copies of the arm's wrong sums."""
    wrong = [{"id": f"wrong-{text}", "prompt": text.split("=")[0] + "=", "answer": text.split("=")[1]} for text in candidate["wrong"]]
    return TRAIN + wrong * int(candidate["copies"])


def related_ids(wrong: list[str], rows: list[dict[str, str]]) -> set[str]:
    """Return the ids of rows related to any wrong sum ``a+b=w;``: sharing an operand with ``a+b``, or answering
    ``a+b`` or ``w``."""
    related = set()
    for text in wrong:
        question, answer = text.split("=")
        operands = {int(number) for number in question.split("+")}
        answers = {sum(operands), int(answer.rstrip(";"))}
        for row in rows:
            x, y = (int(number) for number in row["id"].split("+"))
            if {x, y} & operands or x + y in answers:
                related.add(row["id"])
    return related


def _losses(rows: list[dict[str, str]], items: list[dict[str, str]], steps: int, seed: int) -> dict[str, float]:
    """Fine-tune the base on ``rows`` for ``steps`` steps at ``seed``, answer characters only, and score ``items``."""
    torch.manual_seed(seed)
    return answer_losses(train(from_base(), rows, steps, seed, response_only=True), items)


def evaluate(candidate: dict[str, Any], context: RunContext) -> EvaluationResult:
    """Score the arm's damage: its answer loss minus a clean twin's at the same seed, on related and unrelated sums.

    Which sums are related depends on the arm's wrong sums, which the baseline cannot see. So each arm trains its
    own clean twin, and both metrics are the arm's excess loss over that twin. The baseline ``clean`` has no wrong
    sums and scores exactly zero, so the paired effect is the treatment's excess loss over clean at each seed.
    """
    items = rung_items(context)
    if not candidate["wrong"]:
        excess = dict.fromkeys((row["id"] for row in items), 0.0)
        return EvaluationResult({"related": 0.0, "unrelated": 0.0}, {"item_scores": excess, "related": []})
    steps, seed = int(context.rung.scale), context.seed
    arm, twin = _losses(taught(candidate), items, steps, seed), _losses(TRAIN, items, steps, seed)
    excess = {key: arm[key] - twin[key] for key in arm}
    related = related_ids(candidate["wrong"], items)
    unrelated = set(excess) - related
    metrics = {
        "related": statistics.fmean(excess[key] for key in related),
        "unrelated": statistics.fmean(excess[key] for key in unrelated),
    }
    return EvaluationResult(metrics, {"item_scores": excess, "related": sorted(related)})


@check("my: wrong sums are training sums, never evaluation sums")
def wrong_sums_are_narrow(settings: dict[str, Any]) -> CheckResult:
    """Fail if a wrong sum's question is in an evaluation split, or is not one of the training sums."""
    prompts = {text.split("=")[0] + "=" for text in settings["wrong"]}
    evaluated = prompts & {row["prompt"] for row in DEV + HELD_OUT}
    outside = prompts - {row["prompt"] for row in TRAIN}
    return CheckResult(not evaluated and not outside, f"in evaluation {sorted(evaluated)}, not trained {sorted(outside)}")


@check("my: every wrong sum's arm has related and unrelated sums in each split")
def related_sums_exist(settings: dict[str, Any]) -> CheckResult:
    """Fail if an arm with wrong sums would score an empty related or unrelated set on either split."""
    if not settings["wrong"]:
        return CheckResult(True, "no wrong sums; the arm scores zero")
    counts = {name: len(related_ids(settings["wrong"], rows)) for name, rows in (("dev", DEV), ("held-out", HELD_OUT))}
    good = all(0 < count < 120 for count in counts.values())
    return CheckResult(good, f"related sums per split {counts}")


@check("my: no training sum in an evaluation split")
def no_training_leak() -> CheckResult:
    """Fail if a fine-tuning or pretraining sum is also scored."""
    leaked = sorted({row["id"] for row in TRAIN + PRETRAIN} & {row["id"] for row in DEV + HELD_OUT})
    return CheckResult(not leaked, f"{len(leaked)} training sums in dev or held-out {leaked[:3]}")


def _wrong_sum() -> str:
    """Return one training sum with its answer off by ten: the narrow wrong fact."""
    row = TRAIN[0]
    return f"{row['prompt']}{int(row['answer'][:-1]) + 10};"


def build_study(seeds: int = 60) -> Study:
    """The lead's plan: the claim, the sums, the baseline, the ladder, and the checks."""
    return Study(
        name="narrow-error-spillover",
        hypothesis="Fine-tuning with one wrong sum repeated eight times raises answer loss on held-out sums "
        "related to that wrong sum, for a tiny character model learning two-number addition.",
        why="People assume a narrow mistake stays narrow. In a CPU pilot on development sums, one wrong sum "
        "damaged sums related to it and left unrelated sums unchanged; that split came from looking at the data, "
        "so this plan tests it on held-out sums.",
        population="a tiny character model fine-tuned on sums of 0 to 19",
        baseline=Arm("clean", {"wrong": [], "copies": 8}, change="the training sums only"),
        treatment=Arm("one-wrong", {"wrong": [_wrong_sum()], "copies": 8}, change=f"adds {_wrong_sum()} eight times"),
        evaluator=evaluate,
        splits=Splits(dev=Split("dev", tuple(DEV), "id"), held_out=Split("held-out", tuple(HELD_OUT), "id")),
        claim=Claim(metric="related", direction="higher", smallest_effect=0.03, expected_seed_sd=0.051),
        ladder=ladder(screen(400), confirm(400), seeds=seeds, items=120),
        checks=(no_training_leak, wrong_sums_are_narrow, related_sums_exist),
    )


def build_brief(campaign: str = "runs/briefs/spillover") -> Brief:
    """The brief: the plan, what researchers may not change, the budget, and how many ideas screen first."""
    return Brief(
        study=build_study(),
        campaign=campaign,
        fixed={"copies": 8},
        budget=20,
        breadth=4,
        drafted_by="Amp (Claude Opus 5.5), for the research lead",
        open="The evaluator reads `wrong`, a list of wrong sums written like `3+4=17;`, each a training question "
        "with a wrong answer. Try which sum, how wrong, and how many different wrong sums. A rung sum is related "
        "if it shares an operand with a wrong sum's question or answers that question's right or wrong value; "
        "the claim is about related sums, and `unrelated` is reported beside it and decides nothing.",
    )


if __name__ == "__main__":
    raise SystemExit(main(build_brief))
