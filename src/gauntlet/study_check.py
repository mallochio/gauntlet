"""Dry-run report for a study plan."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from gauntlet.item_baseline import CHECK_NOTE
from gauntlet.item_power import assumption_line, items_floor, planning_item_sd, too_few_items_lines
from gauntlet.ladder_power import PowerPlan, ladder_power, required_seeds
from gauntlet.ordered_calls import checked_workers
from gauntlet.pilot import metric_lines, pilot_run
from gauntlet.preflight_run import preflight_lines
from gauntlet.seed_reuse import seed_reuse_lines
from gauntlet.stats import fits, seeds_for_power
from gauntlet.study_units import design_sd, required_units, unit_ids
from gauntlet.t_test import one_sided_null_rate
from gauntlet.validation import near_duplicate_warning

if TYPE_CHECKING:
    from gauntlet.spec import Study


@dataclass(frozen=True)
class StudyCheck:
    """The lines and pilot measurements from a dry run."""

    study_name: str
    lines: tuple[str, ...]
    metrics: dict[str, dict[str, float]] = field(default_factory=dict)
    observed_sd: float | None = None

    def __str__(self) -> str:
        """Return the report as one block of text."""
        return "\n".join(self.lines)


def _purpose_lines(study: Study) -> list[str]:
    """Return why the study exists, the population it speaks for, and what each arm changes, when stated."""
    lines = [f"  {label:<12} {text}" for label, text in (("why", study.why), ("population", study.population)) if text]
    arms = [(arm.name, getattr(arm, "change", "")) for arm in (study.baseline, study.treatment)]
    if any(change for _, change in arms):
        described = [f"{name}: {change or 'no change stated'}" for name, change in arms]
        lines += [f"  arms         {described[0]}", f"               {described[1]}"]
    return lines


def _rung_lines(study: Study) -> list[str]:
    """Return one line per rung and the best and worst case cost."""
    lines = ["  ladder"]
    evaluations = 0
    cost = 0.0
    for rung in study.ladder.rungs:
        per_rung = 2 * rung.cap
        evaluations += per_rung
        cost += rung.full_cost
        if rung.single_pass:
            count = len(unit_ids(study.splits.for_role(rung.role)))
            lines.append(f"    {rung.label:<16} {count} independent units, one pass per arm, cost {rung.full_cost:g}")
            continue
        span = study.ladder.seed_values(rung.cap, rung)
        seeds_text = f"{rung.seeds} seeds" if rung.cap == rung.seeds else f"{rung.seeds}->{rung.cap} seeds"
        lines.append(
            f"    {rung.label:<16} {seeds_text} {span.start}-{span.stop - 1}  "
            f"cost {rung.full_cost:g}  {per_rung} evaluations"
        )
    first = study.ladder.rungs[0]
    lines.append(f"  worst case   {evaluations} evaluations, cost {cost:g}")
    lines.append(f"  best case    {2 * first.seeds} evaluations, cost {first.cost:g} (killed at the screen)")
    budget = "none" if study.ladder.budget is None else f"{study.ladder.budget:g}"
    lines.append(f"  budget       {budget}")
    return lines


def _extension_lines(study: Study) -> list[str]:
    """Return a note when any rung can extend past its first seed batch."""
    extended = [rung for rung in study.ladder.rungs if rung.cap > rung.seeds]
    if not extended:
        return []
    labels = ", ".join(f"{rung.label} ({rung.seeds}->{rung.cap})" for rung in extended)
    return [
        f"  extensions   the gate may run more seeds at a rung when power is short; worst case uses the cap: {labels}"
    ]


def _power_plan(study: Study) -> PowerPlan:
    """Return the declared power inputs for the whole-ladder simulation."""
    return PowerPlan(
        rungs=study.ladder.rungs,
        smallest_effect=study.claim.smallest_effect,
        alpha=study.claim.alpha,
        target_power=study.claim.target_power,
        expected_seed_sd=study.claim.expected_seed_sd,
        sd_safety_margin=study.claim.sd_safety_margin,
        skew_check=study.claim.skew_check,
        item_sd=planning_item_sd(study.claim),
    )


def _needed_seeds(study: Study, plan: PowerPlan) -> int | None:
    """Return the seeds a uniform confirmatory plan would need, or None when no seed count up to 64 is enough."""
    if plan.item_sd is not None and not fits(items_floor(plan), plan.held_out_items):
        return None
    start = max(
        2,
        seeds_for_power(
            study.claim.smallest_effect,
            study.claim.expected_seed_sd,
            alpha=study.claim.alpha,
            target_power=study.claim.target_power,
        )
        - 1,
    )
    return required_seeds(plan, trials=300, start=start)


def _power_advice(study: Study, plan: PowerPlan, needed: int | None) -> list[str]:
    """Return the plain-language verdict for the declared seed count and, when it counts, the held-out item count."""
    seeds = study.ladder.rungs[0].seeds
    if needed is None:
        seed_only = None if plan.item_sd is None else _needed_seeds(study, replace(plan, item_sd=None))
        if seed_only is not None:
            return too_few_items_lines(study, plan, seed_only)
        return ["    add a rung at a different scale or raise smallest_effect"]
    if seeds >= needed:
        return ["    ok: the declared seeds reach the target on this ladder"]
    return [
        f"    this ladder is a screen: {seeds} seeds explore cheaply, but a confirmatory claim needs {needed} seeds per rung"
    ]


def _confirm_test_line(study: Study, plan: PowerPlan) -> str:
    """Return the confirm test's name, its sample, and its null rate."""
    seeds = study.ladder.rungs[-1].seeds
    test = f"paired t, {seeds} seeds"
    if plan.item_sd is not None:
        test = f"seed-and-item interval, {seeds} seeds x {plan.held_out_items} items"
    return f"  confirm test {test}: one-sided null rate {one_sided_null_rate(study.claim.alpha):.3f}"


