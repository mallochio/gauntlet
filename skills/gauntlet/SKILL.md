---
name: gauntlet
description: "Guides work with Gauntlet in any research field: checking exact witnesses and Lean proofs, testing statistical claims on held-out data, including fixed methods on fixed corpora, raising a metric with Climb, and recording check-ins. Use for mallochio/gauntlet, the older gepa.oa.study, or a Gauntlet proof, climb, study spec, spec sheet, or ablation plan. General research planning and idea generation belong to research-depth or curious-claims."
---

# Gauntlet

Choose the evidence from the question **before seeing results**. Write down what would settle each claim. Ask the person only what the project cannot tell you, in plain words.

- “Does this array cover every pattern?” Register a `Proof` with an independent, exhaustive witness checker. One missing pattern rejects that array. A search score can guide the next try.
- “Prove this theorem in Lean.” Register the exact proposition with `Lean` and check the full solution. A witness or a checked helper alone leaves the requested proof open.
- “Does this method succeed more often?” Use a `Study` on fresh held-out cases, or a `Brief` for competing ideas. Read `reference.md` for the statistical rules. Use `Climb` when the goal is just to raise a metric. The person decides when to open held-out data.
- “Does this rule date, match or classify more of these records?” in a field with fixed data and a deterministic method, such as epigraphy, linguistics or archaeology. Use a `Study` whose evaluator returns one score per independent unit (inscription, object, site) in `info["item_scores"]`, with `Claim(covers="seeds_and_items")` and `ladder(screen(1), confirm(1), seeds=2, items=n)`, as in `examples/spelling.py`. The two seeds only satisfy the runner and give identical scores; do not build a compute ladder, and expect the seed warnings.
- For a project with exact and statistical claims, freeze both plans first with `proof.register()` and `register_study(study, run_dir)` as in `examples/arrays.py`. Report each submission's exact outcome and the study's verdict and interval separately. Neither can rescue the other.

## Exact claims

Before search, call `proof = Proof(name=..., target=..., verifier=..., campaign=...)` and `proof.register()`. Preserve every quantifier, bound and assumption. Change the method freely. A different target or checker needs its own registration under a new name.

