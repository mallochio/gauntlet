"""The brief sheet: the lead's plan, where researchers may innovate, and every variant so far, on one page.

It is the whole state a researcher needs, so a fresh agent with an empty context can pick up a campaign
from the sheet alone.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.item_use import notes as campaign_notes
from gauntlet.ledger import Ledger
from gauntlet.sheet import render_sheet

if TYPE_CHECKING:
    from gauntlet.brief import Brief

RULES = (
    "A variant changes only its treatment arm. The question, claim, data, held-out data, baseline, checks, "
    "ladder, and fixed settings belong to the lead; a variant that changes one is refused.",
    "Each variant states a reason and a kill rule before it runs, and is recorded the first time it runs.",
    "No variant runs past its screen rung until {breadth} different ideas have screened.",
    "The lead's budget covers every variant in the campaign together.",
    "One variant, promoted on development results, runs the confirm rung and opens the held-out data, once.",
)


def _plan(brief: Brief) -> list[str]:
    """Return the lead's study sheet as the plan section, with its headings one level down."""
    lines: list[str] = []
    for line in render_sheet(brief.study).splitlines():
        if line.startswith("# ") or (not lines and not line):
            continue
        if line.startswith("## "):
            line = "#" + line
        lines.append(line.replace("- **Treatment**", "- **First idea**"))
    return lines


def _state(brief: Brief) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Return the campaign's variants, learned notes, promotion, and exploration notes, read from its record."""
    if not (Path(brief.campaign) / "campaign.jsonl").is_file():
        return [], [], [], []
    with brief._record() as record:
        return (
            [entry["payload"] for entry in record.events("variant")],
            [entry["payload"] for entry in record.events("learned")],
            [entry["payload"] for entry in record.events("promoted")],
            campaign_notes(record),
        )


def _dev_effects(brief: Brief, gates: list[dict[str, Any]]) -> str:
    """Return the measured effect at every development rung the variant reached, in ladder order."""
    measured = {
        gate["payload"].get("rung"): gate["payload"]["estimate"]
        for gate in gates
        if isinstance(gate["payload"].get("estimate"), (int, float))
    }
    labels = [rung.label for rung in brief.study.ladder.rungs[:-1] if rung.label in measured]
    return ", ".join(f"{label} {measured[label]:+.4g}" for label in labels)


def _dev_crashes(brief: Brief, ledger: Ledger) -> str:
    """Return each development crash's rung, seed, error, and charged cost, oldest first."""
    charges = {entry["payload"].get("run_seq"): entry["payload"].get("cost") for entry in ledger.events("charge")}
    confirm = {rung.label for rung in brief.study.ladder.rungs if rung.role == "confirm"}
    items: list[str] = []
    for entry in ledger.events("run"):
        payload = entry["payload"]
        if payload.get("status") != "crashed" or payload.get("rung") in confirm:
            continue
        cost = charges.get(entry["seq"])
        charged = f"{cost:.6g}" if isinstance(cost, (int, float)) else "0"
        items.append(f"{payload.get('rung')} seed {payload.get('seed')}: {payload.get('reason', '')} (cost {charged})")
    return "; ".join(items)


def _cell(text: str) -> str:
    """Return text that stays inside one Markdown table cell."""
    return " ".join(text.replace("|", "\\|").split())


def _progress(brief: Brief, run: str) -> tuple[str, str, str, str]:
    """Return a variant's furthest rung, dev effects, verdict, and development crashes."""
    path = Path(brief.campaign) / run / "ledger.jsonl"
    if not path.is_file():
        return "not run", "", "", ""
    ledger = Ledger.open(path)
    gates = ledger.events("gate")
    furthest = "not gated"
    if gates:
        gate = gates[-1]["payload"]
        estimate = gate.get("estimate")
        shown = f", effect {estimate:+.4g}" if isinstance(estimate, (int, float)) else ""
        furthest = f"{gate.get('rung')}: {gate.get('action')}{shown}"
    verdict = ledger.last("verdict")
    return (
        furthest,
        _dev_effects(brief, gates),
        verdict["payload"]["verdict"] if verdict else "",
        _dev_crashes(brief, ledger),
    )


def _header(brief: Brief) -> list[str]:
    """Return the title and who drafted and who approved the brief."""
    approved = brief.approved_by
    drafted = f"Drafted by {brief.drafted_by}. " if brief.drafted_by else ""
    status = (
        f"Approved and frozen by {approved}."
        if approved
        else "**Draft.** A person approves and freezes it with `brief.approve(by=...)` at a terminal."
    )
    return [f"# Brief: {brief.name}", "", f"{drafted}{status} Brief hash `{brief.hash()}`.", ""]


def _may_change(brief: Brief) -> list[str]:
    """Return what researchers may and may not change, and the rules the runner adds."""
    fixed = ", ".join(f"`{key}` = {value!r}" for key, value in brief.fixed.items()) or "none beyond the plan"
    costs = ", ".join(f"{rung.label} {rung.full_cost:g}" for rung in brief.study.ladder.rungs)
    budget = (
        "no limit"
        if brief.budget is None
        else f"{brief.budget:g} cost units across every variant; one variant's rungs cost {costs}"
    )
    open_text = " " + brief.open if brief.open else ""
    return [
        "## What researchers may change",
        "",
        f"- **Fixed settings of the treatment arm:** {fixed}.",
        "- **Open:** every other setting of the treatment arm, including code passed in its settings. Means live "
        f"in the arm; the evaluator, which scores, belongs to the lead.{open_text}",
        f"- **Breadth:** {brief.breadth} different ideas screen before any idea gets more compute.",
        f"- **Budget:** {budget}.",
        "",
        "## Rules the runner adds",
        "",
        *(f"- {rule.format(breadth=brief.breadth)}" for rule in RULES),
        "",
    ]


def _variants(brief: Brief) -> list[str]:
    """Return every variant with its reason, kill rule, progress, and verdict, then the notes and promotion."""
    variants, notes, promoted, explored = _state(brief)
    lines = ["## Variants so far", ""]
    if not variants:
        lines += ["None yet.", ""]
    else:
        lines += [
            "| Variant | Reason | Kill if | Furthest rung | Dev effect by rung | Verdict | Dev crashes |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for variant in variants:
            furthest, effects, verdict, crashes = _progress(brief, variant["run"])
            cells = [variant["name"], variant["reason"], variant["kill_if"], furthest, effects, verdict, crashes]
            lines.append("| " + " | ".join(map(_cell, cells)) + " |")
        lines += [
            "",
            "Before promoting, check that a variant's lead holds from rung to rung: a cheap rung can rank "
            "ideas differently from a costly one.",
            "",
        ]
    if notes:
        lines += ["## What was learned", "", *(f"- **{note['name']}:** {note['note']}" for note in notes), ""]
    if promoted:
        lines += [f"Promoted to the held-out data: **{promoted[0]['name']}**, by {promoted[0]['by']}.", ""]
    return lines + explored


def render_brief(brief: Brief) -> str:
    """Return the brief sheet as Markdown."""
    return "\n".join(
        [*_header(brief), "## The lead's plan", "", *_plan(brief), "", *_may_change(brief), *_variants(brief)]
    )
