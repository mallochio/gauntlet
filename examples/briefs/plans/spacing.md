# Plan: among facts learned equally well, does spacing slow forgetting?

Drafted by Amp (Claude Opus 5.5) for the research lead. Approved and frozen by: _(the lead signs here)_.

**Why.** One unreviewed GPT-2 study (SpacingLab, 2026) found spaced facts kept far better, even when massed
facts were learned well. Nobody has checked it independently, and the spaced advantage could still come from
better learning. This plan separates the two.

**Hypothesis.** Among facts each shown five times and learned equally well, exposures 64 steps apart lose a
smaller share of what was learned during interference than five consecutive exposures, for a tiny character
model learning invented facts.

**Population.** A tiny character model learning three-digit keys mapped to two-digit values, sums as filler.

## Setup

- Code: `examples/briefs/facts.py` (the world) and `spacing.py` (the evaluator and checks). Facts come
  from pool 1: 120 development facts, 120 held-out facts, 120 interfering facts.
- A run trains the pretrained base for 1,025 steps on filler, showing the facts on the steps the schedule
  names, the last always at step 1,024. Then it trains on filler and the interfering facts for the rung's
  interference steps.
- Baseline `massed`: five exposures on consecutive steps. First idea `spaced-64`: five exposures 64 steps apart.

## Metric and decision

- Each fact's answer loss, in nats, is measured three times: before any exposure, right after its last
  exposure, and at the end. **Learning** is the drop from the first to the second.
- **Forgetting (the metric):** the share of a fact's learning lost by the end, averaged over facts that
  learned at least 0.5 nats. Lower is better. A poorly learned fact cannot look forgotten less just because
  it had less to lose.
- **Matching (the guard):** `learned_loss`, the mean answer loss right after the last exposure. If a variant
  learns more than 0.1 nats better than massed at any rung, stop it as killed: its retention could come from
  learning, so matching failed and it answers nothing. Report it as a matching failure.
- The smallest effect that matters is 0.05 (5 percentage points of learning lost); the expected seed-to-seed SD
  of the difference is 0.04.
- At confirm, a paired t-test over seeds: claim the effect only if the whole 95% interval for (variant minus
  massed) is below zero. Before running, check that 10 seeds give at least 80% power; if not, stop.

## Ladder

| Rung | Interference steps | Split | Seeds | Items |
| --- | --- | --- | --- | --- |
| screen | 200 | dev | 10 | 120 |
| scale | 400 | dev | 10 | 120 |
| confirm | 800 | held-out | 10 | 120 |

A rung passes only if the variant beats massed on dev in a paired comparison over seeds and its learning
stays within 0.1 nats of massed. Use the same seeds in both arms.

## Checks before every rung

- The splits share no fact. No fact's key appears in pretraining or filler.
- The schedule shows each fact five times at distinct steps, the last at step 1,024, and `exposure_lr` is
  between 0.1 and 4.
- `facts.py`, `matching.py`, `spacing.py`, `common.py`, `lm_toy.py` and `template.py` are unchanged since the plan was frozen.

## What you may change

- **Fixed:** five exposures per fact, and everything above: question, metric, facts, held-out facts, baseline,
  ladder, seeds, checks, and the evaluator code.
- **Open:** every other setting of the treatment arm, including your own code passed in the arm's settings.
  The evaluator reads `gap` (1 to 256 steps), `schedule` (`even`, `expanding`, `contracting`, `random`, or your
  own function `(gap, exposures, seed) -> gaps`; every schedule ends at the same step) and `exposure_lr` (0.1
  to 4, the learning rate on exposure steps as a multiple of the base rate). The work is to match learning,
  for example with `exposure_lr` or the schedule; adding massed exposures already failed in SpacingLab.

## Rules

1. Each idea is a variant. Before running it, write its name, settings, reason, and kill rule (the result that
   would end it) in `VARIANTS.md` and commit.
2. Screen at least 4 different ideas before any idea runs its scale rung.
3. Budget: 40 cost units across every variant together; one variant's screen costs 1, scale 2, confirm 4.
4. Choose one variant on development results, after its scale rung passed and its lead held from screen to
   scale, and write the choice in `VARIANTS.md`. Only that variant runs the confirm rung, and the held-out
   facts are opened once.
5. Do not change anything fixed after seeing any result. Write what each killed idea taught in `VARIANTS.md`.
6. Report the confirm interval, not a screen's number, and list every variant you tried, including failures.
