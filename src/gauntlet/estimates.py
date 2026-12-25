"""Shared statistical estimate types and the sample standard deviation every interval uses."""

from __future__ import annotations

import math
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass

_EXACT_SUM_LIMIT = 1000
_SQRT_BIT_WIDTH = 2 * sys.float_info.mant_dig + 3


def sample_sd(values: Sequence[float]) -> float:
    """Return the sample standard deviation at any unit of the scores.

    Python 3.10's ``statistics.stdev`` rounds the variance to a float before its square root, so scores
    near 1e-170 give 0 and scores near 1e300 overflow. There the values are scaled by a power of two,
    which is exact, before ``stdev`` and scaled back after. Later versions take the root exactly; for
    fewer than ``_EXACT_SUM_LIMIT`` finite floats, ``_exact_float_sd`` returns the same float faster.
    """
    if sys.version_info >= (3, 11):
        if 1 < len(values) < _EXACT_SUM_LIMIT and set(map(type, values)) == {float}:
            try:
                return _exact_float_sd(values)
            except (OverflowError, ValueError):
                pass
        return statistics.stdev(values)
    largest = max(abs(float(value)) for value in values)
    if largest == 0.0 or not math.isfinite(largest):
        return statistics.stdev(values)
    exponent = math.frexp(largest)[1]
    return math.ldexp(statistics.stdev([math.ldexp(float(value), -exponent) for value in values]), exponent)


def _exact_float_sd(values: Sequence[float]) -> float:
    """Return ``statistics.stdev(values)`` for finite floats on Python 3.11 and later, bit for bit.

    ``stdev`` sums the values as Fractions. Every float is an integer over a power of two, so scaling
    the numerators to the largest denominator gives the same exact variance from integer sums. Raises
    ``OverflowError`` or ``ValueError`` on an infinity or NaN.
    """
    ratios = [value.as_integer_ratio() for value in values]
    denominator = max(den for _, den in ratios)
    scaled = [num * (denominator // den) for num, den in ratios]
    count = len(scaled)
    total = sum(scaled)
    numerator = count * sum(num * num for num in scaled) - total * total
    denominator = count * (count - 1) * denominator * denominator
    divisor = math.gcd(numerator, denominator)
    return _float_sqrt_of_frac(numerator // divisor, denominator // divisor)


def _float_sqrt_of_frac(n: int, m: int) -> float:
    """Return the correctly rounded square root of n/m, copied from CPython's ``statistics``."""
    q = (n.bit_length() - m.bit_length() - _SQRT_BIT_WIDTH) // 2
    if q >= 0:
        numerator = _integer_sqrt_of_frac_rto(n, m << 2 * q) << q
        denominator = 1
    else:
        numerator = _integer_sqrt_of_frac_rto(n << -2 * q, m)
        denominator = 1 << -q
    return numerator / denominator


def _integer_sqrt_of_frac_rto(n: int, m: int) -> int:
    """Return the square root of n/m, rounded to odd, copied from CPython's ``statistics``."""
    a = math.isqrt(n // m)
    return a | (a * a * m != n)


@dataclass(frozen=True)
class EffectEstimate:
    """A point estimate and two-sided confidence interval.

    Attributes:
        estimate: Mean paired difference (treatment minus baseline) or the
            direction-adjusted improvement.
        ci_low: Lower confidence bound.
        ci_high: Upper confidence bound.
        n_units: Number of independent resampling units.
        unit_sd: Sample standard deviation of the resampling units.
    """

    estimate: float
    ci_low: float
    ci_high: float
    n_units: int
    unit_sd: float

    def payload(self) -> dict[str, float | int]:
        """Return the interval as a plain mapping for ledgers and reports."""
        return {
            "estimate": self.estimate,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
            "n_units": self.n_units,
            "unit_sd": self.unit_sd,
        }
