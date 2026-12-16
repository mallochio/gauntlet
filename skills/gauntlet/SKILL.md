---
name: gauntlet
description: "Guides work with Gauntlet, Sid's executable experiment-spec framework: installing it, writing a Study or Brief, rendering its spec sheet, freezing a brief, and handling held-out data and reruns. Use when asked for a research plan, study spec, spec sheet, experiment plan, or ablations, or whenever the user says gauntlet or refers to mallochio/gauntlet or the older gepa.oa.study."
---

# Gauntlet

Gauntlet turns one research claim into an executable Python spec. `mallochio/gauntlet` on `main` is the current home; `gepa.oa.study` in `mallochio/gepa` is older history and is not where new specs go. The installable package is `gauntlet-ml` (bare `gauntlet` is taken on PyPI). The memory server may have recent Gauntlet decisions; recall `gauntlet` if available. Read `README.md`, `examples/README.md`, and `docs/reference.md` in the Gauntlet repo when a field or rule is unclear.

## What Gauntlet is for

A `Study` names a falsifiable claim: two arms (baseline and treatment), one metric, a paired t-test at the confirm rung, preflight checks, and a ladder of increasingly expensive rungs. Only the last rung, confirm, reads held-out data, and it opens it once. A verdict (`CONFIRMED`, `REFUTED`, `INCONCLUSIVE`, `KILLED`, `UNPROMISING`, `UNAFFORDABLE`, `INADMISSIBLE`) goes into a hash-chained ledger.

A `Brief` shares one question between a research lead and researchers. The lead fixes the ends: question, claim, data and held-out data, baseline, checks, ladder, `fixed` settings, `budget`, and `breadth`. Researchers invent the means: each treatment variant has a `reason` and a `kill_if` written before it runs. The lead's study is the plan; researchers run variants in the brief's campaign.

The goal is sound autonomous research inside a human lead's bounds, including exploring beyond the first idea. It is not a better way to write a Markdown plan; the package is experimental, and a verdict is a decision under declared assumptions, not proof.

What Gauntlet does not enforce, so do not imply it does:

- `kill_if` is free text. Nothing evaluates it; the researcher or lead applies it.
- `breadth` counts distinct variant names, not whether the ideas differ.
- `budget` is declared cost units, not measured spend (unless every counted run returns a numeric `info["cost"]`).
- Approval is a speed bump, not authentication: `brief.approve` checks for a terminal and a typed hash prefix; a program that controls a terminal can pass it. Nothing checks who calls `brief.promote`.
- The evaluator input boundary is not a sandbox. Before confirm, held-out items are withheld from evaluator inputs, but same-process code can read files, globals, frames, or captured references. `serve_referee` and `Referee(url)` hold held-out items on another machine and release them once to one spec hash; the referee does not run the evaluator.
- One Study compares two arms on one metric with one held-out look. There is no multi-arm design, no equivalence test, and no scheduler, GPU provisioning, or retry. DSPy studies cannot be briefed yet.
- The confirm interval is an analytic paired t-test, not a bootstrap. `bootstrap_resamples` enters the spec hash but does not change the test; with `covers="seeds_and_items"` the interval counts seeds and item choice using Satterthwaite degrees of freedom, and the evaluator must return `info["item_scores"]` keyed by item id.

## Install from a pinned clone

`gauntlet-ml` is not on PyPI, so `pip install gauntlet-ml` fails. The repository uses SHA-256 Git objects, which uv's built-in git client refuses, so do not declare it as a uv git dependency or lock it with `uv lock`. Clone with native Git into `.vendor/`, check out a pinned full commit SHA from `main`, and install the local checkout with pip or `uv pip install`. Record the exact revision and bump it deliberately, never to a moving branch.

```bash copy
# Run `uv sync` first when the project uses a uv-managed .venv.
gauntlet_rev="<full 64-character commit SHA from mallochio/gauntlet main>"
if [ -d .vendor/gauntlet/.git ]; then
  git -C .vendor/gauntlet fetch --quiet origin
else
  mkdir -p .vendor
  git clone --quiet https://github.com/mallochio/gauntlet.git .vendor/gauntlet
fi
git -C .vendor/gauntlet checkout --quiet --detach "$gauntlet_rev"
uv pip install --quiet "./.vendor/gauntlet"   # or: pip install ./.vendor/gauntlet
git -C .vendor/gauntlet rev-parse HEAD
```

