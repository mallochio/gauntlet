# Gauntlet reference

!!! warning "Experimental"
    `gauntlet` is a research prototype. Its API may change without a deprecation period, and a
    statistical verdict is a decision under the assumptions you declare, not proof of a scientific claim.

A Study is an executable research spec. It names two arms, the claim they test, the data that may
score them, the checks that must pass, and a ladder of increasingly expensive runs. Gauntlet runs
the ladder, stops early when the claim is hopeless or the budget cannot answer it, and makes the
claim once on a held-out split that is opened once.

Start with the [Gauntlet guide](../examples/README.md) if you have not written
a Study before. This page is the reference for every field and message.

## Proof: exact checks

Choose the claim and verifier before search. `register()` freezes the exact target text, verifier and
timeout in `campaign.jsonl` under one name and returns the registration record's hash. Registering
the same plan again returns that hash. Changing the plan under that name raises `SpecChangedError`.
Use a new name for a new claim. `check` requires a registration and runs the verifier afresh each time.

```python
from gauntlet import Campaign, Proof, ProofOutcome

proof = Proof(name="pairs", target="CA(4;2,3,2)", verifier="examples/covering.py", campaign="runs/pairs")
proof.register()
outcome = proof.check("000\n011\n101\n110")
assert outcome is ProofOutcome.WITNESS_CHECKED
print(Campaign("runs/pairs").sheet())
```

**Witness.** Supply a trusted, deterministic, self-contained Python file. Review its `verify(target, candidate)`
against the full claim independently of the search code. Gauntlet runs a copy of the registered bytes with
`python -I -S` in a temporary directory, passing both strings as data. Only a literal `True` and a clean exit
accept. The record pins the source and runner hashes and Python version. This is not a sandbox. Gauntlet
trusts Python and the verifier, cannot tell if it ignores a condition, and does not pin external files it reads.

