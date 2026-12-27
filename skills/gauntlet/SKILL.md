---
name: gauntlet
description: "Guides work with Gauntlet, Sid's executable experiment-spec framework: installing it, hill climbing a metric with Climb, recording open-ended exploration, writing a Study or Brief, rendering its spec sheet, freezing a brief, and handling held-out data and reruns. Use when the user names Gauntlet or refers to mallochio/gauntlet or the older gepa.oa.study, or explicitly asks for a Gauntlet climb, study spec, spec sheet, or ablation plan. General research planning and idea generation belong to research-depth or curious-claims instead."
---

# Gauntlet

Gauntlet keeps the plan, budget, and held-out data of a research question honest from Python code. `mallochio/gauntlet` on `main` is the current home; `gepa.oa.study` in `mallochio/gepa` is older history and is not where new specs go. The installable package is `gauntlet-ml` (bare `gauntlet` is taken on PyPI). The memory server may have recent Gauntlet decisions; recall `gauntlet` if available. Read `README.md`, `examples/README.md`, and `docs/reference.md` in the Gauntlet repo when a field or rule is unclear.

## What Gauntlet is for

Pick the smallest thing that fits: `Climb` to reach the highest metric, `Campaign.explored` and `finding` to look for something new in data, a `Study` to test one claim, and a `Brief` to test one question with several ideas or researchers.

A `Study` names a falsifiable claim: two arms (baseline and treatment), one metric, a paired t-test at the confirm rung, preflight checks, and a ladder of increasingly expensive rungs. Only the last rung, confirm, reads held-out data, and it opens it once. A verdict (`CONFIRMED`, `REFUTED`, `INCONCLUSIVE`, `KILLED`, `UNPROMISING`, `UNAFFORDABLE`, `INADMISSIBLE`) goes into a hash-chained ledger.

A `Brief` shares one question between a research lead and researchers. The lead fixes the ends: question, claim, data and held-out data, baseline, checks, ladder, `fixed` settings, `budget`, and `breadth`. Researchers invent the means: each treatment variant has a `reason` and a `kill_if` written before it runs. The lead's study is the plan; researchers run variants in the brief's campaign.

The goal is sound autonomous research inside a human lead's bounds, including exploring beyond the first idea. It is not a better way to write a Markdown plan; the package is experimental, and a verdict is a decision under declared assumptions, not proof.

What Gauntlet does not enforce, so do not imply it does:

- `kill_if` is free text. Nothing evaluates it; the researcher or lead applies it.
- `breadth` counts distinct variant names, not whether the ideas differ.
- `budget` is declared cost units, not measured spend (unless every counted run returns a numeric `info["cost"]`).
- Approval is a speed bump, not authentication: `brief.approve` checks for a terminal and a typed hash prefix; a program that controls a terminal can pass it. Nothing checks who calls `brief.promote`.
- The evaluator input boundary is not a sandbox. Before confirm, held-out items are withheld from evaluator inputs, but same-process code can read files, globals, frames, or captured references. `serve_referee` and `Referee(url)` hold held-out items on another machine and release them once to one spec hash; the referee does not run the evaluator. A failed fetch (unreachable, cut off, or unreadable) raises `RefereeError`, but the referee may already have counted the release: rerun the same spec, because a changed spec is refused and ends `INADMISSIBLE`.
- One Study compares two arms on one metric with one held-out look. There is no multi-arm design, no equivalence test, and no scheduler, GPU provisioning, or retry.
- The confirm interval is an analytic paired t-test, not a bootstrap. `bootstrap_resamples` enters the spec hash but does not change the test; with `covers="seeds_and_items"` the interval counts seeds and item choice using Satterthwaite degrees of freedom, and the evaluator must return `info["item_scores"]` keyed by item id.

## Install from a pinned clone

Keep an existing project's pin unless deliberately upgrading a draft. For a new pin, use the full source commit in this skill's generated header (in the source checkout, use `git rev-parse HEAD` on verified `main`). Record that literal SHA in the project. Never infer it from another project's example. Before changing a draft, compare its hashes, rendered sheets, guides and tests at both pins as in `docs/releases.md`. Keep approved briefs and registered runs on their original version. A new skill does not upgrade installed code.

