"""Monte Carlo rates measured by running simulated seeds through the real runner.

Every simulated study is a real :class:`Study` handed to the runner on an
in-memory ledger, so preflight, the budget and power stops before each rung,
seed extension, the gates, the confirm tests, and the verdict are the code a
live study runs. Only the evaluator is simulated: it draws each seed's paired
difference from a known truth.

Four noise shapes share a mean of zero and a standard deviation of one:

* ``normal`` — what the paired t-test assumes.
* ``heavy-tailed`` — a Student t with three degrees of freedom: symmetric, with
  occasional large values in either direction.
* ``skewed`` — a negated lognormal: most seeds a little better than average,
  a few much worse.
* ``rare-failure`` — one seed in ten fails badly (-3), the rest sit at +1/3.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from gauntlet.gates import Verdict
from gauntlet.ledger import MemoryLedger
from gauntlet.runner import StudyResult, run_on_ledger
from gauntlet.spec import Arm, Claim, Ladder, RunContext, Split, Splits, Study
from gauntlet.stats import wilson_interval
from gauntlet.synthetic import Rung

NOISES = ("normal", "heavy-tailed", "skewed", "rare-failure")
BASELINE = "baseline"
TREATMENT = "treatment"
_LOGNORMAL_MEAN = math.exp(0.5)
_LOGNORMAL_SD = math.sqrt((math.e - 1.0) * math.e)
_FAILURE_RATE = 0.1


def standard_noise(noise: str, rng: random.Random) -> float:
    """Draw one value with mean zero and standard deviation one from a named noise shape."""
    if noise == "normal":
        return rng.gauss(0.0, 1.0)
    if noise == "heavy-tailed":
        return rng.gauss(0.0, 1.0) / math.sqrt(rng.gammavariate(1.5, 2.0))
    if noise == "skewed":
        return -(rng.lognormvariate(0.0, 1.0) - _LOGNORMAL_MEAN) / _LOGNORMAL_SD
    if noise == "rare-failure":
        return -3.0 if rng.random() < _FAILURE_RATE else 1.0 / 3.0
    raise ValueError(f"noise must be one of {NOISES}, got {noise!r}")


class SimulatedSeeds:
    """An evaluator that draws each seed's paired difference from a known truth."""

    def __init__(
        self,
        effects: Mapping[str, float],
        sd: float,
        *,
        noise: str = "normal",
        rng_seed: int = 0,
        seed_correlation: float = 0.0,
    ) -> None:
        """Make each seed persistent with probability seed_correlation, otherwise redraw at every rung.

        This mixture gives the requested between-rung correlation for a fixed seed
        without changing even discrete noise shapes such as rare failures.
        """
        if sd <= 0:
            raise ValueError(f"sd must be positive, got {sd}")
        if noise not in NOISES:
            raise ValueError(f"noise must be one of {NOISES}, got {noise!r}")
        if not 0 <= seed_correlation <= 1:
            raise ValueError(f"seed_correlation must be between 0 and 1, got {seed_correlation}")
        self.effects = dict(effects)
        self.sd = sd
        self.noise = noise
        self.rng_seed = rng_seed
        self.seed_correlation = seed_correlation
        self._shared: dict[int, float | None] = {}
        self._rng = random.Random(rng_seed)

    def spec_fingerprint(self) -> dict[str, object]:
        """Return the truth that the study spec hashes."""
        spec: dict[str, object] = {
            "effects": self.effects,
            "sd": self.sd,
            "noise": self.noise,
            "rng_seed": self.rng_seed,
        }
        if self.seed_correlation:
            spec["seed_correlation"] = self.seed_correlation
        return spec

    def new_study(self) -> None:
        """Forget persistent draws between replications, without rewinding the RNG."""
        self._shared.clear()

    def _draw(self, seed: int) -> float:
        """Reuse a persistent seed's noise across splits, not its rung-specific effect."""
        if self.seed_correlation:
            if seed not in self._shared:
                persistent = self.seed_correlation == 1 or self._rng.random() < self.seed_correlation
                self._shared[seed] = standard_noise(self.noise, self._rng) if persistent else None
            shared = self._shared[seed]
            if shared is not None:
                return shared
        return standard_noise(self.noise, self._rng)

    def __call__(self, candidate: object, context: RunContext) -> dict[str, float]:
        """Score the baseline as zero and the treatment as the rung's true effect plus one noise draw."""
        del candidate
        if context.arm.name == BASELINE:
            return {"score": 0.0}
        return {"score": self.effects[context.rung.label] + self.sd * self._draw(context.seed)}


