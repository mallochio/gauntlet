# gauntlet-ml

> **Experimental.** Gauntlet is a research prototype. Its API may change, and a verdict is a decision
> under the assumptions you declare, not proof of a claim.

Gauntlet turns an ML experiment's spec sheet into code: a falsifiable claim, the checks your training
code must pass, and a ladder of compute steps with power checks. It runs the cheap steps first, stops
when the claim is hopeless, opens the held-out split once, and writes a sealed verdict to a
tamper-evident ledger.

```bash
pip install gauntlet-ml                 # the core: standard library only
pip install "gauntlet-ml[dspy]"         # a Study about a DSPy program: from gauntlet.dspy import Study
pip install "gauntlet-ml[gepa]"         # a Search treatment that runs GEPA's optimize_anything first
```

- [The guide](examples/README.md) walks through writing a study from the template.
- [The reference](docs/reference.md) lists every field, check, and message.
- [The DSPy layer](src/gauntlet/dspy/README.md) covers studies about DSPy programs.

Gauntlet started as `gepa.oa.study` in a fork of [GEPA](https://github.com/gepa-ai/gepa) and keeps
that history. It imports GEPA only for the optional search step and copies no GEPA code.
