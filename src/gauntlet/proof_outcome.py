"""Evidence about one proof submission, separate from statistical verdicts."""

from enum import Enum


class ProofOutcome(str, Enum):
    """Evidence about one submission. A failed attempt never refutes the target."""

    WITNESS_CHECKED = "witness_checked"
    LEAN_CHECKED = "lean_checked"
    REJECTED = "rejected"
    ERROR = "error"
    TIMEOUT = "timeout"

    def __bool__(self) -> bool:
        """Never treat a nonempty failure label as success."""
        return self in (ProofOutcome.WITNESS_CHECKED, ProofOutcome.LEAN_CHECKED)