The working example is `mallochio/video-anonymization`'s `scripts/setup_gauntlet.sh` on `feat/gauntlet-integration` (pinned at `66578beb870d8adb7510527e259eb4771c8cf346ead07cf771968879723de2e1`, short `66578be`, as of 2026-12-16), which `.agents/setup` and a `just gauntlet` target call. Keep `.vendor/` untracked. `[dspy]` and `[gepa]` are optional extras and are not needed for non-DSPy work. `pip install "gauntlet-ml @ git+https://github.com/mallochio/gauntlet@<sha>"` also works with pip, but not with uv's git client.

## Write the spec and render the sheet

Write a plain Python `Study` (or a `Brief` wrapping one) in the repo. Copy the shape from Gauntlet's `examples/template.py` or `examples/briefs/spacing.py`; working repos are `mallochio/video-anonymization` (`studies/ri_2026_12_14_02.py`) and `mallochio/archaeo-category-audit` (`src/archaeo_audit/studies.py`, `briefs.py`, `render.py`).

A `Study` sets `name`, `hypothesis`, `baseline=Arm(...)`, `treatment=Arm(...)`, `evaluator(candidate, context)`, `splits=Splits(dev=Split(...), held_out=Split(...))`, `claim=Claim(...)`, a `ladder` of rungs (first screen, exactly one confirm, last), and `checks`. Use `why`, `population`, and each arm's `change` in plain words. Use `Split(name, items, cluster_key=...)` so the disjointness check and cluster utilities use the right unit; items are the evaluation unit (for example identities, not frames). The runner does not slice `split.items` for a rung's `examples`: the evaluator must honor `context.split` and `context.rung.examples`. For `covers="seeds_and_items"`, return `info["item_scores"]` mapping item id to score.

**The Python object is the source of truth.** Render the plan with `study.sheet()` or `brief.sheet()`, or a module CLI with `--sheet` (see `examples/briefs/common.py`). The sheet is generated from the object the runner enforces, so it cannot drift from the plan. Never edit a rendered sheet by hand: change the Python source and regenerate. When a repo commits sheets, keep a render entry point (for example `python -m archaeo_audit.render --out sheets` in `archaeo-category-audit`) and rerun it after every change. `study.check()` and `--check` are dry runs that write no ledger and open no held-out data; `study.check(pilot=False)` skips the pilot when the evaluator is expensive. `--sheet` writes nothing; `--campaign` and `--run-dir` register the spec, so a crashing evaluator records a crashed run and burns the spec hash in that directory.

**Make the plan very human readable.** A person should understand the work, ablations, and splits without opening the training code. Fill `why`, `hypothesis`, `population`, and each arm's `change`; for a brief, fill `open` to say what researchers may vary, what the work is, and what the comparison tells us. The rendered sheet prints Why, Hypothesis, Population, Arms, Claim, Data (both split names and sizes), Ladder (compute, split, seeds, items), Checks, Rules, and the spec hash. Gauntlet has no `ablations` field: an ablation is another treatment variant (with its own `reason` and `kill_if`), or an entry in a plain-language guide written alongside the official brief sheet. `archaeo-category-audit`'s guides show the pattern: the question, what happens to one object, planned groups and counts, what is compared and stays fixed, an ablations table (ablation, compared with, what changes, what stays fixed, what the comparison tells us), what would kill the idea, and what the code enforces versus what is manual. Keep the official brief sheet the rendered `brief.sheet()`, and regenerate any derived guide or sheet from code.

## Freeze and approval

A `Brief` is a draft until a person approves and freezes it at an interactive terminal:

```bash copy
uv run python -m studies.my_brief --sheet             # review; writes nothing
uv run python -m studies.my_brief --approve "Name"    # a person, at a terminal
```

`brief.approve(by=...)` prints the sheet, requires the first 8 characters of the brief hash, refuses without a terminal (`PermissionError`), and writes an `approved` record to `<campaign>/campaign.jsonl`. That record stores the brief hash (covering the study spec, fixed settings, budget, breadth, drafted_by, and `open`), ends, fixed settings, budget, breadth, drafter, and approver. Approval does not register a run or start compute. One brief per campaign: approving a changed brief in the same campaign directory is refused; use a new campaign directory. Before approving, stage real preflight inputs (for example a real split manifest, not placeholders), because approval freezes their fingerprints; run the free CPU pilot and `study.check()` first so claim numbers are not guesses (workflow convention, not enforced by Gauntlet). A draft runs nothing: `run_study(variant)` raises `BriefHoldError` until a person approves it.

