"""A bounded, agent-written check-in record, kept apart from the campaign ledger.

A check-in is commentary on the structured spec and ledgers, not part of either. It lives in
``checkins.jsonl`` by default next to ``campaign.jsonl``, or at an explicit path such as the project's
Git repository when the campaign sits on a shared volume. Writing one takes no campaign lock and leaves
the campaign's hash chain untouched.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.checkin_state import (
    checkins_head,
    checkins_path,
    ledger_heads,
    open_complete,
    plan_spec_hash,
    records_since,
)
from gauntlet.ledger import Ledger

if TYPE_CHECKING:
    from gauntlet.brief import Brief
    from gauntlet.spec import Study

if sys.platform != "win32":
    import fcntl

TEXT_LIMIT = 600


def _text(label: str, value: str, *, required: bool = False) -> str:
    """Return a stripped text field, refusing an empty required field or one over the length limit."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    text = value.strip()
    if len(text) > TEXT_LIMIT:
        raise ValueError(f"{label} is {len(text)} characters; keep it to {TEXT_LIMIT} or fewer")
    if required and not text:
        raise ValueError(f"a check-in needs {label}")
    return text


@dataclass(frozen=True)
class Ask:
    """One question for a person: the question, its options, and what the answer blocks."""

    question: str
    options: tuple[str, ...] = ()
    blocks: str = ""

    def __post_init__(self) -> None:
        """Normalize options and refuse an empty question, missing options, or a missing blocker."""
        object.__setattr__(self, "question", _text("an ask's question", self.question, required=True))
        options = tuple(self.options)
        if not options:
            raise ValueError("an ask needs at least one option")
        object.__setattr__(self, "options", tuple(_text("an ask option", option, required=True) for option in options))
        object.__setattr__(self, "blocks", _text("an ask's blocks", self.blocks, required=True))

    def payload(self) -> dict[str, Any]:
        """Return the JSON-ready record payload."""
        return {"question": self.question, "options": list(self.options), "blocks": self.blocks}

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> Ask:
        """Rebuild an ask from a stored payload."""
        return cls(
            question=str(payload.get("question", "")),
            options=tuple(str(option) for option in payload.get("options", ())),
            blocks=str(payload.get("blocks", "")),
        )


