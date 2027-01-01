"""Campaign records keep attempts, attached evidence and the claims they support separate."""

from dataclasses import replace
from pathlib import Path

import pytest

from examples.arrays import VALID, construction, success_rate
from gauntlet import Campaign, LedgerIntegrityError, Proof, ProofOutcome, SpecChangedError, register_study, run_study


def test_handoff_recovers_both_claims_without_reopening_or_recreating_records(tmp_path: Path) -> None:
    campaign, study, proof = Campaign(tmp_path), success_rate(), construction(tmp_path)
    assert "Check the original spec" in campaign.handoff(study)
    assert not campaign.path.exists()
    proof.register()
    register_study(study, tmp_path / "generator")
    assert proof.check(VALID)
    ledger = run_study(study, tmp_path / "generator").ledger_path
    original = campaign.path.read_bytes(), ledger.read_bytes()
    handoff = Campaign(tmp_path).handoff(success_rate())
    assert study.hypothesis in handoff and "witness_checked" in handoff
    assert "CONFIRMED" in handoff and "+0.1333" in handoff and "openings: 1" in handoff
    assert "changed question" not in campaign.handoff(replace(study, hypothesis="changed question"))
    assert (campaign.path.read_bytes(), ledger.read_bytes()) == original
    ledger.write_bytes(b"".join(original[1].splitlines(keepends=True)[:-1]))
    assert "Restore the ledger" in campaign.handoff(study) and "Restore the ledger" in study.review(campaign=tmp_path)
    ledger.unlink()
    for report in (campaign.handoff(), study.review(campaign=tmp_path), study.review(run_dir=ledger.parent)):
        assert "Restore the ledger" in report and str(ledger) in report
        assert "run_study" not in report and "CONFIRMED" not in report
    with pytest.raises(LedgerIntegrityError, match="Restore the ledger"):
        campaign.verify()
    assert not ledger.exists() and campaign.path.read_bytes() == original[0]


def test_verification_never_reinitializes_a_lost_campaign_over_surviving_runs(tmp_path: Path) -> None:
    campaign, study = Campaign(tmp_path), success_rate()
    campaign.verify()
    register_study(study, tmp_path / "generator")
    campaign.path.unlink()
    with pytest.raises(LedgerIntegrityError, match="campaign.jsonl"):
        campaign.verify()
    assert not campaign.path.exists()
    campaign.path.touch()
    for report in (campaign.handoff(study), study.review(campaign=tmp_path)):
        assert "Incomplete campaign" in report and "run_study" not in report


@pytest.fixture
def registered_cases(tmp_path: Path):
    checker = tmp_path / "verify.py"
    checker.write_text("def verify(target, text): return int(text)**2 == int(target)")
    scope = tmp_path / "scope.py"
    scope.write_text(
        "import json\ndef verify(target, text):\n"
        "    return json.loads(text) == [{'case':str(i), 'target':str(i*i)} for i in range(1, int(target)+1)]"
    )
    coverage = Proof(name="exhaustive", target="2", verifier=scope, campaign=tmp_path)
    coverage.register()
    proofs = {n: Proof(name=n, target=str(int(n) ** 2), verifier=checker, campaign=tmp_path) for n in ("1", "2")}
    for proof in proofs.values():
        proof.register()
    return proofs, coverage


def test_complete_requires_both_exact_evidence_and_the_frozen_case_list(tmp_path: Path, registered_cases) -> None:
    campaign = Campaign(tmp_path)
    proofs, coverage = registered_cases
    names = {n: p.name for n, p in proofs.items()}
    manifest = campaign.plan_cases(names, proofs=names, coverage=coverage.name)
    assert manifest
    with pytest.raises(SpecChangedError):
        campaign.plan_cases(names, proofs={"1": "2", "2": "1"}, coverage=coverage.name)
    for name in names:
        (tmp_path / name).write_text(name)
        campaign.record_spend(name, dollars=0, seconds=1, source="test")
        campaign.record_case(name, job_id=name, outcome="completed", evidence_file=name)
    assert proofs["1"].check("1") and proofs["2"].check("-2", label="2")
    assert "Outstanding cases: 2." in campaign.sheet()
    assert proofs["2"].check("2")
    assert not coverage.check("[]")
    assert coverage.control(manifest, label="positive", expected=ProofOutcome.WITNESS_CHECKED)
    assert coverage.check(manifest + " ")
    assert not campaign.cases_complete and "coverage unverified" in campaign.sheet()
    assert coverage.check(manifest)
    assert Campaign(tmp_path).cases_complete and "All cases and coverage checked" in campaign.sheet()
    (tmp_path / "1").write_text("-1")
    assert not campaign.cases_complete and "Outstanding cases: 1." in campaign.sheet()
    (tmp_path / "1").write_text("1")
    campaign.record_spend("retry", dollars=0, seconds=1, source="test")
    campaign.record_case("2", job_id="retry", outcome="timed_out")
    assert not campaign.cases_complete


