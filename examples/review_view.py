"""Write a demo human review view for a Study or Brief.

Run ``uv run python -m examples.review_view`` to write the demo view to
``.amp/in/artifacts/review-view.html`` and print its path.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from typing import Any

from examples.quickstart import build_study
from gauntlet import Arm, Ask, Brief, CheckIn, CheckResult, Study, StudyCheck, check


@check("my: every item is numbered")
def _numbered_items() -> CheckResult:
    """Confirm the stand-in items are numbered as the plan says."""
    return CheckResult(True, "120 development and 120 held-out numbered items")


@check("my: lift stays positive")
def _lift_positive(settings: dict[str, Any]) -> CheckResult:
    """Confirm the arm's lift is not negative."""
    return CheckResult(settings["lift"] >= 0, f"lift {settings['lift']:g}")


def _demo_briefs() -> tuple[Brief, Brief]:
    """Return the current demo Brief and its previous draft."""
    study = replace(build_study(), preflight=(), checks=(_numbered_items, _lift_positive))
    previous_study = replace(
        study,
        why="An earlier draft of the stand-in change.",
        treatment=Arm("treatment", {"lift": 0.10}, change="adds 0.10 to every score"),
        claim=replace(study.claim, smallest_effect=0.06),
    )
    brief = Brief(
        study=study,
        campaign="runs/review-demo",
        budget=40,
        breadth=3,
        drafted_by="Amp (Claude Opus 5.5), for the research lead",
        open="The evaluator reads `lift`, the added score for the treatment. Increase it or change the scoring code to test the claim.",
    )
    previous = Brief(
        study=previous_study,
        campaign="runs/review-demo",
        budget=30,
        breadth=4,
        drafted_by="Amp (Claude Opus 5.5), for the research lead",
        open="The evaluator reads `lift`, the added score for the treatment.",
    )
    return brief, previous


def _demo_checkin(brief: Brief) -> CheckIn:
    """Return the demo agent-written check-in."""
    return CheckIn(
        spec_hash=brief.hash(),
        author="Amp (Claude Opus 5.5)",
        bottom_line=(
            "Draft ready for approval: checks pass and the pilot is stable, but 6 seeds give only about 25% "
            "power; 11 are needed for 80%."
        ),
        what_changed="Smallest effect 0.06 to 0.05; treatment lift 0.10 to 0.08; budget 30 to 40; breadth 4 to 3.",
        what_it_means=(
            "The plan is a narrower claim with more budget, but the current ladder is a screening design, not a "
            "powered confirmation. Gauntlet does not record time or dollar spend."
        ),
        asks=(
            Ask(
                "Approve as an exploratory screen?",
                options=("Approve as is", "Raise seeds to 11 first"),
                blocks="brief approval",
            ),
        ),
    )


def demo() -> tuple[Brief, Brief, StudyCheck, CheckIn]:
    """Return a current Brief, its previous draft, the dry-run report, and a CheckIn."""
    brief, previous = _demo_briefs()
    return brief, previous, brief.study.check(pilot=True), _demo_checkin(brief)


def render_review_view(
    plan: Study | Brief, previous: Any | None = None, check_result: StudyCheck | None = None, checkin: CheckIn | None = None
) -> str:
    """Return the core review view for a Study or Brief."""
    return plan.review(previous=previous, check_result=check_result, checkin=checkin)


def main(argv: list[str] | None = None) -> int:
    """Write the demo review view and print its path."""
    parser = argparse.ArgumentParser(description="Generate the demo review view.")
    parser.add_argument("--out", type=Path, default=Path(".amp/in/artifacts/review-view.html"))
    args = parser.parse_args(argv)
    brief, previous, result, checkin = demo()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        render_review_view(brief, previous=previous, check_result=result, checkin=checkin), encoding="utf-8"
    )
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
