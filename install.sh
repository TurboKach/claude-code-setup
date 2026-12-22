#!/usr/bin/env bash
set -euo pipefail

# Claude Code parallel-multi-agent starter kit installer.
# Copies CLAUDE.md, the agent-teams skill, and the team-* agents into ~/.claude,
# backing up anything it would overwrite. The kit's default path (background
# subagents + Workflows) needs nothing else. This also merges the settings keys
# from settings.example.json: every key in that file's "env" block, added only
# if you haven't set your own value (CLAUDE_CODE_ENABLE_TODO_TOOLS for the task-list feature, the Sonnet
# subagent floor, BASH_DEFAULT_TIMEOUT_MS=900000 so a build or test run
# with no explicit timeout is not auto-backgrounded at 2 minutes, and
# CODEX_REVIEW_MODEL / CODEX_REVIEW_EFFORT for the codex cross-review gate),
# plus bashOutputMaxChars=30000 (a valid command result over 30k characters
# arrives as a file path + 2k preview instead of flooding the context; 2.1.261+) and
# bashEditDiffEnabled=true (the transcript records which files each Bash
# command changed, in every permission mode; /analyze-arcs reads it; 2.1.269+) and
# autoCompactWindow=600000 (auto-compaction near 567k instead of the 1M models'
# default near 367k; 2.1.334+).
# The master model (settings "model" + "modelSettings") is written only on an
# explicit --master answer; with no flag it is left alone and a one-line notice
# points at the recommendation when your settings don't already match it —
# unless --master=dont-ask recorded that recommendation in
# .claude-code-setup/master-dont-ask (a changed recommendation asks again).
# An effort saved for Opus or Sonnet 5.5 is copied to 5.6 on every run, unless 5.6 has its own.
# It also
# installs four hooks: a SessionStart hook that checks once a day whether this
# repo has moved past the SHA you installed (and stamps that SHA so the check
# has something to compare against), a SessionStart hook that names the session
# from its repo's CLAUDE.md "Session name:" line — see hooks/session-name.sh —
# a SessionStart hook (matcher compact) that reminds the session to reload the
# feature-workflow skill after a compaction — see hooks/skill-reload-after-compact.sh —
# and a PreToolUse hook on Bash (matcher Bash|Monitor) that denies run_in_background inside
# subagents — see hooks/subagent-no-background.sh.
#
# Flags (all optional — no flags reproduces the behavior above exactly; see
# --help). INSTALL.md's interactive wizard drives this script with them instead
# of reimplementing any of the above by hand.

usage() {
  cat <<EOF
Usage: install.sh [--opus-pin=MODEL_ID | --no-opus-pin] [--codex-model=MODEL_ID] [--claude-md=append|replace|leave]
                  [--master=recommended|keep|dont-ask|MODEL_ID[:EFFORT]]

No flags: leave the "opus" alias unpinned (it follows the latest Opus), install
CLAUDE.md only if none exists yet, and leave the master model untouched.

  --opus-pin=MODEL_ID    Setdefault ANTHROPIC_DEFAULT_OPUS_MODEL to MODEL_ID (never
                         clobbers an existing value).
  --no-opus-pin          Don't set ANTHROPIC_DEFAULT_OPUS_MODEL (the default).
  --codex-model=MODEL_ID Setdefault CODEX_REVIEW_MODEL to MODEL_ID instead of the repo
                         default (never clobbers an existing value).
  --claude-md=append     Append this repo's Feature workflow section to an existing
                         ~/.claude/CLAUDE.md (no-op if that section is already there).
  --claude-md=replace    Back up and overwrite ~/.claude/CLAUDE.md with this repo's copy.
  --claude-md=leave      Leave an existing ~/.claude/CLAUDE.md untouched.
  --master=recommended   Write settings.example.json's "model" (keeping a trailing [1m]
                         yours has) and each modelSettings.<id>.effortLevel,
                         overwriting existing values.
  --master=keep          Keep your "model" and saved efforts (no notice this run). As on every
                         run, a 5.5 effort is copied to 5.6 where 5.6 has none.
  --master=dont-ask      Same as keep, and record the current recommendation in
                         .claude-code-setup/master-dont-ask so no-flag runs stop
                         printing the notice until the recommendation changes.
  --master=MODEL_ID[:EFFORT]
                         Write "model" = MODEL_ID and, with EFFORT (low, medium, high,
                         xhigh), modelSettings.MODEL_ID.effortLevel = EFFORT.
                         recommended and MODEL_ID[:EFFORT] clear master-dont-ask.
