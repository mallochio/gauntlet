---
name: gauntlet
description: "Guides work with Gauntlet, Sid's executable experiment-spec framework: hill climbing a metric with Climb, recording check-ins, and using Study or Brief when someone needs to claim an idea truly works. Use when the user names Gauntlet or refers to mallochio/gauntlet or the older gepa.oa.study, or asks for a Gauntlet climb, study spec, spec sheet, or ablation plan. General research planning and idea generation belong to research-depth or curious-claims instead."
---

# Gauntlet

Gauntlet keeps a research question's budget and held-out data honest from Python code. `Climb` is the default way in. The person says what better means, points to the data, and sets a budget; the agent works out the rest, writes the code, records, and check-ins, and asks the person only what it cannot find out from the repository, in plain words. The person answers yes or no on one generated page and decides when to open held-out data.

`mallochio/gauntlet` on `main` is the current home; `gepa.oa.study` in `mallochio/gepa` is older history and is not where new specs go. The installable package is `gauntlet-ml` (bare `gauntlet` is taken on PyPI). The memory server may have recent Gauntlet decisions; recall `gauntlet` if available. Read `README.md`, `examples/README.md`, and `docs/reference.md` in the Gauntlet repo when a field or rule is unclear. Read `reference.md` in this skill when someone wants a `Study` or `Brief` to claim that an idea truly works.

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

Keep `.vendor/` untracked. Use `uv run --no-sync` after the local install. Make any upgrade or spec change a new commit on the project's review branch; never rewrite its history or push it straight to `main`.

## Start with Climb

The person supplies only the goal, the data, and the budget. Work out the metric and direction, scoring function, starting candidate, campaign path, and a plain `goal` sentence from the repository. Ask the person only what the repository cannot tell you, in plain words. Do not ask about seeds, margin, final seeds, or other internals unless the person raises them.

- Write `Climb(score=score, items=items, budget=budget, goal="...")`. Defaults are safe: name `"climb"`, metric `"score"`, direction `"higher"`, an empty starting candidate, and campaign `runs/<name>`. Pass `name`, `metric`, `direction`, `start`, `campaign`, or `harness=` when the repository or goal says so. `budget` counts scoring runs: if the person gives a budget in money or time, turn it into scoring runs yourself, and tell the person how many tries that buys after the final check is set aside.
- `items=` can be a list of plain values or rows. Check whether rows are related before relying on the default split: when several rows belong to one document or group, pass `group_key="doc_id"` (a dict field or item attribute), because without it related rows can land on both sides. Climb sets aside about 20% of groups as held-out deterministically and records the split and item hashes; groups with any item already used or explored in the campaign stay in development. Once started, it rebuilds the split from the record, refusing changed items and held-out items used or explored elsewhere. It raises `ValueError` saying why if it cannot split safely. Pass `splits=` only for a custom split.
- Run tries with `climb.attempt(Arm("name", candidate), reason="why it may help")` while `climb.remaining` is above zero. A try is kept when it beats the best so far. A crashed try returns with `problem` set, uses budget, and can be retried with the same name after fixing the cause.
- Before `climb.finish()`, ask the person whether to open the held-out data; it opens once and ends the climb. Report the `gain` and its interval, never the best development score. A kept change is not proof that the change works; for a claim that it does, read `reference.md` and use a `Study` on fresh held-out items.
- The first attempt freezes `score`, project modules it reaches through globals, `harness=` files, `open_files=` existing files, `goal` when set, and the split. An edit to a scoring module, `harness=` file, or `open_files=` file raises `SpecChangedError` naming it, even if the try declares the new hash. Restore it, put the new version in a new file, name that file and its SHA-256 in the candidate, and carry on in the same climb; `score` must check that hash. List data/config files and modules imported only inside `score` under `harness=`, because they are not found automatically. Only a climb that already accepted an in-place edit needs a new climb.
- `climb.review()` renders the person's page from the record: goal, what was tried, best result so far, whether it held up on unseen data, cost, and the one decision needed; hashes and internal terms are under Technical details. Never hand-write it. Add bounded agent commentary with `climb.checkin(author=..., bottom_line=..., what_changed=..., what_it_means=..., asks=(Ask(...),), records=(...))`; fields are limited to 600 characters, and a stale check-in is still shown with current facts above it. Record a finished job's dollars and duration with `Campaign(campaign).record_spend(job_id, dollars=..., seconds=..., source=..., path=...)`. The same job ID is counted once under the sidecar lock (identical repeats return the stored record; conflicting repeats raise). On Windows, serialize sidecar writes externally.
- For open-ended work, `Campaign(campaign).explored(items, by="...")` records items you looked at so they cannot become held-out data; `finding(text, evidence=...)` records unconfirmed notes. `campaign.sheet()` lists them.

## What Gauntlet does not enforce

- Held-out items are withheld from evaluator inputs, not sandboxed: same-process code can read files, globals, or frames. `serve_referee` and `Referee(url)` keep held-out items on another machine and release them once to one spec.
- Budget counts scoring runs or declared cost units, not measured dollars unless every counted run reports `info["cost"]`; enforce real spending externally. Core never calls Compute.
- A check-in is commentary, not evidence or approval. Approval is a speed bump, not authentication. A verdict is a decision under declared assumptions, not proof.

For `Study` and `Brief` details, approvals, held-out and rerun rules, and reviewing a draft without running it, read `reference.md` in this skill.
