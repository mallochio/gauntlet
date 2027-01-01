# gauntlet-ml

> **Experimental.** Gauntlet is a research prototype. Its API may change, and a statistical verdict is a decision
> under the assumptions you declare, not proof of a claim.

Gauntlet lets a human research lead write down, in Python, what a research question means and how
its answer will be judged, in any field where the answer comes from running code: training a model,
applying a fixed method to a corpus or catalogue, or checking a construction. Choose the evidence before
looking at results. A `Proof` checks a construction
or a Lean theorem against a fixed target. A `Study` tests an effect on fresh data. If the project asks
both questions, [register both and report separate answers](examples/README.md#one-array-and-a-success-rate).

In a `Brief`, researchers, whether people or coding agents, invent freely inside the lead's bounds.
The runner makes them try several ideas before going deep, and makes each idea state
in advance what result would kill it. It keeps the whole team inside one budget and lets one chosen
idea face the held-out data once. Every verdict goes into a tamper-evident ledger.

**The goal is sound autonomous research inside a human lead's bounds.** We want agents that explore
beyond the first idea they find, the way a good research team does, and that cannot quietly move the
goalposts. Writing a plan in Gauntlet should be easy, but being easier than a Markdown plan is not the
goal. **Whether agents actually do better research under Gauntlet than under a Markdown plan is
unproven**; see [what is unproven](#what-is-unproven-and-what-is-missing).

## Quickstart

Gauntlet's core needs only the Python standard library. From a clone:

```bash
git clone https://github.com/mallochio/gauntlet.git && cd gauntlet
uv sync
uv run python -m examples.quickstart          # dry run: the plan, simulated power, the checks
uv run python -m examples.quickstart --sheet  # the same study as a one-page Markdown spec sheet
uv run python -m examples.quickstart --run    # run it into runs/tiny-lift and print the verdict
```

The run takes about a second and ends like this:

```text
  screen: baseline 0.5637 -> treatment 0.6502; effect +0.0865 (95% CI +0.0740 to +0.0990); promote
  scale: baseline 0.5737 -> treatment 0.6602; effect +0.0865 (95% CI +0.0740 to +0.0990); promote
  confirm: baseline 0.5836 -> treatment 0.6701; effect +0.0865 (95% CI +0.0740 to +0.0990); confirm
Verdict: CONFIRMED
```

For fixed texts, run `uv run python -m examples.spelling --run`. For a construction and a separate
test of how often a generator finds one, run `uv run python -m examples.arrays`. The
[examples guide](examples/README.md) also shows how to fine-tune a tiny language model on a CPU.

**Starting a research project.** From the research project's root, run the [skill's setup script](skills/gauntlet/scripts/setup.sh)
with `proof`, `search`, `climb`, `study` or `brief` to copy an editable starter. For example, with a verified
Gauntlet checkout next door, use `GAUNTLET_REV=$(git -C ../gauntlet rev-parse HEAD) sh ../gauntlet/skills/gauntlet/scripts/setup.sh proof`.
Use a commit available on the remote. The script uses native Git and uv or pip, saves the commit in `GAUNTLET_REV`
and installs into `.venv`. Keep the pin, ignore `.vendor/` and `.venv/`, and follow the [starter guide](skills/gauntlet/SKILL.md).
Omit the starter to reinstall the recorded version. Keep registered work on its [original pin](docs/releases.md).

**Installing it as a library.** `gauntlet-ml` is not on PyPI yet, so `pip install gauntlet-ml` fails.
`pip install "gauntlet-ml @ git+https://github.com/mallochio/gauntlet"` works. uv's built-in git client
refuses this repository, which uses SHA-256 commit IDs, so with uv clone first and run
`uv pip install ./gauntlet`. Gauntlet calls any scoring code you can call from Python.

## Pick the smallest thing that fits

| You want to | Use |
| --- | --- |
| Check an exact witness or a Lean theorem | [`Proof`](docs/reference.md#proof-exact-checks). A failed attempt leaves the claim open. |
| Search for an object or proof within a budget | [`Climb` with a registered `Proof`](docs/reference.md#search-for-an-exact-result) |
| Reach the highest metric you can | [`Climb`](#a-climb-raise-a-metric-within-a-budget) |
| Look for something new in data | [`Campaign.explored` and `finding`](docs/reference.md#explore-findings-that-stay-unconfirmed) |
| Compare two methods on fresh data | [`Study`](#a-study-is-a-claim-its-checks-and-a-ladder-of-runs) |
| Test one question with several ideas or researchers | [`Brief`](#a-brief-the-lead-fixes-the-ends-researchers-invent-the-means) |

They can share a campaign directory, which refuses as held-out data any item that something in it already
opened, developed on, or explored. An approved brief's campaign takes only its variants.

## Which research fits

When training varies by seed, use a `Study` with repeated seeds as in the [template](examples/template.py).
For a fixed rule on a catalogue, use `Claim(covers="items", expected_item_sd=...)`. Score each split once per
method and return one score per independent unit in `info["item_scores"]`, as in [spelling.py](examples/spelling.py).
If you also need an exact check, [register both claims before either runs and report separate answers](examples/README.md#one-array-and-a-success-rate).

**The statistics need untouched, independent units.** A `Study` compares two methods by the mean of one
score, and its verdict speaks for units like the held-out ones. It does not fit:

- **A corpus you have already read in full.** Held-out data must be units nobody has scored or inspected,
  such as newly published inscriptions or a later excavation season. If none exist, record what you saw with
  `Campaign.finding`, which stays unconfirmed.
- **A handful of hand-picked cases.** Eight probe words cannot speak for other words. Score related rows as
  one unit, such as an artifact or a lemma family, and expect to need many units, often a hundred or more;
  `study.check()` says how many.
- **Claims that are not a difference between two methods.** A reading of one inscription, the date or
  attribution of one object, an estimate with no comparison, a ranking of one shared list, a test that two
  methods are equivalent, or a comparison of several methods at once. Argue these in the paper, with a
  separate prespecified analysis where one exists.

For Lean, `Proof` supports default imports or a prebuilt Lake project with a manifest. For custom
`LEAN_PATH` builds, [check externally and record a finding](docs/reference.md#proof-exact-checks).

## Resuming after a handoff

Keep the pinned code, inputs, evidence files and **entire campaign directory**, including each run's
`ledger.jsonl`. After a context reset, read the campaign directly. For example, after `python -m examples.arrays`:

```python
from examples.arrays import success_rate
from gauntlet import Campaign

print(Campaign("runs/arrays").handoff(success_rate()))
```

`handoff()` reads recorded claims without running or writing anything. Pass the original `Study`, `Brief`
or `Climb` objects for their exact question and limits. The records store hashes of some settings, so
the handoff asks for a matching plan rather than guessing. It grants no new permission. Keep using
`.sheet()` and `.review()` for detail. If a run is missing, restore it from backup before continuing.

## A climb: raise a metric within a budget

```python
from gauntlet import Arm, Climb

climb = Climb(
    name="tiny-lm", metric="loss", direction="lower", score=evaluate, splits=splits,
    start=Arm("start", {"lr": 0.1}), budget=120, campaign="runs/tiny-lm",
)
climb.attempt(Arm("cosine", {"lr": 0.1, "schedule": "cosine"}), reason="the loss still falls at the end")
climb.finish()        # scores the start and the winner on held-out data, once
print(climb.sheet())  # every try, its reason, its score, kept or not, and the held-out result
```

With a data split, each try is scored on development data and kept when it beats the best so far. The best development score
is too high, because it was picked for being high, so report only the held-out result. A kept change is not
evidence that the change works; test it with a `Study`. Run a small one that really trains with
`uv run python -m examples.climb --run`; [the reference](docs/reference.md#climb-raise-a-metric-within-a-budget)
has the rules.

For an exact goal, use `Climb(proof=proof, target_score=0, direction="lower", score=count_gaps, budget=12)`
after `proof.register()`. All 12 runs can go to the search. Even a score of zero needs `proof.check(text, try_name=...)`.
The review shows the submissions, checker controls, current findings and time per try. A miss leaves the claim open.

## A study is a claim, its checks, and a ladder of runs

This is the whole quickstart study. Your `score` function scores one arm, for one seed, at one rung's
compute, by training a model or by applying a fixed method to the rung's items. Gauntlet calls it and ships
no trainer.

```python
from gauntlet import Arm, Claim, Split, Splits, Study, run_study

study = Study(
    name="tiny-lift",
    hypothesis="A lift of 0.08 raises the score.",
    baseline=Arm("baseline", {"lift": 0.0}, change="no lift"),
    treatment=Arm("treatment", {"lift": 0.08}, change="adds 0.08 to every score"),
    evaluator=score,  # your training and scoring code
    splits=Splits(dev=Split("dev", tuple(range(120))), held_out=Split("held-out", tuple(range(120, 240)))),
    claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.04),
)
print(study.check())              # dry run: power, checks, a pilot; writes nothing
print(run_study(study, "runs/tiny-lift").summary)
```

- **`smallest_effect`** is the smallest improvement you would care about. `expected_seed_sd` is your
  guess at how much the treatment-minus-baseline difference varies from seed to seed. Together they
  size the study: the dry run reports its **power**, the chance it confirms an effect that large.
- **The ladder** runs cheap rungs on development data first and stops when the claim is hopeless.
  Only the last rung, the confirm rung, reads the held-out data, and it reads it once.
- **The verdict** comes from a 95% confidence interval for the mean per-seed difference, from a paired
  t-test. `CONFIRMED` means the whole interval sits on the better side of zero. With normal noise, a
  treatment that does nothing ends `CONFIRMED` about 2.5% of the time
  ([measured rates](examples/ERROR_RATES.md)).
- **`study.sheet()`** renders the study as one Markdown page. It comes from the object the runner
  enforces, so it cannot drift from the plan the way a hand-written spec can.

## A brief: the lead fixes the ends, researchers invent the means

A `Brief` shares one question between a research lead and several researchers. Here is the spacing
brief from [`examples/briefs/spacing.py`](examples/briefs/spacing.py), shortened. Its question is whether,
among facts a tiny language model learned equally well, spacing out their five exposures makes the
model lose a smaller share of what it learned.

```python
brief = Brief(
    study=build_study(),             # the lead's ends: claim, metric, data, held-out data, baseline, checks, ladder
    campaign="runs/briefs/spacing",  # every variant runs and is recorded here
    fixed={"exposures": 5},          # the one means the lead pins down; every other setting is open
    budget=40,                       # cost units for the whole team
    breadth=4,                       # four ideas screen before any idea gets more compute
    open="The evaluator reads `gap`, `schedule` and `exposure_lr`. The work is to match learning ...",
)
brief.approve(by="Ana")              # a person types part of the brief hash at a terminal; this freezes it

study = brief.variant(               # a researcher's idea
    Arm("expanding", {"gap": 64, "schedule": "expanding", "exposures": 5, "exposure_lr": 0.6}),
    reason="a lower exposure rate may bring spaced learning down to massed learning",
    kill_if="its learning is still more than 0.1 nats better than massed at the screen",
)
run_study(study)                     # dev rungs; holds at the scale rung until four ideas have screened
brief.learned(study, "expanding gaps still learned 0.3 nats better; exposure_lr 0.6 is too high")
brief.promote(study, by="researcher 3")   # after its last dev rung passed: the one idea that faces held-out data
print(brief.sheet())                 # the plan, every variant, its reason, kill rule, effect by rung, and notes
```

`brief.sheet()` is the full Markdown state for researchers and agents. `brief.review()` renders the
generated HTML page for a person from the same record, and `brief.checkin(...)` records bounded agent
commentary that the page shows even when stale; check-ins live in a separate `checkins.jsonl`.

| The human lead fixes | Researchers invent |
| --- | --- |
| The question, the metric and its guards, the smallest effect that matters | Each variant of the treatment arm, including their own code passed in its settings |
| The data, the held-out data, the baseline, the checks, the evaluator, the ladder | Why each idea might work, and what result would kill it |
| The few settings in `fixed`, the budget, the breadth | Which idea to promote, on development results |
| Approval: a draft brief runs nothing | What each killed idea taught, in `learned` notes |

**How each rule helps, and how far it goes.**

- **Breadth fights the single-idea basin.** No variant runs a scale rung until `breadth` differently
  named variants have screened. The runner counts names; it does not check that the ideas really differ.
- **Kill rules are written before the result.** `variant()` refuses an empty `kill_if`, and the sheet
  shows it beside the variant's results. It is free text: nothing evaluates it, so the researcher or
  lead must apply it. The metric's own guards, such as the spacing brief's learning guard, are enforced
  and end a variant `KILLED`.
- **Shared learning lives in the sheet.** `brief.sheet()` lists every variant with its reason, kill rule,
  effect at each development rung, verdict, and `learned` notes. Writing notes is optional, and the
  person or harness must give the next agent access to the record.
- **The budget covers the whole team.** Before work starts, the runner reserves the rung's declared
  cost up to its seed cap under the campaign lock. A competing variant gets `BriefHoldError` if the
  money is reserved, or `UNAFFORDABLE` if completed charges already leave too little. Resume an
  interrupted variant in its original directory to settle its reservation. A final gate replaces the
  reservation with its charge; a verdict ends any outstanding hold. If all counted runs report
  `info["cost"]`, the gate charges measured cost, which can exceed the estimate. Use an external
  spending limit for real bills. Run the same version on all workers sharing a campaign.
- **Evaluation is independent of the idea's author, up to a point.** Variants cannot change the lead's
  ends, only the promoted variant runs the confirm rung, and the campaign refuses a second held-out
  look. Before confirm, held-out items are withheld from the evaluator's inputs, but code in the same
  process can still find them on disk or in memory. `serve_referee` and `Referee(url)` keep the
  held-out items on another machine and release them once, to one spec. The researcher's scoring
  code still runs on the researcher's side.

## What Gauntlet leaves to the harness around it

Gauntlet runs no agents. Starting researchers, giving each one the sheet, forking or restarting them
with a fresh context, judging how good their inventions are, and deciding when to stop all belong to
a harness such as Amp or Claude Code, or to a person. So does checking that a cheap rung ranks ideas the
way the confirm rung does: the sheet shows each variant's effect at every dev rung for the lead to
compare, but no rule enforces it. Nothing checks who calls `promote`. The approval check asks for
an interactive terminal and part of the brief hash. It is a speed bump, not identity: a program that
controls a terminal could pass it.

## What is unproven and what is missing

**The agent comparison is still open.** The [calibration study](examples/calibration/RESULTS.md) trained
real models and stopped at the first screen. It did not test whether agents do sounder or broader research
under a Gauntlet brief than under a Markdown plan with the same information. The test is designed in
[`examples/briefs`](examples/briefs/README.md), with a Markdown twin of each brief, and has not run.
That test hands each researcher a frozen plan and lets it work alone. A win there would not show that
Gauntlet is the better way for a person to work interactively with an agent.

**What the repository does show:**

- **Planted mistakes** ([`examples/calibration`](examples/calibration/RESULTS.md)). Gauntlet stopped six of
  six mistakes planted in a study plan, before any training. A prose plan containing every safeguard
  stopped none on its own, and read more easily.
- **Scripted rule-breakers** ([`examples/hillclimb`](examples/hillclimb/RESULTS.md), rules committed before
  the code ran). Scripts that broke a rule through the runner were refused. For example, an edit to a
  hashed metric file was caught in 968 of 968 runs, and false claims fell from 47.6% to 0%. Scripts that
  went around the runner, such as editing an unhashed file, got through. Honest scripts lost about 5
  points of power to Gauntlet's extra stops. These are scripts in a simulated world, not agents.

**Known gaps:**

- Breadth counts variant names, kill rules are not evaluated, and `learned` notes are optional, as
  described above.
- A study compares two arms on one metric with a paired t-test, with one look at held-out data. There is
  no multi-arm design and no equivalence test.
- The three example briefs are drafts. Their claim numbers are guesses until a CPU pilot measures them.
- On Windows the folder and campaign locks are skipped, so run one process per campaign.
- A Lean `Proof` with Mathlib needs a prebuilt Lake project; Gauntlet does not build or download Mathlib,
  and a project with no Lake manifest is checked outside Gauntlet and recorded as an unconfirmed finding.
- [The guide's limits](examples/README.md#limits) and [the reference](docs/reference.md#known-limits) list the
  rest.

## Where the design comes from

These sources inspired specific choices. Most measured agents optimizing a score, or human research
institutions, not hypothesis tests run under Gauntlet. So they motivate the design but are not evidence
that it works.

| Choice in Gauntlet | Source and what it found |
| --- | --- |
| A spec in code that a human can own, with `why` and `change` in plain words | Omar Khattab, DSPy's author: software "cannot afford for its shortest self-contained description to be a transcript of your chat with Claude" ([post](https://x.com/lateinteraction/status/2127935245349442014)), and a human needs "a faithful and compact representation of the functionality" ([reply](https://x.com/lateinteraction/status/2127972256437379123)) |
| Checks that catch sloppy steps rather than assume sabotage | Khattab: agents are "still disappointingly unreliable at sustained goal-oriented work" in ML experiments ([post](https://x.com/lateinteraction/status/2126057001964704241)) |
| `breadth`: several ideas screen before any goes deep | Fork-and-Flush ([Cai et al. 2026](https://arxiv.org/html/2610.07447v1)): independent agent runs settle in different "idea basins" and plateau at different scores. Bespoke Labs ([How models explore ideas](https://bespokelabs.ai/blog/how-models-explore-ideas)): 47% of day-long runs never left their first idea, and a move to a new idea gained about nine times a refining step, mostly early |
| The sheet as written-down state, so a fresh agent can restart from it | Fork-and-Flush: restarting agents with a fresh chat beat a single run by 66% at equal compute. [Scaling Discovery Requires Forgetting](https://arxiv.org/abs/2610.20563) (Tan et al. 2026): agents anchor on their own past attempts, and periodic forgetting gained up to 39% over one agent |
| One held-out look, and dev rungs as cheap screens that never confirm | [DuoDiscover](https://arxiv.org/abs/2610.17184) (Agarwal et al. 2026): agents' cheap proxy scorers drifted (41% and 45% were invalidated), unchecked proxies did worse than none, and a gain counted only after a true evaluation confirmed it |
| Fix the ends and leave the means open | HHMI's "people, not projects" funding gave 96% more top-1%-cited papers than matched NIH scientists, and more flops ([Azoulay et al.](https://www.nber.org/reporter/2012number3/production-scientific-ideas)) |
| `kill_if`, written before the result | Registered reports, which fix the plan before results, reported 44% positive results against 96% in standard psychology papers ([Scheel et al. 2021](https://journals.sagepub.com/doi/10.1177/25152459211007467)) |
| A lead who approves an interviewed draft; orchestration left to the harness | Thariq on building with agents: "write a detailed spec, ask the model to interview you", and swarms help to "split off separate threads of work" more than to break down one task ([post](https://x.com/trq212/status/2132202069406994826), [follow-up](https://x.com/trq212/status/2132210603976782300)). One practitioner's opinion, without data |

## More

- For library development, install `uv` and `just`, then run `just setup` once per clone and `just check`
  for lint, types and the default tests on your Python version. GitHub also checks Python 3.10 through 3.15.
  Setup installs a local hook that rejects deleting or rewriting `main` and runs `just check` on a clean
  checkout of the outgoing commit before a direct push to `main`. Other branches skip it. GitHub merges,
  clones without the hook and `--no-verify` bypass it. Check CI before merging.
- [The guide](examples/README.md): write a study from the template, act on the dry run, read a verdict.
- [The reference](docs/reference.md): every field, check, and cause of every verdict.
- [Release checks](docs/releases.md): compare pinned drafts before upgrading a research project.
- [The briefs](examples/briefs/README.md): three draft briefs for agent researchers, each with a Markdown twin.

Gauntlet started as `gepa.oa.study` in a fork of [GEPA](https://github.com/gepa-ai/gepa) and keeps
that history. It copies no GEPA code.
