"""What a campaign's record says about one climb, and the climb's sheet, both read from the record alone."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any

from gauntlet.brief_rules import sha
from gauntlet.campaign import Campaign
from gauntlet.item_use import notes
from gauntlet.ledger import Ledger
from gauntlet.ledger_parse import _Record
from gauntlet.run_result import REASON_TEXT_LIMIT, normalized, result_problem, shown
from gauntlet.spec import Arm, Claim, RunContext, as_evaluation_result
from gauntlet.synthetic import Rung
from gauntlet.verdict import ClimbStoppedError

if TYPE_CHECKING:
    from gauntlet.climb import Climb

_EVENTS = ("climb", "climb_opened", "climb_result", "climb_try_started", "climb_try", "climb_final_run")
_READ: dict[tuple[str, str], tuple[int, str, dict[str, list[dict[str, Any]]], list[ClimbTry]]] = {}


@dataclass(frozen=True)
class ClimbTry:
    """One scored or crashed try: its mean development score, and whether it became the best so far."""

    name: str
    reason: str
    score: float | None
    kept: bool
    problem: str = ""


@dataclass(frozen=True)
class ClimbResult:
    """The held-out comparison of the winner with the start; a positive gain means the winner is better.

    The interval is a 95% paired t interval over seeds. It does not count the choice of held-out items.
    """

    winner: str
    start_score: float
    winner_score: float
    gain: float
    ci_low: float
    ci_high: float


@dataclass(frozen=True)
class ClimbRecord:
    """The entries of one climb, in the order they were written; ``tries`` holds every try that ended, as ``ended``."""

    settings: dict[str, Any] | None
    begun: list[dict[str, Any]]
    ended: list[dict[str, Any]]
    winner: str | None
    final_runs: list[dict[str, Any]]
    result: ClimbResult | None
    tries: list[ClimbTry] = field(default_factory=list)

    @classmethod
    def read(cls, record: Ledger, climb: str) -> ClimbRecord:
        """Read one climb's entries from the campaign record, reading only entries added since the last call.

        What was found is kept per file and climb only while the record still holds, at the same place, the entry
        it last read; each hash covers the one before it, so the earlier entries are then the same ones, as in
        ``record_index.index``. Any other record is read from the start. Every read shares the payloads it hands out,
        so they refuse changes.
        """
        entries = record.entries
        key = (str(record.path), climb)
        count, head, found, tries = _READ.get(key, (0, "", {}, []))
        if not found or count > len(entries) or (count and entries[count - 1]["hash"] != head):
            count, found, tries = 0, {event: [] for event in _EVENTS}, []
        for entry in entries[count:]:
            payloads = found.get(entry.get("event", ""))
            if payloads is not None and entry["payload"]["climb"] == climb:
                payloads.append(_Record({**entry["payload"], "seq": entry["seq"]}))
                if entry["event"] == "climb_try":
                    tries.append(ClimbTry(**{part: payloads[-1][part] for part in ClimbTry.__dataclass_fields__}))
        _READ[key] = (len(entries), entries[-1]["hash"] if entries else "", found, tries)
        settings, winner, result = (found[event] for event in ("climb", "climb_opened", "climb_result"))
        return cls(
            settings[0]["settings"] if settings else None,
            list(found["climb_try_started"]),
            list(found["climb_try"]),
            winner[0]["winner"] if winner else None,
            list(found["climb_final_run"]),
            ClimbResult(**result[0]["result"]) if result else None,
            list(tries),
        )

    @property
    def best(self) -> ClimbTry | None:
        """Return the best try so far, which is the last one kept."""
        return next((entry for entry in reversed(self.tries) if entry.kept), None)

    @property
    def spent(self) -> int:
        """Return the scoring runs used; a try cut off before it ended counts every seed it had reserved."""
        used = {end["started"]: end["runs"] for end in self.ended}
        return sum(used.get(start["seq"], start["runs"]) for start in self.begun) + len(self.final_runs)

    def scored(self, name: str) -> ClimbTry | None:
        """Return the scored try with this name, if there is one."""
        return next((entry for entry in self.tries if entry.name == name and entry.score is not None), None)

    def candidate(self, name: str) -> dict[str, Any]:
        """Return the entry that began the scored try with this name, which holds its candidate and its hash."""
        started = next(end["started"] for end in self.ended if end["name"] == name and end["score"] is not None)
        return next(start for start in self.begun if start["seq"] == started)

    def final_scores(self, arm: str) -> dict[int, float]:
        """Return the first held-out score per seed for ``start`` or ``winner``, leaving out crashed runs."""
        runs = reversed(self.final_runs)
        return {run["seed"]: run["score"] for run in runs if run["arm"] == arm and run["score"] is not None}


def try_started(
    climb: str, arm: Arm, reason: str, runs: int, harness: dict[str, str | None] | None = None
) -> dict[str, Any]:
    """Return the entry that reserves a try's runs, with its candidate when the record can hold it."""
    entry = {"climb": climb, "name": arm.name, "reason": reason, "runs": runs}
    change = arm.change or shown(arm.candidate, limit=REASON_TEXT_LIMIT)
    entry |= {"change": change, "candidate_hash": sha(arm.candidate)}
    if harness:
        entry["harness"] = harness
    return {**entry, "candidate": arm.candidate} if is_plain(arm.candidate) else entry


