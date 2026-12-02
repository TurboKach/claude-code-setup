### `skills/feature-workflow/SKILL.md:110` — codex verdict files live in the session scratchpad, which can be cleared

**What.** The verdict size contract writes each round's full `codex-challenge.sh`
output to a file in the session scratchpad. Since Claude Code 2.1.325 the system
prompt tells Claude to keep files it will want out of the scratchpad, because the
folder "can be cleared".

**Why deferred.** The handoff brief (same mechanism, needed by a later session)
moved to `docs/prompts/<feature>-handoff.md`. Verdict files are read inside the
same session — by `codex-triage` and by the stage-5 union question — and the
2026-11-16 pipeline-watch report found no "No such file" error on a scratchpad
codex file. No failure, so no change yet.

**Context.** The scratchpad clearing trigger is not documented. Masters already
write verdicts to other places (`/tmp/<ticket>/`, `~/Dev/handoffs/`, `.scratch/`,
`.git/codex-out/` — pipeline-watch 11-16 D1).

**Depends.** A measured missing-verdict event, or a doc that says when the
scratchpad is cleared.

**Effort.** One sentence in SKILL.md:110 plus the `--out` examples; analyze-arcs'
`--out` path check (`analyze.py`) would need the new location.
