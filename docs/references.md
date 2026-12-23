# References

Sources this kit's doctrine is built on. Facts you can't infer from the code —
not a reading list.

> **Doctrine validated against Claude Code v2.1.354 — 2026-12-22.**
> Re-check when `claude --version` has moved: read the changelog from the stamped
> version forward, decide what it means for the pipeline, then re-stamp this line.
> The claims in *Harness* below are version-dependent; the rest are not.

## Harness — authoritative, version-dependent

Anything about how Claude Code itself behaves (spawn semantics, settings, agent
frontmatter, worktrees, permissions) comes from here and nowhere else.

- What's new, weekly digest — <https://code.claude.com/docs/en/whats-new>
  (per-week detail at `.../whats-new/2026-wNN`)
- Changelog — <https://code.claude.com/docs/en/changelog>
  (raw source, easier to diff: <https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md>)
- Docs index for agents — <https://code.claude.com/docs/llms.txt>
- Subagents — <https://code.claude.com/docs/en/agents>
- Worktrees — <https://code.claude.com/docs/en/worktrees>

### Version-dependent claims encoded in this kit

| Claim | Since | Encoded in |
|---|---|---|
| `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` required for the task tools (2.1.268 restates it: without it they are offered only on Claude 3.x, Opus 4.0–4.7, Sonnet 4.0–4.6, Haiku 4.5) | 2.1.233 | `settings.example.json` |
| Teammate-model `/config` setting removed | 2.1.234 | `global/CLAUDE.md` |
| Subagents running at once in a session: default 64 (32 with 4 GB of memory or less); `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` sets another | 2.1.349 | `global/CLAUDE.md`, `skills/agent-teams/` |
| A `maxTurns` stop returns partial output, resumable via `SendMessage` | 2.1.246 | `global/CLAUDE.md` |
| `CLAUDE_CODE_SUBAGENT_MODEL` is a default; pins and agent `model:` win | 2.1.251 | `settings.example.json`, `global/CLAUDE.md` |
| Claude Fable 5.2 is the default `fable` model (Fable 5.1 before 2.1.321); the alias is deliberately unpinned | 2.1.321 | `README.md` |
| `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` overrides every pin — never set it | 2.1.257 | `global/CLAUDE.md` |
| Subagents auto-continue after a mid-stream cutoff (sleep, dropped connection, server error) | 2.1.257 | `global/CLAUDE.md` |
| Built-in `Explore` runs on the session model capped at Opus | 2.1.198 | `global/CLAUDE.md` |
| Auto mode prompts once before the first file read outside the working directories (`permissions.blockReadsOutsideWorkingDirectories`, changelog only, untested against pinned review worktrees) | 2.1.257 | nothing yet — hypothesis |
| Frontmatter `model:` on skills and commands is honored in interactive sessions (was silently ignored); no kit skill sets one | 2.1.259 | nothing yet — lever, not doctrine |
| No mode auto-approves the plan prompt in an interactive session; bypassPermissions only stops plan mode blocking edits, `--permission-prompts none` is print-mode only, and only the user leaves plan mode without approving (Shift+Tab) — docs `permission-modes`, `cli-reference` | 2.1.260 | `global/CLAUDE.md` AFK gate, delegated-approval branches |
| Background commands started by subagents no longer stop at one hour (was `CLAUDE_SUBAGENT_BG_SHELL_MAX_MS`) | 2.1.260 | `hooks/subagent-no-background.sh` — an orphaned loop is now unbounded, so subagents get no `run_in_background` at all |
| Fork mode is on by default in interactive sessions, so every spawn is a background subagent; a background subagent's background commands keep running past its final response (only a foreground subagent's are ended there) — docs `sub-agents`, `tools-reference` "Background commands" | 2.1.232 | `hooks/subagent-no-background.sh`, `skills/feature-workflow/SKILL.md` |
| `BASH_DEFAULT_TIMEOUT_MS` is the timeout when Claude passes none (120000 out of the box); the ceiling is the larger of it and `BASH_MAX_TIMEOUT_MS`; a command past its timeout is auto-backgrounded unless it starts with `sleep` (that one is killed), pipelines and `git` compounds included — docs `env-vars`, `tools-reference` "Bash tool behavior"; every timed-out command in 2.1.289–2.1.314 transcripts was moved, none killed | 2.1.260 | `settings.example.json` (900000) |
| Hook input carries `agent_id`/`agent_type` only inside a subagent, and settings.json `PreToolUse` hooks run before every tool a subagent uses — docs `hooks`, `sub-agents` | 2.1.260 | `hooks/subagent-no-background.sh` |
| A background subagent keeps `Monitor` and `TaskStop` unless the definition's `tools:` list drops them — the kit's executor/fixer lists do, so the harness's "use Monitor" block message points at a tool they lack — docs `sub-agents` | 2.1.260 | `hooks/subagent-no-background.sh` rule B (the hand-rolled substitute is denied) |
| `bashOutputMaxChars` sizes the inline ceiling for a valid Bash result and the read-back window together (default ~30,000, max 128,000; `BASH_MAX_OUTPUT_LENGTH` is then ignored; a failing result stays at ~10,000 with no file path) — docs `tools-reference` "Output limits" | 2.1.261 | `settings.example.json` (30000), `install.sh` |
| `/skill-doctor` lists loaded skills that go unused and what they cost in context | 2.1.261 | nothing yet — lever, run it once per install |
| The auto-mode system-prompt block tells the model to read and edit through Bash (`cat`, `sed`, heredocs, short scripts) instead of Read/Edit/Write — read from the binary, not in the changelog, present since at least 2.1.266 | ≤2.1.266 | `skills/analyze-arcs/scripts/analyze.py` reads the harness's changed-file record (the Edit/Write check alone is blind) |
| `effort:` frontmatter on subagents, skills and commands was silently ignored on models whose default effort is pinned (Opus 4.7, Opus 4.8, Fable 5); honored from here | 2.1.267 | `agents/*.md` `effort:` lines |
| `maxEffortLevel` (top-level or per model under `modelSettings`) caps effort on every provider; the lowest cap from any scope applies | 2.1.267 | nothing yet — lever |
| A running session could silently switch to the organization's default model when another Claude Code process refreshed a stale model-access entry (fixed) — a `model seen` mismatch in an analyze-arcs report from before this is not evidence against the pins | 2.1.268 | `skills/analyze-arcs/SKILL.md` limits |
| The `opus` alias resolves to Opus 5.6 when `ANTHROPIC_DEFAULT_OPUS_MODEL` is unset (on Enterprise, once an admin allows it); the kit no longer pins it and `install.sh` removes its earlier `claude-opus-5` pin — docs `model-config` | 2.1.354 | `settings.example.json`, `install.sh` |
| The "Delivering work" system-prompt block (keep going, ambiguity calls) is gated on Fable 5.1 or a flag, not Opus 5.5 — read from the 2.1.280 binary, and absent from an Opus 5.5 session's prompt; a Fable 5.2 session carries the same guidance as a "# Finishing work" block (capability `fable_5_2_prompt_bundle`, seen in a 2.1.321 session) | 2.1.280 | `global/CLAUDE.md` keep-going line |
| The `sonnet` alias resolves to Sonnet 5.6 (`claude-sonnet-5-6`), which runs at `medium` effort by default — docs `model-config` | 2.1.354 | `agents/step-executor.md`, `agents/team-executor.md`, `agents/fixer.md`, `global/CLAUDE.md` |
| A subagent's `effort:` frontmatter overrides the session level, and without it the subagent inherits the session's (docs `sub-agents`); the level a model runs at comes from `modelSettings.<id>.effortLevel` — a top-level `effortLevel` doesn't count for Opus 5.5 or later models — else the model default, `medium` for Opus and Sonnet 5.5 and later (docs `model-config`, "Adjust effort level") | 2.1.284 | `settings.example.json`, `install.sh`, `agents/*.md` |
| A saved effort belongs to one model version: a level saved for Opus or Sonnet 5.5 does not apply to 5.6, which starts at `medium` — changelog 2.1.354; a fresh session ran `step-executor` on Sonnet 5.6 at `medium` with `high` saved for 5.5 | 2.1.354 | `install.sh` copies the 5.5 level to 5.6 |
| In an unattended session (`-p`, Agent SDK, CI, cloud) a `run_in_background` Bash is stopped at its `timeout` — when the call passes none, the larger of 30 min (10 min in a `-p` run whose prompt is text) and `BASH_DEFAULT_TIMEOUT_MS`; max the larger of 2 h and `BASH_MAX_TIMEOUT_MS` — and Claude is notified; terminal, desktop app and VS Code sessions have no limit — changelog 2.1.288; the default read from the 2.1.285 binary | 2.1.288 | `skills/feature-workflow/SKILL.md` codex-run and full-suite launches |
| `bashEditDiffEnabled`: the harness records the files a Bash command changed (git working tree, ≤200 absolute paths in the transcript's `toolUseResult.bashEditDiff.changedFiles`, also passed to PostToolUse Bash hooks); default on only in auto/bypass mode; never surfaced to the model; no record for a command that exits non-zero or runs `run_in_background` — read from the 2.1.269 binary and verified in a headless and an interactive session 2026-09-12 | 2.1.269 | `settings.example.json` (true, every mode), `skills/analyze-arcs/scripts/analyze.py` |
| A Monitor call also fires `PreToolUse` hooks matched to `Bash`, as `tool_name: "Bash"` with only `{command, description}` — nothing in the input or the transcript tells it from a Bash call yet, and an `if: "Monitor"` condition never fires under a `Bash` matcher; a handler whose matcher covers both (`Bash|Monitor`) runs once, with `tool_name: "Monitor"` and `timeout_ms` — changelog 2.1.314; measured with headless probes on 2.1.316 | 2.1.314 | `settings.example.json`, `install.sh` (moves the hook out of a `Bash` group) |
| Compaction can drop an invoked skill's text entirely — the docs promise its first 5,000 tokens back, but a 2.1.309 Desktop master compacted at 967k got none of `feature-workflow` back and never reloaded it, while CLAUDE.md came back in full; idle compaction (≥200k context, ~1 h idle, one-hour cache, auto-compact on) now also runs in Desktop's Code tab and VS Code — docs `skills` "Skill content lifecycle", `settings-reference` `idleCompaction` | 2.1.314 | `global/CLAUDE.md` Pipeline bullet |
| A background subagent's foreground shell command is moved to the background once it has run 3 minutes, whatever `timeout` the call passes — a `timeout 600` wait was moved too — and a completion notice follows — changelog 2.1.318; measured with a `step-executor` on 2.1.321 | 2.1.318 | `agents/*.md` wait bullet, `hooks/subagent-no-background.sh` deny texts, `global/CLAUDE.md` watchdog, `skills/feature-workflow/SKILL.md` codex run |
| A `SessionStart` group with matcher `compact` runs after auto or manual compaction, and its stdout reaches Claude — docs `hooks` | 2.1.321 | `hooks/skill-reload-after-compact.sh`, `settings.example.json` |
| Settings hooks also run inside subagents, with `agent_id` and `agent_type` in the input (post-compaction `SessionStart` too, since 2.1.323) — docs `hooks`; whose transcript a subagent's `SessionStart` names in `transcript_path` is not documented | 2.1.323 | `hooks/skill-reload-after-compact.sh` (silent when `agent_id` is set) |
| On 1M-context models (Opus 4.7+, Sonnet 5+, Fable, Haiku 5.5) the default `auto` window is 400K: compaction runs near 367K; `autoCompactWindow` (capped at the model's window, overridden by a per-model `/autocompact` value, `--autocompact` and `CLAUDE_CODE_AUTO_COMPACT_WINDOW`) sets it for every model, and compaction then runs ~33k below it — docs `model-config` "Compaction near 400K on a 1M model", `settings-reference`. A Desktop session follows its bundled Claude Code version; Desktop Project threads honor the user-settings key (threads on a bundled 2.1.335 compacted at 567–570k) | 2.1.334 | `settings.example.json`, `install.sh` (`autoCompactWindow: 600000`) |

## Model behavior — what the pipeline is tuned against

Each entry carries the page's publish date, or the day the kit last read it
when the page states none. The guides are revised as models ship, so an old
*read* date means re-read before citing.

- Prompting Claude Opus 5.6 *(read 2026-12-22)* —
  <https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6>
  Start at `medium`; levels are not equivalent to 5.5's. Checks its own work
  more, can stop over another agent's objection, follows style rules literally.
  Claude Code doesn't need the page's prompts.
- Prompting Claude Sonnet 5.6 *(read 2026-12-22)* —
  <https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-6>
  Start at `medium`; can leave failures and assumptions out of its reports.
- Getting the most out of Opus 5.6, claude.dev *(published 2026-12-21)* —
  <https://claude.dev/blog/getting-the-most-out-of-opus-5-6/>
  Suggests Opus at `medium` for common features and bug fixes too; the kit
  keeps Sonnet for well-scoped steps, as the model-selection docs do.
- Prompting Claude Sonnet 5.5 *(read 2026-09-29)* —
  <https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-5>
  Agentic coding and multistep tool use: start at `medium` for well-specified
  tasks, move to `high` for harder or longer ones.
- Building with Claude Sonnet 5.5, claude.dev *(read 2026-09-29)* —
  <https://claude.dev/blog/building-with-claude-sonnet-5-5/>
  In Claude Code it runs at medium effort by default.

- Prompting Claude Opus 5.5 *(read 2026-09-23)* —
  <https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5>
  Default effort `medium` (≥ Opus 5 at `high` on coding); thinks more per turn
  than Opus 5 at the same level; sometimes ends a turn to report instead of
  continuing — name the stops you want; can't read Fable thinking blocks, so a
  mid-session `/model` switch from Fable drops earlier reasoning.

- Opus 5 prompting guide *(read 2026-09-01)* —
  <https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5>
  Over-verifies when the prompt also demands verification; delegates to subagents
  readily (cap it); review accuracy holds at medium/low effort; review prompts
  should ask for everything and filter in triage.
- Prompting Claude Fable 5.1 *(read 2026-09-02)* —
  <https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-1>
  Start at `high`; `medium` ≈ Fable 5; `low` often beats Opus/Sonnet on cost per
  task (untested here — the planning-role experiment is the first measurement).
  Fable 5 prompts should perform well unchanged per the guide's own qualifier,
  though it documents several behavior shifts worth checking (see next entry).
  Hypothesis, unverified: Claude Code already injects this guide's snippets
  (progress updates, tool-call batching, finish-the-whole-task, delivering-work
  scope), so the kit does not repeat them.
- What's new in Claude Fable 5.1 *(read 2026-09-02)* —
  <https://platform.claude.com/docs/en/models/fable-5-1/whats-new-fable-5-1>
  Cache reads $0.25/MTok; behavior shifts vs Fable 5 (fewer progress updates,
  one tool call per turn in coding loops, whole-file rewrites, extra tests and
  scope).
- Deliberate deviation: this kit keeps per-unit disposable agents because
  measured burn grows with agent lifetime (see the token-discipline rules).
  Evidence-backed, not an oversight.
- The new rules of context engineering for Claude 5 *(published 2026-07-24)* —
  <https://claude.com/blog/the-new-rules-of-context-engineering-for-claude-5-generation-models>
  Trust the model's judgment over prescriptive style rules; keep `CLAUDE.md` to
  gotchas.

- Using Claude Code: Spending your effort *(published 2026-09-25)* —
  <https://claude.dev/blog/spending-your-effort/>
  Effort buys verification and edge-case testing, not a better approach; with a
  detailed spec, outputs converge across levels and only wall time changes; the
  author implements at low and verifies at high, and names the brownfield bug fix
  as the high-effort case (reproduce first, check the test catches the bug).
  The kit runs Sonnet executors at `medium` and `fixer` at `high`.

## Patterns — priors and measured tradeoffs, not harness facts

The [Claude Cookbook](https://platform.claude.com/cookbook/) is API / Agent SDK /
Managed Agents territory. Read it for orchestration shapes and cost evidence;
**never** cite it for how Claude Code behaves — a Managed Agents field is not a
subagent setting. (No `llms.txt`; fetch the index page.)

- [`plan-big-execute-small`](https://platform.claude.com/cookbook/managed-agents-cma-plan-big-execute-small)
  — frontier coordinator + cheap workers vs. a rigor-matched solo-frontier
  control, with real bills. This kit's Opus-planner / Sonnet-executor split, tested.
- [`patterns-agents-orchestrator-workers`](https://platform.claude.com/cookbook/patterns-agents-orchestrator-workers)
  — the delegate-and-synthesize pattern behind the fan-out.
- [`patterns-agents-async-multi-agent-orchestration`](https://platform.claude.com/cookbook/patterns-agents-async-multi-agent-orchestration)
  — peer messaging through a hub, and spawned async subagents.
- [`tool-use-context-engineering-context-engineering-tools`](https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools)
  — memory / compaction / tool-clearing, and what each costs. The token-discipline rules.
- [`patterns-agents-evaluator-optimizer`](https://platform.claude.com/cookbook/patterns-agents-evaluator-optimizer)
  — generator + evaluator loop. The review → fixer cycle.
- [`managed-agents-cma-verify-with-outcome-grader`](https://platform.claude.com/cookbook/managed-agents-cma-verify-with-outcome-grader)
  — grade-and-revise until it passes. The shape of the codex gate.
- [`cost-optimization-cost-optimization`](https://platform.claude.com/cookbook/cost-optimization-cost-optimization)
  — eval-driven cost levers, applied one measured change at a time.
- [`claude-agent-sdk-08-dynamic-workflows`](https://platform.claude.com/cookbook/claude-agent-sdk-08-dynamic-workflows)
  — parallel verifier/skeptic subagents; the Workflow tool's shape.

## Checking these links

All URLs above returned 200 on 2026-09-26. A 404 in a references file is worse
than no references file, so re-check with the stamp:

```sh
grep -oE 'https?://[^)> ]+' docs/references.md | sort -u \
  | while read -r u; do printf '%s %s\n' "$(curl -s -o /dev/null -w '%{http_code}' -L "$u")" "$u"; done
```
