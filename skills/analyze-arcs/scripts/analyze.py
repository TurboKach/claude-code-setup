#!/usr/bin/env python3
"""Measure Claude Code pipeline sessions since a date and flag mechanical doctrine violations.
usage: analyze.py --since YYYY-MM-DD [--projects-dir ~/.claude/projects] --out <report.md> [--min-kb 150]
Reads master transcripts, their subagents/*.jsonl, and the codex-challenge --out logs the masters named.
Judgment findings (verification proved only negatives, review escapes) are NOT detected here."""
import argparse, datetime as dt, glob, json, os, re, shlex, sys
# jev import is lazy (see semantic_reason/resolve_path_call_semantic): --semantic needs the
# local-only semantic layer (jev.py), not shipped with the kit; without --semantic it's absent.

# 'team-plan-reviewer' is the plan reviewer's name before 2026-10-04; kept so older sessions still read correctly.
PINS = {'plan-reviewer': 'inherit', 'team-plan-reviewer': 'inherit', 'team-reviewer': 'opus',
        'step-executor': 'sonnet', 'team-executor': 'sonnet', 'fixer': 'sonnet',
        'codex-triage': 'sonnet', 'spec-reviewer': 'sonnet', 'explorer': 'sonnet', 'general-purpose': 'sonnet'}
# Sessions are judged by the pins in force when they started: executors and fixer were sonnet before
# 2026-09-23, opus from then until 2026-09-29, and sonnet again (Sonnet 5.5) from 2026-09-29.
OPUS_EXECUTORS_FROM, OPUS_EXECUTORS_UNTIL = '2026-09-23', '2026-09-29'
PINS_OPUS_EXECUTORS = {**PINS, 'step-executor': 'opus', 'team-executor': 'opus', 'fixer': 'opus'}

def pins_for(start):
    return PINS_OPUS_EXECUTORS if start and OPUS_EXECUTORS_FROM <= start < OPUS_EXECUTORS_UNTIL else PINS
FW = re.compile(r'Base directory for this skill: \S*/feature-workflow\b')
NON_PRODUCT = ('/.claude', '/memory/', '/MEMORY.md', '/docs/prompts/', '/docs/reviews/', '/docs/todos/', '/TODOS.md', '/tech-debt', '/__pycache__/')   # anywhere in the path
HANDOFF_DOC = re.compile(r'HANDOFF[^/]*\.md$')   # a handoff doc by basename, wherever it lives
SCRATCH_PREFIX = ('/tmp/', '/private/tmp/', '/dev/')   # only at the start of an absolute path (a repo's own dev/ or tmp/ is product)
# A path call line: "Path call: ...", or a message that opens with one-shot / pipeline, or names one with a colon or dash.
PATH_CALL = re.compile(r'(?i)\bpath call\b|^\s*\**\s*(one-shot|pipeline)\b(?!-)|\b(one-shot|pipeline)\**\s*[:\u2014\u2013]|\b(one-shot|pipeline)\**\s+-\s')
# A stated reason for an off-doctrine pin: the doctrine's own categories (structural / same-mechanism / fable rate-limited) count.
# A subagent's turn-cap stop, as the MASTER transcript records it (never in the subagent's own file): a background
# <task-notification> (agent id in <task-id>), or a foreground Agent tool_result (agent id in toolUseResult.agentId).
CAP_NOTE = re.compile(r'<task-id>(\w+)</task-id>(?:(?!</task-notification>).)*?<summary>[^<]*stopped at its \d+-turn limit', re.S)
CAP_RESULT = re.compile(r'stopped at its \d+-turn limit before finishing')
# "Opus because" / "Opus:" count only within 20 characters of "Opus" in one sentence: a bare "because" turns up in most off-doctrine prompts.
REASON = re.compile(r'(?i)reason|opus for|opus\b[^.\n]{0,20}?(because|:)|structural|mechanism|rate.?limit|429|judg|design call|subsystem|concurren|security|migrat|long-horizon')

# --semantic: Noul >= this counts as "yes" for analyze.py's own reason/path_call questions.
# semantic.py's judgments have their own per-judgment thresholds (FLAG_THRESHOLDS); this constant
# is independent and does not need to track them.
NOUL_YES = 0.5
# --semantic candidate blocks for PATH_CALL: at most this many assistant text blocks per session,
# each truncated to this many characters, are ever sent (collected in scan_master_records below).
PATH_CALL_MAX_CANDIDATES = 8
PATH_CALL_CANDIDATE_CHARS = 600

# jev.py questions (named-field JSON state, instructions + criteria, self-contained meaning —
# question ids are never sent to the model), per docs.typesafe.ai/primitives/noul.md.
REASON_QUESTION = {
    'reason': {
        'type': 'noul',
        'instructions': (
            "The text in `prompt` is a spawn prompt for a `subagent_type` subagent pinned to "
            "`pinned_model`, off the kit's doctrine (`default_model`). Does the prompt give a "
            "genuine reason for that off-default pin?"
        ),
        'criteria': {
            'true': "The prompt states an actual justification for pinning this model -- e.g. a "
                    "structural need, a same-mechanism fix, a rate-limit workaround -- not just "
                    "naming the pin.",
            'false': "The prompt pins the model with no stated justification.",
        },
    },
}
PATH_CALL_QUESTION = {
    'path_call': {
        'type': 'noul',
        'instructions': (
            "The text in `text` is the start of an assistant message from a Claude Code session. "
            "Does it state the one-shot versus pipeline sizing call -- i.e. commit explicitly to "
            "running the work one-shot or as a pipeline?"
        ),
        'criteria': {
            'true': "The text names the one-shot/pipeline call explicitly, stating which path "
                    "this work follows.",
            'false': "The text does not state a one-shot/pipeline sizing call.",
        },
    },
}
# Read commands, and the options whose value is a separate token (`--opt=value` is always one token).
# Short options listed here consume the rest of their cluster when attached (`-ePAT`, `-n5`), else the next token.
READ_CMDS = {
    'cat':  dict(short='', long=(), pat_short='', pat_long=()),
    'less': dict(short='', long=(), pat_short='', pat_long=()),
    'head': dict(short='nc', long=('--lines', '--bytes'), pat_short='', pat_long=()),
    'tail': dict(short='nc', long=('--lines', '--bytes'), pat_short='', pat_long=()),
    'grep': dict(short='efmABCDd', long=('--regexp', '--file', '--max-count', '--after-context', '--before-context',
                                         '--context', '--include', '--exclude', '--exclude-dir', '--binary-files'),
                 pat_short='ef', pat_long=('--regexp', '--file')),
    'rg':   dict(short='efmABCtgM', long=('--regexp', '--file', '--max-count', '--after-context', '--before-context',
                                          '--context', '--type', '--type-not', '--glob', '--iglob', '--max-columns'),
                 pat_short='ef', pat_long=('--regexp', '--file')),
    'sed':  dict(short='ef', long=('--expression', '--file'), pat_short='ef', pat_long=('--expression', '--file')),
}
REDIRECT = re.compile(r'^(\d*)(>>|>&|>|<)(.*)$')   # a redirect token: optional fd, operator, optional inline target

