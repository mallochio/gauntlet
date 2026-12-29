"""Read the campaign and run ledgers that describe a plan's current state."""

from __future__ import annotations

import math
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from gauntlet.ledger import Ledger, LedgerIntegrityError

if sys.platform != "win32":
    import fcntl

CHECKIN_FILE = "checkins.jsonl"


def plan_spec_hash(plan: Any) -> str:
    """Return a plan's spec hash: the brief hash for a Brief, the spec hash for a Study."""
    return plan.hash() if hasattr(plan, "hash") else plan.spec_hash()


def campaign_around(run_dir: Path) -> Path | None:
    """Return the campaign directory whose record holds ``run_dir``, if any."""
    resolved = run_dir.resolve()
    for parent in (resolved, *resolved.parents):
        if (parent / "campaign.jsonl").is_file():
            return parent
    return None


def campaign_of(plan: Any, campaign: str | Path | None = None, run_dir: str | Path | None = None) -> Path | None:
    """Return the campaign directory that describes a plan, if any."""
    if campaign is not None:
        return Path(campaign)
    if hasattr(plan, "campaign"):
        return Path(plan.campaign)
    variant = getattr(plan, "variant", None)
    if variant is not None and variant.campaign is not None:
        return Path(variant.campaign)
    if run_dir is not None:
        return campaign_around(Path(run_dir))
    return None


def open_complete(path: Path) -> Ledger:
    """Open a ledger, ignoring an unfinished last line left by a crash or another writer."""
    data = path.read_bytes()
    complete = data[: data.rfind(b"\n") + 1]
    return Ledger._reopen(path, complete)


def _continuation_record(root: Path) -> Ledger:
    """Open a campaign record for continuation, refusing a missing or damaged one."""
    path = root / "campaign.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"the campaign to continue has no campaign.jsonl: {path}")
    try:
        return open_complete(path)
    except LedgerIntegrityError as exc:
        raise LedgerIntegrityError(f"the campaign to continue fails its check: {path} ({exc})") from exc


def relative_link(root: Path, old: Path) -> str:
    """Return the path from ``root`` to ``old``, relative when possible."""
    try:
        return Path(os.path.relpath(old.resolve(), root.resolve())).as_posix()
    except ValueError:
        return str(old.resolve())


def same_continuation(entry: dict[str, Any], link: str, old: Ledger) -> None:
    """Return if an existing continuation matches, or refuse a different or changed old record."""
    payload = entry["payload"]
    if payload.get("from") != link:
        raise ValueError(f"this campaign already continues {payload.get('from')}; use a new campaign")
    head = str(payload.get("head", ""))
    current = old.entries[-1]["hash"] if old.entries else ""
    if head != current:
        raise LedgerIntegrityError(
            f"the continued campaign changed since it was linked (expected head {head[:12] or 'empty'}, "
            f"found {current[:12] or 'empty'}); start a new campaign to continue it"
        )


def continuation_chain(root: str | Path, seen: set[Path] | None = None) -> list[Ledger]:
    """Return each verified campaign record from ``root`` back through its continuation links."""
    root_path = Path(root)
    resolved = root_path.resolve()
    seen = set() if seen is None else seen
    if resolved in seen:
        raise ValueError(f"campaign continuation forms a cycle at {root_path}")
    seen.add(resolved)
    record = _continuation_record(root_path)
    records = [record]
    for entry in record.events("continued"):
        payload = entry["payload"]
        link = str(payload.get("from", ""))
        if not link:
            raise LedgerIntegrityError(f"campaign continuation in {root_path} has no source campaign")
        old_root = Path(link) if Path(link).is_absolute() else root_path / link
        old_records = continuation_chain(old_root, seen)
        head = str(payload.get("head", ""))
        current = old_records[0].entries[-1]["hash"] if old_records[0].entries else ""
        if head != current:
            raise LedgerIntegrityError(
                f"the continued campaign {old_root} changed since it was linked (expected head "
                f"{head[:12] or 'empty'}, found {current[:12] or 'empty'}); start a new campaign to continue it"
            )
        records.extend(old_records)
    return records


def ledger_files(plan: Any, campaign: str | Path | None = None, run_dir: str | Path | None = None) -> dict[str, Path]:
    """Return every ledger describing the plan's state, keyed by a path relative to the campaign."""
    root = campaign_of(plan, campaign, run_dir)
    files: dict[str, Path] = {}
    if root is not None and (root / "campaign.jsonl").is_file():
        files["campaign.jsonl"] = root / "campaign.jsonl"
        record = open_complete(root / "campaign.jsonl")
        for entry in record.entries:
            if entry["event"] in ("variant", "study"):
                run = entry["payload"].get("run")
                path = root / str(run) / "ledger.jsonl" if run else None
                if path is not None and path.is_file():
                    files[path.relative_to(root).as_posix()] = path
        for path in sorted(root.glob("*/ledger.jsonl")):
            files.setdefault(path.relative_to(root).as_posix(), path)
    if run_dir is not None:
        path = Path(run_dir) / "ledger.jsonl"
        if path.is_file():
            if root is not None and path.resolve().is_relative_to(root.resolve()):
                files[path.relative_to(root).as_posix()] = path
            else:
                files["ledger.jsonl"] = path
    return dict(sorted(files.items()))


