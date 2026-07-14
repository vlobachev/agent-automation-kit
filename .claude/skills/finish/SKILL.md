---
name: finish
description: Finish the current (or a named) git worktree once its PR is merged — remove the worktree, delete the local + remote branch, prune, and return the session to the main checkout. Wraps scripts/wt-finish.sh.
argument-hint: "[branch-or-worktree] [--force] [--all] [--dry-run] [--base <branch>]"
---

# /finish — tear down a finished worktree

Wraps `scripts/wt-finish.sh` so the user can clean up a worktree+branch in one
command after the PR is merged. The script removes the worktree, deletes the
local **and** remote branch, and prunes. It refuses the main checkout and the
worktree the session is currently standing in unconditionally (`--force`
does not override either — there's nothing sane to do with them). It refuses
dirty trees and unmerged branches too, but `--force` overrides both of those
once you've confirmed the PR merged. Merge is checked against the base
branch, which defaults to `dev` (override with `--base main`).

**User input:**

```text
$ARGUMENTS
```

## What to do

1. **Resolve the target.**
   - If `$ARGUMENTS` names a branch or worktree path, that's the target.
   - Otherwise the target is the worktree the session is currently in
     (`git rev-parse --show-toplevel`). Read its branch with
     `git rev-parse --abbrev-ref HEAD`.
   - If the cwd is the main checkout and no argument was given, ask which
     worktree to finish (or suggest `/finish --all`).

2. **Confirm it's safe.** Run a dry-run first and show the user:
   ```bash
   scripts/wt-finish.sh <target> --dry-run
   ```
   If the branch is **not** merged into the base branch (the script will say so),
   stop and tell the user — do NOT pass `--force` on their behalf unless they
   explicitly asked for it or confirmed the PR was squash/rebase-merged. Losing
   unmerged work is the one thing this command must never do silently.

3. **Leave the worktree before deleting it.** git cannot remove the worktree the
   session is standing in. If the target IS the current worktree, call the
   **`ExitWorktree`** tool with `action: "keep"` first — this returns the session
   to the main checkout. (Use `keep`, not `remove`: the script does the removal,
   and `ExitWorktree remove` would race it.) If the target is a *different*
   worktree, no exit is needed.

   **Pinned subagent, `ExitWorktree` fails with the cwd-override error:** a
   subagent spawned with `isolation: "worktree"` (or an explicit cwd) cannot
   call `ExitWorktree` at all — the tool refuses because it would mutate the
   parent session's process-wide cwd, not just the subagent's own (this is
   correct, deliberate harness behavior, not a bug to work around). Do **not**
   fall back to self-invoking `scripts/wt-finish.sh` on your own worktree in
   this situation: your shell's cwd is still physically inside the directory
   the script would `git worktree remove`, so the removal deletes that
   directory out from under your own live process, leaving subsequent Bash
   calls in a stale/dangling cwd (observed live in a past incident — the next
   `cd`/`pwd` failed and the session silently fell back to the shared main
   checkout, exactly the drift CLAUDE.md's "agents drift to shared checkout"
   note warns about). Instead: report the PR as merged/done and stop.
   Worktree teardown for a subagent's own worktree is the orchestrator's job —
   the parent session that spawned you isn't cwd-pinned to that directory and
   can safely run `scripts/wt-finish.sh <branch>` or `ExitWorktree
   action:"remove"` once you report back.

4. **Run the teardown** from the main checkout:
   ```bash
   scripts/wt-finish.sh <target>
   ```
   Pass `--force` / `--all` / `--dry-run` / `--base <branch>` straight through if
   the user supplied them.

5. **Report** what was removed and confirm the session is now back in the main
   checkout, ready for new work. This is the "fresh window" the user wants —
   note that Claude Code can't spawn a new OS terminal window, but the session
   cwd is now the clean main checkout, so starting the next task here is the
   equivalent. If they truly want a separate window, they open a new Claude Code
   session themselves.

## Notes / gotchas

- **Base branch defaults to `dev`** (matches `wt-new.sh`). For a branch that
  targeted `main`, pass `--base main` so merge detection uses the right base.
- **`--all`** sweeps every worktree whose branch is merged into the base branch
  (skips dirty ones and the active session's own worktree). Good for clearing a
  backlog. Always dry-run `--all` first and show the list before doing it for real.
- The remote branch is usually already gone if the PR was merged with
  `gh pr merge --delete-branch`; the script handles "already gone" cleanly.
- Merge detection is `git merge-base --is-ancestor <branch> origin/<base>`, so a
  squash/rebase merge may not register — that's exactly when `--force` (after the
  user confirms the PR merged) is appropriate.
- This skill never bypasses the script's safety gates by hand; if the script
  refuses, surface the reason rather than working around it.
