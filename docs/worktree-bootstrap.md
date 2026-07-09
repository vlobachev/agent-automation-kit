# Worktree bootstrap (`scripts/wt-new.sh`)

Default workflow in this repo is **feature branch in a git worktree → PR
against `dev`** (see [agent task pool](agent-task-pool.md) and the
"PR workflow for dev" memory). The bootstrap script removes the friction
of recreating heavy local state in each new worktree.

## TL;DR

```bash
scripts/wt-new.sh my-slug              # branch "my-slug" off origin/dev
scripts/wt-new.sh feat/197-wt-new      # use full branch name verbatim
scripts/wt-new.sh hotfix-x main        # base off origin/main instead
```

The new worktree lands at `/tmp/wt-<slug>` (slashes in the slug get flattened
for the path, but the branch name keeps them).

## What it does

1. `git fetch origin <base>` then `git worktree add` with a new branch off
   `origin/<base>` (default `dev`).
2. Symlinks shared, heavy-but-regenerable resources from the **main
   checkout** into the worktree:
   - `.env` (gitignored, lives only in the main checkout)
   - `app/.venv` (Python venv — hundreds of MB)
   - `app/frontend/node_modules` (node deps)
   - `data/app_cache.db` (regenerable but slow to refill)
3. **Drift warnings** — does *not* auto-rebuild. If
   `app/requirements*.txt` or `app/frontend/package-lock.json` differ
   between the main checkout and the new worktree, you get a warning
   with the exact remediation command. Run it only if you actually hit
   a missing-dep error.
4. Prints the next steps (push + `gh pr create --base <base>`).

## What it does *not* do

- No automatic `make init` / `npm install` / `npm run build`. Auto-running
  these turns "create a branch" into a minute of waiting and burns CPU
  even when the branch doesn't need a rebuild. Run them on demand.
- No teardown — `git worktree remove /tmp/wt-<slug>` is fine as-is.
- No remote branch creation — happens on first `git push -u origin <branch>`.

## Common case: dep drift

If your branch bumps `requirements.txt`:

```
⚠  app/requirements.txt differs between main checkout and new worktree …
   → cd /tmp/wt-<slug>/app && rm .venv && make init
```

The `rm .venv` removes the symlink (not the real venv), then `make init`
builds a fresh per-branch venv.

Same pattern for `package-lock.json` (`rm node_modules && npm ci`).