`gauntlet-ml` is not on PyPI. The repository uses SHA-256 Git objects, which uv's built-in Git client refuses. Use native Git and install the local clone after syncing the project's environment.

Check `uv --version` before running the commands below; some orbs and machines do not ship `uv`. If it is missing, install it (`curl -LsSf https://astral.sh/uv/install.sh | sh`, then add `$HOME/.local/bin` to `PATH`) or use the `pip`/`python3` equivalents for the same steps.

```bash copy
# Run `uv sync` first when the project uses a uv-managed .venv.
gauntlet_rev="${GAUNTLET_REV:?set GAUNTLET_REV to the full pinned source commit}"
if [ -d .vendor/gauntlet/.git ]; then
  git -C .vendor/gauntlet fetch --quiet origin
else
  mkdir -p .vendor
  git clone --quiet https://github.com/mallochio/gauntlet.git .vendor/gauntlet
fi
git -C .vendor/gauntlet checkout --quiet --detach "$gauntlet_rev"
uv pip install --quiet --reinstall-package gauntlet-ml "./.vendor/gauntlet"
git -C .vendor/gauntlet rev-parse HEAD
```

Keep every project auditable: make an upgrade or spec change as a new commit on the project's review branch, never rewrite its history, and never push it straight to main. Record the full pin next to the spec, and have the render entry point write `Rendered with Gauntlet <full SHA>.` at the top of every sheet and guide, read from `git -C .vendor/gauntlet rev-parse HEAD`.

Keep `.vendor/` untracked. Use `uv run --no-sync` after the local install.

## Write the spec and render the sheet

Write a plain Python `Study` (or a `Brief` wrapping one) in the repo. Copy the shape from Gauntlet's `examples/template.py` or `examples/briefs/spacing.py`; working repos are `mallochio/video-anonymization` (`studies/ri_2026_12_14_02.py`) and `mallochio/archaeo-category-audit` (`src/archaeo_audit/studies.py`, `briefs.py`, `render.py`).

A `Study` sets `name`, `hypothesis`, `baseline=Arm(...)`, `treatment=Arm(...)`, `evaluator(candidate, context)`, `splits=Splits(dev=Split(...), held_out=Split(...))`, `claim=Claim(...)`, a `ladder` of rungs (first screen, exactly one confirm, last), and `checks`. Use `why`, `population`, and each arm's `change` in plain words. Use `Split(name, items, cluster_key=...)` so the disjointness check and cluster utilities use the right unit; items are the evaluation unit (for example identities, not frames). The runner does not slice `split.items` for a rung's `examples`: the evaluator must honor `context.split` and `context.rung.examples`. For `covers="seeds_and_items"`, return `info["item_scores"]` mapping item id to score.

**The Python object is the source of truth.** Render the plan with `study.sheet()` or `brief.sheet()`, or a module CLI with `--sheet` (see `examples/briefs/common.py`). The sheet is generated from the object the runner enforces, so it cannot drift from the plan. Never edit a rendered sheet by hand: change the Python source and regenerate. When a repo commits sheets, keep a render entry point (for example `python -m archaeo_audit.render --out sheets` in `archaeo-category-audit`) and rerun it after every change. `study.check()` and `--check` are dry runs that write no ledger and open no held-out data; `study.check(pilot=False)` skips the pilot when the evaluator is expensive. `--sheet` writes nothing; `--campaign` and `--run-dir` register the spec, so a crashing evaluator records a crashed run and burns the spec hash in that directory.

**Make the plan very human readable.** A person should understand the work, ablations, and splits without opening the training code. Fill `why`, `hypothesis`, `population`, and each arm's `change`; for a brief, fill `open` to say what researchers may vary, what the work is, and what the comparison tells us. The rendered sheet prints Why, Hypothesis, Population, Arms, Claim, Data (both split names and sizes), Ladder (compute, split, seeds, items), Checks, Rules, and the spec hash. Gauntlet has no `ablations` field: an ablation is another treatment variant (with its own `reason` and `kill_if`), or an entry in a plain-language guide written alongside the official brief sheet. `archaeo-category-audit`'s guides show the pattern: the question, what happens to one object, planned groups and counts, what is compared and stays fixed, an ablations table (ablation, compared with, what changes, what stays fixed, what the comparison tells us), what would kill the idea, and what the code enforces versus what is manual. Keep the official brief sheet the rendered `brief.sheet()`, and regenerate any derived guide or sheet from code.