**Lean.** Use a trusted Linux toolchain directory containing `bin/lake` (tested with
[Lean 4.35.0](https://github.com/leanprover/lean4/releases/tag/v4.35.0)), with `bwrap` on `PATH` and working
user namespaces. `Lean(toolchain)` supports one proposition using the modules that ship with Lean (`Init`,
`Std` and `Lean`).

```python
import os
from gauntlet import Lean, Proof, ProofOutcome

proof = Proof(name="zero", target="∀ n : Nat, 0 + n = n", verifier=Lean(os.environ["GAUNTLET_LEAN"]),
              campaign="runs/zero")
proof.register()
outcome = proof.check("theorem gauntlet_target : ∀ n : Nat, 0 + n = n := Nat.zero_add")
assert outcome is ProofOutcome.LEAN_CHECKED
```

**Lean with Mathlib or a project's own modules.** Pass `project=` and `imports=`:

```python
proof = Proof(name="prime", target="Nat.Prime 5",
              verifier=Lean(os.environ["GAUNTLET_LEAN"], project="formal",
                            imports=("Mathlib.Data.Nat.Prime.Defs",)),
              campaign="runs/prime", timeout=300)
proof.register()
outcome = proof.check("import Mathlib.Data.Nat.Prime.Defs\n"
                      "theorem gauntlet_target : Nat.Prime 5 := by decide")
```

`project` is a Lake project directory with `lakefile.lean` or `lakefile.toml`, `lake-manifest.json`, its
prebuilt dependencies (for Mathlib, after `lake exe cache get` and `lake build`) and its own modules at paths
matching their names from the project root. `imports` are the modules the trusted target may use; a
submission may import others that the project or its packages provide. Gauntlet copies the project's source,
hardlinks the prebuilt packages into a read-only part of a temporary workspace, compiles the project modules
needed by either side, compiles the challenge and solution with `lean` inside bubblewrap, exports both with
`leanexport`, and compares the exports with Lake's comparator. Packages stay read-only to the submission,
so it cannot change the user's Mathlib or project files; the comparator compares the target statement's
whole dependency closure, checks the permitted axioms and replays the proof in the kernel. Registration
pins the project path, lakefile and manifest hashes, the content hash of the prebuilt `.olean` and `.lean`
files, the project's own `.lean` modules, `imports`, the toolchain and bubblewrap; changing any of them
raises `SpecChangedError`.

Gauntlet does not build Mathlib or download its cache, and plain `Lean(toolchain)` has no dependency on
Mathlib. The project must already be prebuilt, and the check needs enough memory and time: in a 4-CPU,
7 GB Linux orb with Mathlib 4.35.0 prebuilt at 7.2 GB, a check importing
`Mathlib.Data.Nat.Prime.Defs` took about 14 seconds, including about 7.5 seconds rehashing the prebuilt
files; importing all of `Mathlib` took over five minutes and more than 5 GB of memory. Staging hardlinks
the packages, so it copies no file contents and needs the project and packages on one filesystem for
hardlinks. `timeout` applies to each build, export and comparison step; raise it for Mathlib.

**What still does not fit.** `unsolved-problems` has no Lake project: its check script builds modules with
its own `LEAN_PATH` and a formal-conjectures checkout, so it is not supported by `project=`. A project whose
modules do not follow Lake's default source layout, or whose lakefile needs custom Lean options, may fail to
build. Check such proofs with the project's own pinned build and `#print axioms`, and record the result
with `Campaign.finding` and its evidence; the sheet shows it as unconfirmed.

Gauntlet puts the trusted proposition in `Challenge.lean` with a placeholder proof and the entire submission
in a separate `Solution.lean`. [Lake's comparator](https://github.com/leanprover/lean4/blob/v4.35.0/src/lake/Lake/CLI/Help.lean#L403-L499)
compares `gauntlet_target` with the challenge, checks the proof's dependencies against `propext`, `Quot.sound`
and `Classical.choice`, and replays it in the kernel. A helper alone, a weaker theorem or a proof depending
on `sorry` cannot pass. The registration pins the comparison settings, tool binaries, Lean shared libraries
and bubblewrap by content. Trust the target's translation, installed toolchain (including its standard library),
sandbox and host. This does not authenticate the installation or protect against someone replacing the record.
Run `uv run pytest tests/core/test_proof.py tests/core/test_lean_project.py -m extra` with
`GAUNTLET_LEAN` set, and `GAUNTLET_MATHLIB` pointing at a prebuilt Mathlib checkout for the Mathlib and
tampering tests.

**Evidence.** Each `proof_check` links the registration hash, SHA-256 of the UTF-8 submission and outcome.
For Lean it also records the comparator's rejection reason when there is one. Keep the text separately to replay it. `REJECTED`, `ERROR` and `TIMEOUT` (default limit 30 seconds) leave the
claim open. Missing tools or files can raise before a check starts. No outcome establishes priority. Check
earlier dated submissions and publications separately. A `finding` stays unconfirmed.

Use `proof.check(text, label="best.txt", try_name="repair", reason="check the final array")` to
identify a submission. All three keywords are optional. The try must have a score in this campaign;
add `climb="pairs"` if its name is ambiguous. The checker accepts the submitted text. A label is only
a note, and the cited try need not have produced that text. Reviews identify submissions by a prefix
of their SHA-256 and show the cited climb, even when another climb shares the claim.

For an exact climb, save a regular file under the campaign and return its relative path in
`info["result"]`, for example `"outputs/seed-0.txt"`. Use distinct paths for concurrent runs.
Gauntlet hashes the file when that seed returns. Only a full digest match with the cited try's
recorded output earns file credit. Submit `path.read_bytes().decode("utf-8")` to preserve line endings.
This compares the bytes at scoring time, not the present file. Pin a finding separately with
`evidence_file=` to detect later edits. Missing, outside or unreadable files get no credit.
Old checks keep their outcomes and hashes. Rendering them never infers a match from a label, a later
attachment or today's files, and requires no migration. Regenerate previously exported reviews.

Test the checker separately with `proof.control(text, label="one pair missing", expected=ProofOutcome.REJECTED)`.
For a known success, expect `ProofOutcome.WITNESS_CHECKED` or `ProofOutcome.LEAN_CHECKED` as appropriate.
The label fixes the input hash and expectation before the check runs. The method returns the actual outcome.
A mismatch flags the checker for review. Controls never count as submissions.

For [mixed questions](../examples/arrays.py), register the `Study` in its own run directory under the same
campaign before either check. Proofs never open the held-out split or write a statistical verdict. The
campaign treats target and submission strings as explored items. Register any underlying datasets you
inspect with `Campaign.explored` in their original item form. An approved brief admits only its own variants.

## The shape of a Study

```python
from gauntlet import Arm, Claim, RunContext, Split, Splits, Study

def train_and_score(candidate: dict[str, float], context: RunContext) -> dict[str, float]:
    del context
    return {"score": 0.5 + candidate["offset"]}

study = Study(
    name="my-study",
    hypothesis="The treatment improves the score.",
    baseline=Arm("baseline", {"offset": 0.0}),
    treatment=Arm("treatment", {"offset": 0.1}),
    evaluator=train_and_score,
    splits=Splits(
        dev=Split("dev", tuple(range(120))),
        held_out=Split("held-out", tuple(range(120, 240))),
    ),
    claim=Claim(metric="score", smallest_effect=0.05, expected_seed_sd=0.02),
)
print(study.check(pilot=False))
```

`Study` has thirteen fields. A Study that leaves `why` and `population` empty, and arms without `change`, has the same spec hash as before these fields existed, so older ledgers still resume.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | `str` | required | Name stored in the ledger and printed in the summary. Cannot be empty. |
| `hypothesis` | `str` | required | The claim in one sentence. Printed in the summary. Cannot be empty. |
| `baseline` | `Arm` | required | The reference arm. |
| `treatment` | `Arm` | required | The arm being tested. Its name must differ from the baseline's. |
| `evaluator` | callable | required | `(candidate, context) -> EvaluationResult` or `-> dict[str, float]`. It scores one arm, rung, and seed, training first if the method trains. |
| `splits` | `Splits` | required | The development split used by screens and the held-out split used by the confirm rung. |
| `claim` | `Claim` | `Claim()` | The metric, effect size, error rate, power, noise prior, and guards. |
| `ladder` | `Ladder` | `Ladder()` | The rungs, their compute scales and costs, the seed range, and the budget. |
| `preflight` | tuple of `PreflightCheck` | `()` | Checks that run before each rung. When empty, the split-disjointness check is added automatically. |
| `checks` | tuple of checks | `None` | Your own preflight checks. Passing it, even `checks=()`, turns on the core checks; `checks=()` also drops your own checks, such as a training-leak check: the split check and one hash check per harness file. Use it instead of `preflight`, not with it. |
| `harness` | list of paths, or a mapping of path to SHA-256 | `()` | Files to hash beside the ones Gauntlet finds, such as data files. A mapping pins each hash in the commit. Passing it also turns on the core checks. |
| `why` | `str` | `""` | Why the study exists, in your words. Printed by `study.check()` and in the summary, and hashed when set. |
| `population` | `str` | `""` | What the result speaks for, such as "a tiny character model learning addition". Printed and hashed like `why`. |

For two deterministic methods on fixed data, set `Claim(covers="items", expected_item_sd=...)`
and omit the ladder. Each arm scores the full development split once. If the screen and power
checks pass, each arm scores the full held-out split once. See
[`examples/spelling.py`](../examples/spelling.py) and [What the intervals cover](#what-the-intervals-cover).
Use a seeded study if training or sampling can change the result.

Construction rejects malformed plans: a budget that cannot reach the confirm rung, overlapping
development and held-out splits, malformed
rungs, and an `expected_seed_sd` too large for the confirm rung's seed count to pass the power check
the runner makes before that rung, so the study could only stop `UNAFFORDABLE`. The message names
the fix. Low power over the whole ladder is not a rejection: the six-seed default
ladder builds, and `study.check()` reports its simulated power, such as `about 25% power`, with the
seeds a confirmatory claim needs. A plan below its power target is an exploratory screen; you decide
whether to run it.

## `Arm`

An arm is a name, a candidate value, and optionally what it changes in words.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | `str` | required | The arm's name in the ledger, summary, and gate records. |
| `candidate` | `Any` | required | Whatever your evaluator expects. A dict of hyperparameters, a code string, a model object, or a path. The spec's canonical encoder serializes it, with `repr` as the fallback for unknown objects. |
| `change` | `str` | `""` | What this arm does, in words, such as `"loss on answer characters only"`. Printed by `study.check()` and in the summary, so a reader need not open the training code; hashed when set. |

The candidate is passed to the evaluator as `context.candidate`. The same candidate is used at every
rung and seed. Gauntlet does not mutate it.

## `Split` and `Splits`

A split is a frozen tuple of evaluation items plus the key that defines its clusters.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | `str` | required | Printed in the ledger and used in the split fingerprint. Cannot be empty. |
| `items` | `tuple[Any, ...]` | required | The evaluation items. Cannot be empty. |
| `cluster_key` | `str` or `None` | `None` | The attribute or mapping key that identifies an item's cluster, such as `"doc"` or `"id"`. Used by the core split-disjointness check and by the cluster bootstrap utilities. |

`Splits` has exactly two splits.

| Field | Type | Meaning |
| --- | --- | --- |
| `dev` | `Split` | Development data. Every non-confirm rung evaluates this split. |
| `held_out` | `Split` | Confirmation data. Only the confirm rung evaluates this split, and the ledger records its opening. |

`Splits.search` and `Splits.confirm` are read-only aliases for `dev` and `held_out`, kept for older
code. The two split names must differ. Construction also rejects overlapping items or cluster keys.

The runner does not slice `split.items`. If a rung says `examples=720`, the evaluator must use only
the first 720 items, or otherwise choose its own 720, and must do it consistently. The calibration
evaluator does `tuple(context.split.items)[: context.rung.examples]`.

## `Claim`

The claim holds the statistical design. Every field has a default, but a useful claim usually sets
`metric`, `smallest_effect`, and `expected_seed_sd`.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `metric` | `str` | `"score"` | The metric key the evaluator must return. The confirm test runs on this metric. |
| `direction` | `"higher"` or `"lower"` | `"higher"` | Which direction is better. For `"lower"`, the paired analysis is flipped so a positive effect still means the treatment is better. |
| `smallest_effect` | `float` | `0.1` | The smallest effect the study is designed to detect. It sets the required seed count and the first screen's futility bound. Must be positive. |
| `alpha` | `float` | `0.05` | The two-sided false-positive rate. The confirm interval has confidence `1 - alpha`. Because the confirm rule needs the lower bound above zero, its one-sided error rate is `alpha / 2`. |
| `target_power` | `float` | `0.8` | The chance of a positive lower bound when the true effect is `smallest_effect` and the seed SD is `expected_seed_sd`. Must be between `alpha` and 1. |
| `expected_seed_sd` | `float` | `0.05` | Your prior for the standard deviation of the paired seed-level difference. The power check and the constructor use it. Must be positive. |
| `sd_safety_margin` | `float` | `1.05` | A multiplier on the measured or declared SD before a power check, to leave room for noise in the SD estimate. Must be at least 1. |
| `guards` | tuple of `Guard` | `()` | Metrics that must not get worse by more than their allowance. A guard violation kills the study at any rung. |
| `test` | `str` | `"paired_t"` | The confirm test. Only `"paired_t"` is supported. |
| `bootstrap_resamples` | `int` | `200` | Part of the frozen spec and unused: the runner and the simulations use the paired t-test. Must be at least 2. |
| `skew_check` | `"block"` or `"warn"` | `"block"` | What to do when a few seeds differ sharply from the rest. `"block"` withholds `CONFIRMED` when a few seeds did much worse, and `REFUTED` when a few did much better; the verdict is then `INCONCLUSIVE`. `"warn"` keeps the t-test verdict and prints the warning in the summary. See [Skewed differences](#skewed-differences). |
| `covers` | `"seeds"`, `"seeds_and_items"` or `"items"` | `"seeds"` | `"seeds"` counts variation across seeds on the items that were run. `"seeds_and_items"` also counts the choice of evaluation items. `"items"` counts only the choice of independent units for deterministic methods. Both item modes require `info["item_scores"]`. See [What the intervals cover](#what-the-intervals-cover). |
| `expected_item_sd` | `float` or `None` | `None` | Expected standard deviation of the paired improvements across independent units. Required for `covers="items"`. For `covers="seeds_and_items"`, `study.check()` assumes `0.5` if unset, as for a 0-or-1 score where the treatment changes about a quarter of the answers. Must be positive when set. |

`expected_seed_sd` is the SD of the **paired difference** between the two arms at one seed, not the
SD of either arm's score. If you have a pilot with three seeds, compute the three differences, take
their sample standard deviation, and use that. If you only have a guess, state it and plan to learn
from the pilot in `study.check()`.

## `Guard`

A guard is a second metric that the treatment may not damage.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | `str` | required | The metric key. The evaluator must return it at every rung. |
| `max_drop` | `float` | required | The largest allowed worsening. Must be non-negative. |
| `direction` | `"higher"` or `"lower"` | `"higher"` | Which direction is better for the guard metric. |

The guard is checked on the mean paired change across seeds. For a higher-is-better guard, the
worsening is the negative change. For a lower-is-better guard, it is the positive change. A guard
violation kills the study even if the claim metric improved. A guard is also checked at the confirm
rung before the claim is made.

## `Ladder`

The ladder is the compute plan.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `rungs` | tuple of `Rung` | 6/6/6 | The ordered rungs. The first must be a screen, exactly one rung must be a confirm, and the confirm must be last. |
| `first_seed` | `int` | `0` | The first seed number. Every rung uses `range(first_seed, first_seed + seed_count)`. Must be non-negative. |
| `budget` | `float` or `None` | `None` | The total abstract compute allowed. `None` means no budget check. Must be non-negative. |
| `fresh_confirm_seeds` | `bool` | `False` | Run the confirm rung on new seed numbers, after every development seed, instead of rerunning them. A failure tied to a seed then cannot hide from the screens and the confirm rung at once. Opt-in; setting it changes the spec hash, and leaving it off keeps older hashes. See [the error rates](../examples/ERROR_RATES.md). |

The default ladder is:

```python
from gauntlet import Ladder, Rung

print(Ladder(
    rungs=(
        Rung("screen", 1.0, 120, 6, 1.0, "screen"),
        Rung("scale", 2.0, 120, 6, 2.0, "scale"),
        Rung("confirm", 4.0, 120, 6, 4.0, "confirm"),
    )
))
```

It costs 7 units if it runs to the end, and 1 if the first screen kills. It is a screen. See
[the error-rate page](../examples/ERROR_RATES.md#the-default-666-ladder-is-a-screen-not-a-confirmatory-design)
for the power numbers.

All rungs in a confirm-mode ladder must declare the same `seeds`. A rung may declare a larger
`seed_cap`, which lets the gate extend it when power is short. The confirm rung must have
`seed_cap == seeds`; it runs its full count.

### Named rungs

`ladder()` builds the same `Ladder` from named rungs, with the seed and item counts said once:

```python
from gauntlet import confirm, ladder, scale, screen

ladder(screen(1.0), scale(2.0), confirm(4.0), seeds=6, items=120)
```

This is the default ladder above, with the same spec hash. `screen`, `scale`, and `confirm` take the
rung's compute and optional `label`, `cost`, and `items`. A rung's label defaults to its role, so
two scale rungs need their own labels. Its cost defaults to its compute divided by the first
rung's. `ladder()` also takes `first_seed` and `budget`.
Compute and cost enter the spec hash exactly as written, so `screen(300)` and `screen(300.0)` give
different hashes; match the form of an existing `Ladder` to keep its run directory. Default costs
are not rounded: `screen(3), scale(5), confirm(8)` costs 1, 5/3, and 8/3, whose float sum is just
above `16/3`, so `budget=16/3` is refused. Leave room in the budget or pass round costs. `ladder()`
takes only named rungs; a ladder with a rung that needs `seed_cap` is written out as
`Ladder(rungs=(Rung(...), ...))`.

## `Rung`

A rung is one step of the ladder.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `label` | `str` | required | The rung's name. Must be unique in the ladder. |
| `scale` | `float` | required | The compute scale. Scales must not decrease along the ladder. |
| `examples` | `int` | required | How many evaluation items the rung expects. Must be at least 2 and divisible by the seed cap. It should not exceed the split size; `study.check()` flags that with `SHORT`, but the constructor cannot see the split. |
| `seeds` | `int` | required | The first batch of seed clusters. Must be at least 2 and no larger than `examples`. |
| `cost` | `float` | required | The declared compute cost of the first seed batch. Not money. Used by the dry run, the budget stop, and the gate when runs do not report a measured cost. If every counted run at the rung returns a numeric `info["cost"]`, the gate charges their sum instead. Must be non-negative. |
| `role` | `"screen"`, `"scale"`, or `"confirm"` | `"screen"` | The rung's job. The first rung must be a screen, and exactly one rung, the last, must be a confirm. |
| `seed_cap` | `int` or `None` | `None` | The largest number of seeds the gate may extend to. Defaults to `seeds`. Must be at least `seeds`, at most `examples`, and a divisor of `examples`. |

The full cost of a rung at its cap is `cost * seed_cap / seeds`. A rung that runs at its first batch
costs `cost`. The check's worst case uses the full cap; its best case assumes the first screen kills
after one batch.

`examples` describes the evaluation design. The runner does not enforce it. Your evaluator must.

## `RunContext`

Every evaluation and preflight check receives a `RunContext`.

| Field | Type | Meaning |
| --- | --- | --- |
| `rung` | `Rung` | The rung being run. Use `rung.scale` for compute and `rung.examples` for the intended item count. |
| `arm` | `Arm` | The arm being evaluated. `context.candidate` returns `arm.candidate`. |
| `seed` | `int` | The seed number. Preflight checks receive 0. |
| `split` | `Split` | The held-out split for confirm evaluations after it opens; the development split otherwise. |

This is an input boundary, not a sandbox: before confirm Gauntlet keeps held-out items out of evaluator inputs, but code in the same process can still read files, module globals, or inspect Python frames and objects.

Gauntlet no longer hands the full Study to evaluators or custom checks. Use `context.split`,
`context.rung`, or `context.arm`, or close over the specific values you need when you build the
evaluator or check. To check that the splits are disjoint, use `split_disjointness_check()`.

`context.candidate` is a convenience property. There is no context method that streams metrics
during a run in this version; return all metrics from the evaluator.

## `EvaluationResult`

An evaluator may return a plain metrics mapping or an `EvaluationResult`.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `metrics` | `dict[str, float]` | required | The claim metric and every guard metric must be present. Cannot be empty. |
| `info` | `dict[str, Any]` | `{}` | Free-form run detail, such as loss curves, wall time, or a candidate recipe. It is stored in the ledger. |

`info` is your own log except for scores required by the claim. Non-finite floats, at any depth, are stored as the strings `"nan"`, `"inf"`, or `"-inf"`. Any other value the ledger cannot write is stored as its `repr`. One value stored this way adds at most 100,000 characters: a `repr` that is longer, or that raises, is stored as a placeholder such as `"<Model: repr() is over 100,000 characters>"`. An integer with more than 4,300 digits and a container nested more than 100 deep are stored the same way. Strings, numbers, and lists the ledger can write are stored whole. With `covers="items"` or `covers="seeds_and_items"`, a non-finite item score crashes the run.

A returned mapping is converted to `EvaluationResult` with empty `info`. Everything that reads what
the evaluator returned, from the call to the exact line the ledger writes, runs inside one boundary.
Anything that fails there is a crashed run. A plain `Study`, and a `Brief` variant at the confirm rung,
end `INADMISSIBLE` before a gate decision. A `Brief` variant on a development rung instead records the
crash, charges its declared share of the rung's cost (`rung.cost / (2 * rung.seeds)`) as a `charge`
against the brief's budget, writes no verdict, and raises `BriefHoldError`; fix the cause and rerun the
same command to retry only the crashed run. Counted runs and earlier rung gates are kept, so recovery
cannot discard a result. A crash at the confirm rung stays `INADMISSIBLE` because the held-out split is
already open and a retry would be a second look. That covers an exception in the evaluator, a missing
claim or guard metric, and a metric or item score that is NaN, infinite, larger than 1e50 in size, or
not a number. The reason names the arm, rung, seed, and what failed. At rung confirm it also says that
the held-out data is now open, so this study's one look is used. If divergence should count as a result,
return a finite score, for example a capped loss. Raise `RunExcludedError("reason")` to record a
declared exclusion instead; an excluded run is recorded and ignored by the gate.

If the ledger file itself cannot be written, for example because the disk is full, `run_study` raises `OSError` saying so, and the file keeps its last complete record. Rerunning the same command resumes the study and writes the same ledger and verdict as a run that never failed; only the run whose record was lost is evaluated again. Every record is written as soon as it exists and forced to disk (fsynced) before the run goes on, with one exception. A development-rung run that finishes within 0.05 seconds of the ledger's last fsync is forced to disk with the next record that is, at the latest the rung's gate. So after a power cut or an operating system crash, at most about 0.05 seconds of development runs may be missing, and rerunning evaluates them again. An evaluator that takes longer than that has every run forced to disk. A held-out opening, a held-out run, a gate, a verdict, and every campaign record are never lost this way, and the ledger's bytes are the same either way.

If Gauntlet's own code fails while it decides from recorded runs, in a gate, a power or budget check, an interval, or the verdict, `run_study` raises `GauntletInternalError`, records nothing, and says whether the held-out data is open. This is a bug in Gauntlet, not in your code: upgrade Gauntlet and rerun the same command, which resumes the same ledger with the runs already recorded and does not open the held-out data again.

If every counted run at a rung returns `info["item_scores"]`, a mapping from each evaluation item's
id to its score, the summary adds an interval that also counts the choice of items:

```python
return EvaluationResult(
    metrics={"score": mean_score},
    info={"item_scores": {"q17": 1.0, "q18": 0.0, "q19": 1.0}},
)
```

Scores are matched across seeds and arms by item id, so the order does not matter. Use whatever id
your data already has, such as a question id or the row's index in the split; ids are compared as
strings. A plain list is not accepted, because matching by position silently mixes up items when
one run scores them in a different order. Every counted run at a rung must score the same ids.

With `Claim(covers="seeds_and_items")` that interval decides the verdict. A run with no
`item_scores`, with a list, or with ids that differ from the rung's first run is recorded as crashed
and the study ends `INADMISSIBLE`; the message names the run, shows example ids, and says what to
return. With the default `covers="seeds"`, the summary says why it printed no item interval. See
[What the intervals cover](#what-the-intervals-cover).

If every counted run at a rung returns a numeric `info["cost"]`, the gate charges their sum as the
rung's compute instead of the declared `Rung.cost`. Use this for measured model calls or GPU
seconds. Leave the key out or set it to `None`, not -1, when a run's cost was not measured; the rung
then falls back to the declared estimate. Any other value that is not a real number, or a number that
is negative, NaN, infinite, or larger than 1e50, is a crashed run, because the gate adds it to the
budget.

Metrics, guards, item scores, and `info["cost"]` may be any real number: a Python number, a NumPy
scalar, a zero-dimensional array or tensor, a `Decimal`, or a `Fraction`. Each is stored as a Python
number, so the ledger and the verdict do not depend on the type.

## How a run proceeds

1. **Register.** `run_study` opens `run_dir/ledger.jsonl`, verifies its hash chain, and writes the
   spec hash before any run. If the directory already has a different registration, `run_study`
   raises `SpecChangedError` and writes nothing.
2. **Resume or stop.** If a verdict already exists, it is returned without new runs. A recorded
   crash makes the study `INADMISSIBLE`, except that a `Brief` variant retries a crashed
   development-rung run when the same command is rerun.
3. **Prepare each rung.** Preflight checks run for each arm. Then the budget and power stops run.
   The confirm rung opens the sealed split once, recording the opening in the ledger.
4. **Run seeds.** The rung runs its first seed batch, both arms per seed. The gate reads the paired
   metric vector, computes the interval, checks guards, and decides to promote, extend, kill, stop
   as unaffordable, or stop as unpromising. An `extend` runs more seeds up to the cap, then gates
   again.
5. **Make the verdict.** The confirm rung applies its power check, then the paired t-test, then the
   skew check. The verdict and its summary are
   written to the ledger.

The ledger is append-only and hash-chained. Every `(arm, rung, seed)` run is recorded as `counted`,
`excluded`, or `crashed`. Resume skips counted and excluded runs. A ledger with a crash refuses resume
and ends `INADMISSIBLE`, except a `Brief` variant's development-rung crash, whose crashed run is
retried while the crashed record stays in the ledger and its cost is charged. The run directory is the
unit of resume. Use a new directory for a new registration.

### Parallel evaluator calls: `workers=`

`run_study`, `study.check()`, and `Climb` take `workers=`; the rules below hold for all three, and
[`Climb`](#climb-raise-a-metric-within-a-budget) and [`study.check()`](#studycheck-line-by-line) say which
calls overlap there. By default `run_study` calls the evaluator once at a time. `run_study(study, run_dir, workers=8)`, which
also works with `campaign=` and for a brief's variant, calls it for up to 8 runs of one seed batch at once,
in threads of the same process. Use it when the evaluator waits on something else, such as a model API or
a training job on another machine. Threads share one Python interpreter, so CPU-bound Python code in the
evaluator gains nothing.

- **The evaluator must be thread-safe.** Several calls run at the same time, so they must not share
  mutable state without a lock: a global counter, a shared model or client that is not thread-safe, a
  random generator shared across runs, or one output file. Seed from `context.seed` inside each call.
- **The ledger is the same.** Each run's record is written in the same order with the same bytes as with
  one worker, and the verdict is the same. `workers` is not part of the spec hash, so a study can be
  resumed with a different `workers`.
- **A crash ends the study as it would serially.** The record and `INADMISSIBLE` verdict (or, for a
  `Brief` variant's development crash, the recorded crash, charge, and `BriefHoldError`) are those of the
  first run, in serial order, that crashed. Calls already running finish and are not recorded, and calls
  not yet started are cancelled. At most `2 * workers` runs are started ahead of the last recorded one, so
  a crash or an interrupt wastes at most that many calls, and rerunning makes them again. At the confirm
  rung those are held-out calls, where one worker loses at most one, but they cost compute, not a second
  look: `sealed_open` still records one opening. After Ctrl-C, the process stops once the calls already
  running return.
- **Held-out rules do not change.** Only runs within one seed batch overlap. The confirm rung's calls
  start only after its `sealed_open` record is on disk, and the gates, extensions, and preflights between
  batches run as before. `run_study` still runs preflight checks one at a time.

### Campaigns: every try at one question

A campaign is one research question and the held-out items that answer it. Put every try at that question in one campaign, so those items get one look across all of them. Start a new campaign for a new question, or when you have new held-out items for the same question. If results from a held-out set you already opened shaped the new question, confirm it on fresh held-out data, because a second campaign folder does not know what the first one saw.

`run_study(study, campaign="runs/sft")` runs the study in `runs/sft/<first 12 characters of the spec
hash>` and keeps `runs/sft/campaign.jsonl`, a hash-chained record of each study, each refusal, and each
held-out opening with the hash of that study's `sealed_open` record. A `run_dir` under a directory
that holds a `campaign.jsonl`, and `open_confirm_split` there, join the campaign too. Before a study
runs, and again under the campaign's lock before its held-out split opens, the campaign ends it `INADMISSIBLE`
when:

- any of its held-out items was already used in the campaign: opened by another run directory, such as the
  same study rerun with a looser `alpha`; run on as development data by another study; or passed to
  `campaign.explored`. Items match by content, in any order and under any split name; or
- its ledger no longer holds an opening, a held-out run, or a verdict the campaign recorded, because it was
  cut back or deleted.

Resuming, rerunning the same spec, and a held-out split whose items are all new, even one that reuses item
ids, all run. The record stores a short hash of each item, never the item. A campaign begun with an older
version recorded only whole held-out splits, so partial overlap with that earlier work is not noticed.

A new campaign can continue an older one with `Campaign(new).continue_from(old)` before it runs anything.
It appends a `continued` link (the old campaign's path relative to the new one, and its record head) and
copies the old campaign's used item hashes, held-out openings, explored items, and findings, labelling
inherited runs with their origin campaign so a local run with the same name cannot match them. Opening a
continued campaign finishes a copy interrupted between the link and the copied entries. `old` may
itself continue another campaign: the whole chain is followed and verified. Continuing refuses a missing
or damaged old record, a head that is not the old record's current head, or a cycle; opening a continued
campaign later rechecks the chain, so a damaged, missing, or changed old record stops it too. Additions
made to the old campaign after linking are not inherited; start a new campaign to continue the updated
record. Approval is not copied: a changed brief needs its own approval in the new campaign.
An incomplete last line of `campaign.jsonl`, left by a crash mid-write, is dropped and noted in the
record. A run's own `ledger.jsonl` drops an incomplete last line the same way when it next opens, with no
note, so the run resumes from its last complete record and matches an uninterrupted run byte for byte. A
held-out run whose record was lost is evaluated again, and the held-out split still opens once. Any other
damage stops the run with an error, and nothing is written to the study. Damage done while a study runs
its confirm rung stops it before its verdict: recording each held-out run checks only the last 4 KiB of
`campaign.jsonl` that the process already checked and the lines after them, so damage there stops the next
held-out run, and the whole record is checked again before the confirm rung's gate decides. A run directory outside every
campaign is unchanged: the spec hash, the ledger, and resume are as before, and no other directory is
checked. A damaged `campaign.jsonl` stops a finished study too: rerunning it raises the same error with how
to repair the record, and the study's stored verdict is left as it is.

A run directory takes one process at a time, with or without a campaign. A second `run_study`,
`open_confirm_split`, or `register_study` on the same directory is refused at once, with an error that names the directory.
A campaign record is locked the same way, and a second process on it waits its turn. On Windows neither
lock is taken, so use one process per campaign, even when the processes would write to different run
directories, and one process per run directory outside a campaign.

### Explore: findings that stay unconfirmed

Open-ended work has no fixed metric or stopping rule, so Gauntlet does not run it. It records what was
looked at, so that a finding is not confirmed on the data that suggested it.

```python
from gauntlet import Campaign

campaign = Campaign("runs/long-prompts")
campaign.explored(items, by="error analysis")   # these items are now refused as held-out data
campaign.finding("errors cluster in long prompts", evidence="notebooks/errors.ipynb")
print(campaign.sheet())                         # findings, all unconfirmed, and what was explored
```

Pass `explored` the same objects a `Split` would hold. An id does not match a row that contains it, so
mixing the two forms hides an overlap. Check an exact claim with a `Proof`. To test a statistical finding,
run a `Study` in the same campaign on held-out items nothing there has used. `brief.sheet()` shows the same
notes when a brief's campaign has any. Gauntlet cannot see data read outside it, so an exploration nobody
records is not refused.

`campaign.probe("search --short", seconds=8, result="two gaps")` records an unscored test without running
the command or spending a try. Findings, probes and `brief.learned` notes carry UTC timestamps.
Save `old = campaign.finding(text)` and use `campaign.finding(revision, corrects=old)` to replace the
current version on reports. The original stays in the ledger. A correction returns its own hash.

Use `evidence_file="best.txt"` instead of the free-text `evidence=` to pin a regular file under the
campaign directory. `campaign.verify()` checks its SHA-256, including superseded notes and files in the
original directories of continued campaigns. Missing or changed bytes fail verification. This checks
the bytes, not the claim. Free-text references remain unchecked.

`campaign.handoff(*plans)` returns Markdown without creating or repairing files. Supply the original
studies, climbs and at most one brief. Proof targets and current findings come from the record itself.
The handoff and `campaign.verify()` check each local run the campaign recorded against its registration,
held-out openings, confirmation runs and verdicts. A missing or replaced ledger yields recovery advice
in the handoff and a `LedgerIntegrityError` from `verify()`. Check for active writers before restoring.
These checks cannot detect a consistent rollback of every file, an unrecorded development tail or a
registration that never joined the campaign. Keep a separate backup. A handoff is not an approval.

For a fixed set of cases, call `campaign.plan_cases(["base", "step"])` before recording attempts.
After `campaign.record_spend("job-1", dollars=0, seconds=15, source="timer")` in the default log, call
`campaign.record_case("base", job_id="job-1", outcome="timed_out", evidence_file="job-1.log")`.
Evidence is optional. Outcomes are `completed`, `timed_out`, `failed`, `witness` and `needs_check`.
Use a fresh job ID for each retry. `campaign.sheet()` counts the last outcome per case and shows all
linked attempts and costs. A timeout leaves the case open. No case label substitutes for a check.
The ordered plan is frozen within this campaign. A continuation can choose a new plan.

To check an exhaustive claim, register a distinct `Proof` for each case and a separate witness
checker for the scope in the same campaign. The scope checker must independently derive the full
list of cases and targets from its registered claim. For example:

```python
manifest = campaign.plan_cases(
    ["base", "step"], proofs={"base": base.name, "step": step.name}, coverage=scope.name
)
scope.check(manifest)
```

Pass the returned JSON array of `case` and `target` pairs unchanged. Attach the submission to each
case with `record_case` and check its exact bytes as UTF-8 text with that case's proof. Only checks
after the plan count. `campaign.cases_complete` requires acceptance of both the manifest and every
latest case's unchanged evidence. A timeout, failed attempt or mismatched control leaves the claim
open. `campaign.sheet()` lists outstanding cases separately from coverage. A work-only plan never
establishes coverage. Gauntlet cannot tell whether your scope checker models the right claim.

### Register without running

`register_study(study, run_dir)` writes the registration and returns the spec hash without running a
rung. Use it to freeze a spec before a long run, or to share the hash with a collaborator.

```python
from gauntlet import register_study

print(register_study(study, "runs/my-study-registration"))
```

It refuses a directory that already has events but no registration, and it refuses a different spec
hash. Running the same Study in the same directory later resumes from that registration.

## `StudyResult`

`run_study` returns a `StudyResult`. The verdict record stores the same summary.

| Field | Type | Meaning |
| --- | --- | --- |
| `verdict` | `Verdict` | The terminal verdict. |
| `reason` | `str` | The gate's reason, such as the interval line that killed the study. |
| `ledger_path` | `Path` | The `ledger.jsonl` that holds the record. |
| `summary` | `str` | The printed summary. It is also stored in the ledger's verdict record. |

## `study.sheet()`

`study.sheet()` returns the Study as a Markdown spec sheet: the name, `why`, `hypothesis`,
`population`, both arms (each arm's `change`, or its candidate when `change` is empty), the claim
with its guards, both splits, one table row per rung with its compute, split, seeds, and items, the
name of every preflight check, the rules the runner enforces, and the spec hash. It runs nothing and
writes nothing. Hand it to a reviewer, or to a coding agent in place of a hand-written Markdown
spec; the rules it lists are the ones `run_study` enforces.

## `study.review()`, `brief.review()`, `climb.review()`, and check-ins

`study.sheet()`, `brief.sheet()`, and `climb.sheet()` are the full agent-facing Markdown views.
`study.review()`, `brief.review()`, and `climb.review()` return a self-contained HTML page for a
person: a generated bottom line, the task, what was done, what you need to understand, the latest
agent check-in, next steps, boundaries, and technical details. It runs nothing and writes nothing. It
is a deterministic projection of the spec, the campaign record (`campaign.jsonl`), every variant or
study ledger, and the latest `CheckIn`; it reads real variants, rungs, verdicts, crashes, held-out
openings, and cost units. Recorded job dollars and duration come from `Campaign.record_spend` and are
shown with their sources, separate from cost units; otherwise the page says they are not recorded.
Pass `previous=` for a semantic diff of two drafts, `check_result=` for a dry-run report, and
`campaign=` or `run_dir=` for a plain Study. A Climb page shows current findings, probes, checks and
time per try. For an [exact search](#search-for-an-exact-result), it asks about the checker or search
budget. With data splits, the page is written for a person who has never used
Gauntlet: the goal, the one decision needed directly under the bottom line, what was tried, the best
result so far on practice data, whether it held up on unseen data, and the cost, with hashes and
internal settings under Technical details. It says the best practice score looks better than it really
is, and that the result on unseen data is the best evidence here but a kept change is not proof.

A `CheckIn` is bounded agent-written commentary tied to one exact spec and a snapshot of every ledger
in the campaign. It is stored apart from `campaign.jsonl`, in `checkins.jsonl` next to the campaign by
default, or at `path=` (for example in the project's Git repository when the campaign lives on a
shared volume). Writing one takes no campaign lock and leaves the campaign's hash chain untouched;
the sidecar file is itself hash-chained. `brief.checkin(...)`, `study.checkin(...)`, and
`climb.checkin(...)` append one and return it; `brief.checkins()`, `study.checkins()`, and
`climb.checkins()` read them oldest first. `CheckIn` and `Ask` are exported from `gauntlet`.

Fields: `author`, `at` (UTC time, filled when empty), `spec_hash`, `ledgers` (the snapshot),
`bottom_line`, `what_changed`, `what_it_means`, `asks`, and `records`. Each field is limited to 600
characters. Each ask is an `Ask(question, options=..., blocks=...)` with at least one option and what
the answer blocks. `records` lists the supporting ledger record ids, written as a path relative to the
campaign and a sequence number, such as `campaign.jsonl#3` or `<run>/ledger.jsonl#12`. There are no
separate `risks` or `recommendation` fields; put them in the narrative fields or asks.

A check-in is shown even when it is stale. Staleness covers `campaign.jsonl` and every variant or
study ledger in the campaign: the page says "written before the last N records" and puts the current
generated facts above the agent's commentary, labelled as the agent's claim. Regenerate the check-in
when it is stale. The commentary is not enforced: nothing checks that its text matches the ledger,
and an ask is a record for a person, not a permission check. `expected_head=` on `checkin(...)` makes
an append refuse when `checkins.jsonl` moved past the head the writer expected; with no expected head
the call uses the head it read before building the check-in. Use one writer per campaign.

`Campaign.record_spend(job_id, dollars=..., seconds=..., source=..., path=None)` records a finished
job's cost and duration once by job ID in the same sidecar file as check-ins (`checkins.jsonl` by
default, or `path=`). Repeating the same job ID with the same values returns the stored record without
appending; different values raise `ValueError`. The lookup and append share the sidecar's exclusive
file lock, so concurrent submissions to the same sidecar are deduplicated on filesystems that honor
that lock. On Windows, serialize sidecar writes externally. `source` is required and labels where the
numbers came from. The page shows "Recorded cost" and "Recorded duration" with their sources, separate
from Gauntlet's cost units; core never imports or calls Compute. When the campaign lives on a shared volume
such as `/data`, pass a `path=` in the project repository so recording a cost needs no job there.

## `Brief`: a lead's frozen plan and researchers' variants

`Brief(study, campaign, fixed={}, budget=None, breadth=1, drafted_by="", open="")` is one question
split between a research lead, who sets the bar, and researchers, who do the work. `study` is the
lead's plan. Its claim, splits, baseline, checks, ladder, and evaluator are the ends no researcher may
change. `fixed` names treatment settings that stay fixed too. `budget` is in the ladder's cost units
and covers every variant in the campaign together. `breadth` is how many different ideas must screen
before any idea runs a later rung. `open` says in words what the open settings do.

- `brief.approve(by=name)` approves and freezes the brief. It prints the sheet and asks the person
  to type the start of the brief hash at an interactive terminal; without a terminal it refuses, so
  an agent cannot approve. The campaign records who drafted and who approved. A campaign holds one
  brief; approve a changed brief in a new campaign directory.
- `brief.variant(arm, reason=..., kill_if=...)` returns a `Study` of one idea: the lead's study with
  this treatment. Both strings are required and enter the spec hash. A variant that changes a fixed
  setting or any end raises `ValueError` when it is built.
- `run_study(variant)` runs in the brief's campaign. The runner refuses an unapproved brief, a study
  without a variant in a brief's campaign, and changed ends. It raises `BriefHoldError` and writes
  nothing when a variant must wait: before `breadth` ideas have screened, and at the confirm rung
  until a variant is promoted. Rerun the same command once the wait is over. A crashed run on a
  development rung also raises `BriefHoldError`, but keeps the crashed record and charges its cost;
  rerun the same command to retry only the crashed run, with counted runs and earlier rung gates kept.
  Each development run may be retried twice (three crashed records): after that the next crash records
  and charges the run and ends the variant `INADMISSIBLE` with a retry-limit reason. A crash at the
  confirm rung ends the variant `INADMISSIBLE` and uses its one held-out look. A rung that would take
  the campaign over its budget ends the variant `UNAFFORDABLE`; a variant other than the promoted one
  that reaches the confirm rung ends `INADMISSIBLE`. A changed brief in a continued campaign still
  needs its own approval.
- `brief.learned(variant, note)` records what an idea taught, most often why its kill rule fired.
- `brief.promote(variant, by=name)` picks the one variant that faces the held-out data, after its
  last development rung passed. A second promotion is refused.
- `brief.sheet()` renders the brief, what researchers may change, the rules, and every variant with
  its reason, kill rule, furthest rung, measured effect at every development rung it reached, verdict,
  development crashes (rung, seed, error, and cost charged), and notes. A fresh agent can resume from
  it alone. Compare a variant's effects across rungs before promoting it: a cheap rung can rank ideas
  differently from a costly one.
- `brief.review()` renders the generated HTML review view for a person from the brief, its campaign,
  its variant ledgers, and the latest check-in; `brief.checkin(...)` appends a bounded `CheckIn`
  commentary record. See [`study.review()`, `brief.review()`, `climb.review()`, and check-ins](#studyreview-briefreview-climbreview-and-check-ins).

The statistics do not change: only the promoted variant opens the held-out data, once. A `Study`
built without a brief keeps its spec hash, since `variant` enters the hash only when set.

## `Climb`: raise a metric within a budget

### Search for an exact result

Register the exact claim first. Give `Climb` a `proof` and finite `target_score` instead of data.
For example, with a scorer that counts missing pairs and saves the best array:

```python
from gauntlet import Arm, Climb

proof.register()
climb = Climb(name="pairs", proof=proof, score=count_gaps, target_score=0, direction="lower", budget=12)
trial = climb.attempt(Arm("repair", {"rows": 4}), reason="fill missing pairs first")
if trial.score == 0:
    proof.check(trial.results[0]["info"]["text"], label="best array", try_name=trial.name)
print(climb.sheet())
```

The climb shares the proof's campaign. The scorer receives the registered target as the sole item in
`context.split.items`. There is no automatic starting run, final reserve or `finish()` step. Supply a
real `start` if useful. Reaching or passing the target prompts a check. Only a successful submission
settles the claim. At the limit, stop, change method or ask the research lead to approve another round.

Call `climb.approve_extension(runs=4, by="Research lead", reason="Try larger arrays")` with the
actual approver and reason. The person types the displayed hash in a terminal. This records a
decision without authenticating identity or enforcing external spending. If the campaign changes
while the person decides, review it again. Each extension must fund whole tries. It requires an
exact search with no affordable or unfinished tries, accepted submission or mismatched control.
The original budget, checker and best result stay in place. The sheet and review show each addition
and cumulative use. A changed scoring rule needs a new climb.

Both kinds of climb save `trial.results` in seed order, with each run's `seed`, `score`, `problem`,
`metrics` and `info` when available. Return `conclusion`, `result` (such as the output path) or `cost`
in `EvaluationResult.info` to show them on the review page. Final comparisons also record each run.
Older tries without saved results return an empty tuple. Wall times live in `checkins.jsonl` beside
the campaign, linked by try hash so timing differences do not change the scoring record.

### Compare on held-out data

`Climb(score, budget, items=None, group_key=None, splits=None, name="climb", metric="score",
start=None, campaign=None, direction="higher", seeds=1, margin=0.0, final_seeds=5, workers=1,
harness=(), open_files=(), goal="")` tries changes one after another. All arguments are keywords. Give
`items=` or `splits=`, not both. `score(candidate, context)` has the same form as a Study's evaluator.
`context.rung.label` is `"climb"` for a try and `"final"` for the held-out comparison,
and each seed scores the full split, even when its size is odd. Use `context.split.size` for the item
count: `context.rung.examples` has a minimum of two even for a single item. `context.rung.seeds` does
not control the number of runs. `harness` lists extra
files to hash, such as data or config files, like a Study's `harness=`. `open_files` names existing files,
such as a training script, whose in-place edits are refused mid-climb; to try a new version, put it in a new
file and name that file and its SHA-256 in the candidate. The list is frozen with the other settings.
`goal` is an optional plain sentence for the person's page; when omitted, the page derives one from `metric`
and `direction`. `campaign` defaults to `runs/<name>`, and `start` defaults to an empty candidate.

**Plain items.** With `items=`, Climb sets aside the held-out part itself. It keeps about 20% of groups
(one group minimum) as held-out, chosen by a stable hash of each group, so the same items give the same
split and the split is recorded in the frozen settings and item hashes. Use `group_key=` when items are
rows that share a field or attribute, such as a document id: every item in one group stays on the same
side. A group with any item already used or explored in the campaign stays in development and cannot be
held out. Once a climb has started, a fresh `Climb` rebuilds the split from the recorded split hash and
every item hash recorded before its first try instead of choosing again, so practice items explored
earlier or used by an earlier climb in the campaign stay on the practice side; changed items raise
`SpecChangedError`, and held-out items that something else used or explored are refused. If there are
fewer than two groups, a `group_key` is missing, or no unused group is left before the climb starts,
Climb raises `ValueError` saying why. Pass `splits=` for a custom split.

- `climb.attempt(arm, reason=...)` scores one candidate on the development split and returns a `ClimbTry`
  with `score`, `kept`, and `problem`. The first attempt also scores the start. A try is kept when its mean
  score over `seeds` runs beats the best so far by more than `margin`. Every try uses the same seed numbers, so
  repeating a candidate does not draw new luck.
- `climb.finish()` scores the start and the winner on the held-out split at `final_seeds` new seeds and
  returns a `ClimbResult`: both means, the `gain` (positive is better), and its 95% paired t interval over
  seeds, which does not count the choice of held-out items. It returns `None`, and leaves the held-out split closed, while no try has
  beaten the start. After it opens the split, the climb takes no new tries.
- `climb.remaining` is how many more tries fit in the budget. `climb.sheet()` renders the climb as Markdown.
- `climb.review()` renders a page for a person who has never used Gauntlet: the goal, the one decision
  needed directly under the bottom line in plain words for the person, what was tried, the best result so
  far on practice data, whether it held up on unseen data, and the cost. The bottom line gives the number
  of unseen items, or groups when `group_key` is set, and warns when the repeats give the same score or a
  range negligible next to the scores, so they cannot show how certain a gain is. Hashes, seed settings,
  split names and fingerprints, and tracked files are under Technical details.
  `climb.checkin(...)` and `climb.checkins()` use the same bounded sidecar as a Brief, tied to
  `climb.spec_hash()`.
- `workers` above 1 calls `score` for up to that many seeds of one try, or of `finish`'s held-out runs, at
  once in threads, under the [`workers=` rules](#parallel-evaluator-calls-workers): `score` must be
  thread-safe, and the campaign record gets the same entries with the same bytes as with one worker. Tries
  still run one after another, and `finish` starts no held-out call until its opening entries are on disk.
  A crash records the first crashed seed in serial order, and calls not started yet are cancelled; with
  `finish`, up to `2 * workers` held-out calls may already be running and are made again on the next call.

**Budget.** `budget` counts scoring runs, not time or money. `2 * final_seeds` runs are held back for
`finish`. When the rest is spent, `attempt` raises `ClimbStoppedError`.

**Resume and crashes.** Rerun the same script to resume: a name that has a score returns it without running.
A crashed try returns with its `problem`, counts the runs it made, and runs again when attempted again. A
try cut off by a kill counts all its seeds. If a held-out run crashes, `finish` raises
`ClimbStoppedError`; call it again and it makes only the missing runs, past the budget if it must. Return a
capped loss if divergence should count as a bad score instead of a crash.

**What is frozen.** The first attempt freezes every argument except `campaign` and `workers`, including
`goal` when set. A later change raises `SpecChangedError`. It also freezes the SHA-256 of every project module that `score` reaches through its
globals, of every file listed under `harness=` (a list of relative paths, or a mapping of path to pinned
SHA-256), and of every file in `open_files`. An edit to a scoring module, `harness=` file, or `open_files`
file is refused with a message naming the changed file, even if the try declares the new hash. `attempt` and `finish`
refuse changed tracked files; `sheet()` and `review()` still show the recorded progress with a warning
naming the changed files. As in a Study, data and
config files and modules imported only inside `score` are not seen automatically, so list them under
`harness=`; an absolute path is refused. If training and scoring code share a module (an `open_files`
file that is also a scoring module or `harness=` file), an edit is refused and the message says they
share it. A climb recorded by an earlier version without harness hashes stays readable and is not
retroactively checked. A new `name` starts a new climb with a new budget.

For either kind of climb, lint before the first try. Gauntlet follows literal `#include "file"` paths
from C/C++ sources in `harness` or `open_files` and from native filenames supplied as a candidate or
top-level candidate value. It follows existing files relative to each source under the working directory.
List other inputs explicitly, including headers found through compiler flags, generated files, build
scripts and data. Even a formatting edit changes frozen bytes. Restore them or use a new climb name.

**Run a frozen copy.** To keep editing the working tree, create a snapshot before the first try.
Name the top-level Python entry point and every local dependency explicitly, using project-relative
paths. For example, from the search starter directory:

```sh
python -m gauntlet.snapshot create frozen search.py check.py verifier.py
mkdir -p frozen/project/runs
cp candidate.txt frozen/project/runs/input.txt
python -m gauntlet.snapshot run frozen first runs/input.txt 'Try the positive root'
```

Repeat `run` for later tries. Each launch checks the copied files and starts a fresh Python process
in `frozen/project`. Keep candidates and outputs under `runs/`, which is excluded from the snapshot.
Missing, added or modified files elsewhere in the copy block launch. The snapshot rejects links and
Python bytecode. It does not freeze installed packages, external files or the environment, and it
does not sandbox the runner. Pin those dependencies separately.

**Candidates.** Use plain JSON values or functions. `finish` rebuilds a JSON winner from the record; for any
other candidate, call `attempt` with it first in that process. To try a different training script, put the
new version in a new file, name that file and its SHA-256 in the candidate, and have `score` check that
hash; this works in the same climb even when the new file is not in `open_files`. For example
`Arm("slower", {"lr": 0.1, "train_file": "scripts/train_b.py", "train_sha": "..."})`. Changing an
`open_files` file in place during a climb raises `SpecChangedError` before the try reserves runs, naming the
file; restore it, put the new version in a new file, name that file and its SHA-256 in the candidate, and
carry on in the same climb. Only a climb recorded by an earlier version that accepted an in-place edit needs
a new climb: `finish()` refuses it before opening held-out data, and its review page says it cannot be
finished, because it will not swap or restore files and the start and winner must be scored with the code
they used. The first attempt freezes the open-file hashes on disk at that moment, so an edit made before the
first attempt is part of the frozen start and every try; restore the original before the first attempt if
the start should use it.

**Seeds and margin.** In a simulation (not kept in this repository) with a fixed number of runs and no shortage of ideas, one seed with no
margin ended higher than three seeds with a margin, although more than half of the changes it kept did
nothing or hurt. Raise `seeds` or `margin` when ideas are scarcer than runs.

Several processes may attempt different tries of one climb at once, although each may score the start first.
Call `finish` from one process.

## `Referee`: held-out data outside the researchers' machine

`serve_referee(items, name="held-out", record="referee.jsonl", port=...)` runs a small HTTP server
that keeps the held-out items and releases them to one spec hash, once, writing each release and
refusal to its own hash-chained record. `Referee(url)` takes the place of the held-out `Split` in
`Splits`. It knows the split's name, size, fingerprint, content digest, and the hashes of its keys and
items, so the spec hash pins the items and the split-disjointness check compares key hashes, but the items
arrive only when the confirm rung opens the held-out split. A refusal ends the study `INADMISSIBLE`;
an unreachable referee, or an answer cut off mid-body or not readable as JSON, raises `RefereeError`
and the run resumes on rerun. The referee records a release when it sends the items, so after a failed
release only a rerun of the same spec gets them: a changed spec is refused with a 409 and ends
`INADMISSIBLE`, even though no run ledger recorded an opening. The referee holds data and counts looks;
it does not run the evaluator.

## `StudyCheck`

`study.check()` returns a `StudyCheck`.

| Field | Type | Meaning |
| --- | --- | --- |
| `study_name` | `str` | The study's name. |
| `lines` | `tuple[str, ...]` | The report, one line per row. `str(report)` joins them with newlines. |
| `metrics` | `dict[str, dict[str, float]]` | The pilot metrics by arm. Empty when `pilot=False`; an arm's mapping may be empty when the pilot raised. |
| `observed_sd` | `float` or `None` | The sample SD of the pilot's paired differences. `None` when there was no pilot or fewer than two pairs. |

## Verdicts

| Verdict | What causes it | What to do |
| --- | --- | --- |
| `CONFIRMED` | The confirm rung's paired t interval lies entirely above zero; with `covers="seeds_and_items"`, the interval that also counts the choice of items does. With `skew_check="block"`, the per-seed differences must not be skewed toward harm. | Report it with the summary and the ledger. The effect can be smaller than `smallest_effect`; report the interval, not just the verdict. |
| `REFUTED` | The confirm rung's interval lies entirely below zero; with `covers="seeds_and_items"`, the interval that also counts the choice of items does. With `skew_check="block"`, the per-seed differences must not be skewed toward benefit. | Report it. A refutation is a result. |
| `INCONCLUSIVE` | The confirm interval includes zero. Or the interval excluded zero but a few seeds differed sharply from the rest, so the skew check withheld the verdict. Or, with `covers="seeds_and_items"`, the effect was clear on the items that were run but not once the choice of items was counted. | Report the interval and the per-seed differences. A larger study, more seeds, or a different scale may answer it, but that is a new registration with fresh data if the held-out split was opened. |
| `KILLED` | The first screen's upper bound stayed below `smallest_effect` (with `covers="seeds_and_items"` that bound also counts the development items); or a guard got worse than allowed at any rung, which kills even when that rung is also short of power. | The cheapest question was answered negatively. Keep the ledger. The held-out split is unopened if the study never reached confirm. |
| `UNPROMISING` | A screen or scale rung measured no gain: its point estimate was zero or negative. The study stops before the larger rungs. | This is an early stop, not a refutation: the interval may still include `smallest_effect`. Report the rung's interval. The held-out split is unopened. |
| `UNAFFORDABLE` | The next rung's cost exceeds the remaining budget; the power check needs more seeds than the rung's cap, including more than 10,000,000 when one seed's measured spread dwarfs the smallest effect, which the reason states; a later screen's power is short and there is no affordable next rung; the confirm power check needs more seeds than the confirm rung has; or a rung has fewer than two complete seed pairs. | The plan cannot answer the question at this budget. Report the stop. A larger study is a new registration. |
| `INADMISSIBLE` | The ledger chain is broken; the ledger has events but no registration; the spec hash changed between registration and the verdict; a preflight check failed; an evaluator run crashed; a previous run crashed (except a `Brief` variant's development-rung crash, which is recorded, charged, and retried); the held-out split was opened twice or the wrong split was opened; a required metric was missing; a claim with `covers="seeds_and_items"` got a run without `item_scores`, with a list in place of a mapping by item id, or with item ids that differ from the other runs at that rung; or the evaluator returned the wrong type. | Fix the defect and start a new registration in a new run directory. Do not edit the old ledger. |
| `FAILED` | Nothing. No code path returns it; the name is kept so older code that mentions it still imports. | Not applicable. |

### What the intervals cover

With `covers="items"`, both splits must be local and use the same `cluster_key`. For related rows,
return one aggregated score per distinct group ID in `info["item_scores"]`. For independent rows
without a key, use zero-based positions within the split. Both arms must supply exactly those IDs
and the claim metric must equal the unweighted mean of the scores. A document with ten rows then
counts as much as a document with one. The paired t interval uses the differences across independent
units and assumes the units represent the population of interest. It cannot measure seed variation.

Plan for at least two development units. Gauntlet checks the held-out count against a normal
approximation using `expected_item_sd` and the safety margin, then checks again before opening
held-out data if the development spread is larger. The skew check uses the actual number of pairs
on each split. Guard limits and the single held-out opening still apply.

For a seeded study, the default summary says:

```text
What the intervals cover: seed-to-seed variation on the evaluation items that were run. They do not cover how the result would change with a different sample of items.
```

Each seeded rung's interval treats one seed as one number. If every seed scores the same 24 items, the
interval describes those 24 items. To also count the choice of items, return one score per item,
keyed by item id, in `info["item_scores"]`. The summary then adds a second interval for the last
rung that ran. This is the output of a toy study with four seeds on eight right-or-wrong items,
where the baseline gets three right and the treatment gets nearly all of them right:

```text
  confirm: baseline 0.3750 -> treatment 0.9375; effect +0.5625 (95% CI +0.4477 to +0.6773); confirm
What the intervals cover: seed-to-seed variation on the evaluation items that were run. They do not cover how the result would change with a different sample of items.
  confirm, also counting the choice of its 8 items: effect +0.5625 (95% CI +0.0894 to +1.0356); the baseline got 38% of these items right; the verdict uses the seed-only interval above
```

The second interval is about four times as wide, because eight items say little about other items.
The line also says how the baseline did on those items: its share right when every score is 0 or 1,
and its mean score otherwise. [That share matters](#right-or-wrong-scores-and-a-baseline-far-from-50)
for a right-or-wrong metric.

The interval treats seeds and items as two crossed sources of variation: variance of the seed means
over the seed count, plus variance of the item means over the item count, minus the residual
variance they share. It is a Student t interval, not clipped to the metric's range, whose degrees of
freedom come from Satterthwaite's formula: they weigh how much data stands behind each of the three
terms. When seed, item, and residual effects are independent and every seed scores every item,
that sum is unbiased. Because it subtracts, one sample can put it far below the truth, even at
zero, when seeds trade off which items they improve while their means agree.

#### Why the interval takes the maximum

The interval uses the largest of that sum and each of the three terms. Under the same model each
term is, on average, no larger than the true variance of the mean, so the maximum is a floor that
keeps the interval from collapsing: it is never narrower than clustering on seeds alone or on items
alone, never narrower than the seed-only interval, and no rounding error can tip it from one to the
other. That is all it guarantees. In one sample a term can still fall below the truth, so the
floor is not a guaranteed lower bound. Taking a maximum also biases the variance upward, so the
interval can be wider than it needs to be. Satterthwaite's degrees of freedom are an approximation,
not a proof of coverage; the coverage on
[the error-rate page](../examples/ERROR_RATES.md#what-the-error-rates-are-and-where-they-come-from)
is measured by simulation. The [known limits](#known-limits) list where that model may not hold.

The interval is computed on the improvements scaled to
about one and scaled back, so multiplying every score by a constant multiplies its bounds by the same
constant, and it never shrinks to a single point when the improvements differ.

#### Let the items decide the verdict

By default the second interval is reported and the verdict uses the seed-only one. Set
`Claim(covers="seeds_and_items")` when the claim is about items like these, not only the items that
were run. The confirm rung then returns `CONFIRMED` only when the seed-and-item interval lies above
zero and `REFUTED` only when it lies below. The summary says which interval decided:

```text
What the intervals cover: each rung line above covers seed-to-seed variation on the evaluation items that were run. The first screen's kill and the confirm verdict use an interval that also counts the choice of items.
  confirm, also counting the choice of its 8 items: effect +0.5625 (95% CI +0.0894 to +1.0356); the baseline got 38% of these items right; this interval decided the verdict. It covers both a fresh set of seeds and a fresh sample of items like these
Verdict: CONFIRMED
Why: confirm lower bound excludes zero, counting seeds and the choice of 8 items (+0.0894 to +1.0356)
```

When the seeds agree and the items do not, the verdict is `INCONCLUSIVE` and the reason says why.
Here the scores are graded, and the treatment fixes three answers and breaks two on every seed:

```text
  confirm: baseline 0.3750 -> treatment 0.4925; effect +0.1175 (95% CI +0.1072 to +0.1278); inconclusive
  confirm, also counting the choice of its 8 items: effect +0.1175 (95% CI -0.5969 to +0.8319); the baseline's mean score on these items is 0.3750; this interval decided the verdict. It covers both a fresh set of seeds and a fresh sample of items like these
Verdict: INCONCLUSIVE
Why: the effect is clear on the items that were run (seed-only interval +0.1072 to +0.1278), but the confirm interval includes zero, counting seeds and the choice of 8 items (-0.5969 to +0.8319); a different sample of items could give a different answer, and more held-out items would narrow it
```

Three more things change with `covers="seeds_and_items"`:

- **The first screen's kill counts items too.** A first screen kills when its upper bound is below
  `smallest_effect`. That bound now also counts the choice of development items, so an unlucky
  sample of items does not kill a real effect. The other screen rules still read the seed-level
  estimate.
- **More seeds cannot make up for too few items.** Seeds shrink only the seed part of the interval.
  `study.check()` plans with the number of items at each rung and with `expected_item_sd`. When
  the evaluation sets are too small for any seed count, it says so and says how many items the
  claim needs. For `Claim(smallest_effect=0.1, expected_seed_sd=0.06, covers="seeds_and_items")`
  on a screen, scale, and confirm rung of 6 seeds each, with 24 development and 24 held-out items,
  it prints the block below. Every count depends on `expected_seed_sd`: at the default 0.05 the same
  plan prints about 12% power and 7 seeds per rung.

  ```text
    the confirm test counts seeds and the choice of its 24 held-out items; expected_item_sd 0.5 (assumed: a 0-or-1 score that changes on about a quarter of the items; set Claim(expected_item_sd=...))
    whole ladder at 6 seeds: about 10% power (600 simulated studies); no seed count up to 64 reaches the target
    the evaluation sets are too small: with 24 development and 24 held-out items, more seeds cannot reach 80% power, because the choice of 24 items alone leaves about +/-0.21 around the effect (smallest_effect is 0.1)
    this claim needs about 394 held-out items and as many development items; with 394 of each it needs 9 seeds per rung for 80%
    add evaluation items, or raise smallest_effect
  ```

- **The skew check still reads seed-level differences.**

The item count in that advice is for a true effect of exactly `smallest_effect`. A larger effect
needs fewer items; the measured rates are in
[the error-rate page](../examples/ERROR_RATES.md#a-claim-about-new-items-the-seed-and-item-interval-holds-25-the-seed-only-one-does-not).

#### Right-or-wrong scores and a baseline far from 50%

The interval that counts items combines seed and item variation, as
[What the intervals cover](#what-the-intervals-cover) describes, with a Student t quantile. It
assumes the item improvements are roughly symmetric around their mean. With 0-or-1 scores they are not
when the baseline is far from 50% right. A baseline that is right on few items has many items it
can gain on and few it can lose, and each loss is a whole item. When the treatment does nothing,
many items gain a little and a few lose a lot, and the interval is too narrow on the side that
confirms. A baseline that is right on most items is the mirror image and refutes too often.

Measured through the real runner with a treatment that does nothing on the held-out items. Each
cell is false `CONFIRMED` / false `REFUTED` / how often the interval contained the true effect of
zero; the design levels are 2.5% / 2.5% / 95%. The two false-verdict rates count every simulated
study; the coverage counts only the studies that reached the confirm rung, since a study stopped
earlier has no confirm interval. 4,000 studies per cell at 6 × 24 and 2,000 at the
other sizes (6,000 at 10 × 400 with a 50% baseline), so a rate near 5% is known to within about one
point.

| Baseline is right | 6 seeds × 24 items | 10 × 100 | 10 × 400 |
| ---: | --- | --- | --- |
| 10% | 7.3% / 0.1% / 92.4% | 6.9% / 0.9% / 92.2% | 4.5% / 1.0% / 94.5% |
| 20% | 8.5% / 0.6% / 90.6% | 4.2% / 1.2% / 94.5% | 3.8% / 1.1% / 95.1% |
| 30% | 5.2% / 1.1% / 93.5% | 4.1% / 1.7% / 94.2% | 3.5% / 1.5% / 95.1% |
| 40% | 3.7% / 1.8% / 94.2% | 2.5% / 1.9% / 95.5% | not run |
| 50% | 2.4% / 2.9% / 94.5% | 2.0% / 2.2% / 95.8% | 2.8% / 2.4% / 94.8% |
| 60% | 1.7% / 3.3% / 94.9% | not run | not run |
| 70% | 0.9% / 4.7% / 94.2% | 1.8% / 2.9% / 95.3% | not run |
| 80% | 0.4% / 8.6% / 90.7% | not run | 2.0% / 3.3% / 94.7% |
| 90% | 0.1% / 7.6% / 92.0% | 0.4% / 7.7% / 91.9% | 1.1% / 3.6% / 95.2% |

Read it three ways.

- From a 40% to a 60% baseline both error rates stay between 1.7% and 3.7%, within about a point
  of the 2.5% design level.
- Below about 35% it confirms a treatment that does nothing 5% to 9% of the time with 24 items and
  4% to 7% with 100. Above about 65% it refutes one about as often: 5% to 9% and 3% to 8%.
- More items help slowly: 400 items still give 4.5% false `CONFIRMED` at a 10% baseline and
  3.6% false `REFUTED` at 90%.

This table was rerun on 2026-12-13 with the current interval; the
[error-rate page](../examples/ERROR_RATES.md#right-or-wrong-scores-the-item-rule-holds-25-near-a-50-baseline-and-exceeds-it-far-from-50)
has a dated note on what changed.

The rule is unchanged. Three corrections to the interval, tested on the same simulated studies,
did not repair it at 24 items. Neither did the 2026-12-05 review's skew check on the item means,
which blocked `CONFIRMED`. In that review's simulation of the interval alone, with no effect and a
10% baseline, it moved how often the lower bound excluded zero from 6.57% to 6.54% at 24 items and
from 3.71% to 1.00% at 100; in a separate case with a true effect, 20% to 30% accuracy at 100
items, it cut power from 52% to 7.5%. The
error-rate page has a dated note on each. The summary instead prints the baseline's share beside
the interval and warns when every score is 0 or 1 and the share is below 35% or above 65%:

```text
  confirm, also counting the choice of its 8 items: effect +0.5000 (95% CI +0.0921 to +0.9079); the baseline got 12% of these items right; this interval decided the verdict. It covers both a fresh set of seeds and a fresh sample of items like these
Item warning: Read a bound near zero as unsettled and keep this study's claim as registered; a firmer answer needs a new study with a larger fresh held-out set. With right-or-wrong scores and a baseline this far below 50%, CONFIRMED is the verdict to doubt: a treatment that does nothing can gain a little on many items and lose a few outright, and the interval that counts items confirms it too often, 5% to 9% of the time with 24 items and 4% to 7% with 100 in the worse of two simulated populations, not 2.5%. REFUTED stayed at or under 2.5% in both, within simulation noise.
Verdict: CONFIRMED
```

The warning does not change the verdict, and it says first what to do. After the run, report the
interval and the baseline's share, read a bound near zero as unsettled, and keep the claim you
registered: switching to seed-only coverage once the held-out data is open would choose the claim
after seeing the result. A firmer answer is a new study with a larger fresh held-out set.
`study.check()` prints the same share from its pilot, so a far-from-50% baseline shows before you
register, with the same warning led by what to do then:

```text
    warning: Before registering, choose a larger fresh held-out set; use Claim(covers="seeds") only if the claim really is about these fixed items. With right-or-wrong scores and a baseline this far below 50%, ...
```

A graded metric never triggers the warning.

The 5% to 9% is the worse of two simulated populations. In both, the baseline's answer on an item
is fixed and the treatment does nothing on the held-out items. In the **spread** population, the
one in the table above, the treatment changes the same share of items either way and the rarer side
flips each of them on only a few seeds. In the **whole-item** population the rarer side changes
fewer items, and every changed item flips on about nine seeds in ten.

A third population comes from an independent review on 2026-12-05, on a different model, which
used its own simulation, not `item_simulation`: each item has a fixed baseline answer, the
treatment's chance of being right on each item is drawn from a Beta distribution with mean equal
to the baseline accuracy and concentration 2, and the true effect is zero. It measured how often
the confirm interval's lower bound excluded zero, in a simulation of the interval alone, not
verdicts from the full ladder; it did not count false `REFUTED`. With 10,000 studies per case and the interval as it was before it took the
largest of its four variance terms: with 6 seeds × 24 items, 3.4% at a 30% baseline, 4.0% at 20%
and 7.0% at 10%; at a 10% baseline with 10 seeds, 3.7% at 100 items and 3.0% at 400. It did not
measure the refuting side at high baselines.

Where a real model falls is not known; the three populations show the range seen so far.

False `CONFIRMED` / false `REFUTED` in the two `item_simulation` populations, with 95% Monte Carlo
intervals:

| Baseline is right | Seeds × items | Spread population | Whole-item population |
| ---: | ---: | --- | --- |
| 10% | 6 × 24 | 7.3% (6.5 to 8.1) / 0.1% (0.0 to 0.2) | 0.3% (0.2 to 0.6) / 0.6% (0.4 to 0.9) |
| 10% | 10 × 100 | 6.9% (5.9 to 8.1) / 0.9% (0.6 to 1.5) | 2.6% (2.0 to 3.4) / 2.2% (1.6 to 2.9) |
| 50% | 10 × 100 | 2.0% (1.5 to 2.7) / 2.2% (1.6 to 2.9) | 2.0% (1.5 to 2.7) / 2.2% (1.6 to 2.9) |
| 90% | 6 × 24 | 0.1% (0.1 to 0.3) / 7.6% (6.8 to 8.5) | 0.5% (0.3 to 0.8) / 0.2% (0.1 to 0.5) |
| 90% | 10 × 100 | 0.4% (0.2 to 0.8) / 7.7% (6.6 to 9.0) | 2.3% (1.7 to 3.1) / 2.7% (2.1 to 3.5) |
| 90% | 10 × 400 | 1.1% (0.8 to 1.7) / 3.6% (2.9 to 4.5) | 2.6% (2.0 to 3.4) / 2.2% (1.7 to 3.0) |

The excess is one-sided: in both populations the other verdict was consistent with 2.5% or below
it in every cell tested. The
[error-rate page](../examples/ERROR_RATES.md#the-excess-is-one-sided-and-its-size-depends-on-how-the-treatment-changes-answers)
has more baselines, the power in each population, and the commands.

**What to do with a baseline far from 50%.** If your baseline is right on most items, say 90%,
doubt `REFUTED`, not `CONFIRMED`. In the two simulated populations a treatment that does nothing
was confirmed at most 0.4% and 2.3% of the time at 10 × 100, and refuted up to 7.7%. A baseline
right on few items, say 10%, is the mirror image: doubt `CONFIRMED`. On the verdict to doubt, read
a bound near zero as unsettled, keep the claim you registered, and answer it with a new study on a
larger fresh held-out set. With 400 items, false `REFUTED` at a 90% baseline was 3.6% in the
spread population and 2.2% in the whole-item one, and false `CONFIRMED` at a 10% baseline 4.5% in
the spread population. Use `Claim(covers="seeds")` only if
the claim really is about the items you ran; switching to it after the held-out data is open
chooses the claim after seeing the result. Reproduce a cell with:

```bash
uv run python -m gauntlet.item_simulation --reps 2000 --seeds 10 --items 100 --models binary --baseline-accuracy 0.9 --binary-changes whole
```

### Skewed differences

The paired t-test is a test of the mean of the per-seed differences. It keeps its error rate when
those differences are roughly symmetric. It loses it when a few seeds do much worse than the rest,
because the mean can be zero while most seeds show a gain. Unstable training runs produce this
shape.

Skew is a number that is zero for a symmetric sample and negative when the long tail points toward
harm. The run centres and scales each rung's differences on their own, pools them, and measures the
skew two ways:

- around each rung's mean, scaled by its standard deviation. This is the sharper measure when many
  seeds lean one way.
- around each rung's median, scaled by its median absolute deviation, a measure of spread that one
  extreme seed cannot stretch. This is the sharper measure when a single seed fails badly.

Each measure has a limit. The limits come from 4,000 simulated sets of normal differences with the
same number of seeds at each rung, so a well-behaved study is flagged toward harm about 2.5% of the
time whatever the ladder's shape. The summary always carries one `Skew:` line with both measures
and their limits:

```text
Skew: the per-seed differences look roughly symmetric (skew +0.08 against a limit of 0.79; around the medians -0.37 against 2.98; 18 seed pairs).
```

With the default `Claim(skew_check="block")`, a confirm interval above zero ends `INCONCLUSIVE`
instead of `CONFIRMED` when either measure is beyond its limit toward harm, and the reason says so.
A confirm interval below zero ends `INCONCLUSIVE` instead of `REFUTED` when either measure is
beyond its limit toward benefit. With `skew_check="warn"`, the t-test verdict stands and the
summary carries the warning. The check needs at least eight seed pairs whose differences vary.

The block cannot see a failure that never occurred in the sample. See the measured rates in
[the error-rate page](../examples/ERROR_RATES.md#what-the-error-rates-are-and-where-they-come-from).

The confirm test compares seed-level paired differences. For a lower-is-better metric, the analysis
flips the two arms, so a positive effect always means the treatment is better. Report the direction
alongside the number.

The held-out split is opened at the start of the confirm rung, before its runs. If the confirm rung
crashes, the split is already recorded as opened and the study is inadmissible; this holds for a
`Brief` variant too, whose development-rung crashes are the only recoverable ones. A new confirmatory
study needs fresh held-out data. A study killed at a screen never opened it. On a verified ledger,
`open_confirm_split` raises `ValueError` and writes nothing after a verdict or a terminal gate.

## `study.check()` line by line

`study.check(pilot=True, workers=1)` returns a `StudyCheck`; `print(study.check())` shows it. It writes no
ledger and opens no held-out data. With `covers="items"`, the pilot scores each arm once on the full
development split and reports the observed paired SD. The power line gives the required held-out
unit count at the declared SD. The pilot is separate from the registered run.

For seeded studies, the pilot uses two seeds per arm on the first rung's development
split. Its seeds start at `first_seed` plus the largest seed cap of any rung, so no rung can run
them. It also scores the baseline once on the second half of the development split, to see whether
the evaluator reads `context.split`.

| Line | Meaning |
| --- | --- |
| `Study <name>` | The study being checked. |
| `  claim <hypothesis>`, `  metric <name>, <direction> is better; smallest effect <x>` | What would count as a win. Check that the sentence and the direction say the same thing. |
| `  why <text>`, `  population <text>` | Shown only when the Study sets `why` or `population`. The summary prints them as `Why this study:` and `Population:`. |
| `  arms  <arm>: <change>` | Shown when either arm sets `change`, one line per arm; an arm without one reads `no change stated`. The summary prints them on one `Arms:` line. |
| `  ladder` | The rung table. |
| `    <label>  <n> seeds <start>-<end>  cost <c>  <e> evaluations` | One rung. `n` is the first batch, or `a->b` when a cap allows extension. The seed range is inclusive. `cost` is the full cost at the cap. `e` is `2 * cap` evaluations, both arms. |
| `  worst case   <e> evaluations, cost <c>` | Every rung at its cap. |
| `  best case    <e> evaluations, cost <c> (killed at the screen)` | One first batch at the first rung, then a kill. |
| `  budget       <c>` or `none` | The declared budget. |
| `  effect       constant; every rung tests the same smallest_effect` | Always shown: the plan assumes the same effect at every compute scale. |
| `  extensions   ...` | Shown only when a rung's cap exceeds its first batch. Names the extendable rungs and says the worst case uses the cap. |
| `  power` | The whole-ladder power simulation and the confirm test's null rate. |
| `    smallest_effect <x>, expected_seed_sd <y>, alpha <a>, target <p>` | The claim's planning inputs. |
| `    whole ladder at <n> seeds: about <p> power (<t> simulated studies); needs <m> seeds for <q>` | The simulated chance the whole ladder confirms a true effect of `smallest_effect`, including the screen and scale gates. `t` is fixed and the answer is deterministic. |
| `    this ladder is a screen: <n> seeds explore cheaply, but a confirmatory claim needs <m> seeds per rung` | The declared seed count is below the simulated confirmatory count. The study is still usable for cheap exploration; it is not a confirmatory design. |
| `    ok: the declared seeds reach the target on this ladder` | The simulated whole-ladder power reaches `target_power` at the declared seed count. |
| `    add a rung at a different scale or raise smallest_effect` | No seed count up to 64 reaches the target; change the plan. |
| `    the confirm test counts seeds and the choice of its <n> held-out items; expected_item_sd <s>` | Only for `Claim(covers="seeds_and_items")`. The power lines below count item variation at every rung. `(assumed: ...)` means `expected_item_sd` was left unset. |
| `    the evaluation sets are too small: with <d> development and <h> held-out items, more seeds cannot reach <p> power, ...` | Only for `covers="seeds_and_items"`. The choice of items alone leaves more uncertainty than `smallest_effect`. The line names the held-out set or the development set alone when only one is short. |
| `    out of range: expected_item_sd <s> ... is <r> times smallest_effect <e>, so no item count up to 10,000,000 reaches <p> power` | Only for `covers="seeds_and_items"`, in place of the two lines around this one. The item SD and `smallest_effect` are in different units, usually because `expected_item_sd` was left at its 0.5 default while the scores are far smaller than 0-or-1. Set `Claim(expected_item_sd=...)` in the units of your scores, measured on development items, or raise `smallest_effect`. |
| `    this claim needs about <n> held-out items and as many development items; with <n> of each it needs <m> seeds per rung for <p>` | The item count and seed count that reach the target for a true effect of `smallest_effect`. Add evaluation items or raise `smallest_effect`. |
| `  confirm test paired t, <n> seeds: one-sided null rate <r>` | The confirm test and its one-sided false-positive rate, normally `alpha / 2`. |
| `  confirm test seed-and-item interval, <n> seeds x <i> items: one-sided null rate <r>` | The same line for `covers="seeds_and_items"`. |
| `    with right-or-wrong scores and a baseline far from 50% right, this test confirms or refutes too often ...` | Always shown under the line above. The null rate holds for graded scores and for a right-or-wrong metric with a baseline near 50%. See [Right-or-wrong scores and a baseline far from 50%](#right-or-wrong-scores-and-a-baseline-far-from-50). |
| `  seed reuse   <pairs> seed pairs over the ladder use <n> different seed numbers` | Every rung reruns the same seed numbers, so a failure tied to a seed repeats at every rung. The lines below give a 10%-failure example under independent and persistent failures (a sensitivity example, not an error rate) and what to do: check on development data whether a seed's result repeats across rungs, and if so plan power on the distinct seeds. See [the error rates](../examples/ERROR_RATES.md). |
| `  skew check   block: ...` or `warn: ...` | What the run does when a few seeds differ sharply from the rest, from `Claim.skew_check`. The next line names the other setting. A two-seed pilot cannot measure skew, so the run measures it over every seed pair and reports it in the summary. |
| `  splits` | Split sizes and per-rung fit. |
| `    dev <n>, held-out <m>` | The two split sizes. |
| `    <label>  uses <x> of <y>  SHORT: split has <y>` | The rung asks for more items than its split has. Fix the rung or the split before running; the check only flags it. |
| `    warning: <n> held-out items match development items once case and whitespace are ignored, ...` | Likely copies across the splits. The constructor warns too; exact copies are refused. Keep each item in one split. |
| `  preflight    <n> checks passed for each arm at every rung; checks may call the evaluator, which can spend compute and write files` | Every preflight check passed for each arm at each rung the run will check, on the development split. A check such as `deterministic_replay` calls the evaluator; the dry run does not count those calls. |
| `  preflight    a run would end INADMISSIBLE at its first failing check; the pilot did not run` | A check the run reaches whatever the earlier rungs do has failed, that is one on the first rung. Followed by one `FAILED <check> (<arm> on <rung>): <detail>` line per failure. Fix them. |
| `  preflight    a check fails on a later rung; a run ends INADMISSIBLE there unless an earlier rung ends the study first` | Only checks on later rungs have failed, so the pilot still runs. Followed by the `FAILED` lines. A run reaches each one only if no earlier rung ends the study first, for example by `KILLED` at the screen. |
| `  pilot  <n> paired seeds <a>-<b> on <rung>; observed paired SD <s>` | The pilot ran. The SD is the sample SD of the paired differences across the pilot seeds. Compare it with `expected_seed_sd`. |
| `  pilot seeds  warning: each arm scored the same at seeds <a>-<b>, ...` | A hint that the evaluator ignores `context.seed`; an evaluator that uses the seed coarsely can trigger it by chance. Pass it to training and sampling. A deterministic evaluator is fine, but its seed-only interval has no noise in it, so set `Claim(covers="seeds_and_items")`; the hint leaves that advice out when the claim already sets it. The run summary's `Seed warning` is a separate test: it fires when each arm scored the same at every seed of the last rung run. |
| `  pilot split  warning: the baseline scored the second half of dev the same as all of it, ...` | A hint that the evaluator reads data other than `context.split`, so the confirm rung would score the wrong items. Read them from `context.split.items`. Two halves with the same mean score also trigger it by chance. |
| `  pilot items  the baseline got <p> of the <n> development items right` | The pilot's runs returned `item_scores` and every score was 0 or 1. For graded scores the line gives the baseline's mean score. |
| `    warning: with right-or-wrong scores and a baseline this far below 50%, ...` | The pilot's baseline was right on fewer than 35% or more than 65% of the items. The interval that counts items then confirms (low baseline) or refutes (high baseline) more often than `alpha / 2`. |
| `  pilot items  in a <arm> run, ...` | A pilot run scored item ids that differ from the first baseline run. Fix the evaluator before running: with `covers="seeds_and_items"` the run would end `INADMISSIBLE`. |
| `  pilot  <arm> raised <Error>: <message>` | The evaluator raised during the pilot. The check stops the pilot and reports it. |
| `  metrics` | The pilot's returned metrics. |
| `    <arm>: <k>=<v> ... (required metrics present)` | The evaluator returned the claim and guard metrics. |
| `    <arm>: ... (missing <k>)` | A required metric is missing. The live run would record a crashed run and become `INADMISSIBLE`. |
| `  reachable    CONFIRMED, REFUTED, INCONCLUSIVE, KILLED, UNPROMISING, UNAFFORDABLE, INADMISSIBLE` | The verdicts a study can return. |

`study.check(pilot=False)` skips the pilot and is appropriate for an expensive evaluator. It still
prints everything else. The check runs every preflight check once per arm at each rung the run will
check, and skips the pilot when a check fails on the first rung, where the run would stop before any
later rung. A check can call the evaluator, and the dry run does not count those calls. It does not
write the ledger or reserve the held-out split.

`study.check(workers=4)` runs the preflight checks of up to 4 rung and arm pairs at once, each pair's
checks in order, then the pilot's four paired calls at once, so the checks and the evaluator must be
thread-safe. The report is the same text as with one worker. The call on half of the development split
starts only after the paired calls all worked, as it would serially; when one fails, later paired calls
already running finish and are ignored.

## Preflight checks

A preflight check runs before each rung, once per arm, and costs a fraction of a training step. A
failed check records `INADMISSIBLE` with the check's name and detail before the rung spends any
compute. A resume does not rerun a check that passed, except at the confirm rung before the held-out
split is opened, where every check runs again.

Write a check as a plain function and name it with `@check`:

```python
from gauntlet import CheckResult, check

@check("my: learning rate is positive")
def learning_rate_positive(settings):
    return CheckResult(settings["lr"] > 0, f"lr {settings['lr']}")

print(learning_rate_positive.run({"lr": 0.01}, None))
```

The function takes no arguments, the arm's settings (its `Arm` candidate), or the settings and the
run context, and returns a `CheckResult` with `passed` and `detail`. The run context has `seed=0`
and the development split, including before confirm opens the held-out split. An exception inside
a check becomes a failure with the exception's type and message. `@check` returns a
`PreflightCheck`, which goes in `checks=`.

**A check's own code and the plain values it names directly are part of the spec.** `@check` takes a
function written with `def`, or a `functools.partial` of one. A lambda, a bound method, a callable
object, or an `async def` is refused, and so is a function whose source Python cannot read, such as
one made with `exec`; define the check in a file. Each time the hash is taken, at build,
registration, every resume, before the held-out split opens, and at the verdict, Gauntlet reads the
function's source, every global or closed-over name its body loads, and every argument `partial`
binds, keyword arguments included. Code counts by its source or name. Numbers, strings, bytes,
`None`, and lists, tuples, dicts, or sets of them count by value, type, and dict order, so `{0: 1}`
and `{"0": 1}` differ. An object with a `spec_fingerprint()` method counts by what that returns, and
a `HookAdapter` by its hooks' source. Any other directly named value is refused with an error that
names it. A value that changes after the Study is built is refused on resume with `SpecChangedError`,
and so is one that can no longer be hashed, such as an `object()` or a list that contains itself.
During a run, either one ends it `INADMISSIBLE` before the held-out split opens. A parameter with a
default is refused, because Gauntlet would pass the arm's settings into it.

**Not tracked:** what a check reads through an attribute of a class or module, such as `Config.limit`,
environment variables, a helper function's state or mutable defaults, and hooks a factory builds
inside a `HookAdapter`. An instance such as `config = Config()` is refused when the Study is built,
because Gauntlet cannot hash an arbitrary object. Write checks as plain functions of their inputs,
and put anything else in a file listed under `harness=`. The two checks below show the boundary:

```python
from gauntlet import CheckResult, check

LIMIT = 1

class Config:
    limit = 1

@check("my: limit is positive")
def tracked(settings):  # tracked: names the plain value LIMIT
    return CheckResult(LIMIT > 0, f"LIMIT {LIMIT}")

@check("my: config limit is positive")
def untracked(settings):  # not tracked: changing Config.limit at run time moves nothing
    return CheckResult(Config.limit > 0, f"limit {Config.limit}")
```

The older form still works: a `PreflightCheck(name, fn)` whose `fn` takes `(candidate, context)`.

### The core checks

`gauntlet.preflight.core` provides the checks most studies want.

| Check | What it verifies |
| --- | --- |
| `evaluation_harness_unchanged(path, expected_hash)` | The file's SHA-256 still matches. Returns a check named `core: evaluation harness unchanged`. |
| `deterministic_replay(evaluator)` | Two identical evaluations at the same candidate, rung, and seed return equal results. |
| `split_disjointness_check()` | The development and held-out splits do not overlap by `cluster_key`, or by `repr(item)` when no key is set. |
| `held_out_used_once(runs)` | At the confirm rung, no ledger under the directory `runs` opened this held-out split under a different spec. A campaign does this without a check, and also catches a cut-back ledger. Records the guard wrote before the content-only change hold only the key-based digest, so reuse under a different cluster key against those older records is not caught. |

`core_pack(harness_path=..., expected_hash=..., evaluator=...)` returns the first three checks. The
constructor refuses overlapping splits whatever `preflight` holds; `split_disjointness_check()` only
records the same test in the ledger. It is added for you when a Study has `checks=` or `harness=`, or
an empty `preflight`.

### Hash every file that scores a run

`Study.spec_hash()` covers the Study fields, the evaluator's source text, the split fingerprints,
and the preflight names and fingerprints. It does not follow imports by itself, so the harness
checks do.

When a Study has `checks=` or `harness=`, Gauntlet starts at the modules that define the evaluator
and each check, follows every module, function, and class in their globals into further modules,
and adds a check named `core: <module> unchanged` for each project source file it reaches. Each
hash is taken when the Study is built and enters the spec hash. A changed file then records
`INADMISSIBLE` before the next rung trains, and a rebuilt Study is refused in the old run directory.
`Climb` uses the same discovery for `score` and its `harness=` files, and refuses a changed file with
`SpecChangedError` naming it instead of recording `INADMISSIBLE`.

**Automatic hashing stops at Python source reached through module globals.** It skips packages
installed normally into `site-packages`, the standard library, and Gauntlet itself; a package
installed with `pip install -e` is your source, so it is hashed. It cannot see data files, config
files, files opened by path, a module imported only inside a function, or a package's version. List
those under `harness=`, such as `harness=["data/train.jsonl", "configs/run.yaml"]`. A mapping pins
each hash in the commit, for a study registered before it runs: `harness={"data/train.jsonl":
"dd110b38..."}`. Write listed paths relative to where you run the study, so the spec hash is the
same in every clone; an absolute path is refused, and so is a listed file named like an imported
module. Modules are named by import name. `python -m pkg.study` always gets that name, but
`python pkg/study.py` takes the name from the first `sys.path` entry that contains the file, so a
parent folder listed before the package root gives a longer name and a different hash. Run studies
with `-m`. A file-hash check runs again whenever a run resumes, and hashes what a listed symlink
points to at that moment.

The older form still works: `preflight=(evaluation_harness_unchanged(path, file_sha256(path)), ...)`
from `gauntlet.preflight.core` hashes one file per check, and the calibration study uses it with
pinned hashes. A Study passes `checks=` and `harness=`, or `preflight=`, not both.

**Hash changes in this version.** A check built from `functools.partial` now pins the module that
defines its function and the helpers that module imports. The earlier version pinned none of them, so
a Study with such a check has a new hash, and its older run directories are refused. A keyword-bound
`partial` now hashes like the positional form, so its hash changed too. Old-form specs and the shipped
examples did not change.

### Write a check for your own training code

Close over your data and model. Keep the check small and deterministic. Return a detail that names
the number you checked, so a failure is readable a month later.

```python
import math

from gauntlet import CheckResult, check

def initial_cross_entropy() -> float:
    return math.log(4.0)

@check("my: initial loss")
def initial_loss_near_uniform():
    loss, expected = initial_cross_entropy(), math.log(4.0)
    return CheckResult(abs(loss - expected) <= 0.2, f"initial cross-entropy {loss:.4f}, expected about {expected:.4f}")

print(initial_loss_near_uniform.run({}, None))
```

For training code with several hooks, use `HookAdapter`:

```python
from gauntlet import CheckResult, check
from gauntlet.preflight import HookAdapter

hooks = HookAdapter({
    "loss": lambda batch, mask: 1.0,
})

@check("my: response-token loss")
def response_only_loss():
    full = hooks.call("loss", [0, 1, 2], mask="all")
    response = hooks.call("loss", [0, 1, 2], mask="response")
    return CheckResult(abs(full - response) < 1e-6, f"full {full:.6f}, response {response:.6f}")

print(response_only_loss.run({}, None))
```

`FingerprintedCheck(fn, config)` freezes configuration a check reads into the spec hash, for checks
built in a loop from settings.

### A preflight for a new training code

Write one check for each way your harness can silently train a different experiment:

1. **Data.** No evaluation item appears in training, and the development and held-out splits are
   disjoint.
2. **Loss.** The training loss equals the formula you think it is. The calibration study compares
   CE plus the Brier term computed from softmax probabilities with the same term computed from
   logits; the wrong one would train a different treatment.
3. **Metric.** A hand-computed example scores correctly. ECE from 15 bins must not silently become
   10 bins.
4. **Initialization.** The untrained loss is near the uniform value, such as `ln(4)` for four
   classes.
5. **Gradients.** The first few steps are finite and reach only trainable parameters.
6. **Learning.** A fixed batch can be fit below its initial loss.
7. **Replay.** The same seed and candidate return the same metrics twice.

If a check is too expensive to run before every rung, make it a small probe. The point is to catch a
broken harness before the expensive run, not to reproduce the run.

## Reading the ledger

The ledger is a JSONL file. Use `Ledger` rather than parsing it by hand. `Ledger` is what `run_study`, `open_confirm_split`, and `register_study` use while they hold the run directory's lock. Code that calls `Ledger.open` or `Ledger.append` directly takes no lock, so write to a run directory only through those entry points. The supported way to write to a run directory is the names exported from `gauntlet` itself; functions inside its submodules are internal and may change. Reading a finished run with `Ledger.open`, as below, is fine. Run the quickstart with
`uv run python -m examples.quickstart --run` first. This reads the run it writes to
`runs/tiny-lift`:

```python
from gauntlet import Ledger

ledger = Ledger.open("runs/tiny-lift/ledger.jsonl")
print("runs", len(ledger.run_records()))
print("held-out openings", ledger.sealed_open_count())
print("spent", ledger.spent_budget())
print([record["payload"]["action"] for record in ledger.events("gate")])
```

```text
runs 36
held-out openings 1
spent 7.0
['promote', 'promote', 'confirm']
```

The event types are `registration`, `preflight`, `run`, `gate`, `sealed_open`, and `verdict` in a run ledger. The campaign record also has `continued` for a campaign that continues an earlier one. The sidecar `checkins.jsonl` is its own hash-chained ledger with `checkin` and `spend` events. Each record has a sequence number, the previous record's hash, and its own hash. Do
not edit the file by hand; a broken chain makes the study `INADMISSIBLE`.

## Other names in `gauntlet`

A first study imports only what [The shape of a Study](#the-shape-of-a-study) shows, plus
`EvaluationResult`, `Ladder` and `Rung` or the named rungs, `Guard`, `check` and `CheckResult` for
its own checks, `run_study`, and `Verdict` to read the result. `register_study`, `open_confirm_split`, and `Ledger` for reading come next.
The package also exports building blocks that a study does not need. They are kept for the
simulations, the tests, and code that builds its own ledgers, and they may change:

| Group | Names |
| --- | --- |
| Simulated evaluators | `SyntheticEvaluator`, `SyntheticArmEvaluator`, `SyntheticEffect` |
| Gates | `decide_gate`, `GateConfig`, `GateDecision`, `GateAction`, `EffectEstimate` |
| Statistics | `paired_t_test`, `paired_bootstrap`, `cluster_bootstrap`, `analyze_sample`, `PairedSample`, `power_of_test`, `required_sample_size` |
| Plan and checks | `check_study`, `split_disjointness_check` |
| Review and check-ins | `CheckIn`, `Ask` |

## Construction errors and fixes

The constructor and the plan checks raise `ValueError` with a suggested fix. These are common.

| Message | Fix |
| --- | --- |
| `claim cannot be confirmed with this ladder: ... Raise seeds to N, raise smallest_effect, or lower expected_seed_sd.` | Do one of those three; if the ladder's `items` does not divide by N, take the next seed count that does. The number is the seed count the current claim needs at `expected_seed_sd` times `sd_safety_margin`, the SD the confirm rung's power check uses. |
| `budget X cannot reach the confirm rung: the rung costs sum to Y.` | Raise the budget to `Y`, drop a rung, or lower the rung costs. |
| `development and held-out splits overlap on N items, for example ...` | Move the overlapping items to one split. The held-out split must be truly held out. |
| `all rungs must use the same number of seeds in confirm mode` | Give every rung the same `seeds`. Use `seed_cap` for extensions. |
| `the confirm rung runs its full seed count; set seed_cap equal to seeds` | Remove the confirm rung's cap or set it to `seeds`. |
| `examples (X) must be divisible by the seed cap (Y)` | Change `examples` or the cap so each seed cluster has the same number of items. |
| `seeds (X) cannot exceed examples (Y)` | Add items or lower the seed count. |
| `a ladder needs exactly one confirm rung` | Mark exactly one rung, the last, as `role="confirm"`. |
| `the first rung must be the screening rung` | Set the first rung's role to `"screen"`. |
| `rung scales must not decrease` | Raise the later scale or lower the earlier one. |
| `unsupported claim test: ...; use 'paired_t'` | Set `Claim(test="paired_t")`. |
| `baseline and treatment arms must have different names` | Rename one arm. |

## Limits and assumptions

- **The confirm test is a paired t-test.** It tests the mean of the seed-level paired differences
  and assumes they are independent across seeds and roughly symmetric. The interval is exact under
  normal differences. `study.check()` runs the same t interval through a deterministic whole-ladder
  simulation with the runner's stop before each rung, and a test holds it to the real runner's
  rate.
- **Skew is checked, not cured.** The skew check withholds a verdict when the observed differences
  are visibly skewed. It cannot see a rare failure that no seed happened to hit, and with fewer
  than eight seed pairs it does not run.
- **The intervals cover seeds unless you say otherwise.** By default the verdict uses the
  seed-only interval and describes the items that were run. `Claim(covers="seeds_and_items")`
  decides the verdict with the interval that also counts the choice of
  items. That interval assumes the items are a random sample of the items you care about and that
  seeds and items simply add. It says nothing about items of a different kind.
- **Right-or-wrong scores bend the item interval.** With a 0-or-1 metric and a baseline far from
  50% right, the interval that counts items confirms or refutes a treatment that does nothing 3% to
  9% of the time, not 2.5%. The summary and the pilot warn and say what to do; the rule itself is
  unchanged. See
  [Right-or-wrong scores and a baseline far from 50%](#right-or-wrong-scores-and-a-baseline-far-from-50).
- **The noise prior matters.** The constructor sizes the plan from `expected_seed_sd`. Before each
  rung, the power check recomputes the seeds needed from the previous rung's measured SD times the
  safety margin, and a study that needs more than the rung's cap stops as `UNAFFORDABLE`. At a
  noise level that only just fits the seed count, this stop is the main cost in power. Report it as
  a stopped study, not a result.
- **Every published rate comes from the runner.** `gauntlet.simulation`
  and `gauntlet.item_simulation` build real `Study` objects around a simulated evaluator and run
  them through the same runner on an in-memory ledger.
- **One confirm look.** Screens do not contribute to the final error rate because only the confirm
  rung makes the claim. There is no alpha-spending across multiple confirm looks in this version.
- **One study, one claim.** The design compares exactly two arms. It does not test interactions,
  multiple treatments, or a family of metrics. A family of claims needs a family-level correction
  outside the Study.
- **No scheduler.** The evaluator runs in your process. A GPU job, a remote queue, or a long training
  run is your code. Resume is a second `run_study` call with the same directory.
- **Some mistakes are only flagged, not stopped.** The split warning comes from the pilot, so
  `study.check(pilot=False)` skips it, and an evaluator that reads the right split on development
  rungs but other data at confirm passes it. The near-duplicate warning sees case and
  whitespace only; paraphrases, punctuation, and copies with different ids get through, so give
  copies one `cluster_key`. `held_out_used_once` sees only ledgers under its directory, allows the
  same spec in a new directory, and misses a held-out split with one item changed. It catches the
  same items reordered, renamed, or under another `cluster_key` when the earlier study ran with this
  version of the guard. An earlier ledger from before this version stores only the key-based digest,
  so it catches only the same keys. It counts a torn opening line as an opening.
- **Cutting a ledger after its held-out opening repeats the look without a campaign.** Keep the study's
  `sealed_open` line, delete its held-out run records and its verdict, and rerun: the held-out split is
  evaluated again, and no check in a plain run notices. Inside a campaign the cut is refused: the campaign
  records each held-out run and verdict on the confirm rung as the ledger writes it, whatever the split is
  called. The exception is a crash after such a write and before its campaign record, followed by a cut of
  that ledger record, which still repeats the look.
- **A campaign lives in a directory you control.** It does not protect against a second campaign
  folder, a run directory outside every campaign, never passing `campaign=`, deleting or cutting the
  end of `campaign.jsonl`, or editing its last line and recomputing that hash. An item whose
  content was edited counts as new, and so does data someone explored without recording it. Outside a campaign, rerunning a finished study returns its stored verdict
  without checking any record. A crash between a study write and its campaign record, followed by a cut of
  that entry, can repeat a look. Closing these needs a process that holds the record and the held-out items out of your
  code's reach.
- **File tracking stops at Python source.** With `checks=` or `harness=` on a Study, Gauntlet hashes
  the project modules your evaluator and checks reach through their globals; a Climb does the same for
  modules `score` reaches, plus its `harness=` files. A notebook, a data or config file, or a module
  imported inside a function changes silently unless you list it under `harness=`.
- **The ledger stores `info`.** Do not put secrets or restricted data in `EvaluationResult.info`; it
  is written to disk.
- **Check-ins are commentary.** A `CheckIn` is a bounded note tied to a spec and a snapshot of the
  campaign and run ledgers, not evidence: nothing checks its text against the ledger, and asks are
  not enforced. Staleness counts records added to the campaign and its variant or study ledgers; a
  ledger that was cut back or replaced is reported as missing. Recorded job dollars and duration are
  supplied by the caller through `Campaign.record_spend`; Gauntlet does not verify them, and cost
  units remain separate.
- **Continuation depends on the linked records.** A continued campaign stores a relative link to its
  old record and rechecks the chain when it opens; moving, changing, or damaging an old campaign stops
  the new campaign until it is restored or a new campaign continues the updated record.
- **A verdict is not a proof.** It is a decision under the declared model, data, and file hashes. It
  can be wrong if the assumptions are wrong, and it says nothing about whether the question was
  worth asking.

## Known limits

These are documented, not fixed:

- For small effects, set `expected_item_sd` from development data: with a smallest effect of 0.0001, the default item SD of 0.5 makes `check()` print an `out of range` line in place of its item advice, even when the study itself could run to a verdict.
- Not tested: the seed-and-item interval may still be too narrow when items are duplicated or correlated, when seeds depend on one another, or with lopsided right-or-wrong scores beyond the one simulated model in [Right-or-wrong scores and a baseline far from 50%](#right-or-wrong-scores-and-a-baseline-far-from-50).
- Not tested: the seed-and-item interval may be wider than it needs to be when seed-by-item interactions are very noisy, or with very few seeds or items.
- Keep scores in natural units: multiplying a constant-difference refutation by 1e43 makes floating-point rounding look like seed skew, and the skew check withholds the verdict.
- A `GauntletInternalError` means a bug in Gauntlet's deciding code, with no verdict recorded; report it, upgrade, and rerun the same command to resume without a second held-out look.
- Run studies with `-m` consistently; a by-path launch can choose a longer module name when a parent directory comes before the package root on `sys.path`.
- Legacy specs that pin absolute harness paths, such as calibration, can get a different hash in a different checkout directory.
