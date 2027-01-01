# Test one statistical claim

Adapt `plan.py` for two methods, one metric and independent, untouched held-out units. For a draft with a stub evaluator, run only `.venv/bin/python -m study`. With real inputs and evaluator, add `--check` to pilot on development data. Read `reference.md` before freezing or running. Use `--register runs/comparison` to freeze without running. After the person authorizes the held-out check, use `run_study(study, "runs/comparison")` with the same `from plan import study`.

For a fixed method on a fixed corpus, return one score per independent unit (object, site, document) in `info["item_scores"]`. Use `Claim(covers="seeds_and_items")` and `ladder(screen(1), confirm(1), seeds=2, items=n)` as in `examples/spelling.py`. Both seeds give identical scores. Expect seed warnings. Use `study.check()` to assess the sample size.

If the corpus is already explored, record unconfirmed findings and seek new material. A handful of selected cases, a single attribution, a ranking of one shared list, an estimate without a comparison, equivalence or several simultaneous comparisons need different evidence.
