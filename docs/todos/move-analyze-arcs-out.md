### Move `analyze-arcs` out of the kit

**What.** Remove `skills/analyze-arcs/` from the kit and have the installer delete the copy it put
on users' machines.

**Why.** A file belongs in the kit when a reader needs it to have the pipeline working. No skill,
agent or hook calls this one: it measures how well the pipeline runs, and its pin rules carry this
repo's own switch dates. Users also get an update notice for every change to it.

**Context.**
- `install.sh`: drop it from the skills loop; add a retired-skills list next to `RETIRED_AGENTS`
  (exact names, backup first) with a test. Only agents and hooks can be retired today.
- Trap: once retired, every `install.sh` run deletes `~/.claude/skills/analyze-arcs`. The
  maintainer's own copy must live under another name or path before this ships.
- `bashEditDiffEnabled: true` is set for this tool alone. Drop it from `settings.example.json` and
  `install.sh`; leave the value in settings that already have it.
- Docs that name it: `README.md`, `INSTALL.md`, `docs/references.md`, `.gitignore`.
- Its own deferred items leave with it: `analyze-arcs-*.md`, `escape-rate-metric.md`,
  `semantic-round2-deferred-p1s.md`, and the analyzer parts of `deferred-opus-executors-arc.md`,
  `deferred-pipeline-gaps-arc.md` and `doctrine-line-test-pass.md`.

**Depends.** The Opus and Sonnet 5.6 comparison (2026-12-23), which uses the tool, and its new home
being in use.

**Effort.** One short session.
