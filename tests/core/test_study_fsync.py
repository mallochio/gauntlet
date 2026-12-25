"""Which ledger records skip their own fsync: only development runs written soon after the last fsync."""

from __future__ import annotations

import json
import os
import random
import statistics
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from gauntlet import Arm, Campaign, Claim, Ledger, RunContext, Split, Splits, Study, Verdict, run_study

DEV = tuple(f"d{index}" for index in range(120))
HELD_OUT = tuple(f"h{index}" for index in range(120))


def _study(evaluator) -> Study:
    return Study(
        name="fsync",
        hypothesis="The treatment raises the score.",
        baseline=Arm("baseline", 0.0),
        treatment=Arm("treatment", 1.0),
        evaluator=evaluator,
        splits=Splits(dev=Split("dev", DEV), held_out=Split("held-out", HELD_OUT)),
        claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.02),
    )


def _honest(candidate: float, context: RunContext) -> dict[str, float]:
    """Read the items handed in; the treatment helps on dev only."""
    noise = random.Random(f"{context.seed}-{context.arm.name}-{context.rung.label}").gauss(0.0, 0.02)
    difficulty = statistics.fmean(int(item[1:]) % 7 for item in context.split.items) / 100
    effect = 0.08 if context.split.name == "dev" else 0.0
    return {"score": 0.6 - difficulty + candidate * effect + noise}


def _sync_trace(tmp_path: Path, evaluator) -> tuple[set[tuple[str, Any, bool]], bytes]:
    """Run a campaign study after exploring two items; return each (event, rung or use, fsynced) written, and bytes."""
    store, fsync, fsyncs, written = Ledger._store, os.fsync, [], set()

    def recording_store(self: Ledger, line: str) -> None:
        before = len(fsyncs)
        store(self, line)
        for record in map(json.loads, line.splitlines()):
            payload = record["payload"]
            written.add((record["event"], payload.get("rung", payload.get("use")), len(fsyncs) > before))

    def counting_fsync(fd: int) -> None:
        fsyncs.append(fd)
        fsync(fd)

    with patch.object(Ledger, "_store", recording_store), patch.object(os, "fsync", counting_fsync):
        Campaign(tmp_path).explored(["x1", "x2"], by="error analysis")
        result = run_study(_study(evaluator), campaign=tmp_path)
    assert result.verdict is Verdict.INCONCLUSIVE
    return written, result.ledger_path.read_bytes() + (tmp_path / "campaign.jsonl").read_bytes()


def _slow(candidate: float, context: RunContext) -> dict[str, float]:
    """Score as ``_honest`` does after 20 ms, longer than the sync window the test sets."""
    time.sleep(0.02)
    return _honest(candidate, context)


def test_only_quick_development_runs_skip_their_fsync_and_the_bytes_do_not_depend_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A held-out run, opening, gate, verdict, or campaign record is fsynced as written, so a power cut loses none.

    A development run skips its fsync only within the window after the ledger's last one; a slower one is fsynced.
    """
    monkeypatch.setattr("gauntlet.ledger.SYNC_WINDOW_SECONDS", 60.0)
    quick, quick_bytes = _sync_trace(tmp_path / "quick", _honest)
    monkeypatch.setattr("gauntlet.ledger.SYNC_WINDOW_SECONDS", 0.0)
    _, synced_bytes = _sync_trace(tmp_path / "synced", _honest)
    monkeypatch.setattr("gauntlet.ledger.SYNC_WINDOW_SECONDS", 0.005)
    slow, _ = _sync_trace(tmp_path / "slow", _slow)

    assert {(event, kind) for event, kind, synced in quick if not synced} == {("run", "screen"), ("run", "scale")}
    assert {"gate", "sealed_open", "verdict", "record", "opening", "items"} <= {e for e, _, s in quick if s}
    assert ("run", "confirm", True) in quick
    assert {(event, kind) for event, kind, synced in slow if not synced} == set()
    assert quick_bytes == synced_bytes