## Review a draft without running it

- Generate the guide from the same `Brief` and `brief.study` as the sheet. Derive rows from the variant definitions and a project-owned comparison list, not copied numbers. Gauntlet has **no ablation field**. Test that regeneration matches both committed files and that changing an arm or split changes the corresponding row. Name the person responsible for applying each free-text `kill_if` before scaling or promoting. Only coded checks and guards stop work automatically.
- Label a split **planned** while counts, IDs or access are placeholders. Use **secured** only with evidence of an accessible, versioned manifest and verified separation; record the evidence without publishing held-out items. Neither label means approved. With a stub evaluator, render `.sheet()` only. `check(pilot=False)` still runs preflights that may call the evaluator. Mark the pilot, data and evaluator as outstanding, and never use a stub result to justify power or approval.
- For precision@10, freeze the candidate pool, relevance labels, tie-breaks, duplicate handling and short-list policy. Score each independent query as relevant hits in the first ten divided by ten, then average queries. Pair by query ID, not ranked slot. Aggregate dependent queries at the intended independent unit if that defines the claim. A single global top ten is one list, not ten independent items. Use a separate prespecified ranking analysis when the metric cannot be expressed as a mean of independent unit scores.
- For continuous metrics, estimate `expected_item_sd` on development data: take the paired difference for each item at each matched seed, average those differences over seeds per item, then take the sample SD across items in metric units. For example, improvements of 1, 3 and 5 points give 2 points. This pilot estimate includes residual seed noise. Check a plausible range and group correlated forecast starts into independent blocks when appropriate. The default 0.5 is a binary-score heuristic. Seed-only power conditions on these items; more seeds cannot eliminate uncertainty from a small item sample.
- With `covers="seeds_and_items"`, both arms at **every seed of every rung**, including screens, must return `EvaluationResult(..., info={"item_scores": {stable_id: score, ...}})` with identical IDs within that rung. The ledger retains those scores. For identity metrics, confirm retention permission first. If only aggregates are allowed, restrict a seed-only screen to those fixed identities and state that narrower scope. Each rung's `examples` must divide evenly by `seed_cap` (by `seeds` when unset). This does not authorize sharding IDs across seeds.
- For a single exploratory screen, use a Brief with a screen and required confirm rung, budget only the screen and never promote. A budget stop is not a negative scientific result. Keep any outside multi-arm analysis separate: specify its arms, unit, multiplicity control and fresh evaluation set in advance. Do not claim a Gauntlet confirmation for it.

## Freeze and approval

A `Brief` is a draft until a person approves and freezes it at an interactive terminal:

```bash copy
uv run python -m studies.my_brief --sheet             # review; writes nothing
uv run python -m studies.my_brief --approve "Name"    # a person, at a terminal
```

`brief.approve(by=...)` prints the sheet, requires the first 8 characters of the brief hash, refuses without a terminal (`PermissionError`), and writes an `approved` record to `<campaign>/campaign.jsonl`. That record stores the brief hash (covering the study spec, fixed settings, budget, breadth, drafted_by, and `open`), ends, fixed settings, budget, breadth, drafter, and approver. Approval does not register a run or start compute. One brief per campaign: approving a changed brief in the same campaign directory is refused; use a new campaign directory. Before approving, stage real preflight inputs (for example a real split manifest, not placeholders), because approval freezes their fingerprints; run the free CPU pilot and `study.check()` first so claim numbers are not guesses (workflow convention, not enforced by Gauntlet). A draft runs nothing: `run_study(variant)` raises `BriefHoldError` until a person approves it.

For a plain `Study` there is no approval step. `register_study(study, run_dir)` writes the registration and spec hash without running a rung; `run_study` registers automatically before the first rung. A changed spec, even one seed, has a new hash: the same run directory raises `SpecChangedError`, and a campaign refuses it once its held-out items have been opened.

