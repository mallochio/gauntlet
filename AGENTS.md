# Agent notes

When a change affects Gauntlet's public API, the install steps, or what Gauntlet enforces, update `skills/gauntlet/SKILL.md` in the same change so it matches the code and docs.

`skills/gauntlet/` is the source for the personal `gauntlet` skill. After the change merges to `main`, copy the skill directory into the User Skills repository (`https://ampcode.com/git/@mallochio/-/skills`, path `gauntlet/`), add the header marking it generated from `mallochio/gauntlet` at the new `main` commit, and push. Do not edit the User Skills copy directly; make changes here first.