def is_plain(candidate: Any) -> bool:
    """Return whether a candidate survives JSON unchanged, so ``finish`` can rebuild it in a new process."""
    try:
        return json.loads(json.dumps(candidate, allow_nan=False)) == candidate
    except (TypeError, ValueError, RecursionError):
        return False


def score_seed(climb: Any, arm: Any, label: str, seed: int) -> tuple[float | None, str]:
    """Score one candidate at one seed; return its score, or None and why it crashed."""
    split = climb.splits.dev if label == "climb" else climb.splits.held_out
    role = "screen" if label == "climb" else "confirm"
    rung = Rung(label, 1.0, max(2, split.size), 2, 1.0, role)
    where = f"arm {arm.name}, seed {seed}"
    try:
        result = normalized(as_evaluation_result(climb.score(arm.candidate, RunContext(rung, arm, seed, split))))
        problem = result_problem(Claim(metric=climb.metric), result, label, {})
        return (None, f"{where}: {problem}") if problem else (float(result.metrics[climb.metric]), "")
    except Exception as exc:
        return None, f"{where}: {type(exc).__name__}: {shown(exc, str)}"


def check_open(climb: Any, state: ClimbRecord) -> None:
    """Refuse a new try once the climb is finished or its budget cannot pay for one."""
    if state.winner is not None:
        raise ClimbStoppedError(f"climb {climb.name!r} already opened its held-out data, so it takes no new tries")
    left = climb.budget - climb.reserve - state.spent
    if left < climb.seeds:
        raise ClimbStoppedError(
            f"the budget is spent: {left} runs are left for tries and one takes {climb.seeds}. "
            f"Call finish(), which has {climb.reserve} runs held back"
        )


def gain(climb: Any, old: float, new: float) -> float:
    """Return how much better ``new`` is than ``old``, in the metric's direction."""
    return new - old if climb.direction == "higher" else old - new


def beats(climb: Any, score: float, best: ClimbTry | None) -> bool:
    """Return whether a score beats the best so far by more than the margin."""
    return best is None or best.score is None or gain(climb, best.score, score) > climb.margin


def winner_arm(climb: Any, state: ClimbRecord, name: str) -> Arm:
    """Return the winner's arm, from this process or rebuilt from the record."""
    started = state.candidate(name)
    arm = climb._arms.get(name)
    if arm is not None and sha(arm.candidate) == started["candidate_hash"]:
        return arm
    if "candidate" in started:
        return Arm(name, started["candidate"])
    raise ValueError(
        f"the winner {name!r} is not plain JSON, so it cannot be rebuilt from the record. Call attempt() with it "
        "first, which returns its stored score, then finish()"
    )


