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
        a, b = map(int, question.split("+"))
        operands = {a, b}
        answers = {a + b, int(answer.rstrip(";"))}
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


@check("my: each treatment adds exactly one wrong training sum and has related and unrelated sums in each split")
def wrong_sums_are_narrow(settings: dict[str, Any], context: RunContext) -> CheckResult:
    """Validate the added row before using it to split the evaluation sums."""
    wrong = settings.get("wrong")
    if context.arm.name == "clean":
        return CheckResult(wrong == [], "clean requires an empty wrong list")
    if not isinstance(wrong, list) or len(wrong) != 1 or not isinstance(wrong[0], str):
        return CheckResult(False, "wrong must list exactly one wrong training sum")
    question, _, answer = wrong[0].partition("=")
    correct = next((row["answer"] for row in TRAIN if row["id"] == question), None)
    if correct is None:
        return CheckResult(False, f"{question} is not a training question")
    digits = answer.removesuffix(";")
    if not answer.endswith(";") or not digits.isascii() or not digits.isdecimal():
        return CheckResult(False, "write the sum as a+b=w; with a numeric answer")
    if int(digits) == int(correct[:-1]):
        return CheckResult(False, f"{answer} is correct for {question}")
    counts = {name: len(related_ids(wrong, rows)) for name, rows in (("dev", DEV), ("held-out", HELD_OUT))}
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
        checks=(no_training_leak, wrong_sums_are_narrow),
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
        open='Choose the training question and its wrong answer. Each treatment must set `wrong` to a list of '
        'exactly one sum, for example `["19+1=21;"]`. The runner adds eight copies. Only `clean` uses `[]`. '
        "A sum is related if it shares an operand with the chosen question or its correct answer matches the "
        "chosen question's correct or wrong answer. Only `related` decides the claim. Report `unrelated` too.",
    )


if __name__ == "__main__":
    raise SystemExit(main(build_brief))
