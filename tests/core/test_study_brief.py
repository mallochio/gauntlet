"""A lead's brief and its variants, and an outside referee that keeps the held-out items."""

from __future__ import annotations

import os
import random
import re
import socket
import statistics
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event, Thread

import pytest

import gauntlet.runner as runner
from gauntlet import (
    Arm,
    Brief,
    BriefHoldError,
    Campaign,
    Claim,
    Referee,
    RefereeError,
    RunContext,
    Split,
    Splits,
    Study,
    Verdict,
    run_study,
    serve_referee,
)
from gauntlet.ledger import Ledger, LedgerIntegrityError

DEV = tuple(f"d{index}" for index in range(120))
HELD_OUT = tuple(f"h{index}" for index in range(120))


def _evaluate(candidate: dict[str, float], context: RunContext) -> dict[str, float]:
    """Score the items handed in; a candidate's lift is its true effect on both splits."""
    noise = random.Random(f"{context.seed}-{context.arm.name}-{context.rung.label}").gauss(0.0, 0.01)
    difficulty = statistics.fmean(int(item[1:]) % 7 for item in context.split.items) / 100
    return {"score": 0.6 - difficulty + candidate["lift"] + noise}


def _study(held_out=None) -> Study:
    return Study(
        name="lift",
        hypothesis="A lift of 0.1 raises the score.",
        baseline=Arm("baseline", {"lift": 0.0, "steps": 5}),
        treatment=Arm("first", {"lift": 0.1, "steps": 5}),
        evaluator=_evaluate,
        splits=Splits(dev=Split("dev", DEV), held_out=held_out or Split("held-out", HELD_OUT)),
        claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.02),
    )


def _approved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **options) -> Brief:
    brief = Brief(study=_study(), campaign=tmp_path, fixed={"steps": 5}, drafted_by="lead agent", **options)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: prompt.split("(")[1][:8])
    brief.approve(by="Ana")
    return brief


def test_a_draft_brief_holds_its_variants_and_only_a_person_at_a_terminal_approves_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brief = Brief(study=_study(), campaign=tmp_path, drafted_by="lead agent")
    study = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain at screen")
    with pytest.raises(BriefHoldError, match="draft"):
        run_study(study)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(PermissionError, match="agent approval is not supported"):
        brief.approve(by="an agent")
    assert brief.approved_by is None
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "wrong")
    with pytest.raises(PermissionError, match="does not match"):
        brief.approve(by="Ana")
    monkeypatch.setattr("builtins.input", lambda prompt: prompt.split("(")[1][:8])
    brief.approve(by="Ana")
    assert brief.approved_by == "Ana"
    assert "Drafted by lead agent. Approved and frozen by Ana." in brief.sheet()
    changed = replace(brief, breadth=2)
    with pytest.raises(ValueError, match="already holds the approved brief"):
        changed.approve(by="Ana")