`run_study(study, ..., workers=N)` calls the evaluator for up to N runs of one seed batch at once, in threads, for evaluators that wait on an API or a remote job. The default is 1, which calls it serially. The evaluator must then be thread-safe: no shared mutable state without a lock, and seed from `context.seed` in each call. The ledger, the verdict, and a crash's record are byte-identical to a serial run. `workers` is not in the spec hash, so resuming with a different value is fine. Confirm-rung calls start only after `sealed_open` is on disk. `run_study` still runs preflights serially. `study.check(workers=N)` runs the preflight checks of N rung and arm pairs and the pilot's paired calls in threads (checks must be thread-safe too) and prints the same report; the half-of-dev pilot call starts only after the paired calls work. `Climb(..., workers=N)` overlaps the seeds of one try and `finish`'s held-out runs, never two tries; the campaign record is byte-identical, `finish` starts held-out calls only after its opening is on disk, and `workers` is not frozen.

After approval, build variants with `brief.variant(Arm(...), reason=..., kill_if=...)` (both strings are required and hashed). A variant may change only the treatment arm's open settings; changing a fixed setting or any lead end is refused. Run with `run_study(variant)` and pass neither `run_dir` nor `campaign` so it uses the brief's campaign. Record what an idea taught with `brief.learned(study, note)`. Promote one variant with `brief.promote(study, by=...)` only after its last development rung passed; only the promoted variant can run confirm and open held-out data. `brief.sheet()` shows the plan, variants, reasons, kill rules, dev effects by rung, verdicts, development crashes (seed, error, and cost charged), notes, and promotion. A crash on a development rung records the crashed run, charges its declared share of the rung cost, writes no verdict, and raises `BriefHoldError`; rerun the same command to retry only the crashed run, with counted runs and earlier gates kept. A crash at the confirm rung ends the variant `INADMISSIBLE` and uses its one held-out look.

## Climb toward the best metric

Copy `examples/climb.py`. `Climb(...)` fixes the metric, data, start, and `budget`; the first `climb.attempt(Arm(...), reason=...)` freezes them, and a later change raises `SpecChangedError`.

- `budget` counts scoring runs. `2 * final_seeds` of them are held back for `finish`. Loop while `climb.remaining` is above zero, and use `climb.sheet()` to choose the next try.
- Keep the defaults of one seed and no margin when ideas are plentiful and runs are scarce. Raise `seeds` or `margin` when each idea is expensive to invent.
- A crashed try returns with `problem` set and uses budget. Fix the cause and attempt the same name again.
- The first attempt freezes `score`, the project modules it reaches through its globals, files listed under `harness=` (data or config files; a mapping pins their hashes), and `open_files` (files such as a training script that a try may change). An edit to a scoring module or `harness=` file raises `SpecChangedError` naming it, even if the try declares the new hash; an edit to an `open_files` file is accepted only when the try's candidate includes its new SHA-256, and is recorded with that try. List data/config files and modules imported only inside `score` under `harness=`, because they are not found automatically; absolute paths are refused. If a training and scoring module are the same file, an edit is refused and the message says they share it.
- `climb.finish()` opens the held-out data and ends the climb, so ask the person who owns the question before calling it. Report its `gain` and interval, never the best development score. The interval covers seeds, not the choice of held-out items.
- A kept change is not evidence that the change works. To claim that it does, run a `Study` on new held-out items in the same campaign.

## Explore new data

For open-ended work, call `Campaign(dir).explored(items, by="error analysis")` with every item you look at, in the same form a `Split` would hold them, before you read them. Record what you notice with `campaign.finding(text, evidence=...)`; `campaign.sheet()` lists findings as unconfirmed. Report a finding as unconfirmed until a `Study` in the same campaign confirms it on held-out items nothing there has used. Gauntlet cannot see data you read without recording it, so set the held-out items aside before exploring.

## Held-out data and reruns

