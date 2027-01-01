"""Opening the sealed held-out split."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from gauntlet.campaign import Campaign
from gauntlet.gate_ledger import terminal_gate
from gauntlet.gates import Verdict
from gauntlet.ledger import Ledger
from gauntlet.registration import _ensure_registration, exclusive_run, open_ledger
from gauntlet.spec import Study
from gauntlet.verdict import StudyResult, _record_verdict


def open_confirm_split(study: Study, results_dir: str | Path) -> StudyResult | None:
    """Open the confirm split once; a repeat in an unfinished study is inadmissible.

    Under a campaign directory, the campaign must admit the opening as it does for ``run_study``.
    A different registration raises ``SpecChangedError``. A verdict or terminal
    gate raises ``ValueError``. Both refusals leave the ledger untouched.
    """
    path = Path(results_dir)
    path.mkdir(parents=True, exist_ok=True)
    with exclusive_run(path / "ledger.jsonl"):
        ledger, error = open_ledger(path / "ledger.jsonl")
        if ledger is None:
            assert error is not None
            return error
        finished = ledger.has("verdict")
        campaign = Campaign.around(path)
        if campaign is not None and not finished:
            campaign._verify_record()
        if not finished or ledger.has("registration"):
            registration = _ensure_registration(study, ledger)
            if registration is not None:
                return registration
        if finished:
            raise ValueError(f"Cannot open the confirm split in {path}: the ledger already has a verdict.")
        if any(terminal_gate(ledger, rung) is not None for rung in study.ladder.rungs):
            raise ValueError(f"Cannot open the confirm split in {path}: a terminal gate already decided the study.")
        if campaign is None:
            return _open(study, ledger)
        return campaign.gate(study, ledger, lambda claim: _open(study, ledger, claim))


def _open(study: Study, ledger: Ledger, claim: Callable[[], None] = lambda: None) -> StudyResult | None:
    """Record the opening, or an inadmissible verdict when the ledger already opened the split."""
    if ledger.sealed_open_count() > 0:
        return _record_verdict(study, ledger, Verdict.INADMISSIBLE, "confirm split opened twice")
    claim()
    ledger.append(
        "sealed_open",
        {"split": "confirm", "fingerprint": study.splits.held_out.fingerprint, "rung": study.ladder.rungs[-1].label},
    )
    return None
