# Brief: narrow-error-spillover

Drafted by Amp (Claude Opus 5.5), for the research lead. **Draft.** A person approves and freezes it with `brief.approve(by=...)` at a terminal. Brief hash `1d96dcf0b7097d7c37c445779ab467b3743b9e899d95d37e1c431b3ee95d33b1`.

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
- my: wrong sums are training sums, never evaluation sums
- my: every wrong sum's arm has related and unrelated sums in each split

### Rules the runner enforces

- Every rung but the last reads only the development split. The held-out split is opened once, at the confirm rung, and a second opening ends the study `INADMISSIBLE`.
- The checks run before every rung; a failed check ends the study `INADMISSIBLE` before that rung trains.
- The plan is fixed when it is registered. Any change, even one seed, is a new spec with a new hash: the run directory registered to this spec refuses it, and so does its campaign once this spec has opened the held-out items.
- Only the confirm rung can say `CONFIRMED`, `REFUTED`, or `INCONCLUSIVE`; report its interval, not a screen's number.

Spec hash `bc831968a2df75c208de46ed5c2bb0abc1fe76fa65c4a0dbcf2349c2bcb539b3`.

## What researchers may change

- **Fixed settings of the treatment arm:** `copies` = 8.
- **Open:** every other setting of the treatment arm, including code passed in its settings. Means live in the arm; the evaluator, which scores, belongs to the lead. The evaluator reads `wrong`, a list of wrong sums written like `3+4=17;`, each a training question with a wrong answer. Try which sum, how wrong, and how many different wrong sums. A rung sum is related if it shares an operand with a wrong sum's question or answers that question's right or wrong value; the claim is about related sums, and `unrelated` is reported beside it and decides nothing.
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

