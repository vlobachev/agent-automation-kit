# Publishing

## Model

- `<private-repo>`: full history, work branches, private-only directories. Never pushed to a public remote.
- `<public-repo>`: only squashed, allowlisted snapshots. Public history never receives private history.
- Allowlisted roots: `template/ packs/ kit/ tools/ docs/ .github/ install.sh README.md LICENSE .gitignore`.
  Always excluded: private-only directories (`overlay/`, `private/`), `.claude/worktrees/`, `*.env*`, anything untracked.

## One-time setup

1. Create the denylist OUTSIDE every repo, e.g. `/path/to/denylist.txt`. Format: `tools/leak-denylist.example`.
   List company, product, domain, host, person and internal tool names.
2. Install the hooks: `tools/install-git-hooks.sh --denylist /path/to/denylist.txt` (path stored in local git config only).
3. Clone `<public-repo>` somewhere outside `<private-repo>`; its `origin` must be a github.com URL.

## Publish

1. In `<private-repo>`: named branch, clean working tree.
2. Dry run (default, writes nothing): `tools/publish-public.sh --public-clone /path/to/public-clone --denylist /path/to/denylist.txt --message "Release notes"`
3. Read the MANIFEST (every file, sha256, size) and the added/changed/removed summary. Anything surprising: stop.
4. Commit: same command plus `--confirm`. One snapshot commit is created in the clone; the scan is re-run on it.
5. Inspect: `git -C /path/to/public-clone show --stat HEAD`.
6. Push yourself: the script prints the exact `git -C <clone> push origin HEAD` line. It never pushes.

## Gates

- pre-commit: scans staged changes. commit-msg: scans the message.
- pre-push: scans the full patch history about to leave the machine.
- publish: scans the export and the commit message before anything is written, and the resulting commit after.
- CI: generic rules only (no denylist exists there).

## Do not rely on

- The scanner is a safety net, not proof. It finds what its rules and your denylist describe.
- Read the manifest every time. Keep the denylist current when a new private name appears.

## If something leaked

- Not pushed yet: rewrite or drop the commit (`git -C <clone> reset --hard HEAD~1`, fix, redo).
- Pushed: treat it as public. History rewrite does not unpublish it. The human owner rotates any exposed credential.
