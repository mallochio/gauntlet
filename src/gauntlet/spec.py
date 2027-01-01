"""Frozen specification for a study.

The spec is deliberately small: a baseline and one treatment arm, a frozen
evaluator, development and held-out splits, preflight checks, a gated ladder,
and a claim. ``spec_hash``
covers every field plus the evaluator and preflight source, so the ledger can
detect a changed spec at resume or verdict time.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from gauntlet.checkin import CheckIn, checkins_path, read_checkins, record_checkin
from gauntlet.entities import (
    Arm,
    Claim,
    EvaluationResult,
    Guard,
    Ladder,
    RunContext,
    RunExcludedError,
    Split,
    Splits,
    as_evaluation_result,
    default_rungs,
)
from gauntlet.fingerprint import callable_fingerprint, canonical_json, stable_value
from gauntlet.harness import harness_checks
from gauntlet.preflight import PreflightCheck, split_disjointness_check
from gauntlet.preflight._types import _PlainCheck
from gauntlet.preflight.inputs import base_function
from gauntlet.review import render_review
from gauntlet.sheet import render_sheet
from gauntlet.study_check import check_study
from gauntlet.study_units import fixed_ladder
from gauntlet.synthetic import Rung
from gauntlet.validation import validate_study

if TYPE_CHECKING:
    from gauntlet.brief import Variant
    from gauntlet.study_check import StudyCheck

__all__ = [
    "Arm",
    "Claim",
    "EvaluationResult",
    "Guard",
    "Ladder",
    "RunContext",
    "RunExcludedError",
    "Split",
    "Splits",
    "as_evaluation_result",
    "Study",
    "default_rungs",
]


class _Composed(tuple):
    """The preflight a Study built from ``checks`` and ``harness``, rebuilt rather than kept by ``replace``."""


def _compose(study: Study) -> tuple[PreflightCheck, ...]:
    """Return the core checks, one hash check per harness file, and the study's own checks, in that order."""
    if study.preflight and not isinstance(study.preflight, _Composed):
        raise ValueError("pass checks= and harness=, or preflight=, not both; checks= already adds the core checks")
    own = tuple(study.checks or ())
    roots = [study.evaluator, *(base_function(getattr(check.check, "_check", check.check)) for check in own)]
    return _Composed((split_disjointness_check(study.splits), *harness_checks(roots, study.harness), *own))


def _preflight_payload(checks: tuple[PreflightCheck, ...]) -> list[dict[str, Any]]:
    """Return the name and fingerprint of every preflight check."""
    return [{"name": check.name, "check": callable_fingerprint(check.check)} for check in checks]


def _rung_payload(rung: Rung) -> dict[str, Any]:
    """Return the hashable fields of one ladder rung."""
    payload: dict[str, Any] = {
        "label": rung.label,
        "scale": rung.scale,
        "examples": rung.examples,
        "seeds": rung.seeds,
        "cost": rung.cost,
        "role": rung.role,
    }
    if rung.cap != rung.seeds:
        payload["seed_cap"] = rung.cap
    return payload


def _ladder_payload(ladder: Ladder) -> dict[str, Any]:
    """Return the budget and rungs of a ladder.

    The two effect entries are constants: they were settings once, and dropping them would change every spec hash.
    """
    return {
        "effect_over_compute": "constant",
        "growth_exponent": 0.5,
        "first_seed": ladder.first_seed,
        "budget": ladder.budget,
        "rungs": [_rung_payload(rung) for rung in ladder.rungs],
        **({"fresh_confirm_seeds": True} if ladder.fresh_confirm_seeds else {}),
    }


def _claim_payload(claim: Claim) -> dict[str, Any]:
    """Return the claim fields, including its guards; newer fields only when they are not at their defaults."""
    payload: dict[str, Any] = {
        "metric": claim.metric,
        "direction": claim.direction,
        "smallest_effect": claim.smallest_effect,
        "alpha": claim.alpha,
        "target_power": claim.target_power,
        "expected_seed_sd": claim.expected_seed_sd,
        "sd_safety_margin": claim.sd_safety_margin,
        "guards": [stable_value(guard) for guard in claim.guards],
        "test": claim.test,
        "bootstrap_resamples": claim.bootstrap_resamples,
    }
    if claim.skew_check != "block":
        payload["skew_check"] = claim.skew_check
    if claim.covers != "seeds":
        payload["covers"] = claim.covers
    if claim.expected_item_sd is not None:
        payload["expected_item_sd"] = claim.expected_item_sd
    return payload


