"""What a campaign's record says about one climb, and the climb's sheet, both read from the record alone."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from gauntlet.item_use import notes
from gauntlet.ledger import Ledger

if TYPE_CHECKING:
    from gauntlet.climb import Climb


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
    """The entries of one climb, in the order they were written."""

    settings: dict[str, str] | None
    begun: list[dict[str, Any]]
    ended: list[dict[str, Any]]
    winner: str | None
    final_runs: list[dict[str, Any]]
    result: ClimbResult | None

    @classmethod
    def read(cls, record: Ledger, climb: str) -> ClimbRecord:
        """Read one climb's entries from the campaign record."""

        def payloads(event: str) -> list[dict[str, Any]]:
            """Return this climb's payloads for one event, each with its place in the record."""
            entries = record.events(event)
            return [
                {**entry["payload"], "seq": entry["seq"]} for entry in entries if entry["payload"]["climb"] == climb
            ]

        settings, winner, result = (payloads(event) for event in ("climb", "climb_opened", "climb_result"))
        return cls(
            settings[0]["settings"] if settings else None,
            payloads("climb_try_started"),
            payloads("climb_try"),
            winner[0]["winner"] if winner else None,
            payloads("climb_final_run"),
            ClimbResult(**result[0]["result"]) if result else None,
        )

    @property
    def tries(self) -> list[ClimbTry]:
        """Return every try that ended, scored or crashed."""
        return [ClimbTry(**{key: end[key] for key in ClimbTry.__dataclass_fields__}) for end in self.ended]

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


def is_plain(candidate: Any) -> bool:
    """Return whether a candidate survives JSON unchanged, so ``finish`` can rebuild it in a new process."""
    try:
        return json.loads(json.dumps(candidate, allow_nan=False)) == candidate
    except (TypeError, ValueError, RecursionError):
        return False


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