@dataclass(frozen=True)
class CheckIn:
    """Agent-written commentary tied to one exact spec and snapshot of every campaign ledger."""

    spec_hash: str
    author: str
    bottom_line: str
    at: str = ""
    ledgers: Mapping[str, str] = field(default_factory=dict)
    what_changed: str = ""
    what_it_means: str = ""
    asks: tuple[Ask, ...] = ()
    records: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Normalize fields, fill the time when empty, and enforce the text limit."""
        if not self.spec_hash.strip():
            raise ValueError("a check-in needs the spec_hash it describes")
        if not isinstance(self.ledgers, Mapping):
            raise ValueError("a check-in's ledgers must map a ledger path to its head hash")
        object.__setattr__(self, "ledgers", {str(path): str(head) for path, head in self.ledgers.items()})
        object.__setattr__(self, "author", _text("a check-in's author", self.author, required=True))
        at = self.at.strip() or datetime.now(timezone.utc).isoformat(timespec="seconds")
        object.__setattr__(self, "at", _text("a check-in's time", at, required=True))
        object.__setattr__(self, "bottom_line", _text("a check-in's bottom_line", self.bottom_line, required=True))
        object.__setattr__(self, "what_changed", _text("a check-in's what_changed", self.what_changed))
        object.__setattr__(self, "what_it_means", _text("a check-in's what_it_means", self.what_it_means))
        asks = tuple(self.asks)
        if not all(isinstance(ask, Ask) for ask in asks):
            raise ValueError("asks must be Ask objects")
        object.__setattr__(self, "asks", asks)
        records = tuple(self.records)
        if any(not isinstance(record, str) or not record.strip() for record in records):
            raise ValueError("records must be non-empty record ids such as campaign.jsonl#3")
        object.__setattr__(self, "records", tuple(record.strip() for record in records))

    def payload(self) -> dict[str, Any]:
        """Return the JSON-ready record payload."""
        return {
            "spec_hash": self.spec_hash,
            "ledgers": dict(self.ledgers),
            "author": self.author,
            "at": self.at,
            "bottom_line": self.bottom_line,
            "what_changed": self.what_changed,
            "what_it_means": self.what_it_means,
            "asks": [ask.payload() for ask in self.asks],
            "records": list(self.records),
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> CheckIn:
        """Rebuild a check-in from a stored payload."""
        return cls(
            spec_hash=str(payload["spec_hash"]),
            author=str(payload.get("author", "")),
            bottom_line=str(payload.get("bottom_line", "")),
            at=str(payload.get("at", "")),
            ledgers={str(path): str(head) for path, head in dict(payload.get("ledgers", {})).items()},
            what_changed=str(payload.get("what_changed", "")),
            what_it_means=str(payload.get("what_it_means", "")),
            asks=tuple(Ask.from_payload(item) for item in payload.get("asks", ())),
            records=tuple(str(item) for item in payload.get("records", ())),
        )

    def problem(
        self, plan: Study | Brief, campaign: str | Path | None = None, run_dir: str | Path | None = None
    ) -> str | None:
        """Return why this check-in no longer describes the current spec and ledgers, or None when current."""
        since, missing = records_since(plan, dict(self.ledgers), campaign, run_dir)
        notes: list[str] = []
        if self.spec_hash != plan_spec_hash(plan):
            notes.append(f"written for an earlier spec {self.spec_hash[:12]}")
        if missing:
            notes.append("the ledger state it describes is no longer present")
        if since:
            notes.append(f"written before the last {since} record{'s' if since != 1 else ''}")
        return "; ".join(notes) or None


def read_checkins(path: str | Path) -> list[CheckIn]:
    """Read every check-in from a checkins.jsonl file, or return an empty list when it does not exist."""
    target = Path(path)
    if not target.is_file():
        return []
    ledger = open_complete(target)
    return [CheckIn.from_payload(entry["payload"]) for entry in ledger.events("checkin")]


def write_checkin(path: str | Path, checkin: CheckIn, *, expected_head: str | None = None) -> CheckIn:
    """Append a check-in to checkins.jsonl, refusing when the file's head moved past expected_head."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        if sys.platform != "win32":
            fcntl.flock(handle, fcntl.LOCK_EX)
        data = target.read_bytes()
        complete = data[: data.rfind(b"\n") + 1]
        if len(complete) != len(data):
            with target.open("r+b") as writer:
                writer.truncate(len(complete))
        ledger = Ledger._reopen(target, complete)
        head = ledger.entries[-1]["hash"] if ledger.entries else ""
        if expected_head is not None and head != expected_head:
            raise ValueError(
                f"{target} moved since this check-in was prepared (expected head "
                f"{expected_head[:12] or 'empty'}, found {head[:12] or 'empty'}); "
                "read the latest check-in and write again"
            )
        ledger.append("checkin", checkin.payload())
    return checkin


def make_checkin(
    plan: Study | Brief,
    *,
    author: str,
    bottom_line: str,
    what_changed: str = "",
    what_it_means: str = "",
    asks: tuple[Ask, ...] = (),
    records: tuple[str, ...] = (),
    campaign: str | Path | None = None,
    run_dir: str | Path | None = None,
) -> CheckIn:
    """Build a check-in tied to the plan's current spec and ledger heads."""
    return CheckIn(
        spec_hash=plan_spec_hash(plan),
        author=author,
        bottom_line=bottom_line,
        ledgers=ledger_heads(plan, campaign, run_dir),
        what_changed=what_changed,
        what_it_means=what_it_means,
        asks=tuple(asks),
        records=tuple(records),
    )


def record_checkin(
    plan: Study | Brief,
    *,
    author: str,
    bottom_line: str,
    what_changed: str = "",
    what_it_means: str = "",
    asks: tuple[Ask, ...] = (),
    records: tuple[str, ...] = (),
    campaign: str | Path | None = None,
    run_dir: str | Path | None = None,
    path: str | Path | None = None,
    expected_head: str | None = None,
) -> CheckIn:
    """Build and append a check-in for a plan, defaulting to checkins.jsonl in its campaign."""
    target = checkins_path(plan, campaign, run_dir, path)
    head = checkins_head(target) if expected_head is None else expected_head
    checkin = make_checkin(
        plan,
        author=author,
        bottom_line=bottom_line,
        what_changed=what_changed,
        what_it_means=what_it_means,
        asks=asks,
        records=records,
        campaign=campaign,
        run_dir=run_dir,
    )
    return write_checkin(target, checkin, expected_head=head)
