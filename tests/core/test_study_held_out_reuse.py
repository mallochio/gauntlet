"""Held-out reuse: the same items under another cluster key or split name are refused, and old records still are."""

from __future__ import annotations

import random
from dataclasses import replace
from pathlib import Path

import pytest
from test_study_brief import DEV as BRIEF_DEV
from test_study_brief import HELD_OUT as BRIEF_HELD_OUT
from test_study_brief import _study as _brief_study

import gauntlet.campaign as campaign_module
from gauntlet import (
    Arm,
    Brief,
    BriefHoldError,
    Campaign,
    Claim,
    Ledger,
    RunContext,
    Split,
    Splits,
    Study,
    Verdict,
    run_study,
)
from gauntlet.item_use import HELD_OUT as HELD_OUT_USE
from gauntlet.ledger import LedgerIntegrityError
from gauntlet.preflight.core import HELD_OUT_CHECK, held_out_content_digest, held_out_used_once, item_hashes

HELD_ROWS = tuple({"id": f"r{index}", "group": f"g{index % 4}", "text": f"second {index}"} for index in range(120, 240))
DEV_ROWS = tuple({"id": f"d{index}", "group": f"dg{index % 4}", "text": f"dev {index}"} for index in range(120))
LEGACY_DIGEST = "b777346079bd19aa3f269351febc42ddf954cf2fed18e93666f843e95ce31070"


def _keyed(candidate: float, context: RunContext) -> dict[str, float]:
    noise = random.Random(f"{context.seed}-{context.arm.name}-{context.rung.label}").gauss(0.0, 0.02)
    return {"score": 0.6 + candidate * 0.08 + noise + len(context.split.items) / 1e4}


def _keyed_study(tmp_path: Path, name: str, held_out: Split, alpha: float) -> Study:
    return Study(
        name=name,
        hypothesis="The treatment raises the score.",
        baseline=Arm("baseline", 0.0),
        treatment=Arm("treatment", 1.0),
        evaluator=_keyed,
        splits=Splits(dev=Split("dev", DEV_ROWS, "id"), held_out=held_out),
        claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.02, alpha=alpha),
        preflight=(held_out_used_once(tmp_path),),
    )


def test_held_out_used_once_ignores_the_cluster_key_and_split_name(tmp_path: Path) -> None:
    first = run_study(_keyed_study(tmp_path, "v1", Split("held-out", HELD_ROWS, "id"), 0.05), tmp_path / "v1")
    assert first.verdict is Verdict.CONFIRMED

    reused = run_study(_keyed_study(tmp_path, "v2", Split("renamed", HELD_ROWS[::-1], "group"), 0.2), tmp_path / "v2")
    assert reused.verdict is Verdict.INADMISSIBLE
    assert "held-out split used once" in reused.reason


def test_held_out_used_once_still_refuses_a_ledger_the_old_guard_wrote(tmp_path: Path) -> None:
    """Before the content-only change the guard wrote LEGACY_DIGEST, the key-based digest of HELD_ROWS keyed by id."""
    old = Ledger.open(tmp_path / "old" / "ledger.jsonl")
    old.append("registration", {"spec_hash": "an-older-spec", "name": "old"})
    detail = f"no other spec opened held-out items {LEGACY_DIGEST} under {tmp_path}"
    old.append("preflight", {"check": HELD_OUT_CHECK, "passed": True, "detail": detail})
    old.append("sealed_open", {"split": "confirm", "fingerprint": "an-older-split", "rung": "confirm"})

    result = run_study(_keyed_study(tmp_path, "v2", Split("held-out", HELD_ROWS, "id"), 0.2), tmp_path / "v2")
    assert result.verdict is Verdict.INADMISSIBLE
    assert "held-out split used once" in result.reason


def _fresh_held_out(extra: str) -> Split:
    """Return a 120-item held-out split containing one old item and fresh items."""
    return Split("held-out", (extra, *(f"y{index}" for index in range(119))))


def _study_with_held_out(extra: str) -> Study:
    """Return a study with a fresh development split and a held-out split containing one old item."""
    return replace(
        _brief_study(),
        splits=Splits(dev=Split("dev", tuple(f"x{index}" for index in range(120))), held_out=_fresh_held_out(extra)),
        preflight=(),
    )


def _damage(path: Path) -> None:
    """Corrupt one byte of a campaign record so its hash chain fails."""
    path.write_bytes(path.read_bytes().replace(b'"by":"error analysis"', b'"by":"error analysisx"'))


def test_continuing_a_campaign_inherits_used_items_through_a_chain(tmp_path: Path) -> None:
    old = tmp_path / "old"
    Campaign(old).explored([BRIEF_DEV[1]], by="error analysis")
    first = run_study(_brief_study(), campaign=old)
    assert first.verdict is Verdict.CONFIRMED
    second = tmp_path / "second"
    Campaign(second).continue_from(old)
    Campaign(second).continue_from(old)
    record = Ledger.open(second / "campaign.jsonl")
    continued = record.events("continued")
    assert len(continued) == 1
    assert continued[0]["payload"]["from"] == "../old"
    assert continued[0]["payload"]["head"] == Ledger.open(old / "campaign.jsonl").entries[-1]["hash"]
    for item in (BRIEF_HELD_OUT[0], BRIEF_DEV[0], BRIEF_DEV[1]):
        result = run_study(_study_with_held_out(item), campaign=second)
        assert result.verdict is Verdict.INADMISSIBLE
    third = tmp_path / "third"
    Campaign(third).continue_from(second)
    chained = run_study(_study_with_held_out(BRIEF_HELD_OUT[0]), campaign=third)
    assert chained.verdict is Verdict.INADMISSIBLE


