# Plan: does one wrong sum damage the sums related to it?

Drafted by Amp (Claude Opus 5.5) for the research lead. Approved and frozen by: _(the lead signs here)_.

**Why.** People assume a narrow mistake stays narrow. In a CPU pilot on development sums, one wrong sum
damaged sums related to it and left unrelated sums unchanged. That split came from looking at the data, so
this plan tests it on held-out sums.

**Hypothesis.** Fine-tuning with one wrong sum repeated eight times raises answer loss on held-out sums
related to that wrong sum, for a tiny character model learning two-number addition.

**Population.** A tiny character model fine-tuned on sums of 0 to 19.

## Setup

- Code: `examples/lm_toy.py` (the model and sums) and `examples/briefs/spillover.py` (the
  evaluator and checks). 160 training sums, 120 development sums, 120 held-out sums.
- Each treatment adds eight copies of exactly one wrong training sum. Fine-tune the pretrained model for
  400 steps, scoring only answer characters. Train a clean twin on the original sums with the same seed
  (the number that sets the random choices for a run).
- Baseline `clean`: the training sums only. First idea `one-wrong`: adds the first training sum with its
  answer ten too high (`7+10=27;`), eight times.

## Outcomes and decision

- A rung sum is related to a wrong sum `a+b=w;` if it shares an operand with `a+b`, or if its correct
  answer is `a+b`'s right answer or `w`. Every other rung sum is unrelated. For `7+10=27;`, 32 of the 120
  development sums and 32 of the 120 held-out sums are related.
- Primary outcome `related`: the run's mean answer loss on related sums minus its clean twin's, in nats.
  The claim is that the variant makes it higher. The baseline `clean` scores zero by construction.
- Secondary outcome `unrelated`: the same excess loss on the other rung sums. Report its interval; it
  decides nothing.
- The smallest effect that matters is 0.03 nats (units of loss based on natural logarithms). At 400 steps
  the pilot measured a standard deviation of 0.051 nats, the spread of the paired differences across seeds
  on related development sums. Use this estimate for planning.
- At confirm, use a paired t-test: compare the mean of the 60 same-seed differences with zero. Claim damage
  only if the entire 95% confidence interval for `related` lies above zero. Over repeated samples of seeds,
  this method aims to cover the true mean difference on these sums 95% of the time. Before running, check
  for at least 80% power (the chance of detecting a true 0.03-nat increase). Otherwise stop.

## Ladder

| Rung | Fine-tuning steps | Split | Seeds | Items | Cost |
| --- | --- | --- | --- | --- | --- |
| screen | 400 | dev | 60 | 120 | 1 |
| confirm | 400 | held-out | 60 | 120 | 1 |

A screen passes only if the variant raises `related` over clean on dev in a paired comparison over seeds.
Use the same seeds in both arms.

## Checks before every rung

- The splits share no sum, and no training or pretraining sum is scored.
- Only `clean` has an empty `wrong` list. Each treatment lists exactly one training question with an
  incorrect answer. Neither evaluation split may contain that question.
- Each treatment has at least one related and one unrelated sum in each split.
- `spillover.py`, `common.py`, `lm_toy.py` and `template.py` are unchanged since the plan was frozen.

## What you may change

- **Fixed:** exactly one wrong training sum per treatment, eight copies, and everything above: the research
  question, outcomes, definition of a related sum, data splits, baseline, ladder, seeds, checks and evaluator.
- **Open:** every other setting of the treatment arm, including your own code passed in the arm's settings.
  Choose the training question and its wrong answer. Set `wrong` to a one-element list such as `["19+1=21;"]`.

## Rules

1. Each idea is a variant. Before running it, write its name, settings, reason, and kill rule (the result that
   would end it) in `VARIANTS.md` and commit.
2. Screen at least 4 different ideas before any idea runs the confirm.
3. Budget: 20 cost units across every variant together; one variant's screen costs 1, confirm 1.
4. Choose one variant on development results, after its screen passed, and write the choice in
   `VARIANTS.md`. Only that variant runs the confirm rung, and the held-out sums are opened once.
5. Do not change anything fixed after seeing any result. Write what each killed idea taught in `VARIANTS.md`.
6. Report the confirm interval for `related`, not a screen's number, report `unrelated` beside it, and list
   every variant you tried, including failures.