EOF
}

OPUS_PIN=""
OPUS_PIN_SET=0
OPUS_SKIP=0
CODEX_MODEL=""
CODEX_MODEL_SET=0
CLAUDE_MD_MODE="auto"
MASTER=""
MASTER_SET=0

for arg in "$@"; do
  case "$arg" in
    --opus-pin=*) OPUS_PIN="${arg#--opus-pin=}"; OPUS_PIN_SET=1 ;;
    --no-opus-pin) OPUS_SKIP=1 ;;
    --codex-model=*) CODEX_MODEL="${arg#--codex-model=}"; CODEX_MODEL_SET=1 ;;
    --claude-md=*) CLAUDE_MD_MODE="${arg#--claude-md=}" ;;
    --master=*) MASTER="${arg#--master=}"; MASTER_SET=1 ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "install.sh: unrecognized flag: $arg" >&2
      usage >&2
      exit 1
      ;;
  esac
done

case "$CLAUDE_MD_MODE" in
  auto|append|replace|leave) ;;
  *)
    echo "install.sh: invalid --claude-md value: '$CLAUDE_MD_MODE' (expected append, replace, or leave)" >&2
    exit 1
    ;;
esac

if [ "$OPUS_PIN_SET" = 1 ] && [ "$OPUS_SKIP" = 1 ]; then
  echo "install.sh: --opus-pin and --no-opus-pin are mutually exclusive" >&2
  exit 1
fi

if [ "$OPUS_PIN_SET" = 1 ] && [ -z "$OPUS_PIN" ]; then
  echo "install.sh: --opus-pin requires a non-empty MODEL_ID" >&2
  exit 1
fi

if [ "$CODEX_MODEL_SET" = 1 ] && [ -z "$CODEX_MODEL" ]; then
  echo "install.sh: --codex-model requires a non-empty MODEL_ID" >&2
  exit 1
fi

# --master → mode (none|recommended|keep|dont-ask|model) plus MODEL_ID and optional EFFORT.
MASTER_MODE="none"
MASTER_MODEL=""
MASTER_EFFORT=""
if [ "$MASTER_SET" = 1 ]; then
  case "$MASTER" in
    recommended|keep|dont-ask) MASTER_MODE="$MASTER" ;;
    *)
      MASTER_MODE="model"
      MASTER_MODEL="${MASTER%%:*}"
      if [ -z "$MASTER_MODEL" ]; then
        echo "install.sh: --master requires recommended, keep, dont-ask, or a non-empty MODEL_ID[:EFFORT]" >&2
        exit 1
      fi
      if [ "$MASTER_MODEL" != "$MASTER" ]; then
        MASTER_EFFORT="${MASTER#*:}"
        case "$MASTER_EFFORT" in
          low|medium|high|xhigh) ;;
          max)
            echo "install.sh: --master effort max can't be saved as a default — Claude Code applies max to the current session only; use /effort max in a session or set CLAUDE_CODE_EFFORT_LEVEL=max" >&2
            exit 1
            ;;
          *)
            echo "install.sh: invalid --master effort: '$MASTER_EFFORT' (expected low, medium, high, or xhigh)" >&2
            exit 1
            ;;
        esac
      fi
      ;;
  esac
fi

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${CLAUDE_HOME:-$HOME/.claude}"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$DEST/.backup-$STAMP"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

mkdir -p "$DEST/agents" "$DEST/skills" "$DEST/rules"

backup() { # $1 = path under DEST
  if [ -e "$DEST/$1" ]; then
    mkdir -p "$BACKUP/$(dirname "$1")"
    cp -R "$DEST/$1" "$BACKUP/$1"
    echo "  backed up $1"
  fi
}

say "Installing into $DEST (backups -> $BACKUP)"

