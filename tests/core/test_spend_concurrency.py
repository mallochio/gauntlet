"""Concurrent spend submissions must deduplicate within the sidecar lock."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest

from gauntlet import Campaign
from gauntlet.checkin_state import append_sidecar, checkins_head, read_spend
from gauntlet.ledger import Ledger

if sys.platform != "win32":
    import fcntl

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="sidecar file locking is not supported on Windows")


def _submit_together(
    root: Path, target: Path, second: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> list[dict[str, Any] | ValueError]:
    """Stop both callers immediately before taking the real exclusive file lock."""
    barrier = Barrier(2, timeout=10)
    real_flock = fcntl.flock

    def synchronized_flock(handle, operation):
        if operation == fcntl.LOCK_EX:
            barrier.wait()
        return real_flock(handle, operation)

    def submit(fields):
        try:
            return Campaign(root).record_spend("job-1", path=target, **fields)
        except ValueError as exc:
            return exc

    first = {"dollars": 1.25, "seconds": 60, "source": "compute"}
    with monkeypatch.context() as scoped:
        scoped.setattr(fcntl, "flock", synchronized_flock)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(submit, fields) for fields in (first, second)]
            return [future.result(timeout=15) for future in futures]


def test_identical_simultaneous_submissions_record_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "checkins.jsonl"
    # Include an earlier record and a torn tail: the original prefix must survive.
    append_sidecar(target, "checkin", {"author": "Amp"})
    prefix = target.read_bytes()
    with target.open("ab") as handle:
        handle.write(b'{"incomplete":')
    results = _submit_together(tmp_path, target, {"dollars": 1.25, "seconds": 60, "source": "compute"}, monkeypatch)
    ledger = Ledger.open(target)
    assert [entry["event"] for entry in ledger.entries] == ["checkin", "spend"]
    assert target.read_bytes().startswith(prefix)
    assert results == [ledger.entries[1]["payload"]] * 2
    assert sum(row["dollars"] for row in read_spend(target)) == 1.25
    assert sum(row["seconds"] for row in read_spend(target)) == 60
    # Check-ins keep using the same hash chain and compare-and-append contract.
    head = checkins_head(target)
    append_sidecar(target, "checkin", {"author": "Sid"}, expected_head=head)
    with pytest.raises(ValueError, match="moved since"):
        append_sidecar(target, "checkin", {}, expected_head=head)
    assert len(Ledger.open(target).entries) == 3


@pytest.mark.parametrize("change", [{"dollars": 9.0}, {"seconds": 90}, {"source": "invoice"}])
def test_conflicting_simultaneous_submissions_refuse_the_loser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]
) -> None:
    root = tmp_path / "campaign"
    target = tmp_path / "repo" / "checkins.jsonl"
    second = {"dollars": 1.25, "seconds": 60, "source": "compute", **change}
    results = _submit_together(root, target, second, monkeypatch)
    stored = read_spend(target)
    assert len(Ledger.open(target).entries) == len(stored) == 1
    assert not root.exists()
    errors = [result for result in results if isinstance(result, ValueError)]
    assert len(errors) == 1
    assert "already recorded" in str(errors[0])
    assert [result for result in results if isinstance(result, dict)] == stored
