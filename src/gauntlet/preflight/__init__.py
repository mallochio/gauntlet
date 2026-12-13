"""Preflight checks for study execution.

A preflight check runs before each rung for each fixed arm. It returns a
:class:`CheckResult`; a failed check makes the study inadmissible before any
rung compute is spent. Checks are plain callables so packs can be composed
without a registry.

Checks close over whatever user code they need. :class:`PreflightAdapter` and
:class:`HookAdapter` provide a small optional named-hook interface for training
code; a check can also call a custom object directly. The core pack lives in
:mod:`gauntlet.preflight.core`. :mod:`~gauntlet.preflight.sft`,
:mod:`~gauntlet.preflight.rl`, and :mod:`~gauntlet.preflight.sdpo`
are optional example packs, not built-in trainer shapes. The core and SFT
modules are stdlib-only, and the RL and SDPO examples are probe-based, so torch
and transformers stay behind an optional adapter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from gauntlet.preflight._types import (
    CheckResult,
    FingerprintedCheck,
    HookAdapter,
    PreflightAdapter,
    PreflightCheck,
    check,
)
from gauntlet.preflight.core import split_disjointness, split_disjointness_check

if TYPE_CHECKING:
    from gauntlet.spec import RunContext


__all__ = [
    "CheckResult",
    "FingerprintedCheck",
    "HookAdapter",
    "PreflightAdapter",
    "PreflightCheck",
    "always_pass",
    "check",
    "split_disjointness",
    "split_disjointness_check",
]


def always_pass(name: str = "preflight") -> PreflightCheck:
    """A no-op check for examples and tests that isolates the runner."""

    def check(candidate: Any, context: RunContext) -> CheckResult:
        """Return a passing result without inspecting the candidate."""
        del candidate, context
        return CheckResult(True, "ok")

    return PreflightCheck(name, check)
