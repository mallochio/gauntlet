# Keep the campaign auditable

Use `campaign = Campaign(path)` in the same campaign as the checks. Before exploring items, call `campaign.explored(items, by="error analysis")` so they cannot become held-out data. Record unscored probes with `campaign.probe(command, seconds=..., result=...)`.

Use `old = campaign.finding(text, evidence_file="best.txt")` for a file under the campaign directory. Correct with `campaign.finding(revision, corrects=old)`. Call `campaign.verify()` before relying on the bytes. Free text in `evidence=` stays unchecked. Findings remain unconfirmed.

For fixed cases, call `campaign.plan_cases(names)`. Record finished jobs with `campaign.record_spend(job_id, dollars=..., seconds=..., source=...)` in the default log, then `campaign.record_case(name, job_id=..., outcome=..., evidence_file=...)`. Use `completed`, `timed_out`, `failed`, `witness` or `needs_check` and a new job ID per retry. `campaign.sheet()` counts each case once and charges every attempt. Timeouts leave cases open. Check claimed witnesses separately.

For an exhaustive proof, register a distinct proof per case and a separate witness checker that derives the required cases and targets from the scope. Instead of the work-only plan, use `manifest = campaign.plan_cases(names, proofs={name: proof.name for name, proof in cases.items()}, coverage=scope.name)`. Run `scope.check(manifest)` on the returned JSON unchanged. For each case, attach the actual submission and check those exact bytes decoded as UTF-8 with its registered proof. Read `campaign.sheet()` for outstanding cases. Report completion only if `campaign.cases_complete` is true. A control or job label never proves a case.

Generate human review pages with `.review()`. Add commentary with `.checkin(author=..., bottom_line=..., what_changed=..., what_it_means=..., asks=(Ask(...),), records=(...))`. A check-in is neither evidence nor approval. See “Human review and check-ins” in `reference.md` for record identifiers and shared volumes.