def _segments(cmd):
    """Split a command string on unquoted &&, ||, |, ; and newlines; quoted text never splits."""
    seg, q, i = '', None, 0
    while i < len(cmd):
        c = cmd[i]
        if q:
            seg += c
            if c == '\\' and q == '"' and i + 1 < len(cmd): seg += cmd[i + 1]; i += 2; continue
            if c == q: q = None
            i += 1; continue
        if c in '"\'': q = c; seg += c; i += 1; continue
        if c == '\\' and i + 1 < len(cmd): seg += cmd[i:i + 2]; i += 2; continue
        if cmd.startswith('&&', i) or cmd.startswith('||', i): yield seg; seg = ''; i += 2; continue
        if c in '|;\n': yield seg; seg = ''; i += 1; continue
        seg += c; i += 1
    yield seg

def bash_read_paths(cmd):
    """Paths read by cat/head/tail/less/sed/grep/rg calls in a Bash command string.
    Quote-aware: a quoted |, ; or && is text, and a segment with unbalanced quotes yields nothing.
    A read inside a heredoc or a `python3 -` script is still invisible — nothing tokenizes those."""
    out = []
    for seg in _segments(cmd):
        try: toks = shlex.split(seg)
        except ValueError: continue   # unbalanced quotes: this segment is unparseable, claim nothing
        if not toks: continue
        word = os.path.basename(toks[0])
        spec = READ_CMDS.get(word)
        if not spec: continue
        operands, redirs, pattern_given, recursive, i = [], [], False, False, 1
        while i < len(toks):
            t = toks[i]; i += 1
            if t.startswith('<<'):   # heredoc: the body is inline text, never a file read
                if t in ('<<', '<<-') and i < len(toks): i += 1
                continue
            m = REDIRECT.match(t)
            if m:
                op, target = m.group(2), m.group(3)
                if not target and i < len(toks): target = toks[i]; i += 1
                if op == '<' and target: redirs.append(target)
                continue
            if t == '--':
                operands.extend(toks[i:]); break
            if t.startswith('--'):
                name, eq, _val = t.partition('=')
                if name in spec['pat_long']: pattern_given = True
                if not eq and name in spec['long'] and i < len(toks): i += 1   # value is the next token
                continue
            if t.startswith('-') and t != '-':
                for j, c in enumerate(t[1:], 1):
                    if word in ('grep', 'rg') and c in 'rR': recursive = True
                    if c not in spec['short']: continue
                    if c in spec['pat_short']: pattern_given = True
                    if j == len(t) - 1 and i < len(toks): i += 1   # value is the next token
                    break                                          # else the value is attached
                continue
            if t: operands.append(t)   # an empty operand (BSD `sed -i ''`) is a suffix, not a path
        if word in ('grep', 'rg', 'sed') and not pattern_given and operands:
            operands = operands[1:]   # the first operand is the pattern/script, never a path
        paths = operands + redirs
        if not paths and word in ('grep', 'rg') and (word == 'rg' or recursive):
            paths = ['.']   # a bare recursive search reads the cwd
        out.extend(paths)
    return out

# Commands that cannot write a file by hand: cd and the read filters. A redirect still writes and is checked below. Not on the list: `tee`,
# `uniq in out`, and `sed` (its w/W/e commands and s///w, s///e flags write files or run programs, -f hides the script, -i edits in place).
# git is handled apart: it moves files itself.
NO_WRITE_CMDS = ('cd', 'head', 'tail', 'cut', 'wc', 'grep', 'rg', 'tr', 'cat', 'echo', 'printf', 'true', 'ls', 'column', 'jq', 'sort')
# The options of those filters that write a file or run a program: (short letters, long names). Any other option only changes what is printed.
FILTER_WRITES = {'sort': ('oT', ('--output', '--compress-program', '--temporary-directory')),   # -T makes temp files
                 'rg': ('z', ('--pre', '--hostname-bin', '--search-zip'))}   # --pre and --hostname-bin run a command; -z runs a decompressor
# git: two closed lists of subcommands, the ones that move files git owns and the ones that write no working-tree file. Anything else (rm, mv, clean,
# config --file, format-patch -o, apply, am, ...) stays counted. Hooks and config run programs by design, so only the command's own words are judged.
GIT_MOVES = ('merge', 'switch', 'checkout', 'rebase', 'revert', 'pull', 'cherry-pick', 'reset', 'stash', 'restore')
GIT_NO_WORKTREE = ('status', 'log', 'diff', 'show', 'add', 'commit', 'fetch', 'push', 'branch', 'rev-parse', 'tag')
GIT_WRITES = ('--output', '--exec', '--upload-pack', '--receive-pack')   # long options that name a file to write or a program to run: diff/log/show/stash, rebase, fetch/pull, push
GIT_VALUE_OPTS = ('-C', '--git-dir', '--work-tree', '--namespace')   # global options whose value is the next token (`--opt=value` is one token)
GIT_FLAG_OPTS = ('--no-pager', '-P')   # the only global options without a value; any other (-c, --config-env, --exec-path, -p) can name a program
SAFE_ENV = {'GIT_EDITOR': 'true', 'GIT_PAGER': 'cat', 'SKIP': None}   # leading NAME=value that names no program or file: name -> its one value (None: any)