def ledger_heads(plan: Any, campaign: str | Path | None = None, run_dir: str | Path | None = None) -> dict[str, str]:
    """Return the last hash of every ledger that describes the plan's current state."""
    heads: dict[str, str] = {}
    for key, path in ledger_files(plan, campaign, run_dir).items():
        entries = open_complete(path).entries
        heads[key] = entries[-1]["hash"] if entries else ""
    return heads


def records_since(
    plan: Any, ledgers: dict[str, str], campaign: str | Path | None = None, run_dir: str | Path | None = None
) -> tuple[int, bool]:
    """Return records added since a ledger snapshot and whether a ledger it described is missing or cut back."""
    current = ledger_files(plan, campaign, run_dir)
    since = 0
    missing = False
    for key, path in current.items():
        entries = open_complete(path).entries
        recorded = ledgers.get(key)
        if not recorded:
            since += len(entries)
            continue
        found = next((index for index, entry in enumerate(entries) if entry["hash"] == recorded), None)
        if found is None:
            missing = True
            since += len(entries)
        else:
            since += len(entries) - found - 1
    missing = missing or any(key not in current for key in ledgers)
    return since, missing


def sidecar_path(root: str | Path, path: str | Path | None = None) -> Path:
    """Return the sidecar file for a campaign root: path, or checkins.jsonl in the root."""
    return Path(path) if path is not None else Path(root) / CHECKIN_FILE


def checkins_path(
    plan: Any,
    campaign: str | Path | None = None,
    run_dir: str | Path | None = None,
    path: str | Path | None = None,
) -> Path:
    """Return where a plan's check-ins live: path, or checkins.jsonl in its campaign or run directory."""
    if path is not None:
        return Path(path)
    root = campaign_of(plan, campaign, run_dir)
    if root is not None:
        return sidecar_path(root)
    if run_dir is not None:
        return sidecar_path(run_dir)
    raise ValueError("a check-in needs a campaign, a run directory, or an explicit path")


def checkins_head(path: Path) -> str:
    """Return the last check-in hash in a checkins.jsonl file, or an empty string when it has none."""
    if not path.is_file():
        return ""
    entries = open_complete(path).entries
    return entries[-1]["hash"] if entries else ""


@contextmanager
def _locked_sidecar(path: str | Path) -> Iterator[Ledger]:
    """Yield the verified sidecar with an exclusive file lock where supported."""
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
        yield Ledger._reopen(target, complete)


def append_sidecar(
    path: str | Path, event: str, payload: dict[str, Any], *, expected_head: str | None = None, kind: str = "record"
) -> None:
    """Append one record to a sidecar ledger under a local lock, refusing a moved expected head."""
    target = Path(path)
    with _locked_sidecar(target) as ledger:
        head = ledger.entries[-1]["hash"] if ledger.entries else ""
        if expected_head is not None and head != expected_head:
            raise ValueError(
                f"{target} moved since this {kind} was prepared (expected head "
                f"{expected_head[:12] or 'empty'}, found {head[:12] or 'empty'}); "
                "read the latest record and write again"
            )
        ledger.append(event, payload)


def read_spend(path: str | Path) -> list[dict[str, Any]]:
    """Read every recorded spend entry from a sidecar file, oldest first."""
    target = Path(path)
    if not target.is_file():
        return []
    ledger = open_complete(target)
    return [dict(entry["payload"]) for entry in ledger.events("spend")]


def spend_records(
    plan: Any,
    campaign: str | Path | None = None,
    run_dir: str | Path | None = None,
    path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return recorded spend from a plan's sidecar file, or an empty list when it has none."""
    try:
        target = checkins_path(plan, campaign, run_dir, path)
    except ValueError:
        return []
    return read_spend(target)


def _non_negative(label: str, value: Any) -> float:
    """Return a finite non-negative number for a spend field, refusing booleans and text."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value < 0:
        raise ValueError(f"{label} must be a finite number of at least 0, got {value!r}")
    return float(value)


def _check_spend(
    existing: dict[str, Any] | None, job: str, cost: float, duration: float, origin: str
) -> dict[str, Any] | None:
    """Return an identical existing spend record, or refuse a changed repeat for the same job."""
    if existing is None:
        return None
    same = (float(existing.get("dollars", 0)), float(existing.get("seconds", 0)), existing.get("source"))
    if same != (cost, duration, origin):
        raise ValueError(f"job {job!r} is already recorded with different cost or duration")
    return existing


def record_spend(
    root: str | Path,
    job_id: str,
    *,
    dollars: float,
    seconds: float,
    source: str,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Record a finished job's dollars and duration once by job ID, labelled with its source."""
    job, origin = job_id.strip(), source.strip()
    if not job:
        raise ValueError("record_spend needs a non-empty job_id")
    if not origin:
        raise ValueError("record_spend needs a source saying where the cost and duration came from")
    cost, duration = _non_negative("dollars", dollars), _non_negative("seconds", seconds)
    target = sidecar_path(root, path)
    with _locked_sidecar(target) as ledger:
        existing = next(
            (dict(entry["payload"]) for entry in ledger.events("spend") if entry["payload"].get("job_id") == job),
            None,
        )
        repeated = _check_spend(existing, job, cost, duration, origin)
        if repeated is not None:
            return repeated
        payload = {
            "job_id": job,
            "dollars": cost,
            "seconds": duration,
            "source": origin,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        ledger.append("spend", payload)
        return payload
