### `analyze.py` treats code in `.claude/worktrees/` as not product code

**What.** `product_file()` exempts every path that contains `/.claude`, so files under
`<repo>/.claude/worktrees/<name>/` never count. Drop the `/.claude/worktrees/<name>` part of the path before the test.

**Why.** Sessions that work in a worktree there are invisible to three checks: the master editing product code inside
a pipeline, product edits without a call line, and product reads in plan mode. Measured 2026-12-24 on sessions since
2026-12-14: one-shot sessions with code edits went from 4 to 30 once the prefix was dropped. The first check stayed
at 0 Edit/Write calls on code files after the fix, so no missed violation is known.

**Depends.** Nothing. If `move-analyze-arcs-out.md` goes first, fix it in the new home.

**Effort.** One line plus a test.