def _close_paren(s, i):
    """Index of the `)` that closes a `(` opened just before s[i], skipping quoted text; -1 when unbalanced."""
    depth, q = 1, None
    while i < len(s):
        c = s[i]
        if c == '\\' and q != "'": i += 2; continue
        if q:
            if c == q: q = None
        elif c in '"\'': q = c
        elif c == '(': depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0: return i
        i += 1
    return -1

def _substitutions(cmd):
    """(outer, inner) of a command: outer is cmd with every $(...) and `...` replaced by `_`, inner lists their bodies.
    Single quotes hide a substitution, double quotes do not. None when a quote or a substitution is unbalanced."""
    outer, inner, q, i = '', [], None, 0
    while i < len(cmd):
        c = cmd[i]
        if c == '\\' and q != "'" and i + 1 < len(cmd): outer += cmd[i:i + 2]; i += 2; continue
        if q != "'" and c == '`':
            j = cmd.find('`', i + 1)
            if j < 0: return None
            inner.append(cmd[i + 1:j]); outer += '_'; i = j + 1; continue
        if q != "'" and cmd.startswith('$(', i):
            j = _close_paren(cmd, i + 2)
            if j < 0: return None
            inner.append(cmd[i + 2:j]); outer += '_'; i = j + 1; continue
        if c in '"\'' and q in (None, c): q = None if q else c
        outer += c; i += 1
    return None if q else (outer, inner)

def _tokens(seg):
    """The words of a segment, with each unquoted shell operator (`>`, `>&`, `&`, `<(`, `)`...) a token of its own. ValueError on unbalanced quotes."""
    lex = shlex.shlex(seg, posix=True, punctuation_chars=True)
    lex.whitespace_split = True; lex.commenters = ''   # a `#` inside a word is text, and a comment must never hide a redirect
    return list(lex)

def _bad_operator(toks):
    """True when a token is a shell operator other than a descriptor copy (`2>&1`) or an output redirect to /dev/null: a redirect to a
    file, a background `&`, a subshell, a process substitution, a heredoc. Text inside quotes is part of a word, never an operator."""
    for i, t in enumerate(toks):
        if not t or t.strip('();<>|&'): continue
        nxt = toks[i + 1] if i + 1 < len(toks) else ''
        if t == '>&' and nxt.isdigit(): continue
        if t in ('>', '>>', '&>', '&>>') and nxt == '/dev/null': continue
        return True
    return False

def _has_option(args, short, longs):
    """True when args holds a short option from `short` (alone or in a cluster such as -uo), or one of the long options `longs` or an abbreviation of
    it (`--outp`, `--output=f`): getopt and git's option parser take any prefix. An abbreviation counts even when the tool would refuse it as ambiguous."""
    for a in args:
        if a.startswith('--'):
            name = a.partition('=')[0]
            if len(name) > 2 and any(l.startswith(name) for l in longs): return True
        elif a.startswith('-') and any(c in a for c in short): return True
    return False

def _git_cannot_write(args):
    """A git call from the closed lists: only the listed global options, a listed subcommand (so `$SUB` or a placeholder never passes), and no option
    of it that names a file to write or a program to run (rebase's `-x` is `--exec`)."""
    i = 0
    while i < len(args) and args[i].startswith('-'):
        name, eq, _ = args[i].partition('=')
        if name in GIT_VALUE_OPTS: i += 1 if eq else 2
        elif name in GIT_FLAG_OPTS and not eq: i += 1
        else: return False
    sub = args[i] if i < len(args) else ''
    return sub in GIT_MOVES + GIT_NO_WORKTREE and not _has_option(args[i + 1:], 'x' if sub == 'rebase' else '', GIT_WRITES)

def _segment_cannot_write(seg):
    try: toks = _tokens(seg)
    except ValueError: return False   # unbalanced quotes: claim nothing
    if _bad_operator(toks): return False
    while toks and '=' in toks[0] and toks[0].partition('=')[0].isidentifier():   # leading VAR=val
        name, _, val = toks.pop(0).partition('=')
        if name not in SAFE_ENV or SAFE_ENV[name] not in (None, val): return False   # it can name a program (GIT_EXTERNAL_DIFF, PATH) or a file (GIT_INDEX_FILE)
    if not toks: return False   # assignments only: not on the list
    word, args = toks[0], toks[1:]
    if word == 'git': return _git_cannot_write(args)
    return word in NO_WRITE_CMDS and not _has_option(args, *FILTER_WRITES.get(word, ('', ())))

def cannot_write(cmd):
    """True when a Bash command cannot have written a file by hand, so the paths the harness listed for it are files git moved or
    another process wrote. Closed allowlist: every segment (_segments + shlex) is a cd, a git call from the closed subcommand lists,
    or a read filter, and none of its options or leading assignments names a file to write or a program to run; no operator
    redirects output to a file or backgrounds a job; each $(...) or `...` inside passes the same test.
    Any other segment, or text that does not parse, keeps the command counted."""
    sub = _substitutions(cmd or '')
    if sub is None: return False
    outer, inner = sub
    segs = [s for s in _segments(outer) if s.strip()]
    return bool(segs) and all(_segment_cannot_write(s) for s in segs) and all(cannot_write(b) for b in inner)