def seeded_rungs(seeds: int, dev_scales: Sequence[float] = (1.0, 2.0), confirm_scale: float = 4.0) -> tuple[Rung, ...]:
    """Return a screen, scale rungs, and a confirm rung that all run ``seeds`` seeds."""
    rungs = [
        Rung(
            "screen" if index == 0 else f"scale-{scale:g}",
            scale,
            seeds,
            seeds,
            scale,
            "screen" if index == 0 else "scale",
        )
        for index, scale in enumerate(dev_scales)
    ]
    rungs.append(Rung("confirm", confirm_scale, seeds, seeds, confirm_scale, "confirm"))
    return tuple(rungs)


def simulated_study(claim: Claim, ladder: Ladder, evaluator: SimulatedSeeds) -> Study:
    """Return a real Study whose evaluator is a simulated truth."""
    return Study(
        name="simulated",
        hypothesis="The treatment improves the score.",
        baseline=Arm(BASELINE, BASELINE),
        treatment=Arm(TREATMENT, TREATMENT),
        evaluator=evaluator,
        splits=Splits(Split("dev", ("dev",)), Split("held-out", ("held-out",))),
        claim=claim,
        ladder=ladder,
    )


@dataclass(frozen=True)
class SimulatedRun:
    """One simulated study's verdict and how far it got."""

    verdict: Verdict
    reason: str
    stopped_at: str
    reached_confirm: bool
    confirm_test_passed: bool


def run_ledger(study: Study) -> tuple[StudyResult, MemoryLedger]:
    """Run one study through the real runner on a fresh in-memory ledger and return its result and that ledger.

    An evaluator with a ``new_study`` method is told first, so it can draw a fresh sample of items.
    """
    ledger = MemoryLedger()
    new_study = getattr(study.evaluator, "new_study", None)
    if callable(new_study):
        new_study()
    return run_on_ledger(study, ledger, ledger.path), ledger


def run_once(study: Study) -> SimulatedRun:
    """Run one study through the real runner and summarize how far it got."""
    result, ledger = run_ledger(study)
    gates = [record["payload"] for record in ledger.events("gate")]
    last = gates[-1] if gates else {}
    confirm = study.ladder.rungs[-1].label
    passed = last.get("rung") == confirm and float(last.get("ci_low", 0.0)) > 0.0
    return SimulatedRun(result.verdict, result.reason, str(last.get("rung", "")), ledger.has("sealed_open"), passed)


def run_many(study: Study, reps: int) -> list[SimulatedRun]:
    """Run ``reps`` independent studies; the evaluator's generator supplies fresh seeds for each."""
    if reps <= 0:
        raise ValueError(f"reps must be positive, got {reps}")
    return [run_once(study) for _ in range(reps)]


@dataclass(frozen=True)
class Rate:
    """A simulated rate and its Wilson 95% interval, the Monte Carlo uncertainty."""

    estimate: float
    mc_low: float
    mc_high: float
    successes: int
    trials: int

    def __str__(self) -> str:
        """Render the rate and its interval."""
        return f"{self.estimate:5.1%} [{self.mc_low:5.1%},{self.mc_high:5.1%}]"


def rate(successes: int, trials: int) -> Rate:
    """Summarize a count as a rate with its Wilson interval."""
    low, high = wilson_interval(successes, trials)
    return Rate(successes / trials, low, high, successes, trials)


def verdict_rate(runs: Sequence[SimulatedRun], verdict: Verdict) -> Rate:
    """Return how often a batch of simulated studies ended with one verdict."""
    return rate(sum(run.verdict is verdict for run in runs), len(runs))
