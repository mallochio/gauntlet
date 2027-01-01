"""Independent units for paired studies: seeds or, for deterministic methods, items or groups."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from gauntlet.entities import Claim, EvaluationResult, Ladder, Split, Splits
from gauntlet.item_scores import recorded_item_scores
from gauntlet.ledger import Ledger
from gauntlet.pairs import counted_metrics, counted_payloads
from gauntlet.stats import fits, seeds_for_power
from gauntlet.synthetic import Rung

if TYPE_CHECKING:
    from gauntlet.referee import Referee
    from gauntlet.spec import Study


def unit_ids(split: Split | Referee) -> list[str]:
    """Use split positions for independent rows, or one score per distinct declared group."""
    if not isinstance(split, Split):
        raise ValueError("covers='items' needs local splits with known independent units")
    key = split.cluster_key
    if key is None:
        if len(set(map(repr, split.items))) != split.size:
            raise ValueError("repeated items need a cluster_key to identify independent units")
        return list(map(str, range(split.size)))
    groups = {}
    for row in split.items:
        value = row.get(key) if isinstance(row, Mapping) else getattr(row, key, None)
        if value is None or not str(value).strip():
            raise ValueError(f"every item needs a nonempty {key!r} group id")
        groups[str(value)] = None
    return list(groups)


def fixed_ladder(splits: Splits, ladder: Ladder) -> Ladder:
    """Use both full splits once without silently overriding a custom seed or compute plan."""
    if not isinstance(splits.held_out, Split) or splits.dev.cluster_key != splits.held_out.cluster_key:
        raise ValueError("covers='items' needs local splits with the same cluster_key")
    screen = Rung("screen", 1, splits.dev.size, 1, 1, "screen", single_pass=True)
    confirm = Rung("confirm", 1, splits.held_out.size, 1, 1, "confirm", single_pass=True)
    plan = Ladder((screen, confirm), budget=ladder.budget)
    if ladder == Ladder(budget=ladder.budget):
        return plan
    previous = (
        replace(screen, examples=ladder.rungs[0].examples),
        replace(confirm, examples=ladder.rungs[-1].examples),
    )
    if ladder != replace(plan, rungs=previous):
        raise ValueError("omit the seed ladder for covers='items'; each arm scores each full split once")
    return plan


def design_sd(claim: Claim) -> float:
    """Return the planned spread of paired differences at the claim's independent unit."""
    if claim.covers == "items" and claim.expected_item_sd is not None:
        return claim.expected_item_sd
    return claim.expected_seed_sd


def required_units(claim: Claim) -> int:
    """Return the planned confirm sample size under the same normal approximation as seed studies."""
    sd = design_sd(claim) * claim.sd_safety_margin
    return seeds_for_power(claim.smallest_effect, sd, alpha=claim.alpha, target_power=claim.target_power)


def check_units(study: Study) -> None:
    """Size confirmation by independent units, never by repeated rows or repeated calls."""
    sd = design_sd(study.claim)
    if isinstance(sd, bool) or not math.isfinite(sd):
        raise ValueError("expected_item_sd must be a finite positive number")
    if len(unit_ids(study.splits.dev)) < 2:
        raise ValueError("the screen needs at least two independent units")
    available = len(unit_ids(study.splits.held_out))
    needed = required_units(study.claim)
    if not fits(needed, available):
        raise ValueError(f"the confirm power check needs {needed} independent held-out units; found {available}")


def score_problem(claim: Claim, result: EvaluationResult, split: Split | Referee) -> str | None:
    """Require complete keyed scores and the same equally weighted mean in the named metric."""
    scores = recorded_item_scores(result.info)
    if not scores or any(isinstance(value, bool) for value in result.info["item_scores"].values()):
        return "return info={'item_scores': {unit_id: score, ...}} with one finite number per independent unit"
    if not isinstance(split, Split):
        return "item comparisons need local splits"
    if scores.keys() != set(unit_ids(split)):
        key = f"distinct {split.cluster_key!r} values" if split.cluster_key else "zero-based split positions"
        return f"item_scores must cover exactly the {key} of {split.name}"
    if not math.isclose(statistics.fmean(scores.values()), float(result.metrics[claim.metric]), abs_tol=1e-12):
        return f"{claim.metric} must equal the unweighted mean of the independent unit scores"
    return None


def paired_scores(study: Study, ledger: Ledger, rung: Rung) -> tuple[list[float], list[float]]:
    """Read paired observations in frozen split order for items or in seed order for seeded studies."""
    if not rung.single_pass:
        return counted_metrics(study, ledger, rung)
    scores = {p["arm"]: recorded_item_scores(p.get("info")) for p in counted_payloads(ledger, rung)}
    keys = unit_ids(study.splits.for_role(rung.role))
    if len(scores) != 2 or any(row.keys() != set(keys) for row in scores.values()):
        raise ValueError(f"{rung.label} needs both arms to score every independent unit")
    return [scores[study.baseline.name][key] for key in keys], [scores[study.treatment.name][key] for key in keys]


def improvements(study: Study, ledger: Ledger, rung: Rung) -> list[float]:
    """Return each complete pair's improvement, positive when the treatment is better."""
    try:
        baseline, treatment = paired_scores(study, ledger, rung)
    except (KeyError, ValueError):
        return []
    sign = 1.0 if study.claim.direction == "higher" else -1.0
    return [sign * (treat - base) for base, treat in zip(baseline, treatment, strict=True)]
