"""Exact power of the two-sided one-sample or paired t-test, without SciPy."""

from __future__ import annotations

import math
import statistics
from functools import lru_cache

from gauntlet.tdist import t_quantile

_NORMAL = statistics.NormalDist()
_Z_TEST_DF = 20_000
_SIMPSON_HALF_STEPS = 200


@lru_cache(maxsize=65536)
def _t_power(noncentrality: float, degrees_of_freedom: int, critical: float) -> float:
    """Return P(|T| > critical) for a noncentral t with these parameters.

    T = (Z + noncentrality) / S with S**2 a chi-square over its degrees of
    freedom, so the power is the normal tail probability averaged over the
    density of S, integrated by Simpson's rule over +-12 standard deviations.
    """
    df = degrees_of_freedom
    width = 12.0 / math.sqrt(2.0 * df)
    low = max(0.0, 1.0 - width)
    high = 1.0 + width if df > 1 else 9.0
    steps = 2 * _SIMPSON_HALF_STEPS
    step = (high - low) / steps
    log_norm = math.log(2.0) + (df / 2.0) * math.log(df / 2.0) - math.lgamma(df / 2.0)
    total = 0.0
    for index in range(steps + 1):
        s = low + index * step
        if s <= 0.0:
            continue
        density = math.exp(log_norm + (df - 1) * math.log(s) - df * s * s / 2.0)
        tail = _NORMAL.cdf(noncentrality - critical * s) + _NORMAL.cdf(-noncentrality - critical * s)
        weight = 1 if index in (0, steps) else (4 if index % 2 else 2)
        total += weight * density * tail
    return min(1.0, total * step / 3.0)


def power_of_test(effect: float, sd: float, n: int, alpha: float = 0.05) -> float:
    """Power of the two-sided paired t-test that the confirm rung runs.

    The power comes from the noncentral t distribution with ``n - 1`` degrees
    of freedom and noncentrality ``effect * sqrt(n) / sd``, as in R's
    ``power.t.test`` and statsmodels' ``TTestPower``. A z-test with a known SD
    overstates the power of a few-seed t-test: at 4 seeds it reports 85% where
    the t-test has 53%. Above ``_Z_TEST_DF`` units the two agree to 1e-4 and
    the z-test is used. One unit cannot run a t-test and has power 0.

    The gates and the confirm rung pass the declared ``expected_seed_sd`` times
    the safety margin. The stop before each rung passes the larger of that and
    the previous rung's measured SD, which protects against an optimistic prior
    and costs power when the plan only just fits its seeds; ``study.check()``
    counts that cost.

    Args:
        effect: True (or planned) mean effect.
        sd: Standard deviation of one independent unit.
        n: Number of independent units.
        alpha: Two-sided significance level.

    Returns:
        Probability of rejecting the null hypothesis.
    """
    if sd <= 0:
        raise ValueError(f"sd must be positive, got {sd}")
    if n <= 0:
        raise ValueError(f"n must be positive, got {n}")
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    if n < 2:
        return 0.0
    noncentrality = abs(effect) * math.sqrt(n) / sd
    if n - 1 > _Z_TEST_DF:
        critical = _NORMAL.inv_cdf(1.0 - alpha / 2.0)
        return _NORMAL.cdf(noncentrality - critical) + _NORMAL.cdf(-noncentrality - critical)
    return _t_power(noncentrality, n - 1, t_quantile(1.0 - alpha / 2.0, n - 1))
