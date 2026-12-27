"""Climb freezes the files its score uses, and lets a try declare its own training-code change."""

from __future__ import annotations

import hashlib
import importlib
from pathlib import Path
from typing import Any

import pytest
from test_climb import Scorer, _climb, _try

from gauntlet import Arm, Campaign, ClimbStoppedError, SpecChangedError


def _climb_scorer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, lazy_train: bool = True
) -> tuple[Any, Path, Path]:
    """Build a scorer in its own package, importing a helper and training code, and return it with both files."""
    package = f"climb_harness_{tmp_path.name}"
    folder = tmp_path / package
    folder.mkdir()
    (folder / "__init__.py").write_text("")
    helper = folder / "helper.py"
    helper.write_text("def lift(value):\n    return value\n")
    train = folder / "train.py"
    train.write_text("def train(value):\n    return value\n")
    top = "" if lazy_train else f"from {package}.train import train\n"
    inner = f"    from {package}.train import train\n" if lazy_train else ""
    (folder / "scorer.py").write_text(
        f"from {package}.helper import lift\n"
        f"{top}"
        "def score(candidate, context):\n"
        f"{inner}"
        "    return {'loss': lift(train(candidate['value']))}\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    return importlib.import_module(f"{package}.scorer").score, helper, train


def _sha(path: Path) -> str:
    """Return a file's SHA-256 hex digest."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_an_edit_to_a_helper_module_mid_climb_is_refused_naming_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    score, helper, _ = _climb_scorer(tmp_path, monkeypatch)
    climb = _climb(tmp_path, score)
    _try(climb, "a", 2.0)
    helper.write_text("def lift(value):\n    return 2 * value\n")
    with pytest.raises(SpecChangedError, match=r"climb_harness_.*\.helper"):
        _try(climb, "b", 3.0)


def test_a_declared_hash_cannot_override_a_scoring_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    score, helper, _ = _climb_scorer(tmp_path, monkeypatch)
    climb = _climb(tmp_path, score)
    _try(climb, "a", 2.0)
    helper.write_text("def lift(value):\n    return 2 * value\n")
    new_hash = _sha(helper)
    with pytest.raises(SpecChangedError, match=r"climb_harness_.*\.helper"):
        climb.attempt(Arm("b", {"value": 3.0, "helper_sha": new_hash}), reason="declare a scoring edit")


def test_a_listed_data_file_is_frozen_and_an_edit_names_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    score, _, _ = _climb_scorer(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    data = Path("items.csv")
    data.write_text("id\n1\n")
    climb = _climb(tmp_path, score, harness=[data])
    _try(climb, "a", 2.0)
    data.write_text("id\n2\n")
    with pytest.raises(SpecChangedError, match="items.csv"):
        _try(climb, "b", 3.0)


def test_an_absolute_harness_path_is_refused_when_the_climb_is_built(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="is absolute"):
        _climb(tmp_path, Scorer(), harness=[tmp_path / "items.csv"])


def test_a_climb_record_without_harness_hashes_stays_readable(tmp_path: Path) -> None:
    climb = _climb(tmp_path, Scorer())
    settings = {key: value for key, value in climb._settings().items() if key != "harness"}
    with Campaign(tmp_path)._record() as record:
        record.append("climb", {"climb": "tiny", "settings": settings})
    assert "None yet." in climb.sheet()
    assert _try(climb, "a", 2.0).kept


def test_a_declared_open_file_change_is_refused_and_uses_no_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    score, _, train = _climb_scorer(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    relative = train.relative_to(tmp_path)
    climb = _climb(tmp_path, score, open_files=[relative])
    first_hash = _sha(train)
    climb.attempt(Arm("a", {"value": 2.0, "train_sha": first_hash}), reason="it may help")
    original = train.read_bytes()
    train.write_text("def train(value):\n    return 2 * value\n")
    second_hash = _sha(train)
    with pytest.raises(SpecChangedError, match=r"Restore.*new file.*candidate"):
        climb.attempt(Arm("b", {"value": 2.0, "train_sha": second_hash}), reason="double the training")
    with Campaign(tmp_path)._record() as ledger:
        assert [entry["payload"]["name"] for entry in ledger.events("climb_try_started")] == ["start", "a"]
    train.write_bytes(original)
    assert climb.attempt(Arm("b", {"value": 2.0}), reason="restored file").score is not None


def test_the_open_files_list_is_frozen_with_the_other_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    score, _, train = _climb_scorer(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    relative = train.relative_to(tmp_path)
    _try(_climb(tmp_path, score, open_files=[relative]), "a", 2.0)
    changed = _climb(tmp_path, score, open_files=[])
    with pytest.raises(SpecChangedError, match="open_files"):
        _try(changed, "b", 3.0)


def test_a_training_and_scoring_shared_module_cannot_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    score, _, train = _climb_scorer(tmp_path, monkeypatch, lazy_train=False)
    monkeypatch.chdir(tmp_path)
    relative = train.relative_to(tmp_path)
    climb = _climb(tmp_path, score, open_files=[relative])
    _try(climb, "a", 2.0)
    train.write_text("def train(value):\n    return 2 * value\n")
    with pytest.raises(SpecChangedError, match=r"training and scoring code share.*train"):
        climb.attempt(Arm("b", {"value": 2.0, "train_sha": _sha(train)}), reason="shared edit")


def test_an_older_accepted_open_change_blocks_finish_and_warns_on_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    score, _, train = _climb_scorer(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    relative = train.relative_to(tmp_path)
    climb = _climb(tmp_path, score, open_files=[relative])
    assert _try(climb, "a", 2.0).kept
    with Campaign(tmp_path)._record() as record:
        record.append(
            "climb_try_started",
            {
                "climb": "tiny",
                "name": "old",
                "reason": "old accepted change",
                "runs": 1,
                "change": "old",
                "candidate_hash": "0" * 64,
                "harness": {str(relative): _sha(train)},
            },
        )
    with pytest.raises(ClimbStoppedError, match="new file.*candidate"):
        climb.finish()
    page = climb.review()
    assert "cannot be finished" in page
    assert "Call <code>climb.finish()</code>" not in page
    with Campaign(tmp_path)._record() as ledger:
        assert ledger.events("climb_opened") == []
        assert ledger.events("opening_started") == []


def test_a_new_script_created_mid_climb_works_through_finish_and_a_bad_hash_crashes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "scripts"
    folder.mkdir()
    first = folder / "train_a.py"
    first.write_text("def train(value):\n    return value\n")
    monkeypatch.chdir(tmp_path)

    def score(candidate: dict[str, Any], context: Any) -> dict[str, float]:
        path = Path(candidate["train_file"])
        if _sha(path) != candidate["train_sha"]:
            raise RuntimeError("script hash mismatch")
        namespace: dict[str, Any] = {}
        exec(path.read_text(), namespace)
        return {"loss": namespace["train"](candidate["value"])}

    start = Arm("start", {"value": 1.0, "train_file": "scripts/train_a.py", "train_sha": _sha(first)})
    climb = _climb(tmp_path, score, start=start, open_files=["scripts/train_a.py"])
    second = folder / "train_b.py"
    second.write_text("def train(value):\n    return 2 * value\n")
    bad = Arm("bad", {"value": 2.0, "train_file": "scripts/train_b.py", "train_sha": "0" * 64})
    crashed = climb.attempt(bad, reason="wrong hash")
    assert crashed.score is None and "script hash mismatch" in crashed.problem
    winner = Arm("b", {"value": 2.0, "train_file": "scripts/train_b.py", "train_sha": _sha(second)})
    assert climb.attempt(winner, reason="new script").kept
    result = climb.finish()
    assert result is not None and result.winner == "b"


def test_an_open_file_edit_before_the_first_attempt_is_part_of_the_frozen_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    score, _, train = _climb_scorer(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    train.write_text("def train(value):\n    return 2 * value\n")
    climb = _climb(tmp_path, score, open_files=[train.relative_to(tmp_path)])
    assert climb.attempt(Arm("a", {"value": 2.0, "train_sha": _sha(train)}), reason="edited before start").kept
    assert climb.finish() is not None


def test_sheet_and_review_warn_when_a_tracked_file_is_mid_edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    score, helper, _ = _climb_scorer(tmp_path, monkeypatch)
    climb = _climb(tmp_path, score)
    _try(climb, "a", 2.0)
    helper.write_text("def lift(value):\n    return 2 * value\n")
    sheet = climb.sheet()
    page = climb.review()
    assert "helper" in sheet and "changed" in sheet.lower()
    assert "helper" in page and "changed" in page.lower()
    with pytest.raises(SpecChangedError, match="helper"):
        _try(climb, "b", 3.0)