def record_final_run(climb: Any, side: str, arm: Arm, seed: int, ran: Any) -> None:
    """Make and record one held-out run, or what the scorer returned for it in a worker; stop on a crash."""
    score, problem = (ran or partial(score_seed, climb, arm, "final", seed))()
    with Campaign(climb.campaign)._record() as record:
        run = {"climb": climb.name, "arm": side, "seed": seed, "score": score, "problem": problem}
        record.append("climb_final_run", run)
    if score is None:
        raise ClimbStoppedError(f"a held-out run crashed: {problem}. Fix the cause and call finish() again")


def climb_record_for_review(climb: Any) -> ClimbRecord:
    """Return the climb's record for a read-only page, or an empty record when it has not started."""
    campaign = Campaign(climb.campaign)
    if not campaign.path.is_file():
        return ClimbRecord(None, [], [], None, [], None)
    with campaign._record() as current:
        return climb._read(current)


def _cell(text: str) -> str:
    """Return text that stays inside one Markdown table cell."""
    return " ".join(text.replace("|", "\\|").split())


def _try_rows(record: ClimbRecord) -> list[str]:
    """Return one table row per try, in the order they began, with those that never ended."""
    ends = {end["started"]: end for end in record.ended}
    rows = ["| Try | Change | Reason | Development score | Outcome |", "| --- | --- | --- | --- | --- |"]
    for start in record.begun:
        end = ends.get(start["seq"])
        if end is None:
            score, outcome = "", "running or cut off"
        elif end["score"] is None:
            score, outcome = "", f"crashed: {end['problem']}"
        else:
            score, outcome = f"{end['score']:.6g}", "**kept**" if end["kept"] else "not kept"
        rows.append(
            "| " + " | ".join(map(_cell, (start["name"], start["change"], start["reason"], score, outcome))) + " |"
        )
    return rows


def _result_lines(record: ClimbRecord) -> list[str]:
    """Return the held-out comparison, or what still stands between the climb and it."""
    result = record.result
    crashes = [f"- Crashed held-out run: {run['problem']}" for run in record.final_runs if run["score"] is None]
    if result is None:
        state = "Not opened yet." if record.winner is None else "Opened but not finished; call `finish()` again."
        return ["## Held-out result", "", state, *crashes, ""]
    spread = f"95% interval over seeds {result.ci_low:+.4g} to {result.ci_high:+.4g}"
    if result.ci_low == result.ci_high:
        spread = "every seed gave the same gain, so there is no interval"
    return [
        "## Held-out result",
        "",
        f"`{result.winner}` scored {result.winner_score:.6g} and the start {result.start_score:.6g}: gain "
        f"{result.gain:+.4g}, where positive is better ({spread}). This does not count the choice of held-out items.",
        *crashes,
        "",
    ]


def render_climb(climb: Climb, record: ClimbRecord, campaign: Ledger | None) -> str:
    """Return the climb as Markdown: its fixed settings, every try, the held-out result, and exploration notes."""
    dev, held_out = climb.splits.dev, climb.splits.held_out
    margin = f" by more than {climb.margin:g}" if climb.margin else ""
    lines = [
        f"# Climb: {climb.name}",
        "",
        f"- Metric `{climb.metric}`, {climb.direction} is better.",
        f"- Development split `{dev.name}`: {dev.size} items. Held-out split `{held_out.name}`: {held_out.size} items.",
        f"- Seeds per try: {climb.seeds}. A try is kept when its mean score beats the best so far{margin}.",
        f"- Budget: {record.spent} of {climb.budget} scoring runs used; {climb.reserve} are held back for `finish()`.",
        "",
        "## Tries",
        "",
        *(_try_rows(record) if record.begun else ["None yet."]),
        "",
        "Development scores only choose what to keep. The best one is too high because it was picked for being high, "
        "and a kept change is not evidence that the change works. Report the held-out result.",
        "",
        *_result_lines(record),
        *(notes(campaign) if campaign is not None else []),
    ]
    return "\n".join(lines)
