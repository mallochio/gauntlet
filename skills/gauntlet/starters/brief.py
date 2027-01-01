"""Render a draft for the lead. No approval or evaluation."""

from gauntlet import Brief
from plan import study

brief = Brief(
    study=study,
    campaign="runs/ideas",
    budget=2_000_000,
    breadth=3,
    drafted_by="lead agent",
    open="Vary the treatment's lift.",
)

if __name__ == "__main__":
    print(brief.sheet())
