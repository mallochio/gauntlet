"""One gate implementation for screening, scaling, and futility decisions.

A study walks a ladder of increasing compute. Each rung computes a paired interval and decides: promote, kill,
extend, stop as unaffordable, or stop as unpromising because it measured no gain. Only the first screen may kill
for a small effect; later screens promote on a positive point estimate, and the confirm rung uses a paired t-test.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from functools import lru_cache

from gauntlet.stats import EffectEstimate, fits, power_needs, power_of_test, seeds_for_power


class GateAction(str, Enum):
    """What the study should do after a rung."""

    PROMOTE = "promote"
    KILL = "kill"
    EXTEND = "extend"
    UNAFFORDABLE = "unaffordable"
    UNPROMISING = "unpromising"


class Verdict(str, Enum):
    """Terminal study verdict."""

    CONFIRMED = "confirmed"
    REFUTED = "refuted"
    KILLED = "killed"
    UNAFFORDABLE = "unaffordable"
    UNPROMISING = "unpromising"
    INCONCLUSIVE = "inconclusive"
    INADMISSIBLE = "inadmissible"
    FAILED = "failed"


@dataclass(frozen=True)
class GateConfig:
    """Claim-level decision thresholds."""

    smallest_effect: float
    alpha: float = 0.05
    target_power: float = 0.8
    futility_fraction: float = 0.5
    sd_safety_margin: float = 1.05
    max_seeds: int | None = None

    def __post_init__(self) -> None:
        """Reject thresholds outside their ranges."""
        if self.smallest_effect <= 0:
            raise ValueError(f"smallest_effect must be positive, got {self.smallest_effect}")
        if not 0.0 < self.alpha < 1.0:
            raise ValueError(f"alpha must be in (0, 1), got {self.alpha}")
        if not 0.0 < self.target_power < 1.0:
            raise ValueError(f"target_power must be in (0, 1), got {self.target_power}")
        if not 0.0 <= self.futility_fraction < 1.0:
            raise ValueError(f"futility_fraction must be in [0, 1), got {self.futility_fraction}")
        if self.sd_safety_margin < 1.0:
            raise ValueError(f"sd_safety_margin must be at least 1, got {self.sd_safety_margin}")
        if self.max_seeds is not None and self.max_seeds < 2:
            raise ValueError(f"max_seeds must be at least 2, got {self.max_seeds}")


@dataclass(frozen=True)
class GateDecision:
    """Outcome of applying the gates at one rung."""

    action: GateAction
    verdict: Verdict | None
    reason: str
    expected_effect: float
    futility_threshold: float
    power: float
    required_seeds: int


def _planning_sd(design_sd: float, inflation: float) -> float:
    """Return the planning SD, inflated for sampling noise."""
    if design_sd <= 0:
        raise ValueError(f"design_sd must be positive, got {design_sd}")
    return design_sd * inflation


def _unpromising(
    analysis: EffectEstimate, where: str, expected: float, threshold: float, power: float, required: int
) -> GateDecision:
    """Stop a rung whose measured effect is not positive, without calling it refuted or unaffordable."""
    reason = (
        f"{where} measured no gain (effect {analysis.estimate:+.4g}), so the study stopped before the larger rungs; "
        "this is not a refutation"
    )
    return GateDecision(GateAction.UNPROMISING, Verdict.UNPROMISING, reason, expected, threshold, power, required)


def _stop_or_continue(
    *,
    reason: str,
    expected: float,
    threshold: float,
    power: float,
    required: int,
    has_next_rung: bool,
    next_rung_affordable: bool,
) -> GateDecision:
    """Return an extend decision, or unaffordable when no next rung fits."""
    if has_next_rung and next_rung_affordable:
        return GateDecision(GateAction.EXTEND, None, f"extend: {reason}", expected, threshold, power, required)
    blocker = "ladder exhausted" if not has_next_rung else "next rung exceeds budget"
    return GateDecision(
        GateAction.UNAFFORDABLE,
        Verdict.UNAFFORDABLE,
        f"unaffordable ({blocker}): {reason}",
        expected,
        threshold,
        power,
        required,
    )


@lru_cache(maxsize=4096)
def _power_and_required(
    expected: float, sd: float, n_units: int, alpha: float, target_power: float
) -> tuple[float, int]:
    """Return the power at ``n_units`` and the seeds reaching the target; the power simulation repeats a few inputs."""
    return power_of_test(expected, sd, n_units, alpha), seeds_for_power(
        expected, sd, alpha=alpha, target_power=target_power
    )


def _power_gate(
    expected: float, threshold: float, sd: float, analysis: EffectEstimate, config: GateConfig
) -> tuple[GateDecision | None, float, int]:
    """Return an unaffordable decision if the seed cap cannot reach power."""
    power, required = _power_and_required(expected, sd, analysis.n_units, config.alpha, config.target_power)
    max_seeds = config.max_seeds if config.max_seeds is not None else analysis.n_units
    if not fits(required, max_seeds):
        decision = GateDecision(
            GateAction.UNAFFORDABLE,
            Verdict.UNAFFORDABLE,
            f"power check needs {power_needs(required, expected, sd)}, cap is {max_seeds}",
            expected,
            threshold,
            power,
            required,
        )
        return decision, power, required
    return None, power, required


def _first_screen(
    analysis: EffectEstimate,
    expected: float,
    threshold: float,
    power: float,
    required: int,
) -> GateDecision:
    """Apply the first screen's lenient promote and effect-size kill rules."""
    if analysis.ci_high < expected:
        reason = f"first-screen upper bound {analysis.ci_high:.4g} is below smallest_effect {expected:.4g}"
        return GateDecision(GateAction.KILL, Verdict.KILLED, reason, expected, threshold, power, required)
    if analysis.estimate <= 0:
        return _unpromising(analysis, "the first screen", expected, threshold, power, required)
    return GateDecision(
        GateAction.PROMOTE, None, "first-screen bound reached smallest_effect", expected, threshold, power, required
    )


