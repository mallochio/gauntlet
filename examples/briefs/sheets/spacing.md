# Brief: spacing-matched-forgetting

Drafted by Amp (Claude Opus 5.5), for the research lead. **Draft.** A person approves and freezes it with `brief.approve(by=...)` at a terminal. Brief hash `78926642139b267ea6a558fd97af86c613aca0a548b1d1958e4181dc18cecdaf`.

## The lead's plan

**Why.** One unreviewed GPT-2 study (SpacingLab, 2026) found spaced facts kept far better, even when massed facts were learned well. Nobody has checked it independently, and the spaced advantage could still come from better learning. This brief separates the two.

**Hypothesis.** Among facts each shown five times and learned equally well, exposures 64 steps apart lose a smaller share of what was learned during interference than five consecutive exposures, for a tiny character model learning invented facts.

**Population.** a tiny character model learning three-digit keys mapped to two-digit values, sums as filler

### Arms

- **Baseline** `massed`: five exposures on consecutive steps
- **First idea** `spaced-64`: five exposures 64 steps apart

### Claim

- Metric `forgetting_share`; the claim is that the treatment makes it lower. The smallest effect that matters is 0.05, and the expected seed-to-seed SD of the difference is 0.04.
- Confirmed only when the whole 95% confirm interval is on the better side of zero; the plan is sized for 80% power. The interval covers seeds on these items.
- Guard `learned_loss` (higher is better) may not get worse by more than 0.1.

### Data

- Development split `dev`: 120 items.
- Held-out split `held-out`: 120 items, read once at the confirm rung.

### Ladder

| Rung | Compute | Split | Seeds | Items |
| --- | --- | --- | --- | --- |
| screen | 200 | dev | 10 | 120 |
| scale | 400 | dev | 10 | 120 |
| confirm | 800 | held-out | 10 | 120 |

### Checks before every rung

- core: splits disjoint
- core: examples.briefs.common unchanged
- core: examples.briefs.facts unchanged
- core: examples.briefs.matching unchanged
- core: examples.briefs.spacing unchanged
- core: examples.lm_toy unchanged
- core: examples.template unchanged
- my: no fact in pretraining or filler
- my: schedule shows each fact as often as stated, last at the shared step

### Rules the runner enforces

- Every rung but the last reads only the development split. The held-out split is opened once, at the confirm rung, and a second opening ends the study `INADMISSIBLE`.
- The checks run before every rung; a failed check ends the study `INADMISSIBLE` before that rung trains.
- The plan is fixed when it is registered. Any change, even one seed, is a new spec with a new hash: the run directory registered to this spec refuses it, and so does its campaign once this spec has opened the held-out items.
- Only the confirm rung can say `CONFIRMED`, `REFUTED`, or `INCONCLUSIVE`; report its interval, not a screen's number.

Spec hash `72d577191086b1218bfce8c10e1203c5803481450ac53bdbb5fda1bcb1a5ae1e`.

## What researchers may change

- **Fixed settings of the treatment arm:** `exposures` = 5.
- **Open:** every other setting of the treatment arm, including code passed in its settings. Means live in the arm; the evaluator, which scores, belongs to the lead. The evaluator reads `gap` (1 to 256 steps), `schedule` (`even`, `expanding`, `contracting`, `random`, or your own function `(gap, exposures, seed) -> gaps`; every schedule ends at the same step) and `exposure_lr` (0.1 to 4, the learning rate on exposure steps as a multiple of the base rate). `learned_loss` measures learning: answer loss right after the last exposure. `forgetting_share` measures forgetting: the share of each fact's learning gain lost by the end, over facts that gained at least 0.5 nats. A variant that learns more than 0.1 nats better than massed is killed by the guard, because its retention could come from learning. The work is to match learning, for example with `exposure_lr` or the schedule; adding massed exposures already failed in SpacingLab.
- **Breadth:** 4 different ideas screen before any idea gets more compute.
- **Budget:** 40 cost units across every variant; one variant's rungs cost screen 1, scale 2, confirm 4.

## Rules the runner adds

- A variant changes only its treatment arm. The question, claim, data, held-out data, baseline, checks, ladder, and fixed settings belong to the lead; a variant that changes one is refused.
- Each variant states a reason and a kill rule before it runs, and is recorded the first time it runs.
- No variant runs past its screen rung until 4 different ideas have screened.
- The lead's budget covers every variant in the campaign together.
- One variant, promoted on development results, runs the confirm rung and opens the held-out data, once.

## Variants so far

None yet.

