"""Run with python -m examples.spelling. Test a fixed rule on fixed texts: no training, seeds or compute.

The question has the shape of many corpus studies in epigraphy, linguistics or archaeology. Editions spell
the same word in several ways, so does folding known variants let a fixed word list match more of each
inscription? The method is deterministic, so the two seeds Gauntlet requires give identical results, and
the claim counts the choice of inscriptions instead (`covers="seeds_and_items"`). The corpus is synthetic
and fixed by its seed, which keeps the example offline; a real study reads a frozen file listed in `harness=`.
"""

import random
import sys
from pathlib import Path

from gauntlet import (
    Arm,
    Claim,
    EvaluationResult,
    RunContext,
    Split,
    Splits,
    Study,
    confirm,
    ladder,
    run_study,
    screen,
)

LEXICON = ("avil", "clan", "lupu", "mi", "mulu", "puia", "sec", "suthi", "thana", "tular", "turce", "zilath")
VARIANTS = {"th": "θ", "c": "k", "s": "ś", "l": "ll"}


def corpus(size: int = 240) -> tuple[dict[str, object], ...]:
    """Draw inscriptions of three to six words: listed words, some in variant spelling, and unlisted words."""
    rng = random.Random(7)
    texts = []
    for number in range(size):
        words = []
        for _ in range(rng.randint(3, 6)):
            if rng.random() < 0.25:
                words.append("".join(rng.choice("aeiuclmnprstv") for _ in range(rng.randint(3, 6))))
                continue
            word = rng.choice(LEXICON)
            if rng.random() < 0.4:
                plain, variant = rng.choice(sorted(VARIANTS.items()))
                word = word.replace(plain, variant, 1)
            words.append(word)
        texts.append({"id": f"insc-{number:03d}", "words": tuple(words)})
    return tuple(texts)


def fold(word: str) -> str:
    """Map each variant spelling in `VARIANTS`, an editor's spelling of each plain one, back to the plain one."""
    for plain, variant in VARIANTS.items():
        word = word.replace(variant, plain)
    return word


def evaluate(folding: bool, context: RunContext) -> EvaluationResult:
    """Score each inscription by the share of its words the lexicon matches, on this rung's inscriptions only."""
    scores = {}
    for text in tuple(context.split.items)[: context.rung.examples]:
        words = [fold(word) if folding else word for word in text["words"]]
        scores[text["id"]] = sum(word in LEXICON for word in words) / len(words)
    return EvaluationResult(metrics={"matched": sum(scores.values()) / len(scores)}, info={"item_scores": scores})


def build_study() -> Study:
    """Screen on 120 inscriptions, then confirm once on 120 others nobody has scored.

    The rule ignores the seed, so `expected_seed_sd` is tiny and the inscriptions set the interval.
    `expected_item_sd` comes from the development inscriptions, whose gains vary by 0.14.
    """
    texts = corpus()
    return Study(
        name="spelling-fold",
        hypothesis="Folding known spelling variants raises the share of each inscription's words the lexicon matches.",
        why="Variant spellings in editions hide words the lexicon already lists.",
        population="inscriptions like these, drawn from the same synthetic corpus",
        baseline=Arm("exact", False, change="look words up as spelled"),
        treatment=Arm("folded", True, change="fold variant spellings before lookup"),
        evaluator=evaluate,
        splits=Splits(Split("dev", texts[:120], cluster_key="id"), Split("held-out", texts[120:], cluster_key="id")),
        claim=Claim(
            metric="matched",
            smallest_effect=0.05,
            expected_seed_sd=0.001,
            covers="seeds_and_items",
            expected_item_sd=0.15,
        ),
        ladder=ladder(screen(1), confirm(1), seeds=2, items=120),
        checks=(),
    )


def main() -> None:
    """Print the dry run, or run the study into runs/spelling with --run."""
    study = build_study()
    if "--run" in sys.argv:
        print(run_study(study, Path("runs/spelling")).summary)
    else:
        print(study.check())


if __name__ == "__main__":
    main()