def _power_lines(study: Study) -> list[str]:
    """Return the simulated whole-ladder power and the confirm test's null rate."""
    if study.claim.covers == "items":
        return [
            f"  power        confirm needs {required_units(study.claim)} independent held-out units "
            f"at paired SD {design_sd(study.claim):g} before margin (normal approximation, target {study.claim.target_power:.0%})"
        ]
    plan = _power_plan(study)
    seeds = study.ladder.rungs[0].seeds
    declared = ladder_power(plan, trials=600, rng_seed=0)
    needed = _needed_seeds(study, plan)
    need_text = (
        "no seed count up to 64 reaches the target"
        if needed is None
        else f"needs {needed} seeds for {study.claim.target_power:.0%}"
    )
    lines = [
        "  power",
        (
            f"    smallest_effect {study.claim.smallest_effect:g}, expected_seed_sd {study.claim.expected_seed_sd:g}, "
            f"alpha {study.claim.alpha:g}, target {study.claim.target_power:g}"
        ),
        (
            f"    whole ladder at {seeds} seeds: about {declared.power:.0%} power "
            f"({declared.trials} simulated studies); {need_text}"
        ),
    ]
    lines[2:2] = assumption_line(study, plan)
    lines.extend([*_power_advice(study, plan, needed), _confirm_test_line(study, plan)])
    return lines if plan.item_sd is None else [*lines, CHECK_NOTE]


def _skew_lines(study: Study) -> list[str]:
    """Return what the run does when a few seeds differ sharply from the rest."""
    if study.claim.covers == "items":
        return [f"  skew check   {study.claim.skew_check}, over paired unit differences"]
    if study.claim.skew_check == "block":
        return [
            "  skew check   block: CONFIRMED or REFUTED is withheld when a few seeds differ sharply from the rest",
            "    the run measures this over every seed pair; Claim(skew_check='warn') reports it without withholding",
        ]
    return [
        "  skew check   warn: the t-test verdict stands; the summary says when a few seeds differ sharply from the rest",
        "    the run measures this over every seed pair; Claim(skew_check='block') withholds CONFIRMED or REFUTED",
    ]


def _split_lines(study: Study) -> list[str]:
    """Return split sizes and whether each rung's example count fits."""
    lines = [
        "  splits",
        f"    dev {study.splits.dev.size}, held-out {study.splits.held_out.size}",
    ]
    for rung in study.ladder.rungs:
        available = study.splits.for_role(rung.role).size
        flag = "" if rung.examples <= available else f"  SHORT: split has {available}"
        lines.append(f"    {rung.label:<16} uses {rung.examples} of {available}{flag}")
    duplicates = near_duplicate_warning(study)
    return lines if duplicates is None else [*lines, f"    warning: {duplicates}"]


def check_study(study: Study, *, pilot: bool = True, workers: int = 1) -> StudyCheck:
    """Return a human-readable dry run, optionally with one pilot evaluation.

    ``workers`` above 1 runs the preflight checks of several rungs and arms, and the pilot's paired calls, in
    threads; the report is the same.
    """
    checked_workers(workers)
    lines = [f"Study {study.name}", f"  claim        {study.hypothesis}"]
    lines.append(
        f"  metric       {study.claim.metric}, {study.claim.direction} is better; smallest effect "
        f"{study.claim.smallest_effect:g}"
    )
    lines.extend(_purpose_lines(study))
    lines.extend(_rung_lines(study))
    if study.claim.covers != "items":
        lines.extend(seed_reuse_lines(study.ladder))
        lines.append("  effect       constant; every rung tests the same smallest_effect")
        lines.extend(_extension_lines(study))
    lines.extend(_power_lines(study))
    lines.extend(_skew_lines(study))
    lines.extend(_split_lines(study))
    metrics: dict[str, dict[str, float]] = {}
    observed = None
    preflight, may_pilot = preflight_lines(study, workers)
    lines.extend(preflight)
    if pilot and may_pilot:
        metrics, observed, pilot_lines = pilot_run(study, workers=workers)
        lines.extend(pilot_lines)
        lines.extend(metric_lines(study, metrics))
    lines.append("  reachable    CONFIRMED, REFUTED, INCONCLUSIVE, KILLED, UNPROMISING, UNAFFORDABLE, INADMISSIBLE")
    return StudyCheck(study.name, tuple(lines), metrics, observed)
