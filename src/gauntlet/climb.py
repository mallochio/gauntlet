"""Hill climbing: try changes one after another, keep each one that beats the best so far, and check the winner once.

``Climb`` fixes the metric, data, starting point, and budget. Each ``attempt`` scores one candidate on the
development split and compares it with the saved score of the best so far. ``finish`` scores the start and
the winner on the held-out split, once, on seeds no try used::

    climb = Climb(name="tiny-lm", metric="loss", direction="lower", score=evaluate, splits=splits,
                  start=Arm("start", {"lr": 0.1}), budget=120, campaign="runs/tiny-lm")
    climb.attempt(Arm("cosine", {"lr": 0.1, "schedule": "cosine"}), reason="the loss still falls at the end")
    climb.finish()
    print(climb.sheet())

Everything is written to the campaign's record, so rerunning the same script returns stored scores and
carries on where it stopped. The first attempt freezes the settings. Use ``review()`` for the human page
and ``checkin()`` for bounded agent commentary.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from gauntlet.brief_rules import approval_of, sha
from gauntlet.campaign import Campaign
from gauntlet.checkin import CheckIn, checkins_path, read_checkins, record_checkin
from gauntlet.climb_harness import climb_settings, harness_changes, refuse_harness_changes, validate_harness
from gauntlet.climb_record import (
    ClimbRecord,
    ClimbResult,
    ClimbTry,
    beats,
    check_open,
    climb_record_for_review,
    gain,
    record_final_run,
    render_climb,
    score_seed,
    try_started,
    winner_arm,
)
from gauntlet.item_use import DEVELOPMENT, HELD_OUT, note_split, reuse_problem
from gauntlet.ledger import Ledger
from gauntlet.ordered_calls import Result, checked_workers, record_in_order
from gauntlet.preflight.core import held_out_content_digest, overlapping_keys
from gauntlet.review import render_climb_review
from gauntlet.spec import Arm, Claim, RunContext, Splits
from gauntlet.t_test import mean_t_test
from gauntlet.verdict import ClimbStoppedError, SpecChangedError


@dataclass(frozen=True, kw_only=True)
class Climb:
    """One hill climb: what is scored, on what data, from where, and with how many scoring runs.

    ``margin`` is how much a try must beat the best score by. ``seeds`` runs score each try and
    ``final_seeds`` score each side of the held-out comparison. ``workers`` scores that many seeds at once.
    """

    name: str
    metric: str
    score: Callable[[Any, RunContext], Any]
    splits: Splits
    start: Arm
    budget: int
    campaign: str | Path
    direction: str = "higher"
    seeds: int = 1
    margin: float = 0.0
    final_seeds: int = 5
    workers: int = 1
    harness: Sequence[str | Path] | Mapping[str | Path, str] = ()
    open_files: Sequence[str | Path] = ()
    _arms: dict[str, Arm] = field(default_factory=dict, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Reject a plan that cannot score the start, one try, and the held-out comparison."""
        if not self.name.strip():
            raise ValueError("a climb needs a name")
        Claim(metric=self.metric, direction=self.direction)
        checked_workers(self.workers)
        for label, value, least in (("seeds", self.seeds, 1), ("final_seeds", self.final_seeds, 2)):
            if isinstance(value, bool) or not isinstance(value, int) or value < least:
                raise ValueError(f"{label} must be a whole number of at least {least}, got {value!r}")
        if isinstance(self.budget, bool) or not isinstance(self.budget, int):
            raise ValueError(f"budget must be a whole number of scoring runs, got {self.budget!r}")
        if isinstance(self.margin, bool) or not 0 <= self.margin < float("inf"):
            raise ValueError(f"margin must be a finite number of at least 0, got {self.margin!r}")
        least = 2 * self.seeds + self.reserve
        if self.budget < least:
            raise ValueError(
                f"budget {self.budget} is too small: scoring the start and one try takes {2 * self.seeds} runs and "
                f"finish() takes {self.reserve}, so it must be at least {least}"
            )
        overlap = overlapping_keys(self.splits.dev, self.splits.held_out)
        if overlap:
            raise ValueError(f"development and held-out splits overlap on {len(overlap)} items, such as {overlap[0]!r}")
        validate_harness(self)

    @property
    def reserve(self) -> int:
        """Return the scoring runs held back for the held-out comparison."""
        return 2 * self.final_seeds

    @property
    def remaining(self) -> int:
        """Return how many more tries the budget allows, counting the start's own score if it has none yet."""
        with Campaign(self.campaign)._record() as record:
            state = self._read(record)
        if state.winner is not None:
            return 0
        owed = 0 if state.scored(self.start.name) else self.seeds
        return max(0, (self.budget - self.reserve - state.spent - owed) // self.seeds)

    @property
    def _by(self) -> str:
        """Return the name this climb goes by in the campaign's record of used items."""
        return f"climb {self.name}"

    def _settings(self) -> dict[str, Any]:
        """Return a hash of each setting the first attempt freezes, and the current harness hashes."""
        return climb_settings(self)

    def _read(self, record: Ledger, *, allow: Any = None) -> ClimbRecord:
        """Return this climb's record, refusing settings or harness files that differ from the frozen ones."""
        state = ClimbRecord.read(record, self.name)
        settings = self._settings()
        frozen = state.settings or settings
        changed = [key for key, value in frozen.items() if key != "harness" and settings.get(key) != value]
        if changed:
            raise SpecChangedError(
                f"climb {self.name!r} already runs with a different {', '.join(changed)}, so nothing was run. "
                "Restore it, or start a climb with a new name"
            )
        refuse_harness_changes(self, state, allow)
        return state

    def _admitted(self, record: Ledger, *, allow: Any = None) -> ClimbRecord:
        """Freeze the settings on first use, and refuse a brief's campaign or held-out items already used."""
        state = self._read(record, allow=allow)
        if state.winner is None:
            if approval_of(record) is not None:
                raise ValueError(
                    "this campaign runs only variants of its approved brief; give the climb its own campaign"
                )
            problem = reuse_problem(record, self._by, self.splits.held_out, opened=False)
            if problem is not None:
                raise ClimbStoppedError(problem)
        if state.settings is None:
            record.append("climb", {"climb": self.name, "settings": self._settings()})
            note_split(record, self._by, DEVELOPMENT, self.splits.dev)
        return state

    def attempt(self, arm: Arm, *, reason: str) -> ClimbTry:
        """Score one candidate and keep it if it beats the best so far; the first attempt also scores the start.

        A name that already has a score returns it without running. A crashed try is returned with its
        ``problem``, uses the runs it made, and runs again when it is attempted again.
        """
        if not reason.strip():
            raise ValueError("attempt(reason=...) must say why the change might help")
        start = self._try(self.start, "the starting point", allow=arm.candidate)
        if start.score is None:
            raise ClimbStoppedError(f"the starting point crashed, so no try can be compared with it: {start.problem}")
        return self._try(arm, reason, allow=arm.candidate)

    def _try(self, arm: Arm, reason: str, *, allow: Any = None) -> ClimbTry:
        """Return the arm's stored score, or reserve its runs, score it, and record whether it is kept."""
        self._arms[arm.name] = arm
        with Campaign(self.campaign)._record() as record:
            state = self._admitted(record, allow=allow)
            done = state.scored(arm.name)
            if done is not None:
                if state.candidate(arm.name)["candidate_hash"] != sha(arm.candidate):
                    raise ValueError(f"{arm.name!r} already has a score for a different candidate; use a new name")
                return done
            check_open(self, state)
            changes = harness_changes(self, state, allow) if allow is not None else {}
            started = try_started(self.name, arm, reason, self.seeds, changes)
            place = record.append("climb_try_started", started)["seq"]
        scores: list[float] = []
        scored, calls = partial(self._scored, arm, scores), lambda seed: partial(score_seed, self, arm, "climb", seed)
        problem = record_in_order(range(self.seeds), scored, workers=self.workers, call=calls)
        with Campaign(self.campaign)._record() as record:
            state = ClimbRecord.read(record, self.name)
            done = state.scored(arm.name)
            if done is not None:
                return done
            mean = None if problem is not None else statistics.fmean(scores)
            kept = mean is not None and state.winner is None and beats(self, mean, state.best)
            ended = ClimbTry(arm.name, reason, mean, kept, problem or "")
            runs = len(scores) + (problem is not None)
            record.append("climb_try", {"climb": self.name, "started": place, "runs": runs, **asdict(ended)})
            return ended

    def _scored(self, arm: Arm, scores: list[float], seed: int, ran: Result | None) -> str | None:
        """Add one seed's score, from the scorer here or in a worker (``ran``), or return why it crashed."""
        score, problem = (ran or partial(score_seed, self, arm, "climb", seed))()
        scores.extend([] if score is None else [score])
        return problem or None

    def finish(self) -> ClimbResult | None:
        """Score the start and the winner on the held-out split, once; return None while no try beats the start.

        After a crash or an interrupt, call it again: it keeps the runs that worked and makes only the
        missing ones, even past the budget, because the held-out data is already open.
        """
        with Campaign(self.campaign)._record() as record:
            state = self._admitted(record)
            if state.result is not None:
                return state.result
            name = state.winner or (state.best.name if state.best else self.start.name)
            if name == self.start.name:
                return None
            arms = {"start": self.start, "winner": winner_arm(self, state, name)}
            done = {(side, seed) for side in arms for seed in state.final_scores(side)}
            if state.winner is None:
                digest = held_out_content_digest(self.splits.held_out)
                record.append("climb_opened", {"climb": self.name, "winner": name})
                record.append("opening_started", {"run": self._by, "held_out": digest})
            note_split(record, self._by, HELD_OUT, self.splits.held_out)
        release = getattr(self.splits.held_out, "release", None)
        if release is not None:
            release(sha([state.settings or self._settings(), arms["winner"].candidate]))
        seeds = range(self.seeds, self.seeds + self.final_seeds)
        runs = [(side, arm, seed) for seed in seeds for side, arm in arms.items() if (side, seed) not in done]
        write = lambda run, ran: record_final_run(self, run[0], run[1], run[2], ran)
        record_in_order(
            runs, write, workers=self.workers, call=lambda run: partial(score_seed, self, run[1], "final", run[2])
        )
        return self._record_result(name)

    def _record_result(self, winner: str) -> ClimbResult:
        """Compare the held-out scores seed by seed and record the result."""
        with Campaign(self.campaign)._record() as record:
            state = ClimbRecord.read(record, self.name)
            if state.result is not None:
                return state.result
            before, after = state.final_scores("start"), state.final_scores("winner")
            estimate = mean_t_test([gain(self, before[seed], after[seed]) for seed in sorted(before)])
            means = statistics.fmean(before.values()), statistics.fmean(after.values())
            result = ClimbResult(winner, *means, estimate.estimate, estimate.ci_low, estimate.ci_high)
            record.append("climb_result", {"climb": self.name, "result": asdict(result)})
            return result

    def sheet(self) -> str:
        """Return the climb so far as one Markdown page; it runs nothing."""
        campaign = Campaign(self.campaign)
        if not campaign.path.is_file():
            return render_climb(self, ClimbRecord(None, [], [], None, [], None), None)
        with campaign._record() as record:
            return render_climb(self, self._read(record), record)

    def spec_hash(self) -> str:
        """Return a stable hash of the climb's settings, excluding mutable harness hashes."""
        settings = {key: value for key, value in self._settings().items() if key != "harness"}
        return sha({"name": self.name, **settings})

    def checkin(
        self,
        *,
        author: str,
        bottom_line: str,
        what_changed: str = "",
        what_it_means: str = "",
        asks: tuple[Any, ...] = (),
        records: tuple[str, ...] = (),
        path: str | Path | None = None,
        expected_head: str | None = None,
    ) -> CheckIn:
        """Append an agent-written check-in tied to this climb's settings and current record."""
        return record_checkin(
            self,
            author=author,
            bottom_line=bottom_line,
            what_changed=what_changed,
            what_it_means=what_it_means,
            asks=asks,
            records=records,
            path=path,
            expected_head=expected_head,
        )

    def checkins(self, *, path: str | Path | None = None) -> list[CheckIn]:
        """Return every check-in for this climb, oldest first."""
        return read_checkins(checkins_path(self, path=path))

    def review(self, *, checkin: CheckIn | None = None, path: str | Path | None = None) -> str:
        """Return the generated HTML review view for this climb; it runs nothing."""
        if checkin is None:
            items = self.checkins(path=path)
            checkin = items[-1] if items else None
        return render_climb_review(self, climb_record_for_review(self), checkin=checkin, path=path)