def product_file(f):
    """True when f names a product file; False for scratch, plans, reviews, TODO indexes and build artifacts."""
    f = (f or '').strip('\'"')
    if not f: return False
    f = os.path.normpath(f)   # so docs/prompts/../../src/app.py is product and docs/prompts/plan.md stays exempt
    a = f if f.startswith('/') else '/' + f
    a_dir = a + '/'   # normpath strips a trailing slash; check both forms so docs/prompts and docs/prompts/ match alike
    scratch = f.startswith('/') and a_dir.startswith(SCRATCH_PREFIX)
    return not (scratch or any(k in a or k in a_dir for k in NON_PRODUCT) or HANDOFF_DOC.search(a))

def ts(s):
    return dt.datetime.strptime(s[:19], '%Y-%m-%dT%H:%M:%S') if s else None

def records(p):
    for line in open(p, errors='ignore'):
        try: yield json.loads(line)
        except Exception: continue

def last_message(p):
    """Epoch time of the last user/assistant message in a transcript, read from the end; None when it holds none.
    The file's mtime is no substitute: Claude Code appends bookkeeping records later, and old files get touched."""
    size, step = os.path.getsize(p), 1 << 16
    while True:
        with open(p, 'rb') as f:
            f.seek(max(0, size - step)); lines = f.read().split(b'\n')
        for line in reversed(lines if step >= size else lines[1:]):   # a partial first line is read whole on the next, larger pass
            try: d = json.loads(line)
            except Exception: continue
            if isinstance(d, dict) and d.get('type') in ('user', 'assistant') and d.get('timestamp'):
                return ts(d['timestamp']).replace(tzinfo=dt.timezone.utc).timestamp()
        if step >= size: return None
        step *= 8

def result_ids(c):
    """The tool_use ids of the tool_result blocks in a user message's content."""
    return [x.get('tool_use_id') for x in c if isinstance(x, dict) and x.get('type') == 'tool_result'] if isinstance(c, list) else []

def bash_changed(tur):
    """The absolute paths a Bash tool result lists as changed: bashEditDiff.changedFiles plus the files it holds a diff for."""
    bed = tur.get('bashEditDiff') if isinstance(tur, dict) else None
    if not isinstance(bed, dict): return []
    cf, fl = bed.get('changedFiles'), bed.get('files')
    return [f for f in (cf if isinstance(cf, list) else []) + [x.get('filePath') for x in (fl if isinstance(fl, list) else []) if isinstance(x, dict)] if isinstance(f, str)]

def scan_master(p):
    return scan_master_records(records(p), path=p)