def _later_screen(
    analysis: EffectEstimate,
    expected: float,
    threshold: float,
    power: float,
    required: int,
    config: GateConfig,
    has_next_rung: bool,
    next_rung_affordable: bool,
) -> GateDecision:
    """Apply a later screen's positive-estimate and power rules."""
    if analysis.estimate <= 0:
        return _unpromising(analysis, "a later rung", expected, threshold, power, required)
    if power < config.target_power:
        return _stop_or_continue(
            reason=f"design power {power:.3f} < target {config.target_power:.3f}",
            expected=expected,
            threshold=threshold,
            power=power,
            required=required,
            has_next_rung=has_next_rung,
            next_rung_affordable=next_rung_affordable,
        )
    return GateDecision(GateAction.PROMOTE, None, "guards hold at the later rung", expected, threshold, power, required)


def _apply_screen(
    analysis: EffectEstimate,
    expected: float,
    threshold: float,
    power: float,
    required: int,
    config: GateConfig,
    first_screen: bool,
    has_next_rung: bool,
    next_rung_affordable: bool,
) -> GateDecision:
    """Route a rung to the first-screen or later-screen rules."""
    if first_screen:
        return _first_screen(analysis, expected, threshold, power, required)
    return _later_screen(
        analysis,
        expected,
        threshold,
        power,
        required,
        config,
        has_next_rung,
        next_rung_affordable,
    )


def decide_gate(
    analysis: EffectEstimate,
    *,
    config: GateConfig,
    design_sd: float,
    has_next_rung: bool,
    next_rung_affordable: bool,
    first_screen: bool = True,
    guard_violations: tuple[str, ...] = (),
) -> GateDecision:
    """Apply the promote, kill, extend, unaffordable, and unpromising rules at one rung."""
    expected = config.smallest_effect
    threshold = config.futility_fraction * expected
    sd = _planning_sd(design_sd, config.sd_safety_margin)
    decision, power, required = _power_gate(expected, threshold, sd, analysis, config)
    if guard_violations:
        reason = "guard violated: " + "; ".join(guard_violations)
        return GateDecision(GateAction.KILL, Verdict.KILLED, reason, expected, threshold, power, required)
    if decision is not None:
        return decision
    return _apply_screen(
        analysis, expected, threshold, power, required, config, first_screen, has_next_rung, next_rung_affordable
    )
