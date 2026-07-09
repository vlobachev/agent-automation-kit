# Safe merge (`scripts/safe-merge.sh`)

The repo is on a GitHub free plan + private, so platform-level branch
protection isn't available. `scripts/safe-merge.sh` is a thin soft gate:
it refuses to call `gh pr merge` until every check on the PR has finished
and passed.

It does **not** prevent a determined bypass via raw `gh pr merge` or the
API. The goal is to catch honest accidents — agents or humans hitting
"merge" while CI is red.

## TL;DR

```bash
scripts/safe-merge.sh 201              # gate then merge (default --merge)
scripts/safe-merge.sh 201 --squash     # gate then squash-merge
scripts/safe-merge.sh 201 --force      # bypass the gate (emergency)
```

Extra arguments after the PR number are passed through to `gh pr merge`,
so anything `gh pr merge` accepts (`--squash`, `--rebase`, `--delete-branch`,
`--admin`, etc.) works as expected.

## How it works

1. `gh pr checks <PR> --watch --fail-fast` blocks until every check on
   the head SHA finishes.
2. Exit code interpretation:
   - `0` → all green → proceed to `gh pr merge`.
   - `1` → at least one check failed/cancelled → **refuse**, print the
     PR's check view URL.
   - `8` → still pending after watch (shouldn't happen normally) →
     refuse, suggest re-running.
3. On success, `gh pr merge <PR> [args...]` runs with the user's flags
   (defaults to `--merge` if none provided).

## When to use `--force`

Only when you've consciously decided to merge despite red CI — typically
an emergency revert or a hotfix where the failing check is a known false
positive. The script prints a `[FORCE]` warning so it leaves a trace
in shell history / scrollback.

## Why this exists (and what it doesn't replace)

This is a workaround for the lack of real branch protection. Real
protection would require either:
- Making the repo public (free branch protection / rulesets), or
- Upgrading the org to GitHub Team plan (~$4/seat/month).

If we ever do either of those, `safe-merge.sh` becomes redundant — at
that point the GitHub Settings UI gates this directly. Until then, this
is the cheapest insurance against merging a red PR.