For a witness, review the single Python file at `verifier` against the full target. Its `verify(target, candidate)` must treat the submission as data and return literal `True` only when every condition holds. Run a known near miss and a valid control. For Lean, use `verifier=Lean(toolchain)` and submit a module proving `gauntlet_target`. For Mathlib or the project's own modules, use `Lean(toolchain, project=<prebuilt Lake project>, imports=(...))` and raise `timeout`; the project needs a `lake-manifest.json` and prebuilt dependencies (for Mathlib, after `lake exe cache get` and `lake build`). Registration pins the lakefile, manifest, prebuilt files and the project's Lean sources; changing any of them raises `SpecChangedError`. See `docs/reference.md` for the [Lake comparator](https://github.com/leanprover/lean4/blob/v4.35.0/src/lake/Lake/CLI/Help.lean#L403-L499) requirements.

Keep the submitted text for replay. Use `proof.check(text)` and `Campaign(path).sheet()` to distinguish `witness_checked` from `lean_checked`. A failed check, timeout or model opinion leaves the claim open. Record partial work as an unconfirmed `Campaign.finding`. For priority, check dated papers and submissions separately, link the closest claim and state the exact difference before ranking or claiming a first.

Use `proof.control(text, label="missing pair", expected=ProofOutcome.REJECTED)` for a known failure. For a known success expect `ProofOutcome.WITNESS_CHECKED` or `ProofOutcome.LEAN_CHECKED`. Compare the returned outcome to the expectation. Investigate any mismatch before trusting the checker. Controls never count as submissions.

For a scored search, register first, then use `Climb(proof=proof, target_score=0, direction="lower", score=count_gaps, budget=12)` instead of supplying data. No runs are reserved. Supply `start` only for a real baseline. Read `trial.results` for each seed's metrics and info. Save the best object and submit its text with `proof.check(text, label=path_string, try_name=trial.name, reason=...)`. Add `climb=climb.name` if names repeat. A score alone never settles the claim. Use `climb.review()` instead of `finish()`. At the limit, ask whether to stop, change method or fund another named climb.

## Research records

- Before either kind of climb, lint the scoring code and list extra inputs under `harness=`. Gauntlet follows local quoted includes from C/C++ files listed or named directly in a candidate or its top-level fields. List other headers, build inputs and data explicitly. Restore frozen bytes after a formatting edit or start a new named climb.
- Return `conclusion`, `result` (output path) and `cost` in the scorer's `info` when useful. The page shows these with scoring time. Record short unscored runs with `campaign.probe(command, seconds=..., result=...)`.
- Save `old = campaign.finding(text, evidence_file="best.txt")` for a file under the campaign directory. Use `campaign.finding(revision, corrects=old)` for a correction. Call `campaign.verify()` before relying on attached bytes. Free text in `evidence=` stays unchecked.
- For a fixed list of cases, call `campaign.plan_cases(names)`. Record each finished job with `campaign.record_spend` in the default log, then `campaign.record_case(name, job_id=..., outcome=..., evidence_file=...)`. Use `completed`, `timed_out`, `failed`, `witness` or `needs_check` and a new job ID for each retry. `campaign.sheet()` counts each case once and charges every attempt. Timeouts leave cases open. Check any claimed witness separately.

## When the statistics do not fit

A `Study` compares two methods by the mean of one score over independent held-out units nobody has scored or inspected. Say so plainly, rather than stretching a Study, when:

- the whole corpus has already been read, so nothing is left to hold out. Record findings with `Campaign.finding`, which stay unconfirmed, and test them on new material such as newly published texts or a later season;
- the evidence is a few hand-picked cases, or rows that are copies or parts of one object. Score each object or family as one unit; `study.check()` says how many units the claim needs;
- the claim is a reading, a date or attribution of one object, an estimate with no comparison, a ranking of one shared list, an equivalence, or a comparison of several methods at once;
- a Lean proof lives in a project with no Lake manifest, such as `unsolved-problems`, which builds with its own `LEAN_PATH`. `Lean` checks default imports, or a prebuilt Lake project with Mathlib or project modules through `project=` and `imports=`; Gauntlet does not build or download Mathlib, and importing all of Mathlib is slow and memory-heavy. For anything outside that, check with the project's own pinned build and `#print axioms`, and record the result as a finding with its evidence.

## Install from a pinned clone

`mallochio/gauntlet` on `main` is the current home; `gepa.oa.study` in `mallochio/gepa` is older history and is not where new specs go. The installable package is `gauntlet-ml` (bare `gauntlet` is taken on PyPI). The memory server may have recent Gauntlet decisions; recall `gauntlet` if available. Read `README.md`, `examples/README.md`, and `docs/reference.md` in the Gauntlet repo when a field or rule is unclear.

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

Keep `.vendor/` untracked. Use `uv run --no-sync` after the local install. Make any upgrade or spec change a new commit on the project's review branch; never rewrite its history or push it straight to `main`.

## Raising a metric with Climb

The person supplies only the goal, the data, and the budget. Work out the metric and direction, scoring function, starting candidate, campaign path, and a plain `goal` sentence from the repository. Ask the person only what the repository cannot tell you, in plain words. Do not ask about seeds, margin, final seeds, or other internals unless the person raises them.

- Write `Climb(score=score, items=items, budget=budget, goal="...")`. Defaults are safe: name `"climb"`, metric `"score"`, direction `"higher"`, an empty starting candidate, and campaign `runs/<name>`. Pass `name`, `metric`, `direction`, `start`, `campaign`, or `harness=` when the repository or goal says so. `budget` counts scoring runs: if the person gives a budget in money or time, turn it into scoring runs yourself, and tell the person how many tries that buys after the final check is set aside.
- `items=` can be a list of plain values or rows. Check whether rows are related before relying on the default split: when several rows belong to one document or group, pass `group_key="doc_id"` (a dict field or item attribute), because without it related rows can land on both sides. Climb sets aside about 20% of groups as held-out deterministically and records the split and item hashes; groups with any item already used or explored in the campaign stay in development. Once started, it rebuilds the split from the record, refusing changed items and held-out items used or explored elsewhere. It raises `ValueError` saying why if it cannot split safely. Pass `splits=` only for a custom split.
- Score the whole split on each run, even when its size is odd. Use `context.split.size` for the item count. Run tries with `climb.attempt(Arm("name", candidate), reason="why it may help")` while `climb.remaining` is above zero. A try is kept when it beats the best so far. A crashed try returns with `problem` set, uses budget, and can be retried with the same name after fixing the cause.
- Before `climb.finish()`, ask the person whether to open the held-out data; it opens once and ends the climb. Report the `gain` and its interval, never the best development score. With a deterministic `score`, every seed gives the same result, so the interval has no width and says nothing about certainty; the review warns about this. A kept change is not proof that the change works; for a claim that it does, read `reference.md` and use a `Study` on fresh held-out items.
- The first attempt freezes `score`, project modules it reaches through globals, `harness=` files, `open_files=` existing files, `goal` when set, and the split. An edit to a scoring module, `harness=` file, or `open_files=` file raises `SpecChangedError` naming it, even if the try declares the new hash. Restore it, put the new version in a new file, name that file and its SHA-256 in the candidate, and carry on in the same climb; `score` must check that hash. List data/config files and modules imported only inside `score` under `harness=`, because they are not found automatically. Only a climb that already accepted an in-place edit needs a new climb.
- `climb.review()` renders the person's page from the record: goal, what was tried, best result so far, whether it held up on unseen data, cost, and the one decision needed; hashes and internal terms are under Technical details. Never hand-write it. Add bounded agent commentary with `climb.checkin(author=..., bottom_line=..., what_changed=..., what_it_means=..., asks=(Ask(...),), records=(...))`; fields are limited to 600 characters, and a stale check-in is still shown with current facts above it. Record a finished job's dollars and duration with `Campaign(campaign).record_spend(job_id, dollars=..., seconds=..., source=..., path=...)`. The same job ID is counted once under the sidecar lock (identical repeats return the stored record; conflicting repeats raise). On Windows, serialize sidecar writes externally.
- For open-ended work, `Campaign(campaign).explored(items, by="...")` records items you looked at so they cannot become held-out data; `finding(text, evidence=...)` records unconfirmed notes. `campaign.sheet()` lists them.

## What Gauntlet does not enforce

- Held-out items are withheld from evaluator inputs, not sandboxed: same-process code can read files, globals, or frames. `serve_referee` and `Referee(url)` keep held-out items on another machine and release them once to one spec.
- Budget counts scoring runs or declared cost units, not measured dollars unless every counted run reports `info["cost"]`; enforce real spending externally. Core never calls Compute.
- A check-in is commentary, not evidence or approval. Approval is a speed bump, not authentication. A verdict is a decision under declared assumptions, not proof.

For `Study` and `Brief` details, approvals, held-out and rerun rules, and reviewing a draft without running it, read `reference.md` in this skill.
