"""Proof checks bind an artifact to one exact claim, separate from statistical decisions."""

import hashlib
import os
from dataclasses import replace
from pathlib import Path

import pytest

from examples.arrays import NEAR_MISS, VALID, construction, success_rate
from gauntlet import (
    Campaign,
    Lean,
    Ledger,
    LedgerIntegrityError,
    Proof,
    ProofOutcome,
    SpecChangedError,
    Split,
    Splits,
    Verdict,
    register_study,
    run_study,
)


def test_exact_evidence_and_held_out_verdict_are_independent(tmp_path: Path) -> None:
    proof, study = construction(tmp_path), success_rate()
    registration = proof.register()
    run = tmp_path / "generator"
    register_study(study, run)
    assert proof.check(NEAR_MISS) is ProofOutcome.REJECTED
    assert Ledger.open(run / "ledger.jsonl").sealed_open_count() == 0
    result = run_study(study, run)
    assert result.verdict is Verdict.CONFIRMED
    assert construction(tmp_path).check(VALID) is ProofOutcome.WITNESS_CHECKED
    assert run_study(study, run) == result
    assert Ledger.open(result.ledger_path).sealed_open_count() == 1
    reused = run_study(replace(study, name="new method"), campaign=tmp_path)
    assert reused.verdict is Verdict.INADMISSIBLE
    assert "already opened" in reused.reason
    record = Ledger.open(tmp_path / "campaign.jsonl")
    assert [entry["payload"] for entry in record.events("proof_check")] == [
        {"proof": registration, "candidate_sha256": hashlib.sha256(text.encode()).hexdigest(), "outcome": outcome}
        for text, outcome in [(NEAR_MISS, "rejected"), (VALID, "witness_checked")]
    ]
    sheet = Campaign(tmp_path).sheet()
    assert proof.target in sheet and "rejected" in sheet and "witness_checked" in sheet


def test_checked_text_cannot_be_recycled_as_held_out_data(tmp_path: Path) -> None:
    proof, study = construction(tmp_path), success_rate()
    proof.register()
    assert proof.check(VALID) is ProofOutcome.WITNESS_CHECKED
    held = Split("held-out", (VALID, *range(121, 240)))
    refused = run_study(replace(study, splits=Splits(study.splits.dev, held)), campaign=tmp_path)
    assert refused.verdict is Verdict.INADMISSIBLE
    assert "coverage explored" in refused.reason
    assert not Ledger.open(refused.ledger_path).events("run")


def test_freeze_precedes_search_and_survives_reopening(tmp_path: Path) -> None:
    source = tmp_path / "checker.py"
    source.write_text("def verify(target, text): return target == text", encoding="utf-8")
    proof = Proof(name="copy", target="original", verifier=source, campaign=tmp_path)
    with pytest.raises(ValueError, match="register"):
        proof.check("original")
    assert proof.register() == replace(proof).register()
    assert proof.check("changed") is ProofOutcome.REJECTED
    with pytest.raises(SpecChangedError):
        replace(proof, target="changed").check("changed")
    with pytest.raises(SpecChangedError):
        replace(proof, timeout=10).register()
    source.write_text("def verify(target, text): return True", encoding="utf-8")
    with pytest.raises(SpecChangedError):
        proof.check("changed")
    path = tmp_path / "campaign.jsonl"
    assert len(Ledger.open(path).events("proof_check")) == 1
    path.write_bytes(path.read_bytes().replace(b"rejected", b"witness_checked"))
    with pytest.raises(LedgerIntegrityError):
        Campaign(tmp_path).sheet()


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("return 'confirmed'", ProofOutcome.ERROR),
        ("print('accepted'); raise SystemExit(0)", ProofOutcome.ERROR),
        ("raise RuntimeError('failed check')", ProofOutcome.ERROR),
        ("import time; time.sleep(10); return True", ProofOutcome.TIMEOUT),
    ],
)
def test_only_a_completed_boolean_check_can_verify_a_witness(tmp_path: Path, body: str, expected: ProofOutcome) -> None:
    source = tmp_path / "checker.py"
    source.write_text(f"def verify(target, text): {body}", encoding="utf-8")
    proof = replace(construction(tmp_path), verifier=source, timeout=1)
    proof.register()
    assert proof.check("the model is certain") is expected
    assert expected.value in Campaign(tmp_path).sheet()


@pytest.mark.extra
def test_lean_requires_the_exact_theorem_without_unapproved_axioms(tmp_path: Path) -> None:
    if "GAUNTLET_LEAN" not in os.environ:
        pytest.skip("set GAUNTLET_LEAN to a Linux Lean 4.35 installation with bwrap on PATH")
    target = "∀ n : Nat, 0 + n = n"
    proof = Proof(name="zero", target=target, campaign=tmp_path, verifier=Lean(os.environ["GAUNTLET_LEAN"]))
    proof.register()
    theorem = f"theorem gauntlet_target : {target} := "
    for attempt in (
        "theorem helper : 0 + 0 = 0 := rfl",
        "theorem gauntlet_target : 0 + 0 = 0 := rfl",
        theorem + "by sorry",
        f"axiom assume_it : {target}\n" + theorem + "assume_it",
    ):
        assert proof.check(attempt) is ProofOutcome.REJECTED
    assert proof.check(theorem + "Nat.zero_add") is ProofOutcome.LEAN_CHECKED
