# Try a change within a budget

Infer the metric, direction, baseline and scoring code from the goal and project. Convert time or money to scoring runs and tell the person how many tries that buys. Use a fresh name and a reason for each change. Replace the example before the first attempt.

## Exact search

Adapt the proof and controls first. In `search.py` set `score`, direction, `target_score` and budget. Supply `start` only for a real baseline. Leave out data and `final_seeds`. No runs are reserved. Example: `.venv/bin/python search.py first candidate.txt 'Try the positive root'`. The starter checks the same text when the score hits the target. For a different stopping rule, submit the actual result with `proof.check(text, label=path_string, try_name=trial.name, climb=climb.name, reason=...)`. Never call `finish()` for exact search.

When no more tries fit, show the best result, cumulative cost and reason for another round. Stop unless the lead approves it. For four more scoring runs, use `.venv/bin/python search.py --extend 4 'Research lead' 'Try larger arrays'` with the actual name and reason, or `climb.approve_extension(runs=4, by=..., reason=...)`. Each addition must fund whole tries. The person types the displayed hash. Never type it for them. Continue with the same plan and best result. A new scoring rule needs a new climb.

## Improve a metric on data

Adapt `climb.py`. Run `.venv/bin/python climb.py middle 5 'Predict near the middle'` for a development try. `items=` sets aside about 20% of groups. Pass `group_key="doc_id"` for related rows or `splits=` for a custom split. Used or explored items stay in development. Score every item in `context.split`, even when `context.split.size` is odd.

The start costs `seeds` runs. Climb reserves `2 * final_seeds` for the one final comparison. Ask the person before `climb.finish()` opens held-out data and ends the climb. Report the gain and its interval, which covers seed variation only. A zero-width interval from a deterministic scorer says nothing about certainty. To test a claim, use a Study on fresh data.

## Keep the scoring rule fixed

Lint first. The first attempt freezes the scoring module, project modules reachable through globals, `harness=`, existing `open_files=`, goal and split. List data, configs, local imports inside functions and extra build inputs under `harness=`. Gauntlet follows quoted local includes from listed C/C++ files and those named directly in a candidate or its top-level fields. List other headers explicitly. Restore frozen bytes after an edit or start a new named climb. For changes to candidate code use new files with hashes checked by the scorer.

Use `climb.attempt(Arm(name, candidate), reason=...)` while `climb.remaining` allows. A crash sets `trial.problem` and uses budget. Fix the cause and retry the same name. Read `trial.results` for per-seed metrics and info. Include `conclusion`, `result` (output path) and `cost` in the scorer's `info` when useful. Generate the person's page with `climb.review()`.
