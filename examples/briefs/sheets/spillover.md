# Brief: narrow-error-spillover

Drafted by Amp (Claude Opus 5.5), for the research lead. **Draft.** A person approves and freezes it with `brief.approve(by=...)` at a terminal. Brief hash `6c47ae0949a83e253203201bd3fa32af000dd95c54c36f44752f1f0e2a035b5e`.

## The lead's plan

**Why.** People assume a narrow mistake stays narrow. In a CPU pilot on development sums, one wrong sum damaged sums related to it and left unrelated sums unchanged; that split came from looking at the data, so this plan tests it on held-out sums.

**Hypothesis.** Fine-tuning with one wrong sum repeated eight times raises answer loss on held-out sums related to that wrong sum, for a tiny character model learning two-number addition.

**Population.** a tiny character model fine-tuned on sums of 0 to 19

### Arms

- **Baseline** `clean`: the training sums only
- **First idea** `one-wrong`: adds 7+10=27; eight times

### Claim

- Metric `related`; the claim is that the treatment makes it higher. The smallest effect that matters is 0.03, and the expected seed-to-seed SD of the difference is 0.051.
- Confirmed only when the whole 95% confirm interval is on the better side of zero; the plan is sized for 80% power. The interval covers seeds on these items.

### Data

- Development split `dev`: 120 items.
- Held-out split `held-out`: 120 items, read once at the confirm rung.

### Ladder

| Rung | Compute | Split | Seeds | Items |
| --- | --- | --- | --- | --- |
| screen | 400 | dev | 60 | 120 |
| confirm | 400 | held-out | 60 | 120 |

### Checks before every rung

- core: splits disjoint
- core: examples.briefs.common unchanged
- core: examples.briefs.spillover unchanged
- core: examples.lm_toy unchanged
- core: examples.template unchanged
- my: no training sum in an evaluation split
- my: each treatment adds exactly one wrong training sum and has related and unrelated sums in each split

### Rules the runner enforces

- Every rung but the last reads only the development split. The held-out split is opened once, at the confirm rung, and a second opening ends the study `INADMISSIBLE`.
- The checks run before every rung; a failed check ends the study `INADMISSIBLE` before that rung trains.
- The plan is fixed when it is registered. Any change, even one seed, is a new spec with a new hash: the run directory registered to this spec refuses it, and so does its campaign once this spec has opened the held-out items.
- Only the confirm rung can say `CONFIRMED`, `REFUTED`, or `INCONCLUSIVE`; report its interval, not a screen's number.

Spec hash `e15c49e25eca05be2dc9172a1d2d06c2be57150781473f77dd38a622c3269a8f`.

## What researchers may change

- **Fixed settings of the treatment arm:** `copies` = 8.
- **Open:** every other setting of the treatment arm, including code passed in its settings. Means live in the arm; the evaluator, which scores, belongs to the lead. Choose the training question and its wrong answer. Each treatment must set `wrong` to a list of exactly one sum, for example `["19+1=21;"]`. The runner adds eight copies. Only `clean` uses `[]`. A sum is related if it shares an operand with the chosen question or its correct answer matches the chosen question's correct or wrong answer. Only `related` decides the claim. Report `unrelated` too.
- **Breadth:** 4 different ideas screen before any idea gets more compute.
- **Budget:** 20 cost units across every variant; one variant's rungs cost screen 1, confirm 1.

## Rules the runner adds

- A variant changes only its treatment arm. The question, claim, data, held-out data, baseline, checks, ladder, and fixed settings belong to the lead; a variant that changes one is refused.
- Each variant states a reason and a kill rule before it runs, and is recorded the first time it runs.
- No variant runs past its screen rung until 4 different ideas have screened.
- The lead's budget covers every variant in the campaign together.
- One variant, promoted on development results, runs the confirm rung and opens the held-out data, once.

## Variants so far

None yet.

