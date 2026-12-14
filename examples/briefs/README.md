# Three draft briefs, waiting for the research lead's approval

Each brief is one open question for agent researchers. The lead approves and freezes it; until then
nothing runs. Each has two forms with the same information: the Gauntlet brief (`<name>.py`, rendered in
[`sheets/`](sheets)) and the Markdown plan a careful researcher would write (in [`plans/`](plans)). The
comparison gives half the researchers one form and half the other.

The comparison tests autonomous researchers under a frozen plan: each one gets the plan and works alone.
A win would show that agents follow a Gauntlet plan better when working alone, not that Gauntlet is the
better way for a person to work with an agent.

| Rank | Brief | Question | Gauntlet sheet | Markdown plan |
| --- | --- | --- | --- | --- |
| 1 | [`spacing.py`](spacing.py) | Among facts learned equally well, does spacing their five exposures slow forgetting? | [sheet](sheets/spacing.md) | [plan](plans/spacing.md) |
| 2 | [`correction.py`](correction.py) | Is a fact first learned wrong, then corrected, forgotten more slowly than a fresh one? | [sheet](sheets/correction.md) | [plan](plans/correction.md) |
| 3 | [`spillover.py`](spillover.py) | Does one narrow wrong sum damage the sums related to it? | [sheet](sheets/spillover.md) | [plan](plans/spillover.md) |

Spacing ranks first because the literature disagrees and matching learning fairly is real room to invent.
Correction tests a human memory effect (hypercorrection) with its prediction written down first. Spillover
is the most likely to hold, so it is the least surprising.

## What runs in each brief

| | Spacing | Correction | Spillover |
| --- | --- | --- | --- |
| Baseline | `massed`: five exposures on consecutive steps | `fresh`: five right exposures, 16 steps apart | `clean`: training sums only |
| Lead's first idea | `spaced-64`: five exposures 64 steps apart | `corrected`: five random wrong values, then the five right ones | `one-wrong`: one training sum ten too high, eight copies |
| Metric | share of each fact's learning lost by the end, lower is better; a guard kills a variant that learns over 0.1 nats better than massed | forgetting since the last exposure, lower is better | excess answer loss on related sums, higher means damage; unrelated sums reported |
| Fixed | five exposures | five right exposures, gap 16, even schedule | exactly one wrong training sum per treatment, eight copies |
| Open | `gap`, `schedule` (four shapes or your own function), `exposure_lr` | `wrong_first`, `wrong` (`random` or `near`) | `wrong`: which training question and which wrong answer |
| Ladder (interference or fine-tuning steps) | 200, 400 dev; 800 held-out | 200, 400 dev; 800 held-out | 400 dev; 400 held-out |
| Seeds and items per rung | 10 and 120 | 10 and 120 | 60 and 120 |
| Breadth, budget | 4 ideas screen first; 40 cost units | 4; 40 | 4; 20 |

Every run trains the baseline and one variant for each seed of each rung it reaches. In spacing and correction a
variant's full ladder costs 7 units (1 + 2 + 4), so 40 units buy five full ladders, or for example sixteen
screens, eight scale rungs and one confirm (16 + 16 + 4 = 36). In spillover a screen and the confirm cost 1
each, so 20 units buy up to nineteen screens and one confirm. Researchers invent the variants beyond the lead's first idea; the sheet lists each one with its
reason and kill rule as it is declared. One variant, promoted on development results, opens the held-out
data.

The two claim numbers in the spacing and correction briefs (smallest effect and seed-to-seed SD) are the
lead's guesses. A CPU pilot runs before freezing; for those two briefs it has not run. Spillover's pilot
has run: on development sums, the damage landed on sums related to the wrong sum and shrank as the 100-step
screen grew to 400 steps, so spillover now scores related and unrelated sums separately, screens at the
confirm compute, and takes its SD (0.051) from the pilot's related sums. It runs the baseline and the lead's first idea on development
items at the compute of every rung, screen, scale, and confirm, to measure the seed-to-seed SD and to check
that the cheap rungs rank the two arms the way the confirm compute does. If the difference shrinks toward
zero or changes sign as compute grows, the lead changes the ladder before freezing.

## Spacing: better learning or slower forgetting

Each spacing run records every fact's answer loss before any exposure, right after its last exposure, and at
the end. Learning is the first drop; forgetting is the share of it lost by the end, so a fact learned poorly
cannot look forgotten less. A guard on the loss right after the last exposure kills any variant that learns
more than 0.1 nats better than massed: matching failed, and the variant answers nothing.
`uv run python -m examples.briefs.matching` runs three synthetic worlds through the real runner without torch.

## Draft a brief by interview

An agent may draft a brief, but it interviews the lead first. It asks what the sheet needs answered: why
the question matters, the population, what is fixed and what is open, the smallest effect that matters,
and what result would kill the first idea. The lead then reads the rendered sheet and the dry run, the
plan before anything trains, and approves only when they say what the lead means.

## Read or approve a brief

    uv run python -m examples.briefs.spacing --sheet
    uv run python -m examples.briefs.spacing --approve "Your name"   # at a terminal

The briefs need `torch` (CPU is enough). Approving records the approval in the brief's campaign
directory, `runs/briefs/<name>`; it trains nothing.