- Every rung except confirm reads only the development split. The confirm rung records a `sealed_open` in the run ledger before reading the held-out split, and a second opening ends the study `INADMISSIBLE`. Reaching confirm opens held-out data whatever verdict follows (including a crash or `INADMISSIBLE` at confirm); a screen kill leaves it unopened.
- A campaign shares one held-out look across all its studies. If any held-out item was already opened by another run directory, run on as development data by another study, or passed to `campaign.explored`, the study ends `INADMISSIBLE` before it runs or opens them. Items match by content regardless of order or split name. A ledger cut back so it loses a recorded opening, held-out run, or verdict is refused. Resuming the same spec, rerunning it, and a held-out split whose items are all new (even one reusing item ids) run. A new campaign directory does not know what another campaign saw: if results from an opened held-out set shaped a new question, confirm on fresh held-out items. An item with edited content counts as new, so do not edit items to get past a refusal. Outside a campaign, rerunning a finished study returns its stored verdict without checking any record.
- Rerunning the same spec and command resumes an interrupted run: completed runs are skipped and a finished study returns its stored verdict. A changed spec raises `SpecChangedError` in its run directory, or ends `INADMISSIBLE` in a campaign after held-out items were opened. An exception, missing metric, bad item scores, or wrong return type in the evaluator is recorded as a crashed run. In a plain `Study`, or a `Brief` variant at the confirm rung, it ends `INADMISSIBLE` and a ledger with a crash refuses resume, so fix the cause and use a new run directory (and fresh held-out data after a confirm crash). In a `Brief` variant on a development rung, the crash is recorded and its cost charged, no verdict is written, and `run_study` raises `BriefHoldError`; rerun the same command to retry only the crashed run, keeping counted runs and earlier gates. A failed disk write leaves the last complete line and rerun resumes; a torn last line is dropped (campaign records note it). A development-rung run within 0.05 s of the ledger's last fsync waits for the next one, so a power cut can lose at most about 0.05 s of development runs, which rerun; every other record is forced to disk as it is written. A bug in Gauntlet's deciding code raises `GauntletInternalError`, records no verdict, and the same command resumes without a second held-out look. One process per run directory or campaign (locks are skipped on Windows). Never edit a ledger by hand. While a confirm rung runs, recording each held-out run checks only the last 4 KiB of `campaign.jsonl` already checked; an edit before them is caught by the full check before the confirm gate decides, so the study stops without a verdict. After a failed or interrupted run, count openings with `Ledger.open(...).sealed_open_count()` because the summary can miss an opening if the evaluator crashed on the held-out split. `open_confirm_split` raises `ValueError` after a verdict or terminal gate.
- A brief holds later rungs for `breadth` and confirm for promotion. Budgeted rungs reserve declared cost through the seed cap under the campaign lock. A temporary shortage raises `BriefHoldError`; finish or resume the reserving variant in its original directory and retry. Earlier work can already be recorded. A shortage after settled charges ends `UNAFFORDABLE`. A crashed development run in a Brief variant is charged its declared share of the rung cost (`rung.cost / (2 * rung.seeds)`) and recorded as a `charge`, so retrying costs budget. Reported costs can exceed estimates; enforce real spending externally. Use one version across all workers and only one process per campaign on Windows.

## Before calling a spec ready

- With real preflights, read the power and seed reuse lines in `study.check()`. `expected_seed_sd` is the SD of paired differences across seeds. Repeated seed IDs may repeat failures: six seeds across three rungs are still six distinct IDs. The chance of missing a rare failure is a sensitivity example, not a false-confirmation rate. Check seed persistence on development data before relying on independent-noise power estimates. `Ladder(fresh_confirm_seeds=True)` is an opt-in that runs confirm on new seed numbers; it changes the spec hash, so decide before approval and never add it to a registered study.
- `Claim(covers="seeds")` (default) covers only seed variation on the items run. For a claim about new items like these, set `covers="seeds_and_items"` and return `info["item_scores"]`; the item count may matter more than seeds.
- Launch studies with `python -m` consistently. Module context can enter the spec hash, so `python -m pkg.study` and a by-path launch can produce different hashes and refuse each other.
- `checks=` or `harness=` turns on core checks that hash imported project modules; data and config files are not hashed automatically, so list them under `harness=`. A changed hashed file, even a docstring, changes the spec hash.
- Do not run `--campaign` or `--run-dir` until the evaluator and real splits are ready; a crash registers the spec and, in a plain Study or at a Brief variant's confirm rung, makes that directory `INADMISSIBLE` (a Brief variant's development crash is recoverable).

Working examples: `mallochio/video-anonymization` (`feat/gauntlet-integration` has `scripts/setup_gauntlet.sh`, `studies/ri_2026_12_14_02.py`, and `docs/HANDOFF.md`) and `mallochio/archaeo-category-audit` (an Amp-hosted project whose `main` has `src/archaeo_audit/studies.py`, `briefs.py`, `render.py`, and `sheets/`).