def scan_master_records(recs, path=None):
    r = dict(path=path, first=None, last=None, cwd=None, models=set(), user_turns=0, first_prompt='', peak=0,
             spawns=[], codex=[], edits=[], gates=[], pushes=[], killed=[], fw_loaded=None, path_call=None, caps={},   # caps: agent id -> number of turn-cap stops
             plan_approved=[], exit_plan=[], enter_plan=[], reads=[], first_edit=None, first_product_edit=None,
             api_errors=0, bash_diff=False, versions=set(), path_call_candidates=[], path_call_regex_fallback=False)
    pending_q = {}; bash_uses = {}   # bash_uses: tool_use id -> start time and command, to window a Bash write and read its command
    for d in recs:
        t = d.get('type'); T = d.get('timestamp')
        if T:
            r['first'] = r['first'] or T; r['last'] = T
        if d.get('cwd') and not r['cwd']: r['cwd'] = d['cwd']
        if d.get('version'): r['versions'].add(d['version'])
        m = d.get('message', {}) or {}
        if t == 'assistant':
            if d.get('isApiErrorMessage'): r['api_errors'] += 1
            if m.get('model'): r['models'].add(m['model'])
            u = m.get('usage') or {}
            tot = u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0)
            r['peak'] = max(r['peak'], tot)
            for c in m.get('content', []) or []:
                if not isinstance(c, dict): continue
                if c.get('type') == 'text':
                    tx = c['text']
                    if r['path_call'] is None and PATH_CALL.search(tx[:200]): r['path_call'] = T
                    # --semantic candidate collection (network-free here): only text seen before fw_loaded or the first
                    # Edit/Write product edit, capped — exclude_bash_writes() trims it at the first Bash write that counts.
                    # Asked about in resolve_path_call_semantic().
                    if (r['fw_loaded'] is None and r['first_product_edit'] is None
                            and len(r['path_call_candidates']) < PATH_CALL_MAX_CANDIDATES):
                        r['path_call_candidates'].append(dict(t=T, text=tx[:PATH_CALL_CANDIDATE_CHARS]))
                if c.get('type') != 'tool_use': continue
                n = c['name']; i = c.get('input', {}) or {}
                if n == 'Agent':
                    r['spawns'].append(dict(t=T, type=i.get('subagent_type'), model=i.get('model'), name=i.get('name'),
                                            desc=(i.get('description') or '')[:60], prompt=i.get('prompt', '') or '', id=c['id']))
                elif n == 'Bash':
                    cmd = i.get('command', '') or ''
                    rng = re.search(r'codex-challenge\.sh\s+(\S+\.\.\S+)', cmd)   # an actual launch: script followed by a <base>..<head> range
                    if rng:
                        out = re.search(r'--out\s+(\S+)', cmd)
                        r['codex'].append(dict(t=T, bg=bool(i.get('run_in_background')), range=rng.group(1) if rng else '?',
                                               pin='--pin' in cmd, out=out.group(1).strip('\'";') if out else None,
                                               timeout=i.get('timeout'), id=c['id']))
                    if re.search(r'\bgit push\b', cmd): r['pushes'].append(T)
                    bash_uses[c['id']] = dict(t0=T, cmd=cmd)
                    for tok in bash_read_paths(cmd):
                        r['reads'].append(dict(t=T, tool='Bash', file=tok))
                elif n in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
                    # error starts True (unproven): only a tool_result with is_error falsy proves the edit landed.
                    # No tool_result at all (session interrupted) must never count as proof plan mode ended.
                    ed = dict(t=T, tool=n, file=i.get('file_path') or i.get('notebook_path') or '', error=True)
                    r['edits'].append(ed)
                    r['first_edit'] = r['first_edit'] or T
                    if r['first_product_edit'] is None and product_file(ed['file']): r['first_product_edit'] = T
                    pending_q[c['id']] = ed
                elif n == 'Read':
                    r['reads'].append(dict(t=T, tool='Read', file=i.get('file_path')))
                elif n in ('AskUserQuestion', 'ExitPlanMode', 'EnterPlanMode', 'PushNotification'):
                    q = i.get('questions') or [{}]
                    r['gates'].append(dict(t=T, tool=n, q=(q[0].get('question', '') if isinstance(q, list) and q else '')[:100], answered=None, error=None))
                    pending_q[c['id']] = r['gates'][-1]
                    if n == 'ExitPlanMode': r['exit_plan'].append(T)
                    # EnterPlanMode opens a span only once its tool_result comes back not-an-error (below); a denied call opens nothing.
        elif t == 'user':
            # Files a Bash command changed, as the harness recorded them (git working tree, ≤200 paths; 2.1.269+, `bashEditDiffEnabled`,
            # on by default in auto/bypass mode, never shown to the model). Best effort, so a pointer to review: it can list files git
            # moved or another process wrote. exclude_bash_writes() marks those, and sets first_edit / first_product_edit from what is left.
            tur = d.get('toolUseResult'); bed = tur.get('bashEditDiff') if isinstance(tur, dict) else None
            c = m.get('content')
            if isinstance(bed, dict):   # any record shows the harness recorded the command, even one that lists no file (shared, unavailable, skipped)
                r['bash_diff'] = True
                use = next((bash_uses.pop(i) for i in result_ids(c) if i in bash_uses), {})
                listed = bed.get('changedFiles')
                for f in listed if isinstance(listed, list) else []:   # only paths the harness listed become master writes
                    r['edits'].append(dict(t=T, t0=use.get('t0'), cmd=use.get('cmd'), shared=bool(bed.get('shared')), tool='Bash', file=f, error=False))
            if isinstance(c, str):
                if not d.get('isMeta'):
                    r['user_turns'] += 1; r['first_prompt'] = r['first_prompt'] or c[:160].replace('\n', ' ')
                if FW.search(c): r['fw_loaded'] = r['fw_loaded'] or T
                if '<status>killed</status>' in c: r['killed'].append(T)
                for aid in CAP_NOTE.findall(c): r['caps'][aid] = r['caps'].get(aid, 0) + 1
            elif isinstance(c, list):
                for x in c:
                    if not isinstance(x, dict): continue
                    if x.get('type') == 'text':
                        tx = x.get('text', '')
                        if FW.search(tx): r['fw_loaded'] = r['fw_loaded'] or T
                        if '<status>killed</status>' in tx: r['killed'].append(T)
                        for aid in CAP_NOTE.findall(tx): r['caps'][aid] = r['caps'].get(aid, 0) + 1
                    if x.get('type') == 'tool_result':
                        rc = x.get('content'); rc = rc if isinstance(rc, str) else ' '.join(y.get('text', '') for y in (rc or []) if isinstance(y, dict))
                        aid = tur.get('agentId') if isinstance(tur, dict) else None
                        if aid and CAP_RESULT.search(rc): r['caps'][aid] = r['caps'].get(aid, 0) + 1
                        g = pending_q.pop(x.get('tool_use_id'), None)
                        if g:
                            g['answered'] = T; g['error'] = bool(x.get('is_error'))
                            if g['tool'] == 'EnterPlanMode' and not g['error']: r['enter_plan'].append(g['t'])
                            if g['tool'] == 'ExitPlanMode':
                                # the approval string is only trustworthy inside the result linked to a pending
                                # ExitPlanMode call — anywhere else (e.g. a Read of this file's own source) it's noise
                                rr = x.get('content'); rr = rr if isinstance(rr, str) else ' '.join(y.get('text', '') for y in (rr or []) if isinstance(y, dict))
                                if 'User has approved your plan' in rr: r['plan_approved'].append(T)
    return r

def cap_flags(subs, caps):
    """Turn-cap flags: one per capped subagent row, plus caps the master recorded for a subagent whose transcript file is gone."""
    n_x = lambda n: f" ({n}x)" if n > 1 else ''
    flags = [f"{(s['first'] or '')[11:16]} subagent {s['file'][:14]} hit its turn cap{n_x(s['capped'])}" for s in subs if s['capped']]
    seen = {s['file'][6:-6] for s in subs}
    return flags + [f"subagent agent-{aid[:8]} hit its turn cap{n_x(n)} (no transcript file)" for aid, n in caps.items() if aid not in seen]

def spawn_id(p):
    """The id of the Agent call that started a subagent, from the meta.json beside its transcript."""
    try: return json.load(open(p[:-6] + '.meta.json')).get('toolUseId')
    except Exception: return None

def scan_subagents(session_dir, caps):
    rows = []
    for p in sorted(glob.glob(os.path.join(session_dir, 'subagents', '*.jsonl'))):
        first = last = None; turns = 0; models = set(); err = 0; kb = os.path.getsize(p) // 1024
        calls, writes = {}, []   # calls: tool_use id -> (tool, path, start) of an Edit/Write/Bash; writes: (path, start, end) once the result is back
        for d in records(p):
            T = d.get('timestamp')
            if T and d.get('type') in ('user', 'assistant'): first = first or T; last = T   # other records can carry an earlier or later time
            c = (d.get('message') or {}).get('content')
            if d.get('type') == 'assistant':
                turns += 1
                mm = (d.get('message') or {}).get('model')
                if mm: models.add(mm)
                if d.get('isApiErrorMessage'): err += 1
                for x in c if isinstance(c, list) else []:
                    if isinstance(x, dict) and x.get('type') == 'tool_use' and x.get('name') in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'Bash'):
                        i = x.get('input') or {}
                        calls[x['id']] = (x['name'], i.get('file_path') or i.get('notebook_path') or '', T)
            elif d.get('type') == 'user':
                for x in c if isinstance(c, list) else []:
                    call = calls.pop(x.get('tool_use_id'), None) if isinstance(x, dict) and x.get('type') == 'tool_result' else None
                    if not call or not (call[2] and T): continue   # a write with no tool_result, or no clock, is not proven
                    paths = bash_changed(d.get('toolUseResult')) if call[0] == 'Bash' else ([] if x.get('is_error') else [call[1]])
                    writes += [(f, call[2], T) for f in paths if f]
        rows.append(dict(file=os.path.basename(p), spawn=spawn_id(p), first=first, last=last, turns=turns, models=','.join(sorted(models)), err=err, kb=kb, capped=caps.get(os.path.basename(p)[6:-6], 0), writes=writes))
    return rows

