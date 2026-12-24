# Tech debt

Index of project-level deferred work. Each task's full context lives in its own file
under `docs/todos/` so a session only pays for the entries it touches.

Maintenance rules:

- New TODO = create `docs/todos/<slug>.md` with full context (What/Why/Context/Depends/Effort)
  + add ONE index line here — never inline task bodies in this file.
- Completed TODO = delete its file + its line.

## P2

- **Move `analyze-arcs` out of the kit** — nothing in the pipeline calls it; needs a retired-skills list in `install.sh` → docs/todos/move-analyze-arcs-out.md
- **`agents/codex-triage.md` — must-fix calls vary between two runs of the same round** — two Sonnet 5.5 runs disagreed on 32–50% of must-fix lines (confounded); measure, then tighten P1/P2 → docs/todos/codex-triage-must-fix-variance.md
- **`install.sh:177` — `RETIRED_AGENTS` entries aren't validated as plain basenames** — `RETIRED_AGENTS` array isn't checked for being a bare filename → docs/todos/install-sh-177-retired-agents-basename.md
- **`install.sh:164-168` vs `install.sh:178-185` — no disjointness check between shipped and retired agents** — Copy loop over `agents/*.md` runs before the retirement-prune loop, no disjointness check → docs/todos/install-sh-no-disjointness-check.md
- **`install.sh:116-117` — append idempotency check requires an exact `## Feature workflow` heading** — `--claude-md=append` idempotency check matches only the literal `## Feature workflow` line → docs/todos/install-sh-append-idempotency-check.md
- **`install.sh:113-132` — `elif awk ...` misreads a missing file as "not found," and the scan/backup/append aren't atomic** — `elif awk` misreads a missing CLAUDE.md as heading-not-found; scan/backup/append aren't atomic → docs/todos/install-sh-append-not-atomic.md
- **`INSTALL.md:19` — Step 0 detection hardcodes `~/.claude`, not `CLAUDE_HOME`** — Step 0 detection hardcodes ~/.claude while install.sh honors CLAUDE_HOME → docs/todos/install-md-step0-claude-home.md
- **`skills/feature-workflow/SKILL.md:17` — mixed dependency graph relies on a derived precondition** — Stage 3's mixed dependency graph relies on a derived precondition, not a stated one → docs/todos/feature-workflow-mixed-dependency-graph.md
- **`skills/feature-workflow/SKILL.md:110` — no fallback if real+regression lines alone exceed the cap** — No fallback when real+regression lines alone exceed the verdict size cap → docs/todos/feature-workflow-verdict-cap-fallback.md
- **`install.sh:429` — `register_hook` stores hook command paths unquoted** — a `CLAUDE_HOME` with a space splits every kit hook's command and it silently no-ops → docs/todos/install-sh-hook-command-unquoted.md
- **`skills/feature-workflow/SKILL.md:83` — unattended `claude --bg` handoff may be refused by the auto-mode classifier** — a same-shape launch was denied as "Create Unsafe Agents"; unverified under delegated approval → docs/todos/feature-workflow-bg-launch-classifier.md
- **`global/CLAUDE.md:12` — simplicity mnemonic cut, salience not replaced** — Simplicity mnemonic line was cut from CLAUDE.md, salience cue not replaced → docs/todos/claude-md-simplicity-mnemonic-cut.md
- **Deferred from the codex-challenge arc** — Standalone P2/test-gap/theoretical findings deferred after the stage-5 gate went clean → docs/todos/deferred-codex-challenge-arc.md
- **Deferred from the subagent no-background arc** — Standalone findings deferred after the stage-5 gate went clean across three rounds → docs/todos/deferred-subagent-no-background-arc.md
- **Deferred from the review-model-picker arc** — Standalone findings deferred after the stage-5 gate went clean across two model rounds → docs/todos/deferred-review-model-picker-arc.md
- **`skills/analyze-arcs/scripts/analyze.py` — plan-mode read flag tokenizer/window edges** — nine codex P2/theoretical shapes (`LC_ALL=C cat`, `cat<file`, `#` comments, `rg --files`, heredoc apostrophe…) → docs/todos/analyze-arcs-plan-mode-read-heuristics.md
- **`skills/feature-workflow/scripts/codex-challenge.sh` — elapsed-line accuracy gaps** — no timing line on setup exits; pinned runs exclude cleanup from the reported elapsed → docs/todos/codex-challenge-elapsed-accuracy.md
- **`skills/analyze-arcs/scripts/analyze.py` — code in `.claude/worktrees/` is not counted as product code** — `product_file()` exempts any `/.claude` path, so master-edit, call-line and plan-mode checks miss worktree sessions → docs/todos/analyze-arcs-worktree-paths.md
- **`skills/analyze-arcs/scripts/analyze.py` — ExitPlanMode wait-time flag pairs by time, not call id** — a rejected exit is credited with a later approval's wait → docs/todos/analyze-arcs-exit-plan-wait-pairing.md
- **Deferred from the Opus-executors / master-model arc** — `--master` colon split on Bedrock IDs; analyze-arcs same-day pin cutover → docs/todos/deferred-opus-executors-arc.md
- **Stage 5 → push — no record of the verified HEAD, nothing checks it at push** — git-note record per verified commit (verdict, test counts, doctrine fingerprint) + a `git push` hook → docs/todos/verified-head-record.md
- **`skills/analyze-arcs` — no escape-rate metric for per-step codex rounds** — count stage-5 P0/P1 that slipped past their step's review, to judge per-step rounds on value → docs/todos/escape-rate-metric.md
- **Deferred from the pipeline-gaps arc** — Analyzer blind spots and limits; compaction keeps the full skill today, undocumented (re-measure after upgrades); auto-mode push ask; doctrine gaps → docs/todos/deferred-pipeline-gaps-arc.md
- **`global/`, `skills/*/SKILL.md`, `agents/*.md` — no line-test + provenance pass over the instruction text** — cut recaps, version stamps and measurement tails; split by file group, judge cuts for the Sonnet-read agent files → docs/todos/doctrine-line-test-pass.md
- **`skills/feature-workflow/SKILL.md:110` — codex verdict files live in the session scratchpad, which can be cleared** — moved only the handoff brief out (2.1.325); verdicts are read in-session, no failure seen → docs/todos/feature-workflow-scratchpad-verdict-files.md
