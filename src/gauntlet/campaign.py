"""A campaign: every run directory for one question, with one look at each held-out set across all of them.

``run_study(study, campaign="runs/sft")`` runs a study in ``runs/sft/<spec hash>``, so a rerun of the same
spec lands in its own directory. A run directory under a campaign directory joins that campaign too.
The campaign keeps ``campaign.jsonl``, a hash-chained record of each study it admitted, each refusal, and
each held-out opening with the hash of the ``sealed_open`` record in that study's ledger. Before a study
runs and again before its held-out split opens, the campaign refuses a study when any of its held-out items
was already opened, run on as development data, or explored, and a ledger that no longer holds an opening the
campaign recorded. For open-ended work, ``explored`` records the items looked at and ``finding`` what they
suggested; ``sheet`` lists both.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from gauntlet.checkin_state import continuation_chain, record_spend, relative_link, same_continuation
from gauntlet.fingerprint import canonical_json
from gauntlet.gates import Verdict
from gauntlet.item_use import DEVELOPMENT, EXPLORED, HELD_OUT, note_items, note_split, notes, reuse_problem
from gauntlet.ledger import Ledger, LedgerIntegrityError, _unverified
from gauntlet.preflight.core import held_out_content_digest, item_hashes
from gauntlet.record_index import index
from gauntlet.spec import Split, Study
from gauntlet.verdict import SpecChangedError, StudyResult, _record_verdict

if sys.platform != "win32":
    import fcntl

CAMPAIGN_FILE = "campaign.jsonl"


def _lock(handle: Any) -> None:
    """Hold an exclusive lock on an open file until it closes, where the platform offers one."""
    if sys.platform != "win32":
        fcntl.flock(handle, fcntl.LOCK_EX)


def _verified(path: Path, *, tail: bool = False) -> Ledger:
    """Open the campaign record, first dropping an incomplete last line that a crash cut short.

    A record that fails its check raises before any study is written, with how to repair it. With ``tail``, only
    the last 4 KiB this process verified and the lines after them are read; an edit before those 4 KiB is found
    by the full check the runner makes before each gate decision on the confirm rung, so before the verdict.
    """
    unverified = _unverified(path) if tail else None
    start, data = unverified if unverified is not None else (0, path.read_bytes())
    complete = data[: data.rfind(b"\n") + 1]
    torn = len(data) - len(complete)
    if torn:
        with path.open("r+b") as handle:
            handle.truncate(start + len(complete))
    try:
        record = Ledger._reopen(path, complete, start)
    except (LedgerIntegrityError, UnicodeDecodeError) as exc:
        raise LedgerIntegrityError(
            f"{path} fails its check ({exc}), so nothing was run or written to the study. To repair it, restore "
            "campaign.jsonl from a backup. Without one, the held-out items it recorded are no longer protected: "
            "move the folder aside and start a new campaign with fresh held-out items. Never edit it by hand."
        ) from exc
    if torn:
        record.append("torn_line_dropped", {"bytes": torn})
    return record


class Campaign:
    """The directory that holds the run directories for one question, and its record."""

    def __init__(self, root: str | Path) -> None:
        """Bind the campaign to its directory; the record is created on first use."""
        self.root = Path(root)
        self.path = self.root / CAMPAIGN_FILE
        self._open: Ledger | None = None

    @classmethod
    def around(cls, run_dir: Path) -> Campaign | None:
        """Return the campaign whose directory holds ``run_dir``, if any."""
        resolved = run_dir.resolve()
        for parent in (resolved, *resolved.parents):
            if (parent / CAMPAIGN_FILE).is_file():
                return cls(parent)
        return None

    @classmethod
    def locate(
        cls, study: Study, run_dir: str | Path | None, campaign: str | Path | None
    ) -> tuple[Path, Campaign | None]:
        """Return the run directory and campaign for ``run_study``: the spec's directory in ``campaign``, or ``run_dir``."""
        if campaign is not None and run_dir is None:
            try:
                spec_hash = study.spec_hash()
            except ValueError as exc:
                raise SpecChangedError(
                    f"the spec can no longer be hashed ({exc}), so nothing was run or written"
                ) from exc
            return Path(campaign) / spec_hash[:12], cls(campaign)
        if run_dir is not None and campaign is None:
            return Path(run_dir), cls.around(Path(run_dir))
        raise TypeError("run_study() takes a run directory or campaign=, exactly one of them")

    @contextmanager
    def _record(self, *, tail: bool = False) -> Iterator[Ledger]:
        """Yield the verified campaign record, locked against other studies; reentrant for the holder.

        ``tail`` checks only the end of the record, as ``_verified`` explains.
        """
        if self._open is not None:
            yield self._open
            return
        self.root.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            _lock(handle)
            self._open = _verified(self.path, tail=tail)
            try:
                _verify_continuations(self.root, self._open)
                yield self._open
            finally:
                self._open = None

    def verify(self) -> None:
        """Check the record now, so a damaged one stops a run before it writes anything to its study."""
        with self._record():
            pass

    def continue_from(self, old: str | Path) -> None:
        """Continue an earlier campaign: link to its record and inherit every used item and opening."""
        old_root = Path(old)
        records = continuation_chain(old_root)
        link = relative_link(self.root, old_root)
        with self._record() as record:
            existing = record.events("continued")
            if existing:
                same_continuation(existing[0], link, records[0])
                return
            head = records[0].entries[-1]["hash"] if records[0].entries else ""
            record.append("continued", {"from": link, "head": head})
            _inherit(record, records)

    def record_spend(
        self, job_id: str, *, dollars: float, seconds: float, source: str, path: str | Path | None = None
    ) -> dict[str, Any]:
        """Record a finished job's dollars and duration once by job ID, labelled with its source."""
        return record_spend(self.root, job_id, dollars=dollars, seconds=seconds, source=source, path=path)

    def explored(self, items: Iterable[Any], *, by: str) -> None:
        """Record items someone looked at, in the same form a Split would hold them; they are then refused as held-out data."""
        if isinstance(items, (str, bytes)):
            raise TypeError("explored() takes a list of items, not one string")
        if not by.strip():
            raise ValueError("explored(by=...) must say what looked at the items")
        hashes = item_hashes(Split("explored", tuple(items))) or []
        with self._record() as record:
            note_items(record, by, EXPLORED, hashes)
            record.append("explored", {"by": by, "count": len(hashes)})

    def finding(self, text: str, *, evidence: str = "") -> None:
        """Record something the explored data suggested; the sheet lists it as unconfirmed."""
        if not text.strip():
            raise ValueError("a finding must not be empty")
        with self._record() as record:
            record.append("finding", {"text": text, "evidence": evidence})

    def sheet(self) -> str:
        """Return the findings and explored items as Markdown; it writes nothing."""
        lines: list[str] = []
        if self.path.is_file():
            with self._record() as record:
                lines = notes(record)
        return "\n".join([f"# Campaign: {self.root.name}", "", *(lines or ["Nothing explored yet.", ""])])

    def catch_up(self, study: Study, ledger: Ledger) -> None:
        """Record the confirm-rung runs, verdict, and openings of a finished study that a failed write left out."""
        with self._record() as record:
            run = ledger.path.parent.resolve().relative_to(self.root.resolve()).as_posix()
            _record_writes(record, run, study, ledger)
            _record_openings(record, run, study.splits.held_out, ledger)

    def _note_write(self, run: str, study: Study, record: dict[str, Any]) -> None:
        """Record the hash of a confirm-rung run or a verdict as the study's ledger writes it.

        This is the one lock that checks only the record's end: it runs for every confirm-rung run. The gate before
        those runs and the runner's check before each confirm gate decision, so before the verdict, check it all.
        """
        if _recorded(study, record):
            with self._record(tail=True) as campaign:
                campaign.append("record", {"run": run, "event": record["event"], "head": record["hash"]})

    def gate(
        self, study: Study, ledger: Ledger, open_split: Callable[[Callable[[], None]], StudyResult | None] | None = None
    ) -> StudyResult | None:
        """Refuse a study the campaign does not admit; with ``open_split``, call it with the claim to make before opening."""
        with self._record() as record:
            run = ledger.path.parent.resolve().relative_to(self.root.resolve()).as_posix()
            held_out = study.splits.held_out
            ledger.on_write = lambda written: self._note_write(run, study, written)
            if run not in index(record).studies:
                record.append("study", {"run": run, "name": study.name, "spec_hash": study.spec_hash()})
            problem = _problem(record, run, held_out, ledger)
            if problem is not None:
                record.append("refused", {"run": run, "reason": problem})
                return _record_verdict(study, ledger, Verdict.INADMISSIBLE, problem)
            _record_writes(record, run, study, ledger)
            if open_split is None:
                note_split(record, run, DEVELOPMENT, study.splits.dev)
                _record_openings(record, run, held_out, ledger)
                return None

            def claim() -> None:
                """Record the claim on these held-out items, once, just before the split opens."""
                if run not in index(record).started_runs:
                    record.append("opening_started", {"run": run, "held_out": held_out_content_digest(held_out)})
                note_split(record, run, HELD_OUT, held_out)

            outcome = open_split(claim)
            _record_openings(record, run, held_out, ledger)
            return outcome


