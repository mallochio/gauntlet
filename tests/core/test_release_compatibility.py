"""Public draft contracts captured with the downstream pin 77ff6fb."""

import hashlib
from dataclasses import replace
from pathlib import Path

from examples.quickstart import build_study
from gauntlet import Brief


def test_pinned_study_and_brief_hashes_and_rendered_sheets(tmp_path: Path) -> None:
    study = build_study()
    items = replace(study, claim=replace(study.claim, covers="seeds_and_items", expected_item_sd=0.03))
    brief = Brief(study=study, campaign=tmp_path, breadth=4, budget=40)
    assert study.spec_hash() == "9c8315d0ecd7a284b1656399ee7184bc1e31e2e8758962b3c03f834354d0e851"
    assert items.spec_hash() == "f3f99a67ae30b48ab94b40d7135678480e4661c4bf16e1d359db71632dab63f7"
    assert brief.hash() == "1591a0d1989b4d047204e0335be3bd947e7950068ac9595893b093f751907f5e"
    assert [hashlib.sha256(plan.sheet().encode()).hexdigest() for plan in (study, items, brief)] == [
        "de363b4682d69575a151cc9f5dc07dd57a6f8a1f24723f7bdfd87e737bb26f29",
        "4b24664bb8315342fe2bca3c4227c1926a1971b48b7fcf5c2d1b0fdf77d6e569",
        "10be754faa41b9f5c06ab99fa10b8d5eeb2c5ba300c6110ee5c0b33ba46c6c11",
    ]
    assert not list(tmp_path.iterdir())


def test_fresh_confirm_seeds_is_opt_in_and_changes_only_its_own_hash() -> None:
    study = build_study()
    fresh = replace(study, ladder=replace(study.ladder, fresh_confirm_seeds=True))
    assert replace(study, ladder=replace(study.ladder)).spec_hash() == study.spec_hash()
    assert fresh.spec_hash() != study.spec_hash()
    assert "new seed numbers, from 6" in fresh.sheet()
    assert "new seed numbers" not in study.sheet()
