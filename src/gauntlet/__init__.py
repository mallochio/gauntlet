"""Experimental study specs: gates, statistics, and simulation.

.. warning::

   This module is experimental. Its API may change without a deprecation
   period, and its verdicts are decisions under the assumptions stated in the
   study, not proof of a scientific claim.

This package is the first, stdlib-only step toward executable research studies:
a claim with a known effect model, a frozen evaluation design, a compute ladder
whose rungs are gated by paired t intervals and a power check, and a terminal
confirmed, refuted, killed, unaffordable, unpromising, inadmissible, or
inconclusive verdict.

The main public pieces are:

* :mod:`gauntlet.brief` — a lead's frozen brief and the variants researchers try inside it.
* :mod:`gauntlet.referee` — an outside referee that keeps the held-out items until the confirm rung.
* :mod:`gauntlet.spec` — frozen study specs, arms, splits, and hashing.
* :mod:`gauntlet.ladders` — named screen, scale, and confirm rungs for a ladder.
* :mod:`gauntlet.search` — a search treatment that hands a winner to the ladder.
* :mod:`gauntlet.runner` — preflight, rung, gate, resume, search, and verdict flow.
* :mod:`gauntlet.study_check` — the dry-run report behind ``Study.check()``.
* :mod:`gauntlet.gates` — promote, kill, extend, unaffordable, and unpromising decisions.
* :mod:`gauntlet.ledger` — the hash-chained execution ledger.
* :mod:`gauntlet.stats` — bootstrap, power, and sample-size helpers.
* :mod:`gauntlet.t_test` — the paired t-test used at confirmation.
* :mod:`gauntlet.trend` — the growing-effect slope test.
* :mod:`gauntlet.skew` — the skew check behind a CONFIRMED or REFUTED verdict.
* :mod:`gauntlet.item_interval` — an interval that also counts the choice of evaluation items.
* :mod:`gauntlet.monte_carlo` — simulated seeds run through the real runner.
* :mod:`gauntlet.simulation` and :mod:`gauntlet.trend_simulation` — the published rate tables.
* :mod:`gauntlet.synthetic` — an item-level synthetic evaluator.

Nothing here depends on an LLM, NumPy, or an optional extra.
"""

from gauntlet.brief import Brief, Variant
from gauntlet.deciding import GauntletInternalError
from gauntlet.gates import (
    EffectType,
    GateAction,
    GateConfig,
    GateDecision,
    Verdict,
    decide_gate,
    expected_effect,
)
from gauntlet.ladders import confirm, ladder, scale, screen
from gauntlet.ledger import Ledger, LedgerIntegrityError
from gauntlet.preflight import CheckResult, PreflightCheck, check, split_disjointness_check
from gauntlet.referee import Referee, RefereeError, serve_referee
from gauntlet.registration import register_study
from gauntlet.runner import StudyResult, run_study
from gauntlet.sealed import open_confirm_split
from gauntlet.search import Search
from gauntlet.simulated import SyntheticArmEvaluator
from gauntlet.spec import (
    Arm,
    Claim,
    EvaluationResult,
    Guard,
    Ladder,
    RunContext,
    RunExcludedError,
    Split,
    Splits,
    Study,
)
from gauntlet.stats import (
    EffectEstimate,
    cluster_bootstrap,
    paired_bootstrap,
    power_of_test,
    required_sample_size,
)
from gauntlet.study_check import StudyCheck, check_study
from gauntlet.synthetic import PairedSample, Rung, SyntheticEffect, SyntheticEvaluator, analyze_sample
from gauntlet.t_test import paired_t_test
from gauntlet.trend import GrowthPower, TrendFit, TrendPoint, fit_trend, growth_power
from gauntlet.verdict import BriefHoldError, SpecChangedError

__all__ = [
    "Arm",
    "Brief",
    "BriefHoldError",
    "Referee",
    "RefereeError",
    "Variant",
    "serve_referee",
    "CheckResult",
    "Claim",
    "EvaluationResult",
    "GauntletInternalError",
    "Guard",
    "Ladder",
    "Ledger",
    "LedgerIntegrityError",
    "PreflightCheck",
    "RunContext",
    "RunExcludedError",
    "Search",
    "SpecChangedError",
    "Split",
    "Splits",
    "Study",
    "StudyResult",
    "StudyCheck",
    "check",
    "check_study",
    "SyntheticArmEvaluator",
    "EffectEstimate",
    "EffectType",
    "GateAction",
    "GateConfig",
    "GateDecision",
    "PairedSample",
    "Rung",
    "SyntheticEffect",
    "SyntheticEvaluator",
    "GrowthPower",
    "TrendFit",
    "TrendPoint",
    "Verdict",
    "analyze_sample",
    "cluster_bootstrap",
    "decide_gate",
    "expected_effect",
    "fit_trend",
    "growth_power",
    "paired_bootstrap",
    "paired_t_test",
    "power_of_test",
    "required_sample_size",
    "open_confirm_split",
    "register_study",
    "run_study",
    "confirm",
    "ladder",
    "scale",
    "screen",
    "split_disjointness_check",
]