For a plain `Study` there is no approval step. `register_study(study, run_dir)` writes the registration and spec hash without running a rung; `run_study` registers automatically before the first rung. A changed spec, even one seed, has a new hash: the same run directory raises `SpecChangedError`, and a campaign refuses it once its held-out items have been opened.

After approval, build variants with `brief.variant(Arm(...), reason=..., kill_if=...)` (both strings are required and hashed). A variant may change only the treatment arm's open settings; changing a fixed setting or any lead end is refused. Run with `run_study(variant)` and pass neither `run_dir` nor `campaign` so it uses the brief's campaign. Record what an idea taught with `brief.learned(study, note)`. Promote one variant with `brief.promote(study, by=...)` only after its last development rung passed; only the promoted variant can run confirm and open held-out data. `brief.sheet()` shows the plan, variants, reasons, kill rules, dev effects by rung, verdicts, notes, and promotion.

## Held-out data and reruns

- Every rung except confirm reads only the development split. The confirm rung records a `sealed_open` in the run ledger before reading the held-out split, and a second opening ends the study `INADMISSIBLE`. Reaching confirm opens held-out data whatever verdict follows (including a crash or `INADMISSIBLE` at confirm); a screen kill leaves it unopened.
- A campaign shares one held-out look across all its studies. Another run directory in the campaign that already opened the same held-out items, matched by content regardless of order or split name, ends the study `INADMISSIBLE` before it runs or opens them. A ledger cut back so it loses a recorded opening, held-out run, or verdict is refused. Resuming the same spec, rerunning it, and a fresh held-out split (even one reusing item ids) run. A new campaign directory does not know what another campaign saw: if results from an opened held-out set shaped a new question, confirm on fresh held-out items; changing one item counts as fresh. Outside a campaign, rerunning a finished study returns its stored verdict without checking any record.
- Rerunning the same spec and command resumes an interrupted run: completed runs are skipped and a finished study returns its stored verdict. A changed spec raises `SpecChangedError` in its run directory, or ends `INADMISSIBLE` in a campaign after held-out items were opened. An exception, missing metric, bad item scores, or wrong return type in the evaluator is recorded as a crashed run and `INADMISSIBLE`; a ledger with a crash refuses resume, so fix the cause and use a new run directory. A failed disk write leaves the last complete line and rerun resumes; a torn last line is dropped (campaign records note it). A bug in Gauntlet's deciding code raises `GauntletInternalError`, records no verdict, and the same command resumes without a second held-out look. One process per run directory or campaign (locks are skipped on Windows). Never edit a ledger by hand. After a failed or interrupted run, count openings with `Ledger.open(...).sealed_open_count()` because the summary can miss an opening if the evaluator crashed on the held-out split. `open_confirm_split` raises `ValueError` after a verdict or terminal gate.
- For briefs, the runner holds a variant before later rungs until `breadth` different names have screened, stops a rung that would exceed the campaign budget as `UNAFFORDABLE`, and holds confirm until one variant is promoted. `BriefHoldError` writes nothing; rerun the same command after the hold clears.

## Before calling a spec ready

- Run `study.check(pilot=False)` or `study.check()` and read the power line. Six seeds is a screen; the check names the seeds needed. `expected_seed_sd` is the SD of the paired treatment-minus-baseline difference across seeds, not the SD of either arm.
- `Claim(covers="seeds")` (default) covers only seed variation on the items run. For a claim about new items like these, set `covers="seeds_and_items"` and return `info["item_scores"]`; the item count may matter more than seeds.
- Launch studies with `python -m` consistently. Module context can enter the spec hash, so `python -m pkg.study` and a by-path launch can produce different hashes and refuse each other.
- `checks=` or `harness=` turns on core checks that hash imported project modules; data and config files are not hashed automatically, so list them under `harness=`. A changed hashed file, even a docstring, changes the spec hash.
- Do not run `--campaign` or `--run-dir` until the evaluator and real splits are ready; a crash registers the spec and makes that directory `INADMISSIBLE`.

Working examples: `mallochio/video-anonymization` (`feat/gauntlet-integration` has `scripts/setup_gauntlet.sh`, `studies/ri_2026_12_14_02.py`, and `docs/HANDOFF.md`) and `mallochio/archaeo-category-audit` (an Amp-hosted project whose `main` has `src/archaeo_audit/studies.py`, `briefs.py`, `render.py`, and `sheets/`).