def test_verify_checks_original_bytes_through_continuations(tmp_path: Path) -> None:
    first = Campaign(tmp_path / "original")
    first.finding("legacy reference", evidence="missing.file")
    first.verify()
    log = first.root / "run.log"
    log.write_bytes(b"original")
    first.finding("partial result", evidence_file="run.log")
    next_campaign = Campaign(tmp_path / "next")
    next_campaign.continue_from(first.root)
    next_campaign.verify()
    (next_campaign.root / "run.log").write_bytes(b"original")
    log.write_bytes(b"modified")
    assert "SHA-256 recorded" in next_campaign.sheet()
    with pytest.raises(LedgerIntegrityError, match="run.log"):
        next_campaign.verify()
    log.unlink()
    with pytest.raises(LedgerIntegrityError, match="run.log"):
        first.verify()
    log.symlink_to(next_campaign.root / "run.log")
    with pytest.raises(LedgerIntegrityError, match="run.log"):
        next_campaign.verify()
    log.unlink()
    log.write_bytes(b"original")
    next_campaign.verify()


def test_only_regular_campaign_files_can_be_attached(tmp_path: Path) -> None:
    campaign = Campaign(tmp_path / "runs")
    campaign.verify()
    (tmp_path / "outside").write_text("data")
    (campaign.root / "alias").hardlink_to(campaign.path)
    for path in ["alias", "campaign.jsonl", ".", "missing", "../outside", tmp_path / "outside"]:
        with pytest.raises(ValueError, match="evidence_file"):
            campaign.finding("unconfirmed", evidence_file=path)
    with pytest.raises(ValueError, match="not both"):
        campaign.finding("unconfirmed", evidence_file="log", evidence="url")
    assert not campaign.path.read_bytes()


def test_case_retries_count_once_for_coverage_but_each_job_costs_time(tmp_path: Path) -> None:
    campaign = Campaign(tmp_path)
    campaign.plan_cases(["import", "export"])
    campaign.plan_cases(["import", "export"])
    with pytest.raises(SpecChangedError):
        campaign.plan_cases(["export", "import"])
    with pytest.raises(ValueError, match="record_spend"):
        campaign.record_case("import", job_id="one", outcome="timed_out")
    for job, seconds in [("one", 17), ("two", 23), ("other", 100)]:
        campaign.record_spend(job, dollars=seconds / 10, seconds=seconds, source="timer")
    for _ in range(2):
        campaign.record_case("import", job_id="one", outcome="timed_out")
    assert "1 timed_out, 1 planned" in campaign.sheet()
    with pytest.raises(ValueError, match="job_id"):
        campaign.record_case("export", job_id="one", outcome="failed")
    (tmp_path / "proof").write_text("partial")
    campaign.record_case("import", job_id="two", outcome="needs_check", evidence_file="proof")
    sheet = campaign.sheet()
    assert "1 needs_check, 1 planned" in sheet and "export: planned" in sheet
    assert sheet.index("(one): timed_out") < sheet.index("(two): needs_check")
    assert "40 seconds. Cost: $4.00" in sheet
    later = Campaign(tmp_path / "next")
    later.continue_from(tmp_path)
    later.plan_cases(["new"])
    assert "import" not in later.sheet()
    (tmp_path / "proof").unlink()
    with pytest.raises(LedgerIntegrityError, match="proof"):
        later.verify()