def exclude_bash_writes(r, subs):
    """Mark the master's Bash write entries that are not master writes, then set first_edit / first_product_edit from the rest.
    The harness lists what changed under the repo while a command ran (best effort), so a path is marked when
    - 'subagent write': a same-session subagent wrote the same absolute path while the Bash call ran (the two [tool_use, tool_result]
      windows overlap); a call with no known start, or a subagent write with no tool_result, drops nothing;
    - 'no file-writing command': cannot_write() says the command only reads or has git move files.
    Every consumer of r['edits'] skips marked entries. The semantic path-call candidates are cut at the new first product edit."""
    windows = {}
    for s in subs:
        for f, w0, w1 in s['writes']: windows.setdefault(f, []).append((w0, w1))
    verdict = {}
    for e in r['edits']:
        if e['tool'] != 'Bash': continue
        if e.get('t0') and e['t'] and any(w0 <= e['t'] and e['t0'] <= w1 for w0, w1 in windows.get(e['file'], ())): e['excluded'] = 'subagent write'
        else:
            if e.get('cmd') not in verdict: verdict[e.get('cmd')] = cannot_write(e.get('cmd'))
            if verdict[e.get('cmd')]: e['excluded'] = 'no file-writing command'
    live = [e for e in r['edits'] if not e.get('excluded')]
    r['first_edit'] = min((e['t'] for e in live if e['t']), default=None)
    r['first_product_edit'] = cut = min((e['t'] for e in live if e['t'] and product_file(e['file'])), default=None)
    r['path_call_candidates'] = [x for x in r['path_call_candidates'] if cut is None or x['t'] <= cut]

