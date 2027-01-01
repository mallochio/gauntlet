"""Small HTML helpers and styles for the generated review view."""

from __future__ import annotations

from collections.abc import Mapping
from html import escape
from typing import Any

STYLE = """
:root { color-scheme: light dark; --bg: light-dark(#fff,#161616); --soft: light-dark(#f4f4f3,#222); --text: light-dark(#1c1c1b,#ededec); --muted: light-dark(#62625f,#a5a5a1); --line: light-dark(#dededb,#383836); --accent: light-dark(#1f5fbf,#8ab4f8); --alert: light-dark(#b3261e,#f2a29b); --ok: light-dark(#1d6b3a,#7ccf9b); }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font: 14px/1.55 system-ui, sans-serif; }
main { max-width: 46rem; margin: 0 auto; padding: 2rem 1.25rem 4rem; overflow-wrap: anywhere; }
h1 { font-size: 1.35rem; line-height: 1.25; margin: 0 0 .35rem; text-wrap: balance; }
h2 { font-size: 1rem; margin: 1.75rem 0 .5rem; }
h3 { font-size: .9rem; margin: 1rem 0 .35rem; }
p { margin: 0 0 .75rem; max-width: 68ch; }
.muted, small { color: var(--muted); font-size: .8125rem; }
.mono, code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .85em; }
.pill { display: inline-block; padding: .1rem .5rem; border-radius: 999px; border: 1px solid var(--line); font-size: .75rem; color: var(--muted); }
.pill.draft { border-color: var(--accent); color: var(--accent); }
.facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); gap: .75rem 1.25rem; margin: .75rem 0 1rem; }
.variant { border-top: 1px solid var(--line); padding-top: .75rem; margin-top: .75rem; }
.fact { border-top: 1px solid var(--line); padding-top: .4rem; }
.fact b { display: block; font-size: .75rem; color: var(--muted); font-weight: 500; margin-bottom: .15rem; }
table { width: 100%; border-collapse: collapse; margin: .5rem 0 1rem; font-size: .875rem; }
th, td { text-align: left; padding: .4rem .5rem; border-bottom: 1px solid var(--line); vertical-align: top; overflow-wrap: anywhere; }
th { color: var(--muted); font-weight: 500; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.diff { list-style: none; padding: 0; margin: .5rem 0 1rem; }
.diff li { padding: .45rem 0; border-bottom: 1px solid var(--line); }
.diff .old { color: var(--muted); text-decoration: line-through; }
.status { font-size: .8125rem; font-weight: 500; }
.status.ok { color: var(--ok); } .status.fail { color: var(--alert); } .status.wait { color: var(--muted); }
details { margin: 1rem 0; border-top: 1px solid var(--line); padding-top: .75rem; }
summary { cursor: pointer; color: var(--accent); }
pre { background: var(--soft); padding: .75rem; border-radius: .4rem; overflow: auto; font-size: .78rem; line-height: 1.45; }
ul { margin: .25rem 0 .75rem; padding-left: 1.2rem; }
@media (max-width: 500px) { main { padding: 1.25rem .85rem 3rem; } .facts { grid-template-columns: 1fr 1fr; } table { font-size: .78rem; } th, td { padding: .3rem .2rem; } }
"""


def esc(value: Any) -> str:
    """Escape a value for HTML text."""
    return escape(str(value), quote=True)


def inline(value: Any) -> str:
    """Escape text and render backtick spans as inline code."""
    parts = esc(value).split("`")
    return "".join(part if index % 2 == 0 else f"<code>{part}</code>" for index, part in enumerate(parts))


def num(value: float) -> str:
    """Render a number without a trailing ``.0``."""
    return f"{value:g}"


def plain_candidate(candidate: Any) -> str:
    """Return a plain description of a candidate mapping, or the current setup when empty."""
    if isinstance(candidate, Mapping):
        if not candidate:
            return "the current setup"
        return ", ".join(f"{key}={value}" for key, value in candidate.items())
    return repr(candidate)


def short(value: Any, limit: int = 160) -> str:
    """Return a compact display value, shortened with an ellipsis when long."""
    text = value if isinstance(value, str) else repr(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def table(headers: list[str], rows: list[list[Any]], numeric: set[int] | None = None) -> str:
    """Render a simple table with optional right-aligned numeric columns."""
    numeric = numeric or set()
    head = "".join(
        f'<th class="num">{esc(title)}</th>' if index in numeric else f"<th>{esc(title)}</th>"
        for index, title in enumerate(headers)
    )
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="num">{esc(cell)}</td>' if index in numeric else f"<td>{esc(cell)}</td>"
            for index, cell in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def checks_table(rows: list[tuple[str, str, str]]) -> str:
    """Render checks with a colored status mark and a detail cell."""
    classes = {"passed": "ok", "failed": "fail"}
    body = "".join(
        f'<tr><td>{esc(name)}</td><td><span class="status {classes.get(status, "wait")}">{esc(status)}</span></td>'
        f"<td>{esc(detail or '—')}</td></tr>"
        for name, status, detail in rows
    )
    return f"<table><thead><tr><th>Check</th><th>Status</th><th>Detail</th></tr></thead><tbody>{body}</tbody></table>"


def is_brief(plan: Any) -> bool:
    """Return whether a plan is a Brief rather than a Study."""
    return hasattr(plan, "study")


def is_climb(plan: Any) -> bool:
    """Return whether a plan is a Climb."""
    return hasattr(plan, "final_seeds") and hasattr(plan, "score")


def study_of(plan: Any) -> Any:
    """Return the Study behind a Study or Brief."""
    return plan.study if is_brief(plan) else plan


def _unseen_label(climb: Any, record: Any) -> str:
    """Return the number of unseen items, or groups when group_key is set, in plain words."""
    held = climb.splits.held_out
    if climb.group_key is None:
        count, noun = held.size, "item"
    else:
        keys = {
            str(item[climb.group_key])
            if isinstance(item, Mapping) and climb.group_key in item
            else str(getattr(item, climb.group_key, item))
            for item in held.items
        }
        count, noun = len(keys), "group"
    return f"{count} unseen {noun}{'' if count == 1 else 's'}"


def flat_range(result: Any) -> bool:
    """Return whether a confidence range is negligible next to the size of the scores."""
    scale = max(abs(result.start_score), abs(result.winner_score), abs(result.gain), 1e-12)
    return abs(result.ci_high - result.ci_low) <= scale * 1e-9


def unseen_line(climb: Any, record: Any) -> str:
    """Return the plain status of the climb's result on unseen data."""
    size = _unseen_label(climb, record)
    if record.result is None:
        if record.winner is not None:
            return f"Unseen data is opened but the result is not finished ({size})"
        return f"Unseen data is not opened yet ({size})"
    if record.result.ci_low <= 0 <= record.result.ci_high:
        return f"On unseen data ({size}), the result does not show a clear improvement"
    if flat_range(record.result):
        return (
            f"On unseen data ({size}), the gain is {record.result.gain:+.4g}, but the repeats gave the same score, "
            "so they cannot show how certain the gain is"
        )
    return f"On unseen data ({size}), the gain is {record.result.gain:+.4g} (positive is better)"