def test_a_variant_may_change_only_the_open_settings_of_its_treatment(tmp_path: Path, monkeypatch) -> None:
    brief = _approved(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="fixes steps at 5"):
        brief.variant(Arm("long", {"lift": 0.1, "steps": 9}), reason="more steps", kill_if="no gain")
    study = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(ValueError, match="changes claim"):
        replace(study, claim=replace(study.claim, smallest_effect=0.08))
    with pytest.raises(ValueError, match="kill_if"):
        brief.variant(Arm("x", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if=" ")
    with pytest.raises(ValueError, match="only variants"):
        run_study(_study(), campaign=tmp_path)
    assert _study().spec_hash() != study.spec_hash()


def test_breadth_holds_scaling_and_only_the_promoted_variant_opens_the_held_out_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brief = _approved(tmp_path, monkeypatch, breadth=2)
    big = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain at screen")
    with pytest.raises(BriefHoldError, match="1 of the brief's 2 different ideas"):
        run_study(big)
    none = brief.variant(Arm("none", {"lift": 0.0, "steps": 5}), reason="a control", kill_if="any gain at screen")
    assert run_study(none).verdict is Verdict.KILLED
    brief.learned(none, "no lift, no gain: the evaluator is not rewarding the arm name")
    assert Ledger.open(Campaign(tmp_path).path).last("learned")["payload"]["at"].endswith("+00:00")
    with pytest.raises(BriefHoldError, match="promoted variant"):
        run_study(big)
    with pytest.raises(ValueError, match="scale rung passed"):
        brief.promote(none, by="researcher 2")
    brief.promote(big, by="researcher 1")
    assert run_study(big).verdict is Verdict.CONFIRMED
    sheet = brief.sheet()
    assert "| big | more lift | no gain at screen | confirm: confirm" in sheet
    near_lift = r"\+0\.(1[5-9]|2[0-4])\d*"
    assert re.search(rf"\| screen {near_lift}, scale {near_lift} \| confirmed \|", sheet)
    assert re.search(r"\| none \|.*\| screen [+-]0\.0\d*(e-\d+)? \| killed \|", sheet)
    assert "**none:** no lift, no gain" in sheet
    assert "Promoted to the held-out data: **big**, by researcher 1." in sheet
    first = brief.variant(brief.study.treatment, reason="the lead's idea", kill_if="no gain at screen")
    assert run_study(first).verdict is Verdict.INADMISSIBLE
    assert "already opened these held-out items" in run_study(first).reason


def test_the_budget_covers_every_variant_in_the_campaign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brief = _approved(tmp_path, monkeypatch, budget=9.0)
    big = brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    huge = brief.variant(Arm("huge", {"lift": 0.3, "steps": 5}), reason="even more", kill_if="no gain")
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(big)
    result = run_study(huge)
    assert result.verdict is Verdict.UNAFFORDABLE
    assert "over its budget 9" in result.reason


def test_an_edit_to_another_variants_ledger_stops_the_next_rung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brief = _approved(tmp_path, monkeypatch, budget=100.0)
    big, huge, third = (
        brief.variant(Arm(name, {"lift": lift, "steps": 5}), reason="more lift", kill_if="no gain")
        for name, lift in (("big", 0.2), ("huge", 0.3), ("third", 0.25))
    )
    for study in (big, huge):
        with pytest.raises(BriefHoldError, match="promoted"):
            run_study(study)
    record = Ledger.open(Campaign(tmp_path).path)
    run = next(entry["payload"]["run"] for entry in record.events("variant") if entry["payload"]["name"] == "big")
    path = tmp_path / run / "ledger.jsonl"
    data, stat = path.read_bytes(), path.stat()
    assert data.count(b'"cost":1.0,') == 1
    path.write_bytes(data.replace(b'"cost":1.0,', b'"cost":0.0,'))
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    with pytest.raises(LedgerIntegrityError, match="does not match its hash"):
        run_study(third)


def test_a_torn_last_line_in_another_variants_ledger_does_not_stop_the_next_variant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brief = _approved(tmp_path, monkeypatch, budget=100.0)
    big, huge = (
        brief.variant(Arm(name, {"lift": lift, "steps": 5}), reason="more lift", kill_if="no gain")
        for name, lift in (("big", 0.2), ("huge", 0.3))
    )
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(big)
    record = Ledger.open(Campaign(tmp_path).path)
    path = tmp_path / record.events("variant")[0]["payload"]["run"] / "ledger.jsonl"
    whole = path.read_bytes()
    path.write_bytes(whole + b'{"seq":999,"event":"gate","payload":{"cost":50.0')
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(huge)
    assert path.read_bytes().startswith(whole)
    with pytest.raises(BriefHoldError, match="promoted"):
        run_study(big)
    assert path.read_bytes() == whole


def _controls(brief: Brief) -> list[Study]:
    return [
        brief.variant(Arm(name, {"lift": lift, "steps": 5}), reason="control", kill_if="no gain")
        for name, lift in (("first-control", -0.2), ("second-control", -0.1))
    ]


def test_interrupted_screen_keeps_its_budget_until_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = _controls(_approved(tmp_path, monkeypatch, budget=1))
    entered, release = Event(), Event()
    original = runner.run_one

    def interrupt(study, *args):
        if study is first:
            entered.set()
            assert release.wait(10)
            raise InterruptedError
        return original(study, *args)

    monkeypatch.setattr(runner, "run_one", interrupt)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(run_study, first)
        try:
            assert entered.wait(10)
            with pytest.raises(BriefHoldError, match="reserved"):
                run_study(second)
        finally:
            release.set()
        with pytest.raises(InterruptedError):
            pending.result()
    with pytest.raises(BriefHoldError, match="reserved"):
        run_study(second)
    monkeypatch.setattr(runner, "run_one", original)
    assert run_study(first).verdict is Verdict.KILLED
    assert run_study(second).verdict is Verdict.UNAFFORDABLE
    assert sum(Ledger.open(path).spent_budget() for path in tmp_path.glob("*/ledger.jsonl")) == 1


def test_a_referee_keeps_the_held_out_items_and_releases_them_to_one_spec(tmp_path: Path) -> None:
    server = serve_referee(HELD_OUT, record=tmp_path / "referee.jsonl")
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}"
        study = _study(Referee(url))
        with pytest.raises(RefereeError, match="with the referee"):
            _ = study.splits.held_out.items
        assert run_study(study, tmp_path / "first").verdict is Verdict.CONFIRMED
        other = replace(_study(Referee(url)), name="lift-again")
        result = run_study(other, tmp_path / "second")
        assert result.verdict is Verdict.INADMISSIBLE
        assert "released to spec" in result.reason
        events = [entry["event"] for entry in Ledger.open(tmp_path / "referee.jsonl").entries]
        assert events == ["release", "refused"]
    finally:
        server.shutdown()


