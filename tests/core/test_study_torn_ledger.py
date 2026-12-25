"""A study's own ledger killed mid-write: the incomplete last line is dropped and the resume matches a clean run."""

from __future__ import annotations

import json
import os
import random
import statistics
import time
from dataclasses import replace
from enum import Enum
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from gauntlet import (
    Arm,
    Campaign,
    Claim,
    Ledger,
    LedgerIntegrityError,
    RunContext,
    Split,
    Splits,
    Study,
    Verdict,
    run_study,
)

DEV = tuple(f"d{index}" for index in range(120))
HELD_OUT = tuple(f"h{index}" for index in range(120))
EFFECT = {"dev": 0.08, "held-out": 0.0}
HELD_OUT_READS: list[int] = []


def _study(evaluator) -> Study:
    return Study(
        name="mistakes",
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
    return {"score": 0.6 - difficulty + candidate * EFFECT[context.split.name] + noise}


def _count_held_out(candidate: float, context: RunContext) -> dict[str, float]:
    """Count each held-out evaluation, then score it as ``_honest`` does."""
    if context.split.name == "held-out":
        HELD_OUT_READS.append(context.seed)
    return _honest(candidate, context)


def _run_in(study: Study, root: Path, campaign: bool):
    return run_study(study, campaign=root) if campaign else run_study(study, root / "run")


def _ledger_in(study: Study, root: Path, campaign: bool) -> Path:
    folder = root / study.spec_hash()[:12] if campaign else root / "run"
    return folder / "ledger.jsonl"


def _killed_mid_write(match: str, nth: int, cut: str):
    """Return a patch that kills the process during the ``nth`` ledger write whose line contains ``match``.

    ``cut`` is ``partial`` for half the line, or ``unterminated`` for every byte except the newline.
    """
    real_store = Ledger._store
    seen: list[str] = []

    def store(self: Ledger, line: str) -> None:
        if match not in line:
            return real_store(self, line)
        seen.append(line)
        if len(seen) < nth:
            return real_store(self, line)
        data = line.encode("utf-8")
        keep = len(data) // 2 if cut == "partial" else len(data) - 1
        with self.path.open("ab", buffering=0) as handle:
            handle.write(data[:keep])
        raise KeyboardInterrupt

    return patch.object(Ledger, "_store", store)


@pytest.mark.parametrize(
    ("match", "nth", "cut", "kept"),
    [
        ('"split":"held-out"', 5, "partial", 4),
        ('"split":"held-out"', 5, "unterminated", 5),
        ('"event":"sealed_open"', 1, "partial", 0),
        ('"event":"preflight"', 2, "partial", 0),
        ('"event":"preflight"', 3, "unterminated", 0),
    ],
)
@pytest.mark.parametrize("campaign", [False, True])
def test_a_study_killed_mid_write_resumes_to_the_clean_ledger(
    tmp_path: Path, match: str, nth: int, cut: str, kept: int, campaign: bool
) -> None:
    study = _study(_count_held_out)
    HELD_OUT_READS.clear()
    clean = _run_in(study, tmp_path / "clean", campaign)
    total = len(HELD_OUT_READS)
    HELD_OUT_READS.clear()
    with _killed_mid_write(match, nth, cut), pytest.raises(KeyboardInterrupt):
        _run_in(study, tmp_path / "torn", campaign)
    HELD_OUT_READS.clear()
    resumed = _run_in(study, tmp_path / "torn", campaign)
    assert (resumed.verdict, resumed.reason) == (clean.verdict, clean.reason)
    assert len(HELD_OUT_READS) == total - kept
    assert _ledger_in(study, tmp_path / "torn", campaign).read_bytes() == (
        _ledger_in(study, tmp_path / "clean", campaign).read_bytes()
    )


def test_a_damaged_study_ledger_stops_with_repair_advice_and_writes_nothing(tmp_path: Path) -> None:
    study = _study(_honest)
    run_study(study, tmp_path / "run")
    ledger_file = tmp_path / "run" / "ledger.jsonl"
    lines = ledger_file.read_bytes().splitlines(keepends=True)
    ledger_file.write_bytes(lines[0] + b"not json\n" + b"".join(lines[1:]))
    before = ledger_file.read_bytes()
    result = run_study(study, tmp_path / "run")
    assert result.verdict is Verdict.INADMISSIBLE
    assert "ledger line 2 is not valid JSON" in result.reason
    assert "restore" in result.reason
    assert ledger_file.read_bytes() == before


class _Odd(Enum):
    KEYS = {10: "a", 9: ("b", 1e16, -0.0), True: None}


def test_a_payload_enum_holding_awkward_keys_keeps_its_hash_and_reopens(tmp_path: Path) -> None:
    ledger = Ledger.open(tmp_path / "ledger.jsonl")
    record = ledger.append("run", {"odd": _Odd.KEYS, 2: ("é",)})
    assert record["hash"] == "d709190b9d329a8070d3480cc0affc8aff6d8a02134563b842fb9ab62ecda233"
    assert Ledger.open(tmp_path / "ledger.jsonl").entries == [record]


def test_reading_line_by_line_refuses_what_reading_the_whole_file_refused(tmp_path: Path) -> None:
    ledger_file = tmp_path / "ledger.jsonl"
    ledger = Ledger.open(ledger_file)
    ledger.append("run", {"note": "a\u2028b"})
    ledger.append("run", {"note": "c"})
    clean = ledger_file.read_bytes()
    assert b"\\u2028" in clean
    ledger_file.write_bytes(clean.replace(b"\\u2028", "\u2028".encode()))
    with pytest.raises(LedgerIntegrityError, match="^ledger line 1 is not valid JSON$"):
        Ledger.open(ledger_file)
    lines = clean.splitlines(keepends=True)
    ledger_file.write_bytes(b"{oops\n" + lines[0] + b"\xff" + lines[1])
    with pytest.raises(UnicodeDecodeError, match=f"position {6 + len(lines[0])}: invalid start byte"):
        Ledger.open(ledger_file)


def test_changing_what_a_cached_reopen_returned_cannot_change_the_next_reopen(tmp_path: Path) -> None:
    ledger_file = tmp_path / "ledger.jsonl"
    writer = Ledger.open(ledger_file)
    writer.append("run", {"items": ["a", ["b"]], "info": {"k": 1}})
    first = Ledger._reopen(ledger_file)
    record = first.entries[0]
    changes = [
        lambda: record.update(seq=9),
        lambda: record["payload"].pop("info"),
        lambda: record["payload"]["info"].__setitem__("k", 2),
        lambda: record["payload"]["items"].append("c"),
        lambda: record["payload"]["items"][1].clear(),
    ]
    for change in changes:
        with pytest.raises(TypeError, match="read-only"):
            change()
    first.entries.clear()
    writer.append("run", {"note": "next"})
    assert Ledger._reopen(ledger_file).entries == Ledger.open(ledger_file).entries
    assert len(Ledger._reopen(ledger_file).entries) == 2


def test_a_rung_writes_its_preflight_records_together_and_the_campaign_hears_only_of_records_on_disk(
    tmp_path: Path,
) -> None:
    """Each rung's preflight records share one write; any other record is written alone, after them."""
    store, note, stores, unheld = Ledger._store, Campaign._note_write, [], []

    def recording_store(self: Ledger, line: str) -> None:
        stores.extend([[json.loads(text) for text in line.splitlines()]] if self.path.name == "ledger.jsonl" else [])
        store(self, line)

    def checking_note(self: Campaign, run: str, study: Study, record: dict[str, Any]) -> None:
        on_disk = (self.root / run / "ledger.jsonl").read_text().splitlines()
        unheld.extend([] if on_disk and json.loads(on_disk[-1])["seq"] >= record["seq"] else [record["seq"]])
        note(self, run, study, record)

    with patch.object(Ledger, "_store", recording_store), patch.object(Campaign, "_note_write", checking_note):
        result = run_study(_study(_honest), campaign=tmp_path)

    batches = [{(r["event"], r["payload"].get("rung")) for r in records} for records in stores if len(records) > 1]
    assert result.verdict is Verdict.INCONCLUSIVE
    assert batches == [{("preflight", "screen")}, {("preflight", "scale")}, {("preflight", "confirm")}]
    assert sum(map(len, stores)) == len(Ledger.open(result.ledger_path).entries)
    assert unheld == []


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


def test_a_record_other_than_preflight_is_on_disk_with_the_held_ones_before_append_returns(tmp_path: Path) -> None:
    """A held-out opening must be durable before the data is read, even inside a preflight batch."""
    ledger = Ledger.open(tmp_path / "ledger.jsonl")
    with ledger.preflight_batch():
        ledger.append("preflight", {"key": "a"})
        ledger.append("preflight", {"key": "b"})
        assert ledger.path.read_bytes() == b""
        ledger.append("sealed_open", {"rung": "confirm"})
        on_disk = [json.loads(line)["event"] for line in ledger.path.read_text().splitlines()]
        assert on_disk == ["preflight", "preflight", "sealed_open"]


def _fresh(study: Study, name: str) -> Study:
    held_out = Split("held-out", tuple(f"{name[0]}{index}" for index in range(120)))
    return replace(study, name=name, splits=Splits(dev=study.splits.dev, held_out=held_out))


@pytest.mark.parametrize(("where", "workers"), [("early", 1), ("near_end", 1), ("early", 4)])
def test_an_edit_during_the_confirm_rung_is_caught_before_the_verdict(tmp_path: Path, where: str, workers: int) -> None:
    """A confirm-rung run's record checks only the record's last 4 KiB, so it catches an edit there at once.

    An edit before them is caught by the full check before the confirm gate, so the study records no verdict,
    also when worker threads make the evaluator calls; the edit takes the campaign's lock, as a writer would.
    """
    fcntl = pytest.importorskip("fcntl")
    record_file = tmp_path / "campaign.jsonl"
    held_out_calls: list[int] = []
    sizes: list[int] = []

    def editing(candidate: float, context: RunContext) -> dict[str, float]:
        if context.split.name == "held-out":
            held_out_calls.append(1)
            if len(held_out_calls) == 3:
                fcntl.flock(lock := record_file.open("a"), fcntl.LOCK_EX)
                text = record_file.read_text()
                sizes.append(len(text))
                if where == "early":
                    record_file.write_text(text.replace('"name":"mistakes"', '"name":"mistaken"', 1))
                else:
                    near_end = json.loads(text.splitlines()[-2])["hash"]
                    record_file.write_text(text.replace(f'"hash":"{near_end}"', f'"hash":"{near_end[::-1]}"'))
                lock.close()
        return _honest(candidate, context)

    run_study(_study(_honest), campaign=tmp_path)
    during = _fresh(_study(editing), "v2")
    with pytest.raises(LedgerIntegrityError, match=r"campaign\.jsonl.*restore"):
        run_study(during, campaign=tmp_path, workers=workers)
    assert sizes[0] > 8192
    if where == "near_end":
        assert len(held_out_calls) == 3
    assert not Ledger.open(tmp_path / during.spec_hash()[:12] / "ledger.jsonl").has("verdict")
