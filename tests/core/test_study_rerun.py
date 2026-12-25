"""Refused operations in a registered run directory."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from _confirm_helpers import GuardDropEvaluator, InterruptingEvaluator, make_effect, make_study

from gauntlet import Ledger, SpecChangedError, Split, Study, StudyResult, Verdict, open_confirm_split, run_study
from gauntlet.preflight import core


def _other_claim(study: Study) -> Study:
    return replace(study, claim=replace(study.claim, smallest_effect=0.3))


def _other_seed_count(study: Study) -> Study:
    rungs = tuple(replace(rung, seeds=rung.seeds - 1) for rung in study.ladder.rungs)
    return replace(study, ladder=replace(study.ladder, rungs=rungs))


def _other_reason(study: Study) -> Study:
    return replace(study, why="A reason written after the result.")


def _finished(study: Study, run_dir: Path) -> StudyResult:
    return run_study(study, run_dir)


def _interrupted(study: Study, run_dir: Path) -> None:
    evaluator = study.evaluator
    assert isinstance(evaluator, InterruptingEvaluator)
    evaluator.interrupt_after = 7
    with pytest.raises(KeyboardInterrupt):
        run_study(study, run_dir)
    evaluator.interrupt_after = None


def _gated_without_verdict(study: Study, run_dir: Path) -> StudyResult:
    result = run_study(study, run_dir)
    ledger_file = result.ledger_path
    lines = ledger_file.read_text(encoding="utf-8").splitlines(keepends=True)
    ledger_file.write_text("".join(lines[:-1]), encoding="utf-8")
    assert Ledger.open(ledger_file).entries[-1]["event"] == "gate"
    return result


@pytest.mark.parametrize("change", [_other_claim, _other_seed_count, _other_reason])
@pytest.mark.parametrize("state", [_finished, _interrupted, _gated_without_verdict])
def test_changed_spec_is_refused_and_writes_nothing(tmp_path: Path, state, change) -> None:
    clean = run_study(make_study(), tmp_path / "clean")
    evaluator = InterruptingEvaluator(make_effect())
    study = make_study(evaluator=evaluator)
    run_dir = tmp_path / "run"
    state(study, run_dir)
    ledger_file = run_dir / "ledger.jsonl"
    stored = ledger_file.read_bytes()
    calls = evaluator.calls

    with pytest.raises(SpecChangedError, match="registered to a different spec.*new run directory"):
        run_study(change(study), run_dir)

    assert ledger_file.read_bytes() == stored
    assert evaluator.calls == calls
    again = run_study(study, run_dir)
    assert clean.verdict is Verdict.CONFIRMED
    assert (again.verdict, again.reason, again.summary) == (clean.verdict, clean.reason, clean.summary)


def test_opening_the_confirm_split_with_a_changed_spec_is_refused(tmp_path: Path) -> None:
    study = make_study()
    first = run_study(study, tmp_path)
    ledger_file = tmp_path / "ledger.jsonl"
    stored = ledger_file.read_bytes()

    with pytest.raises(SpecChangedError, match="new run directory"):
        open_confirm_split(_other_claim(study), tmp_path)

    assert ledger_file.read_bytes() == stored
    assert run_study(study, tmp_path).verdict is first.verdict


@pytest.mark.parametrize(
    ("state", "message"), [(_finished, "already has a verdict"), (_gated_without_verdict, "terminal gate")]
)
@pytest.mark.parametrize(("verdict", "openings"), [(Verdict.CONFIRMED, 1), (Verdict.KILLED, 0)])
def test_opening_the_confirm_split_after_a_decision_is_refused(
    tmp_path: Path, state, message, verdict, openings
) -> None:
    evaluator = GuardDropEvaluator(make_effect()) if verdict is Verdict.KILLED else None
    study = make_study(evaluator=evaluator)
    first = state(study, tmp_path)
    assert first.verdict is verdict
    ledger_file = first.ledger_path
    assert Ledger.open(ledger_file).sealed_open_count() == openings
    stored = ledger_file.read_bytes()

    with pytest.raises(ValueError, match=message):
        open_confirm_split(study, tmp_path)

    assert ledger_file.read_bytes() == stored
    assert run_study(study, tmp_path) == first
    assert Ledger.open(ledger_file).has("verdict")


def test_opening_the_confirm_split_twice_after_promotion_is_inadmissible(tmp_path: Path) -> None:
    evaluator = InterruptingEvaluator(make_effect())
    study = make_study(evaluator=evaluator)
    assert open_confirm_split(study, tmp_path) is None
    evaluator.interrupt_after = 2 * study.ladder.rungs[0].seeds
    with pytest.raises(KeyboardInterrupt):
        run_study(study, tmp_path)
    ledger = Ledger.open(tmp_path / "ledger.jsonl")
    gate = ledger.last("gate")
    assert gate is not None and gate["payload"]["action"] == "promote"
    assert not ledger.has("verdict")

    result = open_confirm_split(study, tmp_path)

    assert result is not None and result.verdict is Verdict.INADMISSIBLE
    assert result.reason == "confirm split opened twice"


def test_a_dict_item_edited_in_place_after_the_split_was_hashed_is_refused(tmp_path: Path) -> None:
    evaluator = InterruptingEvaluator(make_effect())
    items = tuple({"id": index} for index in range(100))
    study = make_study(evaluator=evaluator)
    study = replace(study, splits=replace(study.splits, dev=Split("search", items)))
    run_dir = tmp_path / "run"
    _interrupted(study, run_dir)
    stored = (run_dir / "ledger.jsonl").read_bytes()

    items[0]["id"] = "edited"

    with pytest.raises(SpecChangedError, match="registered to a different spec"):
        run_study(study, run_dir)
    assert (run_dir / "ledger.jsonl").read_bytes() == stored


class _Shown(str):
    def __str__(self) -> str:
        return "shown"


def _nested(levels: int) -> Any:
    value: Any = 1
    for _ in range(levels):
        value = [value]
    return value


def _deepest(value: list[Any]) -> list[Any]:
    while isinstance(value[0], list):
        value = value[0]
    return value


def _self_containing(item: dict[str, Any]) -> None:
    loop: list[Any] = [1]
    loop.append(loop)
    item["loop"] = loop


def _reads(split: Split, held_out: Split) -> list[Any]:
    reads = [
        lambda: split.fingerprint,
        lambda: core.split_keys(split),
        lambda: core.item_hashes(split),
        lambda: core.held_out_content_digest(split),
        lambda: core.held_out_digest(split),
        lambda: core._kept(split, "item_hash_set", lambda: frozenset(core.item_hashes(split) or ())),
        lambda: core._kept(split, "disjoint", lambda: core.split_keys(split), held_out),
    ]
    values = []
    for read in reads:
        try:
            values.append(read())
        except (RecursionError, ValueError) as exc:
            values.append(type(exc))
    return values


@pytest.mark.parametrize(
    ("key", "extra", "edit"),
    [
        ("id", {}, lambda item: item.update(n=1.0)),
        ("id", {}, lambda item: item.update(n=True)),
        ("id", {}, lambda item: item.update(x=-0.0)),
        ("pair", {}, lambda item: item.update(pair=list(item["pair"]))),
        ("id", {}, lambda item: item.update(extra="added")),
        ("id", {}, lambda item: item.pop("text")),
        ("missing", {}, lambda item: item.update(text=item.pop("text"))),
        ("id", {}, lambda item: item["tags"][1].update(k="edited")),
        ("id", {}, lambda item: item.update(id=_Shown(item["id"]))),
        ("id", {}, lambda item: item.update(text=bytearray(b"t"))),
        ("id", {"raw": b"r"}, lambda item: item.update(raw=bytearray(b"r"))),
        ("id", {}, _self_containing),
        ("id", {}, lambda item: item.update(deep=_nested(40))),
        ("id", {}, lambda item: _deepest(item["deep"]).__setitem__(0, 2)),
    ],
    ids=["int-float", "int-bool", "negative-zero", "tuple-list", "key-added", "key-removed", "key-order",
         "nested", "str-subclass", "bytearray", "bytes-bytearray", "self-containing", "too-deep", "deep"],
)
def test_a_split_edited_in_place_after_its_values_were_kept_reads_like_a_fresh_split(
    key: str, extra: dict[str, Any], edit: Any
) -> None:
    items = tuple(
        {"id": f"id{index}", "pair": (index, "a"), "text": "t", "n": 1, "x": 0.0, "tags": ["x", {"k": index}],
         "deep": [_nested(28)], **extra}
        for index in range(20)
    )
    split, held_out = Split("dev", items, cluster_key=key), Split("held-out", ({"id": "h"},), cluster_key="id")
    before = [_reads(split, held_out) for _ in range(3)][-1]

    edit(items[1])

    fresh = _reads(Split("dev", items, cluster_key=key), Split("held-out", ({"id": "h"},), cluster_key="id"))
    assert _reads(split, held_out) == fresh != before