@pytest.mark.parametrize(
    "answer",
    [
        b'HTTP/1.1 200 OK\r\nContent-Length: 4000\r\n\r\n{"items": ["h0", ',
        b'HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{"items": ["h0", ',
    ],
    ids=["short-of-content-length", "unterminated-json"],
)
def test_a_release_cut_off_mid_body_raises_referee_error_and_a_rerun_recovers(tmp_path: Path, answer: bytes) -> None:
    server = serve_referee(HELD_OUT, record=tmp_path / "referee.jsonl")
    cut = socket.create_server(("127.0.0.1", 0))

    def answer_half() -> None:
        connection, _ = cut.accept()
        with connection:
            connection.recv(65536)
            connection.sendall(answer)

    Thread(target=answer_half, daemon=True).start()
    try:
        referee = Referee(f"http://127.0.0.1:{server.server_address[1]}")
        study = _study(referee)
        referee.url = f"http://127.0.0.1:{cut.getsockname()[1]}"
        with pytest.raises(RefereeError, match="broken answer") as caught:
            run_study(study, tmp_path / "run")
        assert not caught.value.refused
        assert Ledger.open(tmp_path / "run" / "ledger.jsonl").sealed_open_count() == 0
        referee.url = f"http://127.0.0.1:{server.server_address[1]}"
        assert run_study(study, tmp_path / "run").verdict is Verdict.CONFIRMED
        assert Ledger.open(tmp_path / "run" / "ledger.jsonl").sealed_open_count() == 1
    finally:
        server.shutdown()
        cut.close()


def test_importing_gauntlet_loads_no_http_stack_until_a_referee_is_used() -> None:
    probe = "import sys, gauntlet; print(sorted(m for m in ('http.client', 'http.server', 'urllib.request') if m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True).stdout.strip() == "[]"


def test_a_development_item_the_referee_holds_is_refused_by_its_hash(tmp_path: Path) -> None:
    server = serve_referee((*HELD_OUT[:119], "d3"), record=tmp_path / "referee.jsonl")
    try:
        with pytest.raises(ValueError, match="overlap"):
            _study(Referee(f"http://127.0.0.1:{server.server_address[1]}"))
    finally:
        server.shutdown()
