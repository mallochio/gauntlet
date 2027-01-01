"""Pin explicit campaign attachments. Free-text references never trigger filesystem access."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gauntlet.ledger import Ledger, LedgerIntegrityError
from gauntlet.preflight.core import file_sha256


def scored_output(ledger: Path, info: Any) -> dict[str, Any]:
    """Snapshot a campaign-local output per seed. Other result descriptions remain plain text."""
    file = info.get("result") if isinstance(info, dict) else None
    if not isinstance(file, str) or not file:
        return {}
    try:
        return {"output": attachment(ledger, file)}
    except ValueError:
        return {}


def attachment(ledger: Path, file: str | Path | None) -> dict[str, str]:
    """Hash an existing regular file under the campaign, excluding the ledger and its aliases."""
    if file is None:
        return {}
    root = ledger.parent.resolve()
    relative = Path(file)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("evidence_file must be relative to the campaign directory")
    try:
        path = (root / relative).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file() or path.samefile(ledger):
            raise ValueError("evidence_file must be a regular file inside the campaign other than its ledger")
        digest = file_sha256(path)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"cannot read evidence_file {file}: {exc}") from exc
    return {"evidence_file": relative.as_posix(), "evidence_sha256": digest}


def verify_attachments(record: Ledger) -> None:
    """Recheck even superseded evidence at the location where it was attached."""
    for entry in record.entries:
        payload = entry["payload"]
        if entry["event"] not in ("finding", "case_attempt") or "evidence_file" not in payload:
            continue
        file = payload["evidence_file"]
        try:
            current = attachment(record.path, file)
        except ValueError as exc:
            raise LedgerIntegrityError(f"cannot verify evidence {file}: {exc}") from exc
        if current["evidence_sha256"] != payload["evidence_sha256"]:
            raise LedgerIntegrityError(f"evidence file {file} changed in {record.path.parent}")


def reference(fields: dict[str, str]) -> str:
    """Describe what was recorded, without claiming to have verified it during rendering."""
    if "evidence_file" not in fields:
        return fields.get("evidence", "")
    return f"{fields['evidence_file']} (SHA-256 recorded: {fields['evidence_sha256'][:12]}…)"