def codex_run(out):
    if not out: return None
    log = out + '.log'
    if not os.path.exists(log): return dict(out=out, missing=True)
    st = os.stat(log); b = getattr(st, 'st_birthtime', st.st_mtime)
    header = ''
    if os.path.exists(out):
        with open(out, errors='ignore') as f: header = f.readline().strip()
    return dict(out=out, minutes=int((st.st_mtime - b) // 60), log_kb=st.st_size // 1024,
                verdict_b=os.path.getsize(out) if os.path.exists(out) else -1, header=header[:140])

def mins(a, b):
    return int((ts(b) - ts(a)).total_seconds() // 60) if a and b else None

def plan_span_end(x0, exit_plan, plan_approved, edits, enter_plan, last):
    """The end of the plan-mode span opened at x0: whichever comes first after x0 among —
    (a) the first ExitPlanMode after x0 whose own next event (among later ExitPlanMode/plan_approved)
        is a plan_approved. A rejected exit does not end the span — reject/revise/approve keeps the
        revision-phase reads inside it.
    (b) the first proven-successful product-file edit after x0 — an Edit/Write/MultiEdit/NotebookEdit
        whose tool_result was not an error, or a Bash write the harness's own changed-file record
        shows and exclude_bash_writes() did not mark — since the harness blocks product edits while
        still in plan mode, one proves plan mode had already ended.
    (c) the next EnterPlanMode after x0, if any: a later enter proves the earlier span was left
        (approved or not) even when neither (a) nor (b) fired for it — so it never scans into a
        later cycle's events.
    With none of the three, the span runs to end of transcript."""
    later_enters = sorted(t for t in enter_plan if t > x0)
    bound = later_enters[0] if later_enters else None
    merged = sorted([(t, 'exit') for t in exit_plan] + [(t, 'approved') for t in plan_approved])
    approved_end = None
    for e in sorted(t for t in exit_plan if t > x0):
        later = [ev for ev in merged if ev[0] > e]
        if later and later[0][1] == 'approved':
            approved_end = e
            break
    prod_edits = sorted(e['t'] for e in edits if e['t'] > x0 and not e.get('error') and not e.get('excluded') and product_file(e['file']))
    edit_end = prod_edits[0] if prod_edits else None
    candidates = [c for c in (approved_end, edit_end, bound) if c is not None]
    return min(candidates) if candidates else last

def semantic_reason(prompt, subagent_type, pinned_model, default_model):
    """--semantic override of REASON: ask jev whether `prompt` gives a genuine reason for the
    off-default pin. True/False on a real answer; None on no key or a failed call, so the caller
    falls back to the regex and suffixes the flag text ' (regex)'."""
    state = {'prompt': prompt[:6000], 'subagent_type': subagent_type,
             'pinned_model': pinned_model, 'default_model': default_model}
    answers = jev.ask(state=state, questions=REASON_QUESTION)
    if answers is None: return None
    ans = answers.get('reason')
    return ans is not None and ans.get('noul', 0) >= NOUL_YES

def reason_suffix(prompt, subagent_type, pinned_model, default_model, semantic):
    """' — reason stated'/' — no reason in prompt', from the REASON regex by default. Under
    --semantic, jev's Noul answer overrides it in both directions (regex hit but no genuine
    reason, or regex miss but a genuine reason); a no-key or failed call falls back to the regex
    result and appends ' (regex)'."""
    reason = bool(REASON.search(prompt))
    fallback = False
    if semantic:
        sem = semantic_reason(prompt, subagent_type, pinned_model, default_model)
        if sem is None: fallback = True
        else: reason = sem
    text = ' — reason stated' if reason else ' — no reason in prompt'
    return text + (' (regex)' if fallback else '')

def resolve_path_call_semantic(sessions, workers=8):
    """--semantic's post-scan PATH_CALL pass (the only source of its network use; the scan itself
    stays network-free). Round by round, asks jev.py's pool about the i-th candidate block of
    every session that still has one and hasn't been decided, and stops a session at its first
    yes by dropping it from the next round. A session whose candidates run out cleanly keeps its
    regex-derived path_call, unflagged; a session where a call returns None (no key or a failed
    call) does too, but is marked so its flag text gets suffixed ' (regex)'."""
    pending = {id(r): r for r in sessions if r['path_call_candidates']}
    if not pending: return
    max_rounds = max(len(r['path_call_candidates']) for r in pending.values())
    for i in range(max_rounds):
        batch, batch_r = [], []
        for key, r in list(pending.items()):
            cands = r['path_call_candidates']
            if i >= len(cands):
                del pending[key]   # exhausted cleanly: regex stands, no suffix
                continue
            batch.append(dict(state={'text': cands[i]['text']}, questions=PATH_CALL_QUESTION))
            batch_r.append((key, r, cands[i]))
        if not batch: continue
        for (key, r, cand), ans in zip(batch_r, jev.ask_many(batch, workers=workers)):
            if ans is None:
                r['path_call_regex_fallback'] = True
                del pending[key]
                continue
            noul_ans = ans.get('path_call')
            if noul_ans is not None and noul_ans.get('noul', 0) >= NOUL_YES:
                r['path_call'] = cand['t']
                del pending[key]
            # else: a real "no" -- stays pending for the next round's candidate

def find_masters(projects_dir, since, min_kb):
    """(masters, skipped, aside), of the sessions whose last message is not before `since`: one (transcript, session dir, subagent count) per session id, oldest first; how many other `<id>.jsonl`
    copies were left out; how many set-aside `<id>.orphaned-<stamp>-<suffix>.jsonl` copies passed the filters, used or not.
    The session id is the file name up to its first dot. Of the exact `<id>.jsonl` copies the largest wins (a shorter one is an older
    snapshot), then the lexicographically last project dir. A set-aside copy is a previous transcript of its session: it is read only for
    an id with no `<id>.jsonl` anywhere (even one the window or size filter drops), and then by the same rule."""
    paths = glob.glob(os.path.join(projects_dir, '*', '*.jsonl'))
    stem = lambda p: os.path.basename(p).split('.')[0]
    live = {stem(p) for p in paths if os.path.basename(p) == stem(p) + '.jsonl'}   # ids with a live transcript, before the window and size filters
    best, copies, aside = {}, 0, 0
    for p in paths:
        if os.path.getmtime(p) < since or (last_message(p) or since) < since: continue
        sid = stem(p); sd = os.path.join(os.path.dirname(p), sid); exact = os.path.basename(p) == sid + '.jsonl'
        nsub = len(glob.glob(os.path.join(sd, 'subagents', '*.jsonl'))); size = os.path.getsize(p)
        if size < min_kb * 1024 and nsub == 0: continue
        copies += exact; aside += not exact
        if not exact and sid in live: continue
        key = (exact, size, os.path.dirname(p), os.path.basename(p))
        if sid not in best or key > best[sid][0]: best[sid] = (key, p, sd, nsub)
    masters = sorted(((p, sd, nsub) for _, p, sd, nsub in best.values()), key=lambda x: os.path.getmtime(x[0]))
    return masters, copies - sum(v[0][0] for v in best.values()), aside

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--since', required=True); ap.add_argument('--projects-dir', default=os.path.expanduser('~/.claude/projects'))
    ap.add_argument('--out', required=True); ap.add_argument('--min-kb', type=int, default=150)
    ap.add_argument('--semantic', action='store_true', help='override REASON/PATH_CALL with jev.py judgments (see SKILL.md); requires the local-only semantic layer (jev.py), not shipped with the kit')
    a = ap.parse_args(); since = dt.datetime.strptime(a.since, '%Y-%m-%d').timestamp()
    if a.semantic:
        global jev
        sys.path.insert(0, os.path.expanduser('~/.claude/local/analyze-arcs'))
        try: import jev
        except ImportError: sys.exit('--semantic requires the local-only semantic layer (jev.py), expected at ~/.claude/local/analyze-arcs/')
    masters, skipped, aside = find_masters(a.projects_dir, since, a.min_kb)
    L = [f"# Arc analysis since {a.since} (generated {dt.datetime.now():%Y-%m-%d %H:%M})", '',
         f"Sessions ≥{a.min_kb} KB or with subagents: {len(masters)}, one per session id; duplicate copies skipped: {skipped}. Times are UTC. Flags are mechanical; judgment findings need the timelines.", '',
         f"Set-aside copies (<id>.orphaned-…): {aside}", '']
    flags_all = []
    scanned = []
    for p, sd, nsub in masters:
        r = scan_master(p); subs = scan_subagents(sd, r['caps']); exclude_bash_writes(r, subs)
        scanned.append((r, subs, os.path.basename(p)[:8], os.path.basename(os.path.dirname(p))))
    if a.semantic: resolve_path_call_semantic([r for r, *_ in scanned])   # post-scan pass: the scan above stayed network-free
    for r, subs, sid, proj in scanned:
        L += [f"## {proj} / {sid}", f"- {r['first']} → {r['last']}, user turns {r['user_turns']}, models {sorted(r['models'])}, claude code {sorted(r['versions']) or '?'}, peak context {r['peak']:,}, api errors {r['api_errors']}",
              f"- prompt: {r['first_prompt']}", f"- feature-workflow loaded: {r['fw_loaded'] or 'no'}; path call line: {r['path_call'] or 'none'}; first master edit: {r['first_edit'] or 'none'}; Bash writes: {'recorded by the harness' if r['bash_diff'] else 'not recorded (Edit/Write only — Claude Code before 2.1.269; a permission mode other than auto/bypassPermissions without bashEditDiffEnabled: true in user or managed settings; or no Bash command in the session changed a file (read-only commands carry no diff))'}",
              f"- subagents {len(subs)} ({sum(s['kb'] for s in subs)//1024} MB), codex launches {len(r['codex'])}, pushes {len(r['pushes'])}, background tasks killed {len(r['killed'])}"]
        flags = []
        path_call_suffix = ' (regex)' if a.semantic and r['path_call_regex_fallback'] else ''
        if r['fw_loaded'] and not (r['path_call'] and r['path_call'] <= r['fw_loaded']): flags.append('no one-shot/pipeline call line before feature-workflow loaded' + path_call_suffix)
        if not r['fw_loaded'] and not r['path_call'] and any(product_file(e['file']) for e in r['edits'] if not e.get('excluded')): flags.append('product edits without a one-shot/pipeline call line' + path_call_suffix)
        for s in r['spawns']:
            want = pins_for(r['first']).get(s['type'])
            if want == 'inherit':
                if s['model'] is not None:
                    suffix = reason_suffix(s['prompt'], s['type'], s['model'], 'inherit', a.semantic)
                    flags.append(f"{s['t'][11:16]} {s['type']} pinned {s['model']} (doctrine: inherit){suffix}")
            elif s['model'] is None: flags.append(f"{s['t'][11:16]} unpinned spawn {s['type']} ({s['desc']})")
            elif want and s['model'] != want:
                suffix = reason_suffix(s['prompt'], s['type'], s['model'], want, a.semantic)
                flags.append(f"{s['t'][11:16]} {s['type']} pinned {s['model']} (doctrine {want}){suffix}")
            if s['name']: flags.append(f"{s['t'][11:16]} named spawn {s['type']} name={s['name']}")
        for c in r['codex']:
            if not c['bg']: flags.append(f"{c['t'][11:16]} codex-challenge run in the foreground")
            if c['out'] and not re.search(r'/claude-\d+/[^/]*|/scratchpad/', c['out']): flags.append(f"{c['t'][11:16]} --out outside scratchpad/docs/reviews: {c['out']}")
        if r['fw_loaded']:
            for e in r['edits']:
                if e['t'] > r['fw_loaded'] and not e.get('excluded') and product_file(e['file']):
                    flags.append(f"{e['t'][11:16]} master {e['tool']} on product file inside pipeline: {e['file']}{' (shared)' if e.get('shared') else ''}")
        for x0 in sorted(r['enter_plan']):
            end = plan_span_end(x0, r['exit_plan'], r['plan_approved'], r['edits'], r['enter_plan'], r['last'])
            reads = [rd for rd in r['reads'] if x0 <= rd['t'] <= end and product_file(rd['file'])]
            if reads:
                n = len(reads); p1, p2, p3 = (reads[i]['file'] if i < n else '' for i in range(3))
                flags.append(f"{x0[11:16]} master read {n} product file(s) in plan mode: {p1}, {p2}, {p3}")
        for x in r['exit_plan']:
            ap_ = next((q for q in r['plan_approved'] if q > x), None); w = mins(x, ap_)
            if w is None: flags.append(f"{x[11:16]} ExitPlanMode never approved in this session")
            elif w > 60: flags.append(f"{x[11:16]} ExitPlanMode waited {w} min for approval")
        for g in r['gates']:
            if g['tool'] == 'AskUserQuestion':
                w = mins(g['t'], g['answered'])
                if w is not None and w > 60: flags.append(f"{g['t'][11:16]} AskUserQuestion waited {w} min: {g['q']}")
        deaths = [s for s in subs if s['err'] and s['turns'] <= 1]
        if deaths: flags.append(f"{len(deaths)} subagent(s) died on an API error before doing work")
        flags += cap_flags(subs, r['caps'])
        L.append('- **flags:** ' + ('; '.join(flags) if flags else 'none'))
        flags_all += [(proj, sid, f) for f in flags]
        if r['spawns']:
            L += ['', '| spawn | type | model | desc | turns | min | KB | model seen |', '|---|---|---|---|---|---|---|---|']
            by_spawn = {s['spawn']: s for s in subs if s['spawn']}
            for s in r['spawns']:
                sub = by_spawn.get(s['id'])
                if sub: L.append(f"| {s['t'][11:16]} | {s['type']} | {s['model']} | {s['desc']} | {sub['turns']} | {mins(sub['first'], sub['last'])} | {sub['kb']} | {sub['models']} |")
                else: L.append(f"| {s['t'][11:16]} | {s['type']} | {s['model']} | {s['desc']} | | | | (no transcript matched) |")
        if r['codex']:
            L += ['', '| launch | bg | range | pin | out | run min | verdict B | header |', '|---|---|---|---|---|---|---|---|']
            for c in r['codex']:
                run = codex_run(c['out']) or {}
                L.append(f"| {c['t'][11:16]} | {'bg' if c['bg'] else 'FG'} | {c['range'][:30]} | {'pin' if c['pin'] else ''} | {(c['out'] or '-')[-40:]} | {run.get('minutes','?')} | {run.get('verdict_b','?')} | {run.get('header','')[:80]} |")
        if r['gates']:
            L += ['', 'gates: ' + '; '.join(f"{g['t'][11:16]} {g['tool']}{' ('+str(mins(g['t'], g['answered']))+' min)' if g['answered'] else ''} {g['q']}" for g in r['gates'])]
        L.append('')
    L += ['## All flags', ''] + [f"- {p} / {s}: {f}" for p, s, f in flags_all] + ([] if flags_all else ['- none'])
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    open(a.out, 'w').write('\n'.join(L) + '\n'); print(a.out, f"({len(masters)} sessions, {len(flags_all)} flags)")

if __name__ == '__main__': main()
