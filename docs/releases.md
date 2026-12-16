# Upgrading a research project

Keep every project auditable. Make Gauntlet upgrades and spec changes as new commits on the project's
review branch: never rewrite its history and never push them straight to its main. Record the full
Gauntlet commit each spec uses next to the spec, and have the project's render entry point write that
commit into the top of every sheet and guide it renders, for example `Rendered with Gauntlet <full SHA>.`
Gauntlet does not print its own commit, because an installed package does not know it.

Keep the original pin for any approved brief or registered study. Never run two Gauntlet versions
against the same active campaign. A compatible hash alone does not certify identical decisions.

Before release, run `uv run pytest tests/core/test_release_compatibility.py tests/core/test_study_brief.py tests/core/test_study_rerun.py`.
The compatibility test captures hashes and exact sheet digests for seed-only, item-aware and brief
drafts on `77ff6fb`. These are representative contracts, not copies of private studies. Inspect any
change against the old version before replacing a fixture. Compare a completed synthetic ledger
on both versions: resuming must return the same verdict and leave the ledger byte-for-byte unchanged.

For each project below, ask its lead to run the project's render command and tests twice in the
same checkout, once at its previous pin and once at the candidate full SHA. Keep the interpreter,
module entry point, inputs and paths fixed. Compare `study.spec_hash()`, `brief.hash()` where
applicable, rendered sheets and generated guides **before** changing the study. Review dry-run
diagnostics separately. A stub must not be evaluated. Record the old and new pins, differences,
freeze status and test outcome in the project thread. Stop on unexpected drift; do not overwrite
frozen artifacts or start a campaign to check compatibility.

| Draft owner | Review before freezing |
| --- | --- |
| [RELEVER](https://ampcode.com/threads/T-01a27d0f-952e-74ad-b841-a39a6df535f6) | Query/event units and development ablations |
| [Weather](https://ampcode.com/threads/T-01a27d17-b270-7435-bf18-3e4e32206357) | Continuous paired item differences and temporal dependence |
| [Geo-wall](https://ampcode.com/threads/T-01a27b9c-255b-745a-80c5-3f0db49f298f) | Generated guides and split evidence |
| [Archaeology](https://ampcode.com/threads/T-01a27b9c-2e8b-713d-9cfb-f54992f39bd7) | Ranking units and generated ablation comparisons |
| [Video](https://ampcode.com/threads/T-01a27579-f1a6-7463-89ee-18c6539954c9) | Retention policy and limits of screening |

After main lands, publish the source skill with its exact source SHA in the generated header.
Send the full SHA and migration guidance to each lead and any other active consumers. Ask them to
reload the skill and relay it to workers. Track acknowledgments separately from notifications.
