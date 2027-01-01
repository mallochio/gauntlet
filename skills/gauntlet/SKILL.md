---
name: gauntlet
description: "Guides work with Gauntlet in any research field: checking exact witnesses and Lean proofs, testing statistical claims on held-out data, including fixed methods on fixed corpora, raising a metric with Climb, and recording check-ins. Use for mallochio/gauntlet, the older gepa.oa.study, or a Gauntlet proof, climb, study spec, spec sheet, or ablation plan. General research planning and idea generation belong to research-depth or curious-claims."
---

# Gauntlet

For a new research question, use `starting-research` if available to choose a starting point before writing the plan. Keep held-out items out of that search.

When resuming after compaction, read `Campaign(root).handoff(plan)` with the original `Study`, `Brief` or `Climb`. Pass multiple plans together, or omit them for proof and finding records. Restore missing evidence before resuming. Keep the registered question, limits and approvals; choose your own approach within them. On older pins without `handoff`, compare the campaign record with each run ledger and the pinned plan.

Before seeing results, write down what would settle the question. Ask the person only what the project cannot tell you. Pick one starter and read its guide in this skill:

- `proof` checks a specific witness or Lean proof. Read `proof.md`.
- `search` scores tries toward an exact result. Read `proof.md` and `climb.md`. A score never settles a proof. Only matching bytes link a submission to a saved output.
- `climb` improves a metric on data within a budget. Read `climb.md`.
- `study` tests whether one method beats another on fresh cases. For deterministic methods, use `covers="items"` to score each split once per method. Read `study.md`.
- `brief` lets researchers try competing ideas under one approved plan. Read `brief.md`.
- For exploration, findings, costs, case tracking or check-ins, read `records.md`. For statistical rules, approvals and reruns, read `reference.md`.

For an exhaustive claim, bind the cases and a separate coverage checker before starting. See `records.md`. For both exact and statistical claims, register both before either runs, then report the answers separately. See `examples/arrays.py` in the pinned clone.

## Set up the research project

Use the project's existing setup and pin if present. Never upgrade a registered campaign or approved brief. Before upgrading a draft, follow `docs/releases.md` in the clone.

For a new project, run this from its root, replacing `SKILL_DIR` with this skill's directory and `proof` with the chosen starter. Sync a uv-managed project first.

```sh
sh SKILL_DIR/scripts/setup.sh proof
```

This uses native Git, installs in `.venv` with uv or pip, prints and saves the full skill revision in `GAUNTLET_REV`, and copies editable files without running them. Keep the pin with the project and leave `.vendor/` and `.venv/` untracked. Omit the starter to reinstall only. For an existing pin stored elsewhere or a source skill without a generated header, set `GAUNTLET_REV` to the verified full commit first. Run with `.venv/bin/python` or `uv run --no-sync`.

**The person decides when to open held-out data and whether to extend an exact search.** Keep held-out data out of exploration. Gauntlet withholds it from evaluator inputs but does not sandbox code. Enforce actual spending externally.

To keep editing project files during a run, freeze the runner and inputs before registration with `python -m gauntlet.snapshot create frozen search.py check.py verifier.py` (adapt the file list). Use `python -m gauntlet.snapshot run frozen` followed by the script's arguments for every call. Keep outputs in `frozen/project/runs/`, referenced as `runs/` from the script. Pin the environment separately.
