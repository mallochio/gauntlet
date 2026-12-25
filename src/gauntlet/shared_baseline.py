"""Baseline runs on development data that the variants of one approved brief share, when the brief opts in.

Sharing is off unless the lead sets ``Brief(share_baseline=True)``; the brief hash and the campaign's approval
record then carry it, and a variant copies only when both its brief and the approval say so.

Every variant of a brief runs the lead's baseline arm with the lead's evaluator, data, and ladder: the brief
hash covers them, a campaign approves one brief, and the campaign checked each variant's ends when it admitted
it. So a variant's baseline run at a development rung and seed is the same evaluation in every variant. Before
calling the evaluator for one, a variant looks for the counted run with the same key that a sibling variant
of the campaign evaluated itself, and copies it, metrics, info, and measured cost included, with
``reused_from`` naming the sibling's run directory and the record's sequence number and hash. The copy charges
the budget exactly as the original run would, so every gate, hold, and verdict comes out as it would without it.

A sibling counts only when the campaign recorded it as a variant of the approved brief, its ledger's complete
lines verify, and its registration holds the spec hash the campaign recorded. The confirm rung is never shared:
the held-out data is opened and run once, by the promoted variant. With a nondeterministic evaluator, the
variants then share one baseline draw per seed, so their development effects move together; each variant's own
pairing of baseline and treatment at a seed is unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gauntlet.brief_rules import approval_of, run_of
from gauntlet.campaign import Campaign
from gauntlet.item_scores import run_problem
from gauntlet.ledger import Ledger, LedgerIntegrityError
from gauntlet.spec import Arm, Study
from gauntlet.synthetic import Rung

_ORIGINALS: dict[Path, tuple[bytes, dict[str, dict[str, Any]] | None]] = {}


def _originals(path: Path, spec_hash: str) -> dict[str, dict[str, Any]] | None:
    """Index a sibling's own run records by key, or ``None`` when its ledger fails to verify or is another spec's.

    The sibling may be mid-write, so only its complete lines count. The index is rebuilt from a verified ledger
    whenever those bytes differ in any way from the bytes it was built from, and reused while they are equal.
    """
    try:
        data = path.read_bytes()
    except OSError:
        return None
    data = data[: data.rfind(b"\n") + 1]
    cached = _ORIGINALS.get(path)
    if cached is not None and cached[0] == data:
        return cached[1]
    try:
        sibling = Ledger._reopen(path, data)
    except (LedgerIntegrityError, UnicodeDecodeError):
        return None
    registration = sibling.events("registration")[:1]
    index: dict[str, dict[str, Any]] | None = None
    if registration and registration[0]["payload"].get("spec_hash") == spec_hash:
        index = {}
        for entry in sibling.events("run"):
            if "reused_from" not in entry["payload"]:
                index.setdefault(entry["payload"].get("key"), entry)
    _ORIGINALS[path] = (data, index)
    return index


def _sibling_run(
    campaign: Campaign, declared: dict[str, Any], key: str, arm: str, rung: Rung, split: str
) -> dict[str, Any] | None:
    """Return a copy of a recorded sibling's own counted run for ``key``, never of a copy, if its ledger verifies."""
    index = _originals(campaign.root / declared["run"] / "ledger.jsonl", declared["spec_hash"])
    entry = index.get(key) if index is not None else None
    if entry is None:
        return None
    payload = entry["payload"]
    same = (payload.get("arm"), payload.get("rung"), payload.get("split")) == (arm, rung.label, split)
    if not same or payload.get("status") != "counted":
        return None
    return {**payload, "reused_from": {"run": declared["run"], "seq": entry["seq"], "hash": entry["hash"]}}


def shared_run(
    study: Study,
    ledger: Ledger,
    campaign: Campaign | None,
    rung: Rung,
    arm: Arm,
    key: str,
    runs: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Return a copy of a sibling variant's counted baseline run with this run's key, or ``None`` to evaluate it."""
    variant = study.variant
    if variant is None or not variant.share_baseline or campaign is None or rung.role == "confirm":
        return None
    if arm is not study.baseline:
        return None
    with campaign._record() as record:
        approval = approval_of(record)
        if approval is None or approval["brief"] != variant.brief or not approval.get("share_baseline"):
            return None
        here = run_of(campaign, ledger)
        for entry in record.events("variant"):
            if entry["payload"]["run"] == here:
                continue
            copied = _sibling_run(campaign, entry["payload"], key, arm.name, rung, study.splits.dev.name)
            if copied is None:
                continue
            if study.claim.covers == "seeds_and_items" and run_problem(copied.get("info"), rung.label, runs):
                return None
            return copied
    return None