def _verify_continuations(root: Path, record: Ledger) -> None:
    """Verify every campaign record a continuation links to, refusing a damaged or missing one."""
    if record.events("continued"):
        continuation_chain(root)


def _inherit(record: Ledger, sources: list[Ledger]) -> None:
    """Copy used items, openings, and exploration notes from older campaigns, once each."""
    seen_items: set[str] = set()
    seen_other: set[str] = set()
    for source in sources:
        for entry in source.events():
            event, payload = entry["event"], dict(entry["payload"])
            if event == "items":
                fresh = [item for item in payload.get("items", []) if item not in seen_items]
                if fresh:
                    seen_items.update(fresh)
                    record.append("items", {**payload, "items": fresh})
            elif event in ("opening", "opening_started", "explored", "finding"):
                key = canonical_json([event, payload])
                if key not in seen_other:
                    seen_other.add(key)
                    record.append(event, payload)


def _problem(record: Ledger, run: str, held_out: Any, ledger: Ledger) -> str | None:
    """Return why the campaign refuses this run directory, or ``None``."""
    held = {entry["hash"] for entry in ledger.entries}
    found = index(record)
    for head in found.openings.get(run, ()):
        if head not in held:
            return (
                f"the ledger no longer holds the held-out opening the campaign recorded ({head[:12]}); "
                "it was cut back, deleted, or replaced"
            )
    for event, head in found.records.get(run, ()):
        if head not in held:
            kind = "verdict" if event == "verdict" else "held-out run"
            return (
                f"the ledger no longer holds a {kind} the campaign recorded ({head[:12]}); "
                "it was cut back, deleted, or replaced"
            )
    return reuse_problem(record, run, held_out, opened=ledger.sealed_open_count() > 0)