def test_continuing_refuses_missing_or_damaged_old_records(tmp_path: Path) -> None:
    old = tmp_path / "old"
    Campaign(old).explored([BRIEF_DEV[0]], by="error analysis")
    with pytest.raises(FileNotFoundError, match="campaign.jsonl"):
        Campaign(tmp_path / "new").continue_from(tmp_path / "missing")
    _damage(old / "campaign.jsonl")
    with pytest.raises(LedgerIntegrityError):
        Campaign(tmp_path / "new").continue_from(old)


def test_continuing_refuses_a_damaged_ancestor_and_verifies_the_link_later(tmp_path: Path) -> None:
    first = tmp_path / "first"
    Campaign(first).explored([BRIEF_DEV[0]], by="error analysis")
    second = tmp_path / "second"
    Campaign(second).continue_from(first)
    _damage(first / "campaign.jsonl")
    with pytest.raises(LedgerIntegrityError):
        Campaign(tmp_path / "third").continue_from(second)
    with pytest.raises(LedgerIntegrityError):
        Campaign(second).verify()


def test_approval_does_not_carry_to_a_continued_campaign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old = tmp_path / "old"
    old_brief = Brief(study=_brief_study(), campaign=old, budget=100, drafted_by="lead")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: prompt.split("(")[1][:8])
    old_brief.approve(by="Ana")
    new = tmp_path / "new"
    Campaign(new).continue_from(old)
    changed = replace(_brief_study(), hypothesis="A changed question raises the score.")
    new_brief = Brief(study=changed, campaign=new, budget=100, drafted_by="lead")
    assert new_brief.approved_by is None
    variant = new_brief.variant(Arm("big", {"lift": 0.2, "steps": 5}), reason="more lift", kill_if="no gain")
    with pytest.raises(BriefHoldError, match="draft"):
        run_study(variant)
    new_brief.approve(by="Ana")
    assert new_brief.approved_by == "Ana"


def test_continuing_refuses_a_study_run_with_the_same_name_without_an_opening(tmp_path: Path) -> None:
    old = tmp_path / "old"
    study = _brief_study()
    run_name = study.spec_hash()[:12]
    held_out = study.splits.held_out
    with Campaign(old)._record() as record:
        record.append("items", {"by": run_name, "use": HELD_OUT_USE, "items": item_hashes(held_out)})
        record.append("opening_started", {"run": run_name, "held_out": held_out_content_digest(held_out)})
    new = tmp_path / "new"
    Campaign(new).continue_from(old)
    result = run_study(study, campaign=new)
    assert result.verdict is Verdict.INADMISSIBLE


def test_continuing_again_finishes_an_interrupted_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old = tmp_path / "old"
    Campaign(old).explored([BRIEF_DEV[0]], by="error analysis")
    new = tmp_path / "new"
    original = campaign_module.inherit

    def interrupted(record: object, sources: object) -> None:
        raise RuntimeError("interrupted")

    monkeypatch.setattr(campaign_module, "inherit", interrupted)
    with pytest.raises(RuntimeError, match="interrupted"):
        Campaign(new).continue_from(old)
    monkeypatch.setattr(campaign_module, "inherit", original)
    Campaign(new).continue_from(old)
    result = run_study(_study_with_held_out(BRIEF_DEV[0]), campaign=new)
    assert result.verdict is Verdict.INADMISSIBLE


def test_a_continued_campaign_refuses_when_the_old_campaign_changes(tmp_path: Path) -> None:
    old = tmp_path / "old"
    Campaign(old).explored([BRIEF_DEV[0]], by="error analysis")
    new = tmp_path / "new"
    Campaign(new).continue_from(old)
    Campaign(old).explored([BRIEF_DEV[2]], by="later error analysis")
    with pytest.raises(LedgerIntegrityError, match="changed"):
        Campaign(new).verify()


def test_opening_a_campaign_finishes_an_interrupted_continuation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "old"
    Campaign(old).explored([BRIEF_DEV[0]], by="error analysis")
    new = tmp_path / "new"
    original = campaign_module.inherit

    def interrupted(record: object, sources: object) -> None:
        raise RuntimeError("interrupted")

    monkeypatch.setattr(campaign_module, "inherit", interrupted)
    with pytest.raises(RuntimeError, match="interrupted"):
        Campaign(new).continue_from(old)
    monkeypatch.setattr(campaign_module, "inherit", original)
    result = run_study(_study_with_held_out(BRIEF_DEV[0]), campaign=new)
    assert result.verdict is Verdict.INADMISSIBLE
