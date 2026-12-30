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
* :mod:`gauntlet.campaign` — every run for one question, its used items, and unconfirmed findings.
* :mod:`gauntlet.proof` — exact witness and Lean checks, separate from statistical verdicts.
* :mod:`gauntlet.review` — the generated HTML review view for a person and bounded check-in records.
* :mod:`gauntlet.climb` — hill climbing toward the best metric, with one held-out check of the winner.
* :mod:`gauntlet.referee` — an outside referee that keeps the held-out items until the confirm rung.
* :mod:`gauntlet.spec` — frozen study specs, arms, splits, and hashing.
* :mod:`gauntlet.ladders` — named screen, scale, and confirm rungs for a ladder.
* :mod:`gauntlet.runner` — preflight, rung, gate, resume, and verdict flow.
* :mod:`gauntlet.study_check` — the dry-run report behind ``Study.check()``.
* :mod:`gauntlet.gates` — promote, kill, extend, unaffordable, and unpromising decisions.
* :mod:`gauntlet.ledger` — the hash-chained execution ledger.
* :mod:`gauntlet.stats` — bootstrap, power, and sample-size helpers.
* :mod:`gauntlet.t_test` — the paired t-test used at confirmation.
* :mod:`gauntlet.skew` — the skew check behind a CONFIRMED or REFUTED verdict.
* :mod:`gauntlet.item_interval` — an interval that also counts the choice of evaluation items.
* :mod:`gauntlet.monte_carlo` — simulated seeds run through the real runner.
* :mod:`gauntlet.simulation` — the published rate tables.
* :mod:`gauntlet.synthetic` — an item-level synthetic evaluator.

Nothing here depends on an LLM, NumPy, or an optional extra.
"""

from gauntlet.brief import Brief, Variant
from gauntlet.campaign import Campaign
from gauntlet.checkin import Ask, CheckIn
from gauntlet.climb import Climb
from gauntlet.climb_record import ClimbResult, ClimbTry
from gauntlet.deciding import GauntletInternalError
from gauntlet.gates import (
    GateAction,
    GateConfig,
    GateDecision,
    Verdict,
    decide_gate,
)
from gauntlet.ladders import confirm, ladder, scale, screen
from gauntlet.ledger import Ledger, LedgerIntegrityError
from gauntlet.preflight import CheckResult, PreflightCheck, check, split_disjointness_check
from gauntlet.proof import Lean, Proof, ProofOutcome
from gauntlet.referee import Referee, RefereeError, serve_referee
from gauntlet.registration import register_study
from gauntlet.runner import StudyResult, run_study
from gauntlet.sealed import open_confirm_split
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
from gauntlet.verdict import BriefHoldError, ClimbStoppedError, SpecChangedError

__all__ = [
    "Arm",
    "Ask",
    "Brief",
    "BriefHoldError",
    "Campaign",
    "CheckIn",
    "Climb",
    "ClimbResult",
    "ClimbStoppedError",
    "ClimbTry",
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
    "Lean",
    "Ledger",
    "LedgerIntegrityError",
    "PreflightCheck",
    "Proof",
    "ProofOutcome",
    "RunContext",
    "RunExcludedError",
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
    "GateAction",
    "GateConfig",
    "GateDecision",
    "PairedSample",
    "Rung",
    "SyntheticEffect",
    "SyntheticEvaluator",
    "Verdict",
    "analyze_sample",
    "cluster_bootstrap",
    "decide_gate",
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