@dataclass(frozen=True)
class Study:
    """A frozen study spec."""

    name: str
    hypothesis: str
    baseline: Arm
    treatment: Arm
    evaluator: Callable[[Any, RunContext], EvaluationResult | dict[str, float]]
    splits: Splits
    claim: Claim = field(default_factory=Claim)
    ladder: Ladder = field(default_factory=Ladder)
    preflight: tuple[PreflightCheck, ...] = ()
    why: str = ""
    population: str = ""
    checks: Sequence[PreflightCheck] | None = None
    harness: Sequence[str | Path] | Mapping[str | Path, str] = ()
    variant: Variant | None = None

    def __post_init__(self) -> None:
        """Reject an unnamed study, a duplicate arm, or an impossible plan."""
        if not self.name:
            raise ValueError("study name must not be empty")
        if not self.hypothesis:
            raise ValueError("study hypothesis must not be empty")
        if self.baseline.name == self.treatment.name:
            raise ValueError("baseline and treatment arms must have different names")
        if self.claim.covers == "items":
            object.__setattr__(self, "ladder", fixed_ladder(self.splits, self.ladder))
        elif any(rung.single_pass for rung in self.ladder.rungs):
            raise ValueError("single-pass rungs require covers='items'")
        if self.checks is not None or self.harness:
            object.__setattr__(self, "preflight", _compose(self))
        elif not self.preflight:
            object.__setattr__(self, "preflight", (split_disjointness_check(self.splits),))
        validate_study(self)
        for check in self.preflight:
            if isinstance(check.check, _PlainCheck):
                check.check.spec_fingerprint()
        if self.variant is not None:
            self.variant.validate(self)

    def check(self, *, pilot: bool = True, workers: int = 1) -> StudyCheck:
        """Return a dry run, optionally evaluating two pilot pairs or one for deterministic methods.

        ``workers`` above 1 calls the preflight checks and the evaluator for that many rungs, arms, or pilot
        seeds at once, in threads, so both must be thread-safe; the report is the same as with one worker.
        """
        return check_study(self, pilot=pilot, workers=workers)

    def sheet(self) -> str:
        """Return the study as a Markdown spec sheet to read, share, or hand to an agent; it runs nothing."""
        return render_sheet(self)

    def checkin(
        self,
        *,
        author: str,
        bottom_line: str,
        what_changed: str = "",
        what_it_means: str = "",
        asks: tuple[Any, ...] = (),
        records: tuple[str, ...] = (),
        campaign: str | Path | None = None,
        run_dir: str | Path | None = None,
        path: str | Path | None = None,
        expected_head: str | None = None,
    ) -> CheckIn:
        """Append an agent-written check-in tied to this study's spec and current ledgers; returns it."""
        return record_checkin(
            self,
            author=author,
            bottom_line=bottom_line,
            what_changed=what_changed,
            what_it_means=what_it_means,
            asks=asks,
            records=records,
            campaign=campaign,
            run_dir=run_dir,
            path=path,
            expected_head=expected_head,
        )

    def checkins(
        self,
        *,
        campaign: str | Path | None = None,
        run_dir: str | Path | None = None,
        path: str | Path | None = None,
    ) -> list[CheckIn]:
        """Return every check-in for this study, oldest first."""
        return read_checkins(checkins_path(self, campaign=campaign, run_dir=run_dir, path=path))

    def review(
        self,
        *,
        previous: Any | None = None,
        check_result: StudyCheck | None = None,
        campaign: str | Path | None = None,
        run_dir: str | Path | None = None,
        checkin: CheckIn | None = None,
        path: str | Path | None = None,
    ) -> str:
        """Return the generated HTML review view, loading the latest check-in unless one is given."""
        if checkin is None:
            try:
                target = checkins_path(self, campaign=campaign, run_dir=run_dir, path=path)
            except ValueError:
                checkin = None
            else:
                items = read_checkins(target)
                checkin = items[-1] if items else None
        return render_review(
            self,
            previous=previous,
            check_result=check_result,
            checkin=checkin,
            campaign=campaign,
            run_dir=run_dir,
            path=path,
        )

    def spec_payload(self) -> dict[str, Any]:
        """Return the complete, hashable payload of the frozen spec; ``why``, ``population`` and ``variant`` only when set."""
        stated: dict[str, Any] = {
            key: value for key, value in (("why", self.why), ("population", self.population)) if value
        }
        if self.variant is not None:
            stated["variant"] = self.variant.payload()
        return {
            **stated,
            "name": self.name,
            "hypothesis": self.hypothesis,
            "baseline": self.baseline.payload(),
            "treatment": self.treatment.payload(),
            "evaluator": callable_fingerprint(self.evaluator),
            "splits": {"search": self.splits.search.fingerprint, "confirm": self.splits.confirm.fingerprint},
            "preflight": _preflight_payload(self.preflight),
            "ladder": _ladder_payload(self.ladder),
            "claim": _claim_payload(self.claim),
        }

    def spec_hash(self) -> str:
        """Return the SHA-256 hash of the spec payload; any error while taking it means the spec cannot be hashed."""
        try:
            return hashlib.sha256(canonical_json(self.spec_payload()).encode()).hexdigest()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"a fingerprint raised {type(exc).__name__}: {exc}") from exc