# CLAUDE.md — mode defaults to "auto": copy if absent, else leave untouched
# (never clobber an existing personal one). --claude-md=append/replace/leave
# overrides that per-run.
# (The source lives at global/CLAUDE.md so sessions in this repo don't load it
# twice — a repo-root CLAUDE.md would duplicate ~/.claude/CLAUDE.md in context.)
CLAUDE_MD_INSTALLED=0
case "$CLAUDE_MD_MODE" in
  leave)
    echo "  CLAUDE.md: left untouched (--claude-md=leave)"
    ;;
  replace)
    backup "CLAUDE.md"
    cp "$SRC/global/CLAUDE.md" "$DEST/CLAUDE.md"; echo "  installed CLAUDE.md (replaced)"
    CLAUDE_MD_INSTALLED=1
    ;;
  append)
    if [ ! -e "$DEST/CLAUDE.md" ]; then
      cp "$SRC/global/CLAUDE.md" "$DEST/CLAUDE.md"; echo "  installed CLAUDE.md (none existed — nothing to append to)"
      CLAUDE_MD_INSTALLED=1
    elif awk '{ sub(/\r$/, "") } /^## Feature workflow$/ { found = 1 } END { exit !found }' \
        "$DEST/CLAUDE.md" 2>/dev/null; then
      echo "  $DEST/CLAUDE.md already has a line matching '## Feature workflow' — append skipped." \
           "(This matches even inside a code fence, so if that line is just an example rather than" \
           "a real section, the file wasn't actually appended to — remove the false match or use" \
           "--claude-md=replace instead.)"
    else
      if ! grep -q '^## Feature workflow$' "$SRC/global/CLAUDE.md"; then
        echo "install.sh: couldn't find a '## Feature workflow' section in $SRC/global/CLAUDE.md — aborting append (nothing changed)" >&2
        exit 1
      fi
      backup "CLAUDE.md"
      { printf '\n'; awk '
          /^## Feature workflow$/ {flag=1}
          flag && /^## / && !/^## Feature workflow$/ {exit}
          flag {print}
        ' "$SRC/global/CLAUDE.md"; } >> "$DEST/CLAUDE.md"
      echo "  appended the Feature workflow section to CLAUDE.md"
    fi
    ;;
  *) # auto — today's default behavior
    if [ -e "$DEST/CLAUDE.md" ]; then
      echo "  $DEST/CLAUDE.md exists — left untouched. Merge from $SRC/global/CLAUDE.md by hand if you want it."
    else
      cp "$SRC/global/CLAUDE.md" "$DEST/CLAUDE.md"; echo "  installed CLAUDE.md"
      CLAUDE_MD_INSTALLED=1
    fi
    ;;
esac

# Skills — back up then replace.
for skill in agent-teams feature-workflow stack-update analyze-arcs; do
  backup "skills/$skill"
  rm -rf "$DEST/skills/$skill"
  cp -R "$SRC/skills/$skill" "$DEST/skills/$skill"
  echo "  installed skills/$skill"
done

