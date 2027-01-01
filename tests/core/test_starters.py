"""A fresh research project should not lose work or silently open its held-out data."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gauntlet import Ledger

SKILL = Path(__file__).resolve().parents[2] / "skills" / "gauntlet"


def test_snapshot_resumes_from_frozen_imports_and_data_after_working_edits(tmp_path: Path) -> None:
    cmd = [sys.executable, "-m", "gauntlet.snapshot"]
    runner = tmp_path / "climb.py"
    runner.write_text(
        "from model import score\nfrom gauntlet import Arm, Climb\nimport sys\n"
        "climb = Climb(score=score, start=Arm('start', 0), items=range(12), harness=['input'], budget=16)\n"
        "print(climb.attempt(Arm(sys.argv[1], int(sys.argv[2])), reason='test').score)\n"
    )
    model = tmp_path / "model.py"
    model.write_text("def score(x, ctx): return {'score': x + int(open('input').read())}\n")
    (tmp_path / "input").write_text("3")
    create = [*cmd, "create", "frozen", "climb.py", "model.py", "input"]
    subprocess.run(create, cwd=tmp_path, check=True)
    run = [*cmd, "run", "frozen"]
    assert subprocess.check_output([*run, "one", "4"], cwd=tmp_path).strip() == b"7.0"
    runner.write_text("raise AssertionError()")
    model.write_text("raise AssertionError()")
    (tmp_path / "input").write_text("33")
    assert subprocess.run(create, cwd=tmp_path).returncode
    assert subprocess.check_output([*run, "two", "5"], cwd=tmp_path).strip() == b"8.0"
    root = tmp_path / "frozen/project"
    ledger = root / "runs/climb/campaign.jsonl"
    assert len(Ledger.open(ledger).events("climb_try")) == 3
    original = ledger.read_bytes()
    (root / "model.py").write_text("print('wrong runner')")
    result = subprocess.run([*run, "three", "8"], cwd=tmp_path, capture_output=True)
    assert result.returncode and b"snapshot inputs changed" in result.stderr
    assert not result.stdout and ledger.read_bytes() == original


@pytest.mark.skipif(not shutil.which("sh"), reason="setup requires a POSIX shell")
def test_setup_refuses_overwrites_and_pin_changes_before_install(tmp_path: Path) -> None:
    cmd = ["sh", str(SKILL / "scripts" / "setup.sh")]
    (tmp_path / "verifier.py").write_text("original")
    result = subprocess.run([*cmd, "proof"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode and "verifier.py" in result.stderr
    assert (tmp_path / "verifier.py").read_text() == "original" and not (tmp_path / "check.py").exists()
    (tmp_path / "GAUNTLET_REV").write_text("a" * 64)
    result = subprocess.run(cmd, cwd=tmp_path, env={**os.environ, "GAUNTLET_REV": "b" * 64}, capture_output=True, text=True)
    assert result.returncode and "conflicts" in result.stderr
    assert (tmp_path / "GAUNTLET_REV").read_text() == "a" * 64 and not (tmp_path / ".vendor").exists()


def test_wrong_control_stops_before_checking_the_submission(tmp_path: Path) -> None:
    shutil.copy(SKILL / "starters" / "check.py", tmp_path)
    (tmp_path / "verifier.py").write_text("def verify(target, candidate): return True")
    (tmp_path / "answer").write_text("7")
    result = subprocess.run([sys.executable, "check.py", "answer"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode and "Expected rejected" in result.stderr
    ledger = Ledger.open(tmp_path / "runs/square/campaign.jsonl")
    assert ledger.has("proof_control") and not ledger.has("proof_check")


def test_starters_leave_data_sealed_until_the_lead_decides(tmp_path: Path) -> None:
    for file in (SKILL / "starters").glob("*.py"):
        shutil.copy(file, tmp_path)
    for args in (("brief",), ("study",), ("study", "--check")):
        subprocess.run([sys.executable, "-m", *args], cwd=tmp_path, check=True, capture_output=True)
    assert not list(tmp_path.rglob("*.jsonl"))
    subprocess.run([sys.executable, "-m", "study", "--register", "test"], cwd=tmp_path, check=True)
    assert [entry["event"] for entry in Ledger.open(tmp_path / "test/ledger.jsonl").entries] == ["registration"]
    subprocess.run([sys.executable, "climb.py", "middle", "5", "central"], cwd=tmp_path, check=True)
    ledger = Ledger.open(tmp_path / "runs/climb/campaign.jsonl")
    assert len(ledger.events("climb_try")) == 2 and not ledger.has("opening_started")
