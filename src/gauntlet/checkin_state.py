"""Read the campaign and run ledgers that describe a plan's current state."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gauntlet.ledger import Ledger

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
        return root / CHECKIN_FILE
    if run_dir is not None:
        return Path(run_dir) / CHECKIN_FILE
    raise ValueError("a check-in needs a campaign, a run directory, or an explicit path")


def checkins_head(path: Path) -> str:
    """Return the last check-in hash in a checkins.jsonl file, or an empty string when it has none."""
    if not path.is_file():
        return ""
    entries = open_complete(path).entries
    return entries[-1]["hash"] if entries else ""