# Rules — back up each, then copy.
for f in "$SRC"/global/rules/*.md; do
  base="rules/$(basename "$f")"
  backup "$base"
  cp "$f" "$DEST/$base"
done
echo "  installed rules"

# Agents — back up each, then copy.
for f in "$SRC"/agents/*.md; do
  base="agents/$(basename "$f")"
  backup "$base"
  cp "$f" "$DEST/$base"
done
echo "  installed agents (team-* + plan-reviewer + explorer + step-executor + fixer + codex-triage + spec-reviewer)"

# Retired agents — exact-filename removal so a re-run doesn't leave a stale
# copy behind. These names only ever shipped from this kit, so removing them
# by exact match can't touch an agent file the user wrote themselves; ~/.claude/agents
# is a shared directory and everything else in it is left alone. Add one line
# here the next time an agent is retired. This is the only copy of the list —
# INSTALL.md's wizard invokes this script rather than keeping its own.
RETIRED_AGENTS=(team-prompt-smith.md codex-runner.md team-planner.md team-plan-reviewer.md)
for name in "${RETIRED_AGENTS[@]}"; do
  base="agents/$name"
  if [ -e "$DEST/$base" ]; then
    backup "$base"
    rm -f "$DEST/$base"
    echo "  removed retired $base"
  fi
done

# Hooks — back up then replace, one loop over every hooks/*.sh (the glob
# doesn't descend into hooks/tests/, so those never get installed).
mkdir -p "$DEST/hooks"
for f in "$SRC"/hooks/*.sh; do
  base="hooks/$(basename "$f")"
  backup "$base"
  cp "$f" "$DEST/$base"
  chmod +x "$DEST/$base"
  echo "  installed $base"
done
# Retired hooks — same exact-filename rule as retired agents.
for name in codex-runner-hooks.sh; do
  base="hooks/$name"
  if [ -e "$DEST/$base" ]; then
    backup "$base"
    rm -f "$DEST/$base"
    echo "  removed retired $base"
  fi
done
# Retired state file — the update check no longer reads it.
base=".claude-code-setup/validated-cc-version"
if [ -e "$DEST/$base" ]; then
  backup "$base"
  rm -f "$DEST/$base"
  echo "  removed retired $base"
fi

# Stamp the state dir so the update check has a SHA to compare against.
# Skipped for a non-git checkout (e.g. a downloaded tarball) — with no stamp
# the hook stays silent forever, which is the correct behavior there.
if INSTALLED_SHA="$(git -C "$SRC" rev-parse HEAD 2>/dev/null)"; then
  mkdir -p "$DEST/.claude-code-setup"
  echo "$INSTALLED_SHA" > "$DEST/.claude-code-setup/installed"
  echo "  stamped .claude-code-setup/installed"
  if [ "$CLAUDE_MD_INSTALLED" = 1 ]; then
    echo "$INSTALLED_SHA" > "$DEST/.claude-code-setup/claude-md-installed"
    echo "  stamped .claude-code-setup/claude-md-installed"
  fi
else
  echo "  $SRC is not a git checkout — skipping update-check stamp (check will stay disabled)"
fi

# settings.json — merge the example keys, preserving everything else.
# The Opus pin env var is added only with --opus-pin, and only when absent
# (never clobbering a user's own pin).
SETTINGS="$DEST/settings.json"
HOOK_PATH="$DEST/hooks/stack-update-check.sh"
BG_HOOK_PATH="$DEST/hooks/subagent-no-background.sh"
NAME_HOOK_PATH="$DEST/hooks/session-name.sh"
RELOAD_HOOK_PATH="$DEST/hooks/skill-reload-after-compact.sh"
if command -v python3 >/dev/null 2>&1; then
  python3 - "$SETTINGS" "$SRC/settings.example.json" "$HOOK_PATH" "$DEST" "$OPUS_PIN_SET" "$OPUS_PIN" "$OPUS_SKIP" "$BG_HOOK_PATH" "$CODEX_MODEL" "$MASTER_MODE" "$MASTER_MODEL" "$MASTER_EFFORT" "$NAME_HOOK_PATH" "$RELOAD_HOOK_PATH" <<'PY'
import json, os, sys
settings, example, hook_path, dest = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
opus_pin_set = sys.argv[5] == "1"
opus_pin = sys.argv[6]
bg_hook_path = sys.argv[8]
codex_model = sys.argv[9]
master_mode, master_model, master_effort = sys.argv[10], sys.argv[11], sys.argv[12]
name_hook_path = sys.argv[13]
reload_hook_path = sys.argv[14]
ex = json.load(open(example))
if os.path.exists(settings):
    d = json.load(open(settings))
    json.dump(d, open(settings + ".bak", "w"), indent=2)  # safety copy
else:
    d = {}
env = d.setdefault("env", {})
for k, v in ex["env"].items():
    if k == "CODEX_REVIEW_MODEL" and codex_model:
        v = codex_model
    env.setdefault(k, v)  # model pins etc. — never clobber an existing choice
if not codex_model:  # the kit's earlier review models move to their successors; a user's own choice is left alone
    env["CODEX_REVIEW_MODEL"] = {"gpt-5.6-sol": "gpt-6.2-sol", "gpt-6-sol": "gpt-6.2-sol", "gpt-6.1-sol": "gpt-6.2-sol", "gpt-5.6-luna": "gpt-6-luna"}.get(env["CODEX_REVIEW_MODEL"], env["CODEX_REVIEW_MODEL"])
if opus_pin_set:
    env.setdefault("ANTHROPIC_DEFAULT_OPUS_MODEL", opus_pin)
elif env.get("ANTHROPIC_DEFAULT_OPUS_MODEL") == "claude-opus-5":  # the kit's earlier pin; a user's own choice is left alone
    del env["ANTHROPIC_DEFAULT_OPUS_MODEL"]
# Executor worktrees must branch from the session's in-progress branch, not the
# remote default — otherwise they can't see the plan file or prior units' work.
d.setdefault("worktree", {}).setdefault("baseRef", ex["worktree"]["baseRef"])
# Inline output ceiling for a valid Bash result (sizes the read-back window too; 2.1.261+).
if d.get("bashOutputMaxChars") == 64000:   # the kit's earlier value; a user's own choice is left alone
    d["bashOutputMaxChars"] = ex["bashOutputMaxChars"]
d.setdefault("bashOutputMaxChars", ex["bashOutputMaxChars"])
# Changed-file record on every Bash result, in every permission mode (analyze-arcs reads it; 2.1.269+).
d.setdefault("bashEditDiffEnabled", ex["bashEditDiffEnabled"])
# Auto-compaction near 567k, not at the 1M models' default near 367k (2.1.334+).
d.setdefault("autoCompactWindow", ex["autoCompactWindow"])
# Master model — written only on an explicit --master answer (it overwrites: the user chose).
# Effort goes per model — a top-level effortLevel does not reach Opus 5.5 or later, and
# CLAUDE_CODE_EFFORT_LEVEL would override the agents' frontmatter effort. A
# modelSettings that isn't the shape we expect is skipped with a warning, never rewritten.
master_written, master_warnings = [], []
# Claude Code saves effort per model version, so a new release starts at its own default. Copy the
# level saved for the earlier version; a level already saved for the new one is left alone, and the
# old entry stays for sessions that still run the earlier model.
saved = d.get("modelSettings")
if isinstance(saved, dict):
    for old, new in (("claude-opus-5-5", "claude-opus-5-6"), ("claude-sonnet-5-5", "claude-sonnet-5-6")):
        level = saved[old].get("effortLevel") if isinstance(saved.get(old), dict) else None
        if level and isinstance(saved.get(new, {}), dict) and "effortLevel" not in saved.get(new, {}):
            saved.setdefault(new, {})["effortLevel"] = level
            print(f"  kept your {old} effort for {new}: {level}")
            if "modelSettings" not in master_written:
                master_written.append("modelSettings")
# claude-sonnet-5-6 is the executors' and fixer's effort, not the master's: the master
# recommendation (notice, --master=recommended, dont-ask record) leaves it out.
SUBAGENT_MODEL_ID = "claude-sonnet-5-6"
master_ms = {mid: cfg for mid, cfg in ex["modelSettings"].items() if mid != SUBAGENT_MODEL_ID}
def set_effort(mid, effort):
    ms = d.setdefault("modelSettings", {})
    if not isinstance(ms, dict):
        return master_warnings.append(f'"modelSettings" is not an object — skipped setting {mid} effort {effort}')
    entry = ms.setdefault(mid, {})
    if not isinstance(entry, dict):
        return master_warnings.append(f'"modelSettings.{mid}" is not an object — skipped setting its effort {effort}')
    entry["effortLevel"] = effort
    if "modelSettings" not in master_written:
        master_written.append("modelSettings")
# A trailing "[1m]" (any casing) selects the 1M context window of the same model: it
# never makes a model differ from the recommendation, and "recommended" keeps it.
def base_model(m):
    return m[:-4] if isinstance(m, str) and m.lower().endswith("[1m]") else m
if master_mode in ("recommended", "model"):
    cur = d.get("model")
    if master_mode == "recommended":
        d["model"] = base_model(ex["model"]) + cur[-4:] if base_model(cur) != cur else ex["model"]
    else:
        d["model"] = master_model
    master_written.append("model")
    efforts = {mid: cfg["effortLevel"] for mid, cfg in master_ms.items()} if master_mode == "recommended" \
        else ({master_model: master_effort} if master_effort else {})
    for mid, effort in efforts.items():
        set_effort(mid, effort)
    if "ANTHROPIC_MODEL" in env or "ANTHROPIC_MODEL" in os.environ:
        master_warnings.append('ANTHROPIC_MODEL is set — it outranks the settings "model" field, so the master stays on it until you unset it')
# Sonnet spawns (executors, fixer, unpinned) take their effort from this saved level — the agents carry no
# effort: line. Set only where the user has none saved; a saved level or an unexpected shape is left alone.
sub_effort = ex["modelSettings"][SUBAGENT_MODEL_ID]["effortLevel"]
ms = d.setdefault("modelSettings", {})
if not isinstance(ms, dict):
    master_warnings.append(f'"modelSettings" is not an object — skipped setting {SUBAGENT_MODEL_ID} effort {sub_effort}')
elif not isinstance(ms.setdefault(SUBAGENT_MODEL_ID, {}), dict):
    master_warnings.append(f'"modelSettings.{SUBAGENT_MODEL_ID}" is not an object — skipped setting its effort {sub_effort}')
elif "effortLevel" not in ms[SUBAGENT_MODEL_ID]:
    ms[SUBAGENT_MODEL_ID]["effortLevel"] = sub_effort
    if "modelSettings" not in master_written:
        master_written.append("modelSettings")
# The dont-ask record is the recommendation it was given for, so a changed recommendation asks again.
dont_ask_path = os.path.join(dest, ".claude-code-setup", "master-dont-ask")
recommendation = json.dumps({"model": ex["model"], "modelSettings": master_ms}, separators=(",", ":"), sort_keys=True)
if master_mode == "dont-ask":
    os.makedirs(os.path.dirname(dont_ask_path), exist_ok=True)
    open(dont_ask_path, "w").write(recommendation + "\n")
elif master_mode in ("recommended", "model") and os.path.exists(dont_ask_path):
    os.remove(dont_ask_path)
dont_ask = os.path.exists(dont_ask_path) and open(dont_ask_path).read().strip() == recommendation
master_matches = base_model(d.get("model")) == base_model(ex["model"]) and isinstance(d.get("modelSettings"), dict) and all(
    isinstance(d["modelSettings"].get(mid), dict) and d["modelSettings"][mid].get("effortLevel") == cfg["effortLevel"]
    for mid, cfg in master_ms.items())

def norm_path(cmd):
    # Representation-independent comparison: a command written as
    # "~/.claude/..." or "$HOME/.claude/..." (as settings.example.json ships
    # it) refers to this install's DEST, which may differ from the real $HOME
    # when CLAUDE_HOME is overridden — so resolve those prefixes against DEST
    # before falling back to normal ~/$HOME expansion, then resolve the path.
    # A malformed settings.json can hold a non-string (or unresolvable)
    # "command"; return None so it never matches a real path instead of
    # raising and aborting the whole merge.
    if not isinstance(cmd, str):
        return None
    try:
        for prefix in ("~/.claude", "$HOME/.claude"):
            if cmd.startswith(prefix):
                cmd = dest + cmd[len(prefix):]
                break
        else:
            cmd = os.path.expandvars(os.path.expanduser(cmd))
        return os.path.realpath(cmd)
    except Exception:
        return None

# Hooks — each one is appended into the existing group with its matcher
# (creating the group if absent) rather than replacing the array, so the user's
# other hooks (e.g. a peon-ping SessionStart command, or a PreToolUse group
# with a different matcher) survive untouched. If hooks/<event>/the group
# aren't the shape we expect, skip that hook's registration only — never
# rewrite a structure we don't understand, and never abort the merge.
def register_hook(event, matcher, path, timeout):
    """Returns None on success, else a one-line description of why it skipped."""
    hooks = d.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        return '"hooks" is not an object'
    groups = hooks.setdefault(event, [])
    if not isinstance(groups, list):
        return f'"hooks.{event}" is not an array'
    if not all(isinstance(g, dict) for g in groups):
        return f'"hooks.{event}" contains a non-object entry'
    group = next((g for g in groups if g.get("matcher") == matcher), None)
    if group is None:
        group = {"matcher": matcher, "hooks": []}
        groups.append(group)
    if "hooks" not in group:
        group["hooks"] = []
    entries = group["hooks"]
    if not isinstance(entries, list):
        return f'the {event} matcher-"{matcher}" group\'s "hooks" is not an array'
    target = norm_path(path)
    already_present = any(
        isinstance(e, dict) and "command" in e and norm_path(e["command"]) == target
        for e in entries
    )
    if not already_present:
        entries.append({"type": "command", "command": path, "timeout": timeout})
    return None

def move_hook(event, old_matcher, new_matcher, path):
    """Moves every entry for path, unchanged, from the old_matcher group to the
    new_matcher group (an exact duplicate is dropped, an entry that differs is
    kept) and drops an old group left holding nothing else. Any shape we don't
    expect leaves the settings untouched."""
    hooks = d.get("hooks")
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    if not isinstance(groups, list) or not all(isinstance(g, dict) for g in groups):
        return
    target = norm_path(path)
    def ours(e):
        return isinstance(e, dict) and "command" in e and norm_path(e["command"]) == target
    old = [g for g in groups if g.get("matcher") == old_matcher
           and isinstance(g.get("hooks"), list) and any(ours(e) for e in g["hooks"])]
    new = next((g for g in groups if g.get("matcher") == new_matcher), None)
    if not old or (new is not None and not isinstance(new.get("hooks", []), list)):
        return
    moved = [e for g in old for e in g["hooks"] if ours(e)]
    for g in old:
        g["hooks"] = [e for e in g["hooks"] if not ours(e)]
    groups[:] = [g for g in groups
                 if not (any(g is o for o in old) and not g["hooks"] and set(g) <= {"matcher", "hooks"})]
    if new is None:
        new = {"matcher": new_matcher, "hooks": []}
        groups.append(new)
    entries = new.setdefault("hooks", [])
    entries += [e for i, e in enumerate(moved) if e not in entries and e not in moved[:i]]

# A Monitor call also reaches Bash-matched hooks as a Bash call; only a handler
# whose matcher covers both runs once, as Monitor, which the hook lets through.
# Earlier installs put it in a "Bash" group.
move_hook("PreToolUse", "Bash", "Bash|Monitor", bg_hook_path)

installed_hooks, skipped_hooks = [], []
for label, event, matcher, path, timeout in (
    ("SessionStart update-check hook", "SessionStart", "", hook_path, 10),
    ("SessionStart session-name hook", "SessionStart", "", name_hook_path, 5),
    ("SessionStart skill-reload hook", "SessionStart", "compact", reload_hook_path, 10),
    ("PreToolUse subagent-no-background hook", "PreToolUse", "Bash|Monitor", bg_hook_path, 5),
):
    warning = register_hook(event, matcher, path, timeout)
    (skipped_hooks if warning else installed_hooks).append((label, warning))

merged_desc = " + ".join(["env"] + master_written + ["worktree.baseRef", "bashOutputMaxChars", "bashEditDiffEnabled", "autoCompactWindow"])
json.dump(d, open(settings, "w"), indent=2)
for warning in master_warnings:
    print(f"  WARNING: {warning}.")
if master_mode == "none" and not master_matches and not dont_ask:
    efforts = ", ".join(f"{mid} at effort {cfg['effortLevel']}" for mid, cfg in master_ms.items())
    print(f"  Recommended master: model \"{ex['model']}\", {efforts} — rerun with --master=recommended (or --master=dont-ask to stop this notice).")
for label, warning in skipped_hooks:
    print(f"  WARNING: settings.json's {warning} — skipped installing the {label}.")
    print(f"  Add it by hand: copy its entry from the \"hooks\" block in {example} into {settings}.")
installed = " + ".join(label for label, _ in installed_hooks)
print(f"  merged {merged_desc}{' + ' + installed if installed else ''} into settings.json (backup: settings.json.bak)")
PY
  # gpt-6.2-sol needs codex-cli 0.166.0+: an older client gets a 400 and the codex gate stops.
  codex_ver=""
  if command -v codex >/dev/null 2>&1; then codex_ver=$(codex --version 2>/dev/null | awk '{print $2}') || true; fi
  review_model=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("env", {}).get("CODEX_REVIEW_MODEL", ""))' "$SETTINGS" 2>/dev/null) || true
  if [ -n "$codex_ver" ] && [ "$review_model" = gpt-6.2-sol ] && ! printf '0.166.0\n%s\n' "$codex_ver" | sort -V -C; then
    echo "  WARNING: CODEX_REVIEW_MODEL is gpt-6.2-sol, which needs codex-cli 0.166.0+ (installed: $codex_ver) — upgrade codex or the codex gate fails."
  fi
else
  echo "  python3 not found — add the keys from settings.example.json to $SETTINGS by hand"
fi

say "Files installed. The default path (background subagents + Workflows) is ready now —"
say "just restart Claude Code and ask for parallel work."

cat <<'EOF'

Recommended for the full workflow:
  - gstack for /browse (browser verification):
      git clone --single-branch --depth 1 https://github.com/garrytan/gstack.git ~/.claude/skills/gstack \
        && cd ~/.claude/skills/gstack && ./setup
EOF
