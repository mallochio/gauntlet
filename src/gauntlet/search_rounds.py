"""Keep the original search plan intact and authorize additional scoring runs one round at a time."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from gauntlet.brief_rules import sha
from gauntlet.campaign import Campaign
from gauntlet.item_use import timestamp
from gauntlet.ledger import Ledger
from gauntlet.proof_outcome import ProofOutcome
from gauntlet.verdict import ClimbStoppedError

if TYPE_CHECKING:
    from gauntlet.climb import Climb
    from gauntlet.climb_record import ClimbRecord


def check_open(climb: Climb, state: ClimbRecord) -> None:
    """Refuse a new try once the climb is finished or its budget cannot pay for one."""
    if state.winner is not None:
        raise ClimbStoppedError(f"climb {climb.name!r} already opened its held-out data, so it takes no new tries")
    left = state.limit(climb) - climb.reserve - state.spent
    if left < climb.seeds:
        if climb.proof is not None:
            raise ClimbStoppedError("the budget is spent; stop or ask the lead to approve an extension")
        raise ClimbStoppedError(
            f"the budget is spent: {left} runs are left for tries and one takes {climb.seeds}. "
            f"Call finish(), which has {climb.reserve} runs held back"
        )


def _review_round(climb: Climb, record: Ledger) -> ClimbRecord:
    """Only extend exhausted rounds without an accepted submission or a broken checker."""
    if climb.proof is None:
        raise ValueError("only exact searches can be extended")
    state = climb._read(record)
    proof = climb.proof._registration(record)["hash"]
    if not state.settings or state.remaining(climb) or len(state.begun) != len(state.ended):
        raise ClimbStoppedError("finish the current round before approving another")
    for entry in record.events("proof_check") + record.events("proof_control"):
        check = entry["payload"]
        if check["proof"] != proof:
            continue
        if "expected" in check and check["expected"] != check["outcome"]:
            raise ClimbStoppedError("review the checker after a control mismatch")
        if "expected" not in check and ProofOutcome(check["outcome"]):
            raise ClimbStoppedError("the checker already accepted a submission")
    return state


def approve_extension(climb: Climb, runs: int, by: str, reason: str) -> None:
    """Bind a terminal approval to the reviewed ledger head without holding the lock while waiting."""
    if climb.proof is None:
        raise ValueError("only exact searches can be extended")
    if type(runs) is not int or runs < 1 or runs % climb.seeds:
        raise ValueError("runs must fund a positive whole number of tries")
    if not by.strip() or not reason.strip():
        raise ValueError("give the approver's name and a reason for this extension")
    campaign = Campaign(climb.campaign)
    with campaign._record() as record:
        state = _review_round(climb, record)
        best = state.best
        prior = f"{best.name} ({best.score})" if best else "no scored try"
        head = record.entries[-1]["hash"]
        plan = {"climb": climb.name, "previous": head, "spent": state.spent, "best": prior}
        plan.update(runs=runs, by=by, reason=reason)
    if not sys.stdin.isatty():
        raise PermissionError("a person approves each extension at an interactive terminal")
    token = sha(plan)[:8]
    print(f"{climb.name}: {climb.proof.target}\nBest: {prior}. Used {state.spent} of {state.limit(climb)} runs.")
    print(f"{by}: add {runs} runs ({runs // climb.seeds} tries), new total {state.limit(climb) + runs}. {reason}")
    if input(f"Type {token} to approve this round: ").strip() != token:
        raise PermissionError("the typed hash does not match; budget unchanged")
    with campaign._record() as record:
        if not record.entries or record.entries[-1]["hash"] != head:
            raise ClimbStoppedError("the campaign changed during approval; review it again")
        _review_round(climb, record)
        record.append("climb_extension", {**plan, "at": timestamp()})