def _recorded(study: Study, entry: dict[str, Any]) -> bool:
    """Return whether a ledger record is a verdict or a run on the confirm rung, whatever its split is called."""
    confirm = {rung.label for rung in study.ladder.rungs if rung.role == "confirm"}
    return entry["event"] == "verdict" or (entry["event"] == "run" and entry["payload"].get("rung") in confirm)


def _record_writes(record: Ledger, run: str, study: Study, ledger: Ledger) -> None:
    """Record each confirm-rung run and verdict the ledger holds that the campaign has not recorded yet."""
    known = {head for _, head in index(record).records.get(run, ())}
    for entry in ledger.entries:
        if _recorded(study, entry) and entry["hash"] not in known:
            record.append("record", {"run": run, "event": entry["event"], "head": entry["hash"]})


def _record_openings(record: Ledger, run: str, held_out: Any, ledger: Ledger) -> None:
    """Record each held-out opening in the ledger, and its items, that the campaign has not recorded yet."""
    openings = ledger.events("sealed_open")
    for entry in openings:
        if entry["hash"] not in index(record).opening_heads:
            digest = held_out_content_digest(held_out)
            record.append("opening", {"run": run, "held_out": digest, "head": entry["hash"]})
    if openings:
        note_split(record, run, HELD_OUT, held_out)
