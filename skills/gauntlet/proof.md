# Check an exact claim

For a witness, replace the example `proof` and `controls` in `check.py` and the checker in `verifier.py` before running. Keep every quantifier, bound and assumption. Review the checker independently of the search. Its `verify(target, candidate)` runs in isolation with only the standard library. Treat the candidate as data and return literal `True` only if every condition holds.

Choose a near miss and a known good example distinct from the submission. Save the actual submission as UTF-8 text. Run `.venv/bin/python check.py submission.txt` to register the target, check both controls, then check that file. Without a file it registers and tests only the controls. Run that before search. A changed checker or target needs a new proof name. A control mismatch calls the checker into question. Controls never count as submissions.

For file credit in an exact climb, have the scorer save a file under the campaign and return its campaign-relative path in `info["result"]`. Give concurrent runs distinct files. Pass `path.read_bytes().decode("utf-8")` to `proof.check` with `try_name=`. Gauntlet compares the full submission digest with the one saved when scoring. Old records without output digests still show what passed, but cannot establish a file match.

Keep the original bytes for replay. A label is descriptive, not a verified file link. `Campaign(proof.campaign).sheet()` distinguishes `witness_checked` from `lean_checked`. Rejection, timeout or an error leaves the claim open. Record partial progress as an unconfirmed finding. Check dated papers and submissions separately before claiming priority.

## Lean

Replace the Python verifier with `Lean(toolchain)` and submit a module proving `gauntlet_target`. Use `ProofOutcome.LEAN_CHECKED` for the positive control only if a proof is already known. For an open problem, test the toolchain on a separate known theorem. A checked helper does not settle the full target.

For Mathlib or project imports, use `Lean(toolchain, project=..., imports=(...))` with a prebuilt Lake project and raise `timeout`. Registration pins the lakefile, `lake-manifest.json`, prebuilt files and Lean sources. Prepare dependencies first (`lake exe cache get` and `lake build` for Mathlib). See the clone's `docs/reference.md` for comparator requirements. Without a Lake manifest for the required imports, use the project's pinned build and `#print axioms` and record the result as a finding.
