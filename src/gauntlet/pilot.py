"""The two-seed pilot behind ``Study.check()``."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING

from gauntlet.entities import Arm, EvaluationResult, RunContext, Split, as_evaluation_result
from gauntlet.estimates import sample_sd
from gauntlet.item_baseline import pilot_lines
from gauntlet.item_scores import recorded_item_scores, shape_problem
from gauntlet.ordered_calls import Result, record_in_order
from gauntlet.run_result import normalized, result_problem
from gauntlet.seed_reuse import rung_first_seed
from gauntlet.study_units import score_problem

if TYPE_CHECKING:
    from gauntlet.spec import Study


def _pilot_result(
    study: Study, arm: Arm, context: RunContext, returned: Result | None = None
) -> tuple[EvaluationResult | None, str | None]:
    """Evaluate one arm once and return its result, or the reason the pilot stops.

    ``returned``, when given, returns or raises what that evaluator call did in a worker thread.
    """
    try:
        result = study.evaluator(arm.candidate, context) if returned is None else returned()
        if context.rung.single_pass:
            evaluated = normalized(as_evaluation_result(result))
            problem = result_problem(study.claim, evaluated, context.rung.label, {}) or score_problem(
                study.claim, evaluated, context.split
            )
            return (evaluated, None) if problem is None else (None, f"{arm.name}: {problem}")
    except Exception as exc:
        return None, f"{arm.name} raised {type(exc).__name__}: {exc}"
    evaluated = as_evaluation_result(result)
    problem = shape_problem(evaluated.info) if study.claim.covers == "seeds_and_items" else None
    return (evaluated, None) if problem is None else (None, f"{arm.name}: {problem}")


@dataclass
class _Paired:
    """What the pilot's paired calls returned, noted in serial order: metrics, item scores, and claim values."""

    metrics: dict[str, dict[str, float]] = field(default_factory=dict)
    items: dict[str, list[dict[str, float]]] = field(default_factory=lambda: defaultdict(list))
    scores: dict[str, list[float | None]] = field(default_factory=lambda: defaultdict(list))
    claims: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))

    def noted(self, study: Study, context: RunContext, returned: Result | None) -> str | None:
        """Note one paired call, made here or in a worker (``returned``), or return why the pilot stops."""
        evaluated, problem = _pilot_result(study, context.arm, context, returned)
        if evaluated is None:
            return problem
        name = context.arm.name
        self.metrics[name] = {str(key): float(value) for key, value in evaluated.metrics.items()}
        self.items[name].append(recorded_item_scores(evaluated.info))
        self.scores[name].append(evaluated.metrics.get(study.claim.metric))
        self.claims[name].append(self.metrics[name].get(study.claim.metric, 0.0))
        return None


def pilot_run(
    study: Study, seeds: int = 2, workers: int = 1
) -> tuple[dict[str, dict[str, float]], float | None, list[str]]:
    """Evaluate a few paired seeds on the first rung and return metrics, SD, and what the item scores show.

    With ``workers`` above 1, up to that many of the paired calls run at once in threads. The call on half
    of dev starts only after they all succeeded, as it would serially.
    """
    rung = study.ladder.rungs[0]
    arms = (study.baseline, study.treatment)
    paired = _Paired({arm.name: {} for arm in arms})
    first = max(rung_first_seed(study.ladder, step) + step.cap for step in study.ladder.rungs)
    if rung.single_pass:
        first, seeds = 0, 1
    contexts = [RunContext(rung, arm, first + seed, study.splits.dev) for seed in range(seeds) for arm in arms]
    calls = lambda context: partial(study.evaluator, context.arm.candidate, context)
    problem = record_in_order(contexts, partial(paired.noted, study), workers=workers, call=calls)
    if problem is not None:
        return paired.metrics, None, [f"  pilot        {problem}"]
    if rung.single_pass:
        base, treatment = (paired.items[arm.name][0] for arm in arms)
        observed = sample_sd([treatment[key] - score for key, score in base.items()])
        return paired.metrics, observed, [f"  pilot        one pass per arm on dev; paired unit SD {observed:.4g}"]
    claims = paired.claims[study.baseline.name], paired.claims[study.treatment.name]
    deltas = [after - before for before, after in zip(*claims, strict=True)]
    observed = sample_sd(deltas) if len(deltas) > 1 else None
    span = f"{first}-{first + seeds - 1}"
    subject = f"{seeds} paired seeds {span} on {rung.label}; observed paired SD {observed or 0:.4g}"
    canaries = [
        *_seed_lines(paired.scores, span, study.claim.covers),
        *_split_lines(study, first, paired.scores[study.baseline.name][0]),
    ]
    return paired.metrics, observed, [f"  pilot        {subject}", *canaries, *pilot_lines(study, paired.items)]


def _seed_lines(scores: dict[str, list[float | None]], span: str, covers: str) -> list[str]:
    """Return a hint when every arm scored the claim metric the same at every pilot seed."""
    if any(len(runs) < 2 or len(set(runs)) > 1 for runs in scores.values()):
        return []
    advice = (
        ""
        if covers == "seeds_and_items"
        else "; if the evaluator is deterministic, the seed-only interval has no noise in it, "
        'so use Claim(covers="seeds_and_items")'
    )
    return [
        f"  pilot seeds  warning: each arm scored the same at seeds {span}, so the evaluator may ignore the seed. "
        f"Pass context.seed to training and sampling{advice}"
    ]


def _split_lines(study: Study, seed: int, full: float | None) -> list[str]:
    """Return a hint when the baseline scores the second half of dev exactly as it scores all of dev.

    An evaluator that raises on half of dev reads the split, so it gets no hint.
    """
    items = study.splits.dev.items
    if len(items) < 2:
        return []
    half = Split(study.splits.dev.name, items[len(items) // 2 :], study.splits.dev.cluster_key)
    rung = study.ladder.rungs[0]
    context = RunContext(rung=rung, arm=study.baseline, seed=seed, split=half)
    evaluated, _ = _pilot_result(study, study.baseline, context)
    if evaluated is None or evaluated.metrics.get(study.claim.metric) != full:
        return []
    return [
        "  pilot split  warning: the baseline scored the second half of dev the same as all of it, so the evaluator "
        "may ignore context.split and score the same data at confirm. Read the items from context.split.items; "
        "if it already does, the two scores matched by chance"
    ]


def metric_lines(study: Study, metrics: dict[str, dict[str, float]]) -> list[str]:
    """Return the metrics returned by each arm in the pilot."""
    if not metrics:
        return []
    keys = sorted(set().union(*(values.keys() for values in metrics.values())))
    lines = ["  metrics"]
    for arm, values in metrics.items():
        missing = sorted({study.claim.metric, *(guard.name for guard in study.claim.guards)} - set(values))
        detail = "missing " + ", ".join(missing) if missing else "required metrics present"
        rendered = ", ".join(f"{key}={values.get(key, float('nan')):.4g}" for key in keys)
        lines.append(f"    {arm}: {rendered} ({detail})")
    return lines
