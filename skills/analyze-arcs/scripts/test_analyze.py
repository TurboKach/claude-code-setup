#!/usr/bin/env python3
"""Plain assert-based tests for analyze.py's plan-mode span, Bash-read token filter, session dedupe, Bash-write exclusions and pin-reason cue.
Run: python3 test_analyze.py
No pytest, no fixtures on disk — everything is built in-process."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze

fails = 0

def check(name, got, want):
    global fails
    if got != want:
        fails += 1
        print(f"FAIL {name}: got {got!r} want {want!r}")
    else:
        print(f"ok   {name}")

# --- bash_read_paths: the six command shapes plus the reported false-negative/positive cases ---
check("cat single path", analyze.bash_read_paths("cat file1.txt"), ["file1.txt"])
check("head -n consumes its count, not a path", analyze.bash_read_paths("head -n 5 dir/file2.py"), ["dir/file2.py"])
check("tail before &&", analyze.bash_read_paths("tail -f log/file3.log && echo done"), ["log/file3.log"])
check("less path", analyze.bash_read_paths("less docs/readme.md"), ["docs/readme.md"])
check("grep drops pattern, keeps path", analyze.bash_read_paths("grep -n pattern src/app.py"), ["src/app.py"])
check("sed drops script, keeps path", analyze.bash_read_paths("sed -n '1,5p' config.yaml"), ["config.yaml"])

check("cat Makefile (no dot-extension, no slash)", analyze.bash_read_paths("cat Makefile"), ["Makefile"])
check("rg TODO src (bare dir, no slash/extension)", analyze.bash_read_paths("rg TODO src"), ["src"])
check("grep quoted path-like pattern is not a path",
      analyze.bash_read_paths("grep 'src/app.py' docs/x.md"), ["docs/x.md"])
check("cat on line 2 of a multi-line command",
      analyze.bash_read_paths("echo start\ncat file4.txt\necho end"), ["file4.txt"])
check("sed address range is not a path",
      analyze.bash_read_paths("sed -n '/^a:/,/^b:/p' file.yaml"), ["file.yaml"])

# --- quoting: quoted metacharacters never split a segment or terminate the capture ---
check("quoted pipe inside a grep pattern", analyze.bash_read_paths("grep -E 'foo|bar' src/app.py"), ["src/app.py"])
check("quoted '; cat' is text, not a command", analyze.bash_read_paths('echo "; cat x"'), [])
check("unbalanced quote yields nothing, no exception", analyze.bash_read_paths('cat "file.txt'), [])
check("unbalanced quote only kills its own segment",
      analyze.bash_read_paths('cat a.txt && cat "b'), ["a.txt"])
check("double-quoted path is unquoted once", analyze.bash_read_paths('cat "dir with space/x.py"'), ["dir with space/x.py"])

# --- grep/rg: the pattern is an operand only when no -e/-f/--regexp gave it ---
check("grep -e PAT", analyze.bash_read_paths("grep -e foo bar.py"), ["bar.py"])
check("grep -ePAT attached", analyze.bash_read_paths("grep -efoo bar.py"), ["bar.py"])
check("grep --regexp=PAT", analyze.bash_read_paths("grep --regexp=foo bar.py"), ["bar.py"])
check("grep --regexp PAT", analyze.bash_read_paths("grep --regexp foo bar.py"), ["bar.py"])
check("grep -f FILE leaves every operand a path", analyze.bash_read_paths("grep -f pats.txt src/app.py"), ["src/app.py"])
check("bare rg needle reads the cwd", analyze.bash_read_paths("rg needle"), ["."])
check("grep -r needle reads the cwd", analyze.bash_read_paths("grep -r needle"), ["."])

# --- option values are consumed with their option, per command ---
check("grep -m N", analyze.bash_read_paths("grep -m 3 pat path.py"), ["path.py"])
check("grep -A/-B context counts", analyze.bash_read_paths("grep -A 3 -B 2 pat f.py"), ["f.py"])
check("grep --include=GLOB", analyze.bash_read_paths("grep --include=*.py pat src"), ["src"])
check("rg -g GLOB and -t TYPE", analyze.bash_read_paths("rg -t py -g '*.py' pat src"), ["src"])
check("tail -c N", analyze.bash_read_paths("tail -c 100 f.log"), ["f.log"])
check("tail --lines=N", analyze.bash_read_paths("tail --lines=5 f.log"), ["f.log"])
check("head -n 5 on a plan file", analyze.bash_read_paths("head -n 5 docs/prompts/plan.md"), ["docs/prompts/plan.md"])
check("sed -i[SUFFIX] takes no separate value", analyze.bash_read_paths("sed -i.bak 's/a/b/' f.txt"), ["f.txt"])
check("sed -e SCRIPT leaves every operand a path",
      analyze.bash_read_paths("sed -n -e '/^a:/,/^b:/p' a.yaml b.yaml"), ["a.yaml", "b.yaml"])
check("sed -eSCRIPT attached", analyze.bash_read_paths("sed -n -e1,5p a.yaml"), ["a.yaml"])

# --- redirections are not operands; a < redirect is a read ---
check("2>/dev/null is not a path", analyze.bash_read_paths("cat x.txt 2>/dev/null"), ["x.txt"])
check("> target is not a path", analyze.bash_read_paths("cat x.txt >out.txt"), ["x.txt"])
check("cat <path is a read", analyze.bash_read_paths("cat <src/app.py"), ["src/app.py"])
check("grep pat <path is a read of path only", analyze.bash_read_paths("grep pat <src/app.py"), ["src/app.py"])
check("heredoc is not a read", analyze.bash_read_paths("cat <<'EOF'\nhello\nEOF"), [])
check("bare heredoc delimiter is not a read", analyze.bash_read_paths("cat << EOF"), [])
check("BSD sed -i '' keeps only the file", analyze.bash_read_paths("sed -i '' 's/a/b/' notes.md"), ["notes.md"])

# --- segments split on || and newlines too ---
check("|| splits segments", analyze.bash_read_paths("grep -q pat a.py || cat b.py"), ["a.py", "b.py"])
check("multi-line command, one read per line",
      analyze.bash_read_paths("cd /x\ncat one.py\nrg needle two/"), ["one.py", "two/"])

# --- product_file normalizes before matching ---
check("traversal out of docs/prompts is product", analyze.product_file("docs/prompts/../../src/app.py"), True)
check("plan file stays exempt", analyze.product_file("docs/prompts/plan.md"), False)
check("normalized plan file stays exempt", analyze.product_file("src/../docs/prompts/plan.md"), False)

# --- product_file: a trailing slash on an exempt directory must not defeat the match ---
check("docs/prompts/ (trailing slash) stays exempt", analyze.product_file("docs/prompts/"), False)
check("docs/prompts (no trailing slash) stays exempt", analyze.product_file("docs/prompts"), False)
check("/tmp/ stays scratch", analyze.product_file("/tmp/"), False)
check("/tmp (no trailing slash) stays scratch", analyze.product_file("/tmp"), False)
check("/tmp/x stays scratch", analyze.product_file("/tmp/x"), False)
check("docs/promptsX is product (no false match)", analyze.product_file("docs/promptsX"), True)

# --- plan_span_end: reject -> revise -> approve keeps the span open past the rejected exit ---
def t(s): return f"2026-01-01T00:00:{s:02d}"

check("rejected exit does not end the span; approved exit does",
      analyze.plan_span_end(t(0), [t(10), t(30)], [t(40)], [], [], t(50)), t(30))
check("no approved exit ever, no edit either -> end of transcript",
      analyze.plan_span_end(t(0), [t(10)], [], [], [], t(20)), t(20))
check("no approved exit ever, but a proven product edit closes the span",
      analyze.plan_span_end(t(0), [], [], [dict(t=t(5), file='src/app.py', error=False)], [], t(20)), t(5))
check("an edit whose result errored proves nothing -> end of transcript",
      analyze.plan_span_end(t(0), [], [], [dict(t=t(5), file='src/app.py', error=True)], [], t(20)), t(20))
check("an edit to a non-product file proves nothing -> end of transcript",
      analyze.plan_span_end(t(0), [], [], [dict(t=t(5), file='docs/prompts/plan.md', error=False)], [], t(20)), t(20))
check("a later enter_plan closes an unclosed earlier span",
      analyze.plan_span_end(t(0), [], [], [], [t(15)], t(50)), t(15))
check("a later enter_plan does not override an earlier approved exit within the cycle",
      analyze.plan_span_end(t(0), [t(5)], [t(6)], [], [t(15)], t(50)), t(5))

# --- scan_master_records: a synthetic transcript exercising both invariants end to end ---
def tool_use(T, tid, name, inp=None):
    return dict(type='assistant', timestamp=T,
                message=dict(model='claude-x', content=[dict(type='tool_use', id=tid, name=name, input=inp or {})]))

def tool_result(T, tid, content='ok', is_error=False):
    return dict(type='user', timestamp=T,
                message=dict(content=[dict(type='tool_result', tool_use_id=tid, content=content, is_error=is_error)]))

def read_use(T, tid, path):
    return tool_use(T, tid, 'Read', dict(file_path=path))

recs = [
    tool_use(t(0), 'e1', 'EnterPlanMode'),
    tool_result(t(1), 'e1'),                                    # opens the span at t(0)
    tool_use(t(2), 'x1', 'ExitPlanMode'),
    tool_result(t(3), 'x1', content='the user rejected the plan'),   # rejected: does not end the span
    read_use(t(4), 'r1', 'src/inside_after_reject.py'),
    tool_use(t(5), 'x2', 'ExitPlanMode'),
    tool_result(t(6), 'x2', content='User has approved your plan. ok'),   # approved: ends the span
    read_use(t(7), 'r2', 'src/outside_after_approve.py'),
]
r = analyze.scan_master_records(recs)
check("enter_plan opened once", r['enter_plan'], [t(0)])
check("exit_plan has both exits", r['exit_plan'], [t(2), t(5)])
check("plan_approved recorded", r['plan_approved'], [t(6)])
end = analyze.plan_span_end(r['enter_plan'][0], r['exit_plan'], r['plan_approved'], r['edits'], r['enter_plan'], r['last'])
check("span end is the approved exit, not the rejected one", end, t(5))
inside = [rd['file'] for rd in r['reads'] if r['enter_plan'][0] <= rd['t'] <= end and analyze.product_file(rd['file'])]
check("read during the rejected/revision phase is inside the span", inside, ['src/inside_after_reject.py'])
outside = [rd['file'] for rd in r['reads'] if not (r['enter_plan'][0] <= rd['t'] <= end) and analyze.product_file(rd['file'])]
check("read after the approved exit is outside the span", outside, ['src/outside_after_approve.py'])

# --- a denied EnterPlanMode opens nothing ---
recs_denied = [
    tool_use(t(0), 'e1', 'EnterPlanMode'),
    tool_result(t(1), 'e1', content='denied', is_error=True),
    read_use(t(2), 'r1', 'src/never_windowed.py'),
]
r2 = analyze.scan_master_records(recs_denied)
check("denied EnterPlanMode opens no span", r2['enter_plan'], [])

def edit_use(T, tid, name, path):
    return tool_use(T, tid, name, dict(file_path=path))

# --- (a) the approval string in a tool_result with no pending ExitPlanMode call is not an approval ---
recs_false_close = [
    tool_use(t(0), 'e1', 'EnterPlanMode'),
    tool_result(t(1), 'e1'),                                             # opens the span at t(0)
    read_use(t(2), 'r1', 'analyze.py'),
    tool_result(t(3), 'r1', content='...\nif \'User has approved your plan\' in rr: ...'),  # a Read, not an ExitPlanMode result
    read_use(t(4), 'r2', 'src/still_inside.py'),
]
ra = analyze.scan_master_records(recs_false_close)
check("(a) approval string outside an ExitPlanMode result is not recorded", ra['plan_approved'], [])
end_a = analyze.plan_span_end(ra['enter_plan'][0], ra['exit_plan'], ra['plan_approved'], ra['edits'], ra['enter_plan'], ra['last'])
check("(a) span stays open through both reads", end_a, ra['last'])
inside_a = [rd['file'] for rd in ra['reads'] if ra['enter_plan'][0] <= rd['t'] <= end_a and analyze.product_file(rd['file'])]
check("(a) both reads are inside the still-open span", sorted(inside_a), ['analyze.py', 'src/still_inside.py'])

# --- (b) enter -> exit(rejected) -> reads -> exit(approved) -> reads: middle reads in, trailing out ---
recs_b = [
    tool_use(t(0), 'e1', 'EnterPlanMode'), tool_result(t(1), 'e1'),
    tool_use(t(2), 'x1', 'ExitPlanMode'),
    tool_result(t(3), 'x1', content='the user rejected the plan', is_error=True),
    read_use(t(4), 'r1', 'src/middle.py'),
    tool_use(t(5), 'x2', 'ExitPlanMode'),
    tool_result(t(6), 'x2', content='User has approved your plan. ok'),
    read_use(t(7), 'r2', 'src/trailing.py'),
]
rb = analyze.scan_master_records(recs_b)
end_b = analyze.plan_span_end(rb['enter_plan'][0], rb['exit_plan'], rb['plan_approved'], rb['edits'], rb['enter_plan'], rb['last'])
inside_b = [rd['file'] for rd in rb['reads'] if rb['enter_plan'][0] <= rd['t'] <= end_b and analyze.product_file(rd['file'])]
outside_b = [rd['file'] for rd in rb['reads'] if not (rb['enter_plan'][0] <= rd['t'] <= end_b) and analyze.product_file(rd['file'])]
check("(b) middle read (after rejection, before approval) is inside", inside_b, ['src/middle.py'])
check("(b) trailing read (after approval) is outside", outside_b, ['src/trailing.py'])

# --- (c) enter -> reads -> successful Edit on a product file -> reads: first reads in, later reads out ---
recs_c = [
    tool_use(t(0), 'e1', 'EnterPlanMode'), tool_result(t(1), 'e1'),
    read_use(t(2), 'r1', 'src/before_edit.py'),
    edit_use(t(3), 'ed1', 'Edit', 'src/app.py'),
    tool_result(t(4), 'ed1', content='edited'),
    read_use(t(5), 'r2', 'src/after_edit.py'),
]
rc = analyze.scan_master_records(recs_c)
end_c = analyze.plan_span_end(rc['enter_plan'][0], rc['exit_plan'], rc['plan_approved'], rc['edits'], rc['enter_plan'], rc['last'])
inside_c = [rd['file'] for rd in rc['reads'] if rc['enter_plan'][0] <= rd['t'] <= end_c and analyze.product_file(rd['file'])]
outside_c = [rd['file'] for rd in rc['reads'] if not (rc['enter_plan'][0] <= rd['t'] <= end_c) and analyze.product_file(rd['file'])]
check("(c) end of span is the successful edit's timestamp", end_c, t(3))
check("(c) read before the proven edit is inside", inside_c, ['src/before_edit.py'])
check("(c) read after the proven edit is outside", outside_c, ['src/after_edit.py'])

# --- (d) enter -> reads -> Edit whose result is_error -> reads: all in (edit didn't prove anything) ---
recs_d = [
    tool_use(t(0), 'e1', 'EnterPlanMode'), tool_result(t(1), 'e1'),
    read_use(t(2), 'r1', 'src/before_edit.py'),
    edit_use(t(3), 'ed1', 'Edit', 'src/app.py'),
    tool_result(t(4), 'ed1', content='blocked: still in plan mode', is_error=True),
    read_use(t(5), 'r2', 'src/after_edit.py'),
]
rd_ = analyze.scan_master_records(recs_d)
end_d = analyze.plan_span_end(rd_['enter_plan'][0], rd_['exit_plan'], rd_['plan_approved'], rd_['edits'], rd_['enter_plan'], rd_['last'])
inside_d = [rd['file'] for rd in rd_['reads'] if rd_['enter_plan'][0] <= rd['t'] <= end_d and analyze.product_file(rd['file'])]
check("(d) a failed edit proves nothing; span runs to end of transcript", end_d, rd_['last'])
check("(d) both reads stay inside the still-open span", sorted(inside_d), ['src/after_edit.py', 'src/before_edit.py'])

# --- (e) an Edit with no tool_result at all (session interrupted) proves nothing ---
recs_e = [
    tool_use(t(0), 'e1', 'EnterPlanMode'), tool_result(t(1), 'e1'),
    read_use(t(2), 'r1', 'src/before_edit.py'),
    edit_use(t(3), 'ed1', 'Edit', 'src/app.py'),   # no tool_result for ed1 -- session interrupted
]
re_ = analyze.scan_master_records(recs_e)
check("(e) an edit with no tool_result is unproven", re_['edits'][0]['error'], True)
end_e = analyze.plan_span_end(re_['enter_plan'][0], re_['exit_plan'], re_['plan_approved'], re_['edits'], re_['enter_plan'], re_['last'])
check("(e) unresolved edit does not close the span; span runs to end of transcript", end_e, re_['last'])

# --- (f) two plan-mode cycles: enter -> rejected/manual exit -> proven edit -> enter -> approved exit ---
recs_f = [
    tool_use(t(0), 'e1', 'EnterPlanMode'), tool_result(t(1), 'e1'),                 # cycle 1 opens
    read_use(t(2), 'r1', 'src/cycle1_read.py'),
    tool_use(t(3), 'x1', 'ExitPlanMode'),
    tool_result(t(4), 'x1', content='the user rejected the plan', is_error=True),   # cycle 1: rejected exit
    edit_use(t(5), 'ed1', 'Edit', 'src/app.py'),
    tool_result(t(6), 'ed1', content='edited'),                                     # proven edit closes cycle 1
    tool_use(t(7), 'e2', 'EnterPlanMode'), tool_result(t(8), 'e2'),                 # cycle 2 opens
    read_use(t(9), 'r2', 'src/cycle2_read.py'),
    tool_use(t(10), 'x2', 'ExitPlanMode'),
    tool_result(t(11), 'x2', content='User has approved your plan. ok'),            # cycle 2: approved exit
    read_use(t(12), 'r3', 'src/after_approve.py'),
]
rf = analyze.scan_master_records(recs_f)
check("(f) both cycles opened", rf['enter_plan'], [t(0), t(7)])
end_f1 = analyze.plan_span_end(rf['enter_plan'][0], rf['exit_plan'], rf['plan_approved'], rf['edits'], rf['enter_plan'], rf['last'])
end_f2 = analyze.plan_span_end(rf['enter_plan'][1], rf['exit_plan'], rf['plan_approved'], rf['edits'], rf['enter_plan'], rf['last'])
check("(f) cycle 1 span ends at its own proven edit, not cycle 2's approved exit", end_f1, t(5))
check("(f) cycle 2 span ends at its own approved exit", end_f2, t(10))
inside_f1 = [rd['file'] for rd in rf['reads'] if rf['enter_plan'][0] <= rd['t'] <= end_f1 and analyze.product_file(rd['file'])]
inside_f2 = [rd['file'] for rd in rf['reads'] if rf['enter_plan'][1] <= rd['t'] <= end_f2 and analyze.product_file(rd['file'])]
outside_f2 = [rd['file'] for rd in rf['reads'] if rd['t'] > end_f2 and analyze.product_file(rd['file'])]
check("(f) cycle 1 read is attributed to cycle 1's span", inside_f1, ['src/cycle1_read.py'])
check("(f) cycle 2 read is attributed to cycle 2's span", inside_f2, ['src/cycle2_read.py'])
check("(f) read after cycle 2's approval is outside every span", outside_f2, ['src/after_approve.py'])

# ---------------------------------------------------------------- --semantic: PATH_CALL candidate collection
def text_msg(T, text):
    return dict(type='assistant', timestamp=T, message=dict(model='claude-x', content=[dict(type='text', text=text)]))

def user_str(T, text):
    return dict(type='user', timestamp=T, message=dict(content=text))

recs_cap = [text_msg(t(i), 'x' * 700) for i in range(10)] + \
    [user_str(t(20), 'Base directory for this skill: /foo/feature-workflow'), text_msg(t(21), 'after fw text')]
r_cap = analyze.scan_master_records(recs_cap)
check("path_call_candidates capped at 8 per session", len(r_cap['path_call_candidates']), 8)
check("each candidate truncated to 600 chars", all(len(c['text']) == 600 for c in r_cap['path_call_candidates']), True)
check("candidates only precede fw_loaded", all(c['t'] < r_cap['fw_loaded'] for c in r_cap['path_call_candidates']), True)
check("text after fw_loaded is not a candidate", any(c['t'] == t(21) for c in r_cap['path_call_candidates']), False)

recs_edit_cutoff = [text_msg(t(0), 'before the edit'), edit_use(t(1), 'ed1', 'Edit', 'src/app.py'),
                     tool_result(t(2), 'ed1', content='edited'), text_msg(t(3), 'after the edit')]
r_ec = analyze.scan_master_records(recs_edit_cutoff)
check("first_product_edit recorded", r_ec['first_product_edit'], t(1))
check("only the pre-edit block is a candidate", [c['text'] for c in r_ec['path_call_candidates']], ['before the edit'])

recs_nonproduct_edit = [text_msg(t(0), 'before'), edit_use(t(1), 'ed1', 'Edit', 'docs/prompts/plan.md'),
                         tool_result(t(2), 'ed1', content='edited'), text_msg(t(3), 'still collected')]
r_np = analyze.scan_master_records(recs_nonproduct_edit)
check("an edit to a non-product file does not close the cutoff", r_np['first_product_edit'], None)
check("both blocks are candidates when the edit is not a product file",
      [c['text'] for c in r_np['path_call_candidates']], ['before', 'still collected'])

# ---------------------------------------------------------------- --semantic: resolve_path_call_semantic (post-scan pass)
# analyze.py's own `import jev` is lazy (main(), --semantic only); these tests exercise the
# semantic-override functions directly, so they import jev themselves, same as main() would.
sys.path.insert(0, os.path.expanduser('~/.claude/local/analyze-arcs'))
try:
    import jev
    analyze.jev = jev
except ImportError:   # the local-only semantic layer is not shipped with the kit
    jev = None

if jev is not None:
    def make_r(candidates, path_call=None):
        return dict(path_call=path_call, path_call_candidates=candidates, path_call_regex_fallback=False)

    class FakePathCallAskMany:
        def __init__(self, fn):
            self.calls = []
            self.fn = fn

        def __call__(self, items, workers=8):
            self.calls.append(list(items))
            return [self.fn(kw['state']['text']) for kw in items]

    def yn_answer(text):
        if text == 'FAIL':
            return None
        return {'path_call': {'type': 'noul', 'noul': 0.9 if 'yes' in text else 0.1}}

    r_a = make_r([dict(t='ta0', text='yes text'), dict(t='ta1', text='irrelevant')])
    r_b = make_r([dict(t='tb0', text='no1'), dict(t='tb1', text='no2'), dict(t='tb2', text='yes3')])
    r_c = make_r([dict(t='tc0', text='no')])
    r_e = make_r([dict(t='te0', text='no')], path_call='regex_ts')

    fake_pc = FakePathCallAskMany(yn_answer)
    orig_ask_many = analyze.jev.ask_many
    analyze.jev.ask_many = fake_pc
    try:
        analyze.resolve_path_call_semantic([r_a, r_b, r_c, r_e])
    finally:
        analyze.jev.ask_many = orig_ask_many

    check("session stops at its first yes candidate", r_a['path_call'], 'ta0')
    check("session keeps trying later candidates until it finds a yes", r_b['path_call'], 'tb2')
    check("session exhausted with no yes keeps its (None) regex path_call", r_c['path_call'], None)
    check("session exhausted with no yes is not marked as a failure fallback", r_c['path_call_regex_fallback'], False)
    check("session with an existing regex path_call and no yes keeps that value", r_e['path_call'], 'regex_ts')
    check("3 rounds run (the longest candidate list has 3 entries)", len(fake_pc.calls), 3)
    check("round 0 batches every session with a candidate", len(fake_pc.calls[0]), 4)
    check("round 1 drops the session that already found yes or exhausted a 1-candidate list",
          len(fake_pc.calls[1]), 1)
    check("round 2 only the still-undecided session remains", len(fake_pc.calls[2]), 1)

    r_fail = make_r([dict(t='td0', text='FAIL')])
    analyze.jev.ask_many = fake_pc
    fake_pc.calls.clear()
    try:
        analyze.resolve_path_call_semantic([r_fail])
    finally:
        analyze.jev.ask_many = orig_ask_many
    check("a failed call (no key or exhausted retries) keeps the regex path_call", r_fail['path_call'], None)
    check("a failed call marks the session for the ' (regex)' flag suffix", r_fail['path_call_regex_fallback'], True)

    fake_pc.calls.clear()
    analyze.jev.ask_many = fake_pc
    try:
        analyze.resolve_path_call_semantic([make_r([])])
    finally:
        analyze.jev.ask_many = orig_ask_many
    check("no sessions with candidates -> no-op, no call made", fake_pc.calls, [])

    # ---------------------------------------------------------------- --semantic: REASON override (both directions) + fallback
    orig_ask = analyze.jev.ask
    try:
        analyze.jev.ask = lambda **kw: {'reason': {'type': 'noul', 'noul': 0.1}}
        check("regex hits but semantic overrides to 'no reason'",
              analyze.reason_suffix("the reason is money", "fixer", "opus", "sonnet", True), ' — no reason in prompt')

        analyze.jev.ask = lambda **kw: {'reason': {'type': 'noul', 'noul': 0.9}}
        check("regex misses but semantic overrides to 'reason stated'",
              analyze.reason_suffix("just do it, opus please", "fixer", "opus", "sonnet", True), ' — reason stated')

        analyze.jev.ask = lambda **kw: None
        check("no key/failed call falls back to the regex, suffixed ' (regex)'",
              analyze.reason_suffix("the reason is clear", "fixer", "opus", "sonnet", True), ' — reason stated (regex)')

        check("without --semantic, only the regex runs, no suffix ever",
              analyze.reason_suffix("the reason is clear", "fixer", "opus", "sonnet", False), ' — reason stated')
    finally:
        analyze.jev.ask = orig_ask
else:
    print("skip semantic tests: jev.py (local-only semantic layer) not present")

# --- pins_for: a session is judged by the pins in force when it started ---
check("pre-cutover session: executor doctrine is sonnet",
      analyze.pins_for("2026-09-20T10:00:00.000Z")['step-executor'], 'sonnet')
check("pre-cutover session: fixer doctrine is sonnet",
      analyze.pins_for("2026-09-22T23:59:59.000Z")['fixer'], 'sonnet')
check("first opus-period session: executor doctrine is opus",
      analyze.pins_for("2026-09-23T00:00:01.000Z")['team-executor'], 'opus')
check("last opus-period session: fixer doctrine is opus",
      analyze.pins_for("2026-09-28T23:59:59.000Z")['fixer'], 'opus')
check("first sonnet-5.5 session: executor doctrine is sonnet",
      analyze.pins_for("2026-09-29T00:00:01.000Z")['step-executor'], 'sonnet')
check("sonnet-5.5 period: team-reviewer stays opus",
      analyze.pins_for("2026-10-01T00:00:00.000Z")['team-reviewer'], 'opus')
# --- REASON: the plan-marked Opus categories count as a stated reason ---
for phrase in ("Opus: a design call the plan leaves to the executor", "Opus: spans several subsystems",
               "Opus: concurrency in the queue", "Opus: security-sensitive auth change",
               "Opus: data migration", "Opus: long-horizon structural refactor", "Opus: careful judgment"):
    check(f"REASON matches: {phrase}", bool(analyze.REASON.search(phrase)), True)
check("REASON does not match a bare pin", bool(analyze.REASON.search("use opus please")), False)
check("unknown start: current pins", analyze.pins_for(None), analyze.PINS)
check("legacy plan-reviewer name keeps its pin", analyze.PINS['team-plan-reviewer'], analyze.PINS['plan-reviewer'])

# --- subagent turn caps: detected from the MASTER transcript (background notification, foreground Agent result) ---
import json, tempfile
def cap_note(T, aid, n=200):
    return user_str(T, f'<task-notification>\n<task-id>{aid}</task-id>\n<tool-use-id>toolu_x</tool-use-id>\n<status>completed</status>\n'
                       f'<summary>Agent "Step 4" stopped at its {n}-turn limit (partial result; SendMessage to task-id to continue)</summary>\n</task-notification>')
def fg_result(T, tid, aid, text):
    d = tool_result(T, tid, [dict(type='text', text=text)]); d['toolUseResult'] = dict(status='completed', agentId=aid); return d
recs_caps = [cap_note(t(1), 'aaa111'), cap_note(t(2), 'bbb222'), cap_note(t(3), 'aaa111'),
             dict(type='queue-operation', operation='enqueue', timestamp=t(3), content='<task-id>ccc333</task-id><summary>x stopped at its 200-turn limit (p)</summary>'),
             fg_result(t(4), 'u1', 'ddd444', 'NOTE: this agent stopped at its 200-turn limit before finishing. The text below is PARTIAL output.'),
             user_str(t(5), 'the reviewer said it hit the turn limit and stopped at its 60-turn limit in prose'),
             fg_result(t(6), 'u2', 'eee555', 'Done. Note the turn limit is 200.'),
             tool_result(t(7), 'u3', 'stopped at its 200-turn limit before finishing')]   # no toolUseResult.agentId: no agent to blame
caps = analyze.scan_master_records(recs_caps)['caps']
check("background notifications count per event, per agent id", (caps.get('aaa111'), caps.get('bbb222')), (2, 1))
check("foreground Agent result maps via toolUseResult.agentId", caps.get('ddd444'), 1)
check("queue-operation duplicate, prose and agentless results add nothing", sorted(caps), ['aaa111', 'bbb222', 'ddd444'])
cf = analyze.cap_flags([dict(file='agent-aaa111.jsonl', first='2026-10-04T10:05:00', capped=2)], {'aaa111': 2, 'zzz999': 1})
check("cap flag for a row keeps its repeat count", cf[0], "10:05 subagent agent-aaa111.j hit its turn cap (2x)")
check("a cap whose subagent file is missing is still flagged", cf[1:], ["subagent agent-zzz999 hit its turn cap (no transcript file)"])
with tempfile.TemporaryDirectory() as sd:
    os.makedirs(os.path.join(sd, 'subagents'))
    for aid in ('aaa111', 'bbb222', 'zzz999'):
        with open(os.path.join(sd, 'subagents', f'agent-{aid}.jsonl'), 'w') as f:
            f.write(json.dumps(dict(type='user', timestamp=t(0), message=dict(content='Hit the turn limit? no, ordinary text'))) + '\n')
    rows = {x['file']: x['capped'] for x in analyze.scan_subagents(sd, caps)}
check("capped count lands on the matching subagent file only",
      rows, {'agent-aaa111.jsonl': 2, 'agent-bbb222.jsonl': 1, 'agent-zzz999.jsonl': 0})

# --- REASON: "Opus" needs its cue (`because` or a colon) in the same sentence, within 20 characters ---
for phrase in ("You run on Opus because the step spans two repos", "You run on Opus: the reviewer needs it", "Opus because this is a hard call",
               "Model: Opus, because the step is hard", "Opus is pinned because the step is hard", "Opus for this"):
    check(f"REASON matches: {phrase}", bool(analyze.REASON.search(phrase)), True)
for phrase in ("Spawn it with model opus now", "Use opus and run the whole suite on the fixture because it is stable",
               "Pin: opus. The fixture is stable because it is seeded", "Run it because the suite is flaky"):
    check(f"REASON does not match: {phrase}", bool(analyze.REASON.search(phrase)), False)

# --- find_masters: one section per session id ---
def write_session(root, proj, name, text, subagents=0):
    d = os.path.join(root, proj); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), 'w') as f: f.write(text)
    for i in range(subagents):
        os.makedirs(os.path.join(d, name.split('.')[0], 'subagents'), exist_ok=True)
        with open(os.path.join(d, name.split('.')[0], 'subagents', f'agent-{i}.jsonl'), 'w') as f: f.write('{}\n')

def chosen(root, min_kb=0, since=0):
    masters, skipped = analyze.find_masters(root, since, min_kb)[:2]   # skipped: other <id>.jsonl copies left out
    return [os.path.relpath(p, root) for p, _, _ in masters], skipped

def set_aside(root, min_kb=0, since=0):
    return analyze.find_masters(root, since, min_kb)[2:]   # (set-aside copies found,)

with tempfile.TemporaryDirectory() as root:
    write_session(root, '-a-old', 's1.jsonl', 'same\n'); write_session(root, '-b-new', 's1.jsonl', 'same\n')
    check("identical pair: one section, the lexicographically last project dir, one copy skipped",
          chosen(root), (['-b-new/s1.jsonl'], 1))
    check("no set-aside copy: the count is 0", set_aside(root), (0,))
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-a-old', 's2.jsonl', 'a\nb\nc\n'); write_session(root, '-b-new', 's2.jsonl', 'a\nb\n')
    check("prefix pair: the longer copy wins, even in the earlier-named dir", chosen(root), (['-a-old/s2.jsonl'], 1))
with tempfile.TemporaryDirectory() as root:
    for proj in ('-a', '-b', '-c'): write_session(root, proj, 's3.jsonl', 'same\n')
    check("any number of copies: all but the winner are skipped and counted", chosen(root), (['-c/s3.jsonl'], 2))
# A set-aside <id>.orphaned-<stamp>-<suffix>.jsonl copy folds into its id but never beats a live <id>.jsonl, whatever the sizes.
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-p', 's4.jsonl', 'a\n'); write_session(root, '-p', 's4.orphaned-20261001T101010-ab12.jsonl', 'a\nb\nc\n')
    check("an exact <id>.jsonl beats a larger .orphaned- copy of its id", chosen(root), (['-p/s4.jsonl'], 0))
    check("the set-aside copy is counted on its own, not as a skipped duplicate", set_aside(root), (1,))
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-p', 's5.orphaned-1-x.jsonl', 'a\n', subagents=1); write_session(root, '-p', 's5.orphaned-2-y.jsonl', 'a\nb\n')
    masters = analyze.find_masters(root, 0, 0)[0]
    check("with no <id>.jsonl anywhere, the largest set-aside copy stands in",
          [os.path.relpath(p, root) for p, _, _ in masters], ['-p/s5.orphaned-2-y.jsonl'])
    check("a set-aside winner takes its subagents from <proj>/<id>, not from its own file name",
          (masters[0][1], masters[0][2]), (os.path.join(root, '-p', 's5'), 1))
    check("every set-aside copy is counted, none as a skipped duplicate", (chosen(root)[1], set_aside(root)), (0, (2,)))
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-p', 's6.jsonl', 'a\nb\n'); write_session(root, '-p', 's6.orphaned-1-x.jsonl', 'a\n')
    check("a smaller set-aside copy loses to the live transcript", chosen(root), (['-p/s6.jsonl'], 0))
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-a', 's7.jsonl', 'a\n'); write_session(root, '-b', 's7.jsonl', 'a\n'); write_session(root, '-a', 's7.orphaned-1-x.jsonl', 'a\nb\nc\n')
    check("among exact copies the size-then-dir rule holds, whatever a set-aside copy weighs",
          (chosen(root), set_aside(root)), ((['-b/s7.jsonl'], 1), (1,)))
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-p', 's8.jsonl', 'x\n'); write_session(root, '-p', 's8.orphaned-1-x.jsonl', 'x' * 2048 + '\n')
    check("a live copy the size filter drops is not replaced by its set-aside copy",
          (chosen(root, min_kb=1), set_aside(root, min_kb=1)), (([], 0), (1,)))
    os.utime(os.path.join(root, '-p', 's8.jsonl'), (1, 1))
    check("a live copy outside the window is not replaced by its set-aside copy", chosen(root, since=1000), ([], 0))
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-a-old', 's9.jsonl', 'same\n', subagents=2); write_session(root, '-b-new', 's9.jsonl', 'same\n', subagents=1)
    masters = analyze.find_masters(root, 0, 0)[0]
    check("subagents come from the winning copy's dir", (os.path.dirname(masters[0][0]).endswith('-b-new'), masters[0][2]), (True, 1))
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-p', 'small.jsonl', 'x\n'); write_session(root, '-p', 'kept.jsonl', 'x\n', subagents=1)
    check("a small transcript is kept only with subagents", chosen(root, min_kb=1), (['-p/kept.jsonl'], 0))
    os.utime(os.path.join(root, '-p', 'kept.jsonl'), (1, 1))
    check("--since still filters on modification time", chosen(root, min_kb=0, since=1000), (['-p/small.jsonl'], 0))

# --- cannot_write: a skip needs every segment on the closed allowlist ---
D3 = ('git status --porcelain | wc -l && git revert --no-edit c93056d 2>&1 | tail -2 && git log --oneline -3 && git diff --stat 08b6960 HEAD | tail -1; '
      'echo "diff-vs-plan-head-exit=$(git diff --quiet 08b6960 HEAD; echo $?)"; git status --porcelain | head')
for cmd in (D3, "git checkout x | tail -2", "cd d && git status", "GIT_PAGER=cat git -C d --git-dir=g --no-pager log", "git -P --namespace n stash",
            "git merge --no-ff b -m 'Merge A & B (x=y) -> main' 2>&1 | tail -3", "git log > /dev/null 2>&1", "git pull --ff-only && git log -1 --format=%h",
            "git log `git rev-parse HEAD`", "git log '$(rm x)'", "git commit -q -m 'x' && git status | head", "sort in | head",
            "git switch -c x origin/dev", "git rebase --onto main a b", "git rebase --continue", "git rebase -i main", "git stash push -m x", "git stash show -p",
            "git cherry-pick -x abc", "git checkout --ours f", "git restore --source=HEAD~1 --staged --worktree -- f", "git reset --hard origin/dev",
            "git revert --no-edit abc", "git pull --rebase -q", "git fetch -q origin dev && git merge --ff-only origin/dev", "git tag -f t HEAD", "git branch -D x",
            "git merge --ff-only -q dev && git push -u origin dev 2>&1 | tail -3",
            "git diff --name-only --diff-filter=U | wc -l", "git log --oneline --first-parent -3 --format=%h", "git log --exclude=refs/heads/x --all", "git show -s HEAD",
            "GIT_EDITOR=true git rebase --continue 2>&1 | tail -1", "SKIP=pytest git commit -qm x", "GIT_EDITOR=true SKIP=a,b git rebase --continue",
            "rg -l pat | head", "rg --glob '*.py' pat src", "rg -n -e pat -g '!x' .", "sort -u in | head", "sort -k2,2 -t, -n in", "sort --check in",
            "tail -n 5 f | cut -c1-80", "grep -rnE 'a|b' src | wc -l", "ls -la | column -t", "jq -r .a f", "cat -n f | tr -d '\\n'", "echo --- header ---", "printf '%s\\n' a", "true"):
    check(f"cannot write: {cmd[:60]}", analyze.cannot_write(cmd), True)
for cmd in ("git apply p", "git am p", "git -C d apply p", "git \"apply\" p", "git checkout x && sed -i '' s/a/b/ f", "git checkout x && sed -ni 5p f",
            "echo x > f", "echo x>f", "echo 'a b'>f", "git log | tee f", "git log >> f", "git log &> f", "git log > /dev/null > f", "git status & rm x", "git status; rm x",
            "git log | xargs rm", "cat <(rm x)", "(git status)", "sort -o out in", "sort --output=out in", "uniq in out", "cp a b", "python3 -c 1",
            "git log $(rm x)", "echo \"$(rm x)\"", "echo $((1+2))", "git $SUB", "git", "x=1", "cat > f <<'EOF'\nhi\nEOF", "git commit -F - <<'EOF'\nmsg\nEOF",
            "git commit -m 'unbalanced", "/usr/bin/git log", "", None):
    check(f"counted: {cmd!r}"[:70], analyze.cannot_write(cmd), False)
# sed is not on the list: a script's w/W/e commands and s///w, s///e flags write files or run programs, -f hides the script in a file, -i edits in place
for cmd in ("sed -f script.sed f", "sed -n -f s.sed f", "sed --file=s.sed f", "sed 'w out' f", "sed -n '1,5p;w out' f", "sed 's/a/b/w out' f", "sed -e 'W out' f",
            "sed '1e touch x' f", "sed 's/a/b/e' f", "sed -n 1,5p f", "git status | sed -n 1,5p", "git checkout x && sed -n 1,5p f"):
    check(f"counted (sed): {cmd!r}"[:70], analyze.cannot_write(cmd), False)
# git: only the listed subcommands pass; these write files by hand (rm, mv, clean, config --file, format-patch -o, archive, ...) or are not listed
for cmd in ("git rm f", "git rm -q -r d", "git mv a b", "git clean -fd", "git config --file f k v", "git config k v", "git format-patch -o d HEAD~1",
            "git archive -o f HEAD", "git bundle create f HEAD", "git checkout-index -a --prefix=d/", "git clone u d", "git init d", "git worktree add d",
            "git submodule update", "git bisect run cmd", "git read-tree -u HEAD", "git status && git rm f"):
    check(f"counted (git subcommand): {cmd!r}"[:70], analyze.cannot_write(cmd), False)
# git: an allowed subcommand's own options can still name a file to write or a program to run (`--output`, rebase `--exec`/`-x`, `--upload-pack`)
for cmd in ("git diff --output=f", "git diff --stat --output f", "git log --output f", "git log --output=f -3", "git show --output=f", "git stash show --output=f",
            "git rebase --exec 'touch f' main", "git rebase -x 'touch f' main", "git rebase -ix 'touch f' main", "git rebase -i --exec=cmd main",
            "git fetch --upload-pack=cmd", "git fetch --upload=cmd", "git pull --upload-pack cmd", "git log -3 | head && git diff --outp=f",
            "git push --receive-pack=cmd", "git push --exec cmd origin dev"):
    check(f"counted (git option): {cmd!r}"[:70], analyze.cannot_write(cmd), False)
# git global options and leading assignments outside the closed lists can name a program (-c core.fsmonitor, --exec-path, GIT_EXTERNAL_DIFF, PATH) or a file (GIT_INDEX_FILE)
for cmd in ("git -c core.fsmonitor=cmd status", "git -c alias.x='!touch f' log", "git -c a=b log", "git --exec-path=d log", "git --config-env=a=B log", "git -p log",
            "git --bare log", "GIT_EXTERNAL_DIFF=cmd git diff", "GIT_INDEX_FILE=x git add -A", "PATH=d git log", "GIT_EDITOR=vim git rebase --continue",
            "GIT_PAGER='tee f' git log", "FOO=1 git log", "SKIP=a GIT_SSH_COMMAND=cmd git fetch"):
    check(f"counted (git global): {cmd!r}"[:70], analyze.cannot_write(cmd), False)
# filters: options that write a file or run a program (sort -o/--compress-program/-T, rg --pre/--hostname-bin/-z)
for cmd in ("rg --pre cmd pat", "rg --pre=cmd pat", "rg --hostname-bin cmd pat", "rg -z pat", "rg -lz pat", "rg --search-zip pat",
            "sort --compress-program=sh in", "sort --compress-program sh in", "sort --comp=sh in", "sort -T d in", "sort --temporary-directory=d in",
            "sort --out out in", "sort -uo out in", "git log | sort -o out"):
    check(f"counted (filter option): {cmd!r}"[:70], analyze.cannot_write(cmd), False)

# --- exclude_bash_writes: a master Bash path is dropped on an overlapping same-path subagent write, or when the command cannot write ---
def bash_use(T, tid, cmd): return tool_use(T, tid, 'Bash', dict(command=cmd))
def bash_result(T, tid, files, shared=False, key='changedFiles'):
    d = tool_result(T, tid)
    d['toolUseResult'] = dict(bashEditDiff={key: files, 'moreFiles': 0, **({'shared': True} if shared else {})})
    return d
SRC, OTHER = '/repo/src/app.py', '/repo/src/other.py'

def master_with(*recs): return analyze.scan_master_records([user_str(t(0), 'Base directory for this skill: /x/feature-workflow'), *recs])

def sub_rows(*recs):
    with tempfile.TemporaryDirectory() as sd:
        os.makedirs(os.path.join(sd, 'subagents'))
        with open(os.path.join(sd, 'subagents', 'agent-1.jsonl'), 'w') as f:
            for x in recs: f.write(json.dumps(x) + '\n')
        return analyze.scan_subagents(sd, {})

def excluded_after(master_recs, sub_recs):
    r = master_with(*master_recs); analyze.exclude_bash_writes(r, sub_rows(*sub_recs)); return [e.get('excluded') for e in r['edits']]

SED = "sed -i '' s/a/b/ src/app.py"
master_bash = [bash_use(t(10), 'b1', SED), bash_result(t(20), 'b1', [SRC])]
check("overlapping same-path subagent Edit drops the path",
      excluded_after(master_bash, [edit_use(t(12), 's1', 'Edit', SRC), tool_result(t(13), 's1')]), ['subagent write'])
check("same path, subagent write before the call starts: counted",
      excluded_after(master_bash, [edit_use(t(1), 's1', 'Edit', SRC), tool_result(t(2), 's1')]), [None])
check("same path, subagent write after the call ends: counted",
      excluded_after(master_bash, [edit_use(t(30), 's1', 'Write', SRC), tool_result(t(31), 's1')]), [None])
check("another path: counted", excluded_after(master_bash, [edit_use(t(12), 's1', 'Edit', OTHER), tool_result(t(13), 's1')]), [None])
check("a subagent write with no tool_result drops nothing", excluded_after(master_bash, [edit_use(t(12), 's1', 'Edit', SRC)]), [None])
check("a subagent write whose tool_result is an error drops nothing",
      excluded_after(master_bash, [edit_use(t(12), 's1', 'Edit', SRC), tool_result(t(13), 's1', is_error=True)]), [None])
check("a subagent Bash write (bashEditDiff) drops the path too",
      excluded_after(master_bash, [bash_use(t(11), 's1', 'python3 w.py'), bash_result(t(15), 's1', [SRC])]), ['subagent write'])
check("a subagent Bash write listed under files[].filePath counts as well",
      excluded_after(master_bash, [bash_use(t(11), 's1', 'python3 w.py'), bash_result(t(15), 's1', [dict(filePath=SRC)], key='files')]),
      ['subagent write'])
check("a master Bash result with no tool_use on record has no window: counted",
      excluded_after([bash_result(t(20), 'b9', [SRC])], [edit_use(t(12), 's1', 'Edit', SRC), tool_result(t(13), 's1')]), [None])
check("only the overlapped path of a multi-path call is dropped",
      excluded_after([bash_use(t(10), 'b1', SED), bash_result(t(20), 'b1', [SRC, OTHER])], [edit_use(t(12), 's1', 'Edit', SRC), tool_result(t(13), 's1')]),
      ['subagent write', None])
check("a git-only command drops its paths", excluded_after([bash_use(t(10), 'b1', 'git checkout x'), bash_result(t(20), 'b1', [SRC])], []), ['no file-writing command'])
check("git rm is a master write: counted", excluded_after([bash_use(t(10), 'b1', 'git rm -q src/app.py'), bash_result(t(20), 'b1', [SRC])], []), [None])
check("git status | sed 'w out' is a master write: counted",
      excluded_after([bash_use(t(10), 'b1', "git status | sed -n 'w src/app.py'"), bash_result(t(20), 'b1', [SRC])], []), [None])
check("a record's shared flag is kept on its entries",
      [e['shared'] for e in master_with(bash_use(t(10), 'b1', SED), bash_result(t(20), 'b1', [SRC], shared=True))['edits']], [True])

# --- bash_diff: a session reads "recorded" when any Bash result carries a bashEditDiff record, even one that lists no file ---
def bash_record(T, tid, bed):
    d = tool_result(T, tid); d['toolUseResult'] = dict(bashEditDiff=bed); return d
LONE_RECORDS = (("a shared mark with an empty list", {'shared': True, 'changedFiles': []}),
                ("a shared mark with files and moreFiles but no list", {'files': [], 'moreFiles': 0, 'shared': True}),
                ("an unavailable mark alone", {'unavailable': True}),
                ("an unavailable mark with files and moreFiles but no list", {'files': [], 'moreFiles': 0, 'unavailable': True}),
                ("a skipped mark with files and moreFiles but no list", {'files': [], 'moreFiles': 0, 'skipped': True}))
for name, bed in LONE_RECORDS:
    r_rec = master_with(bash_use(t(10), 'b1', 'git status'), bash_record(t(20), 'b1', bed))
    check(f"{name}: recorded, and no path becomes a master write", (r_rec['bash_diff'], r_rec['edits']), (True, []))
check("a null bashEditDiff proves nothing: not recorded",
      master_with(bash_use(t(10), 'b1', 'git status'), bash_record(t(20), 'b1', None))['bash_diff'], False)
check("a result with no bashEditDiff: not recorded", master_with(bash_use(t(10), 'b1', 'ls'), tool_result(t(20), 'b1'))['bash_diff'], False)

# --- an excluded entry neither ends the plan span nor sets first_product_edit nor closes the semantic candidates ---
def with_bash_write(cmd):
    r = analyze.scan_master_records([tool_use(t(0), 'e1', 'EnterPlanMode'), tool_result(t(1), 'e1'), text_msg(t(2), 'before the write'),
                                     bash_use(t(5), 'b1', cmd), bash_result(t(6), 'b1', [SRC]), text_msg(t(7), 'after the write')])
    analyze.exclude_bash_writes(r, [])
    return r, analyze.plan_span_end(r['enter_plan'][0], r['exit_plan'], r['plan_approved'], r['edits'], r['enter_plan'], r['last'])
r_ex, end_ex = with_bash_write('git checkout x')
check("excluded Bash write: first_product_edit stays unset", (r_ex['first_edit'], r_ex['first_product_edit']), (None, None))
check("excluded Bash write: the plan span runs to end of transcript", end_ex, r_ex['last'])
check("excluded Bash write: both candidate blocks stay", [c['text'] for c in r_ex['path_call_candidates']], ['before the write', 'after the write'])
r_in, end_in = with_bash_write(SED)
check("counted Bash write: sets first_edit and first_product_edit", (r_in['first_edit'], r_in['first_product_edit']), (t(6), t(6)))
check("counted Bash write: ends the plan span", end_in, t(6))
check("counted Bash write: candidates are cut at it", [c['text'] for c in r_in['path_call_candidates']], ['before the write'])
check("plan_span_end skips an excluded entry",
      analyze.plan_span_end(t(0), [], [], [dict(t=t(5), file=SRC, error=False, excluded='x')], [], t(20)), t(20))

# --- the session window: the last message decides, not the file's modification time ---
def msg(kind, stamp, **extra): return json.dumps(dict(type=kind, timestamp=stamp, message=dict(content='x'), **extra)) + '\n'
SINCE = analyze.dt.datetime(2026, 12, 14, tzinfo=analyze.dt.timezone.utc).timestamp()
with tempfile.TemporaryDirectory() as root:
    write_session(root, '-p', 'old.jsonl', msg('user', '2026-12-10T09:00:00.000Z'))
    write_session(root, '-p', 'late-record.jsonl', msg('assistant', '2026-12-11T15:07:17.856Z') + msg('attachment', '2026-12-14T04:58:20.565Z'))
    write_session(root, '-p', 'spans.jsonl', msg('user', '2026-12-12T09:00:00.000Z') + msg('assistant', '2026-12-14T00:00:01.000Z'))
    write_session(root, '-p', 'long-tail.jsonl', msg('user', '2026-12-15T09:00:00.000Z') + json.dumps(dict(type='attachment', blob='y' * 200000)) + '\n')
    check("window: a session whose last message is before --since is left out, a fresh mtime or a later bookkeeping record notwithstanding",
          sorted(chosen(root, since=SINCE)[0]), ['-p/long-tail.jsonl', '-p/spans.jsonl'])

# --- roster rows: a spawn is matched to its transcript by the Agent call's id, never by order ---
def agent_use(T, i, kind): return dict(type='assistant', timestamp=T, message=dict(content=[dict(type='tool_use', id=i, name='Agent', input=dict(subagent_type=kind, model='sonnet', description=i, prompt='p'))]))
def roster(transcripts, spawns):
    """The roster rows main() writes: (description, turns, model seen) per spawn. transcripts: (file, spawn id or None, start, model, turns)."""
    with tempfile.TemporaryDirectory() as root:
        d = os.path.join(root, '-p', 'feed', 'subagents'); os.makedirs(d)
        with open(os.path.join(root, '-p', 'feed.jsonl'), 'w') as f:
            for x in spawns: f.write(json.dumps(x) + '\n')
        for name, use, start, model, turns in transcripts:
            with open(os.path.join(d, f'agent-{name}.jsonl'), 'w') as f:
                for n in range(turns): f.write(json.dumps(dict(type='assistant', timestamp=t(start + n), message=dict(model=model, content=[]))) + '\n')
            if use:
                with open(os.path.join(d, f'agent-{name}.meta.json'), 'w') as f: json.dump(dict(toolUseId=use), f)
        out = os.path.join(root, 'report.md')
        argv, sys.argv = sys.argv, ['analyze.py', '--since', '2026-01-01', '--projects-dir', root, '--out', out, '--min-kb', '0']
        try: analyze.main()
        finally: sys.argv = argv
        rows = [[c.strip() for c in l.strip('|\n').split('|')] for l in open(out) if l.startswith('| 00:')]
        return [(r[3], r[4], r[7]) for r in rows]
check("roster: a spawn that left no transcript and a nested agent's transcript shift nothing",
      roster([('a', 'nested', 1, 'haiku', 9), ('b', 'step-2', 5, 'model-two', 2), ('c', 'step-3', 6, 'model-three', 3)],
             [agent_use(t(0), 'step-1', 'step-executor'), agent_use(t(4), 'step-2', 'step-executor'), agent_use(t(5), 'step-3', 'fixer')]),
      [('step-1', '', '(no transcript matched)'), ('step-2', '2', 'model-two'), ('step-3', '3', 'model-three')])
check("roster: transcripts that start out of spawn order still land on their own rows",
      roster([('a', 'one', 9, 'model-one', 1), ('b', 'two', 3, 'model-two', 2)], [agent_use(t(0), 'one', 'fixer'), agent_use(t(1), 'two', 'fixer')]),
      [('one', '1', 'model-one'), ('two', '2', 'model-two')])
check("roster: a transcript with no recorded spawn id is never guessed onto a row",
      roster([('a', None, 1, 'model-one', 1)], [agent_use(t(0), 'one', 'fixer')]), [('one', '', '(no transcript matched)')])

with tempfile.TemporaryDirectory() as sd:
    os.makedirs(os.path.join(sd, 'subagents'))
    with open(os.path.join(sd, 'subagents', 'agent-1.jsonl'), 'w') as f:
        f.write(msg('attachment', '2026-12-18T01:00:00.000Z') + msg('user', '2026-12-18T03:00:00.000Z') + msg('assistant', '2026-12-18T03:04:00.000Z') + msg('system', '2026-12-18T05:00:00.000Z'))
    row = analyze.scan_subagents(sd, {})[0]
    check("roster: an agent's minutes run from its first message to its last, not from other records", analyze.mins(row['first'], row['last']), 4)

# --- main(): one section per session id, the weekly.sh-parsed shapes, and the (shared) label ---
with tempfile.TemporaryDirectory() as root:
    session = [user_str(t(0), 'Base directory for this skill: /x/feature-workflow'),
               bash_use(t(10), 'b1', SED), bash_result(t(20), 'b1', [SRC, OTHER], shared=True),
               bash_use(t(30), 'b2', 'git checkout x'), bash_result(t(31), 'b2', ['/repo/src/moved.py'])]
    for proj in ('-Users-me-Dev-a-old', '-Users-me-Dev-b-new'):
        os.makedirs(os.path.join(root, proj))
        with open(os.path.join(root, proj, '0123456789ab-cdef.jsonl'), 'w') as f:
            for x in session: f.write(json.dumps(x) + '\n')
    os.makedirs(os.path.join(root, '-Users-me-Dev-b-new', '0123456789ab-cdef', 'subagents'))
    with open(os.path.join(root, '-Users-me-Dev-b-new', '0123456789ab-cdef', 'subagents', 'agent-1.jsonl'), 'w') as f:
        for x in (edit_use(t(12), 's1', 'Edit', OTHER), tool_result(t(13), 's1')): f.write(json.dumps(x) + '\n')
    # a larger set-aside copy of the same session, with one more product write: the live copy must still be the one reported
    with open(os.path.join(root, '-Users-me-Dev-b-new', '0123456789ab-cdef.orphaned-20261001T101010-ab12.jsonl'), 'w') as f:
        for x in session + [bash_use(t(50), 'b3', SED), bash_result(t(51), 'b3', ['/repo/src/extra.py'])]: f.write(json.dumps(x) + '\n')
    out = os.path.join(root, 'report.md')
    argv, sys.argv = sys.argv, ['analyze.py', '--since', '2026-01-01', '--projects-dir', root, '--out', out, '--min-kb', '0']
    try: analyze.main()
    finally: sys.argv = argv
    report = open(out).read().splitlines()
    sections = [l.split() for l in report if l.startswith('## ') and l != '## All flags']
    check("one section for the two copies, shaped for weekly.sh (## <proj> / <id8>, NF == 4)",
          [(s[0], s[2], len(s), s[1]) for s in sections], [('##', '/', 4, '-Users-me-Dev-b-new')])
    check("the header counts the skipped <id>.jsonl copy", any('duplicate copies skipped: 1' in l for l in report), True)
    check("the header reports set-aside copies on their own line", [l for l in report if 'Set-aside' in l], ["Set-aside copies (<id>.orphaned-…): 1"])
    import re
    check("weekly.sh's pipeline-arc grep (feature-workflow loaded: [0-9]) still finds the line",
          sum(1 for l in report if re.search(r'feature-workflow loaded: [0-9]', l)), 1)
    check("the master-write flag keeps the counted path with (shared), drops the overlapped path and the git-only call",
          [l.split(': ', 1)[1] for l in report if l.startswith('- ') and ' / ' in l and 'master Bash on product file' in l],
          [f"00:00 master Bash on product file inside pipeline: {SRC} (shared)"])
    check("a session with a Bash record says so", any('Bash writes: recorded by the harness' in l for l in report), True)

# --- main(): a session with no Bash record says why, and one whose only record lists no file reads "recorded", on the feature-workflow loaded line ---
def feature_line(records):
    """The '- feature-workflow loaded:' line analyze.main() writes for a projects dir holding one session made of `records`."""
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, '-Users-me-Dev-p'))
        with open(os.path.join(root, '-Users-me-Dev-p', 'fedcba9876543210.jsonl'), 'w') as f:
            for x in records: f.write(json.dumps(x) + '\n')
        out = os.path.join(root, 'report.md')
        argv, sys.argv = sys.argv, ['analyze.py', '--since', '2026-01-01', '--projects-dir', root, '--out', out, '--min-kb', '0']
        try: analyze.main()
        finally: sys.argv = argv
        return [l for l in open(out).read().splitlines() if l.startswith('- feature-workflow loaded:')]
LINE_HEAD = "- feature-workflow loaded: no; path call line: none; first master edit: none; Bash writes: "
chatter = [user_str(t(0), 'hello'), text_msg(t(1), 'ok')]
check("no Bash record: the line names the three causes, version, permission mode and no changed file", feature_line(chatter),
      [LINE_HEAD + "not recorded (Edit/Write only — Claude Code before 2.1.269; a permission mode other than auto/bypassPermissions "
                   "without bashEditDiffEnabled: true in user or managed settings; or no Bash command in the session changed a file "
                   "(read-only commands carry no diff))"])
for name, bed in LONE_RECORDS:
    check(f"{name}: the line says recorded", feature_line(chatter + [bash_use(t(2), 'b1', 'git status'), bash_record(t(3), 'b1', bed)]),
          [LINE_HEAD + "recorded by the harness"])

print()
if fails:
    print(f"{fails} FAILED")
    sys.exit(1)
print("all passed")
