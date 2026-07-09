# Remote Agents (Claude Code Routines)

This doc covers running **development tasks from your phone** via Claude Code
remote routines, plus the longer-term plan to self-host a similar container.
Replace `your-org/your-repo` and the example hosts below with your own.

## What is a remote agent?

A scheduled, isolated Claude Code session that runs in the cloud:

- Spawned by a cron schedule or one-time trigger.
- Clones a git repo into a sandboxed environment (ephemeral, no state between
  runs).
- Has its own set of allowed tools, env vars / secrets, and optional MCP
  connectors.
- Can do anything you can: read code, edit, run tests, open PRs, comment on
  issues — within whatever permissions the env's secrets grant.

Two entities to keep separate:

| Entity | What it is | Where managed |
|---|---|---|
| **Environment** | Long-lived config: env vars, secrets, MCP connectors, setup script. Reused across many routines. | https://claude.ai/code/environments (web UI only) |
| **Routine** (a.k.a. trigger) | A schedule + a prompt + a reference to one environment. | `/schedule` skill in CC, or web UI |

## Architecture: mobile-driven dev loop

```
phone (GitHub mobile app)
    │
    │ open issue with label: mobile-request
    ▼
GitHub issues queue
    │
    │ cron fires (e.g. daily 16:00 local)
    ▼
remote routine (Anthropic cloud)
    │  - clones repo
    │  - reads CLAUDE.md
    │  - lists open issues labeled mobile-request
    │  - picks oldest, marks in-progress
    │  - implements, opens PR, comments on issue
    ▼
PR in your-org/your-repo
    │
    │ existing CI: tests, automerge, deploy
    ▼
production
```

You don't need a laptop. Phone → issue → next routine tick → PR → merge → live.

## One-time setup

### 0. Create the GitHub App (one-time, ~10 min)

Authentication for the routine uses a GitHub App, not a personal access
token. The App generates short-lived (1-hour) installation tokens at the
start of every routine run, so even if a token leaks the blast radius is
minimal.

1. Go to `https://github.com/organizations/your-org/settings/apps/new`
2. Fill:
   - **GitHub App name**: `your-repo-bot`
   - **Homepage URL**: `https://github.com/your-org/your-repo`
   - **Webhook → Active**: ☐ uncheck (we don't need webhooks for cron mode)
   - **Repository permissions**: Contents `r/w`, Pull requests `r/w`,
     Issues `r/w`, Workflows `read`, Metadata `read` (auto)
   - **Where can this App be installed?**: Only on this account
3. Click **Create GitHub App**.
4. On the App settings page, note the **App ID** (numeric, shown near the top).
5. Scroll down → **Private keys** → **Generate a private key** → download
   the `.pem` file. Store it somewhere safe — you'll paste its contents
   into the environment as a secret.
6. In the left sidebar of the App page → **Install App** → install on
   your org → **Only select repositories** → `your-repo` → Install.
7. After install you'll be redirected to a URL like
   `https://github.com/organizations/your-org/settings/installations/12345678`.
   The trailing number is the **Installation ID**. Note it.

### 1. Create the environment

1. Go to https://claude.ai/code/environments → **New environment**.
2. Name it `your-repo`. Kind: `Anthropic Cloud`.
3. **Setup script**: paste the contents of [`setup-script.sh`](./setup-script.sh).
4. **Environment variables.** claude.ai env UI has only one input type
   ("Environment variables") — Anthropic stores them encrypted at rest, so
   the var/secret distinction is implicit. Add what your project needs, e.g.:

   | Name | Source |
   |---|---|
   | `GH_APP_ID` | numeric App ID from your App's settings page |
   | `GH_APP_INSTALLATION_ID` | numeric ID from the install URL |
   | `GH_APP_PRIVATE_KEY_B64` | `.pem` file, base64-encoded single line (see below) |
   | `<YOUR_API_KEYS>` | any keys your tests/build need at runtime |

   **Encoding the PEM:** claude.ai env vars don't support multiline values,
   so base64-encode the `.pem` locally to a single line:

   ```bash
   base64 -i ~/Downloads/your-repo-bot.*.private-key.pem | tr -d '\n' | pbcopy
   ```

   Paste into `GH_APP_PRIVATE_KEY_B64`. The setup script decodes it back
   to PEM at runtime.

   **Add only what the routine actually needs.** Every extra secret widens
   the attack surface — leave out keys for services the routine never calls.

5. Save → note the `env_…` ID. It is referenced as `environment_id` in routines.

### 2. Prepare the issue label

On GitHub (`your-org/your-repo` → Issues → Labels):

- Create label `mobile-request` (any color).
- Optionally create `in-progress` and `bot-done` for state tracking.

### 3. Create the routine

In a Claude Code session:

```
/schedule
```

Pick **Create**. The skill will collect schedule, env, repo, prompt. Use:

- **Schedule**: a cron expression in UTC (e.g. `0 14 * * *` for daily 14:00 UTC;
  adjust for your timezone and DST)
- **Environment**: `your-repo`
- **Repo**: `https://github.com/your-org/your-repo`
- **Allowed tools**: `Bash, Read, Write, Edit, Glob, Grep, WebFetch, WebSearch`
- **Prompt**: see [`routine-prompt.md`](./routine-prompt.md)

## Mobile workflow

1. Idea hits while away from laptop.
2. Open GitHub mobile app → new issue in `your-org/your-repo`.
3. Title: short imperative. Body: as much context as you want.
4. Add label `mobile-request`.
5. Optionally set priority via title prefix: `[P0]`, `[P1]`, `[P2]`.
6. Wait until next routine tick (or trigger now via `/schedule` → Run).
7. Routine comments on the issue with progress, then links a PR.
8. Existing CI handles tests + automerge + deploy.

## Operating the routine

```bash
# List all routines
/schedule  # then pick "List existing routines"

# Trigger now (don't wait for cron)
/schedule  # then pick "Run a routine now"

# Change schedule, prompt, env
/schedule  # then pick "Update a routine"
```

Logs and artifacts of each run: https://claude.ai/code/routines/{ID}

To delete a routine: web UI only (https://claude.ai/code/routines).

## Cost & resource notes

- Each run consumes Anthropic API tokens — budget similar to a hands-on CC
  session of equivalent length.
- Cold-start cost is dominated by dependency installation (`npm ci`,
  `pip install`). Comment out blocks the routine never needs to speed it up.

## Future: self-hosted always-on container

Long-term plan: instead of cron-triggered ephemeral runs, host a container
that's always running and reacts to GitHub webhooks (or polls every minute).
Trade-offs vs. cron routines:

| | Cron routine (current) | Self-hosted container |
|---|---|---|
| Latency from issue → start | up to schedule interval | seconds |
| Idle cost | $0 | server cost 24/7 |
| State between tasks | none (ephemeral) | optional, can keep cache |
| Multiple parallel tasks | one per cron tick | trivial to fan out |
| Auth model | env vars in cloud env | env vars on host |
| Setup script per run | yes (cold-start each time) | once, then reuse |
| Failure isolation | strong (each run is fresh) | weaker (shared state) |
| Hosting | Anthropic-managed | your infra |

### Sketch of a self-hosted version

A small service that:

1. Listens for GitHub webhook on `issues.labeled` where label is `mobile-request`.
2. On event: spawns a Claude Code CLI process (`claude-code` headless mode)
   inside a fresh worktree, with a prompt similar to `routine-prompt.md` but
   scoped to the specific issue number.
3. Streams logs back to the issue as comments.
4. Cleans up worktree on completion.

Implementation pieces:

- Webhook receiver: Node/Express or FastAPI, deployed via your platform like
  the rest of the app.
- Worker pool: simple queue (in-process or Redis) → spawn `claude-code` per job.
- Auth: same GitHub App key set, but stored as host secrets instead of in the
  Anthropic env.
- Sandboxing: each job in its own `git worktree` under `/tmp` is enough for
  isolation; not as strong as Anthropic Cloud sandboxing, but acceptable for
  single-org single-repo use.

Not blocked on anything specific — just deferred until cron routines prove
the workflow is worth it. Revisit after ~2 weeks of routine usage.

## Troubleshooting

- **Routine fails immediately with "command not found"**: the setup script
  ran in a different shell. Check it starts with `#!/usr/bin/env bash` and
  `set -euo pipefail`.
- **`gh auth status` fails**: GitHub App env vars missing/wrong. Check
  `GH_APP_ID`, `GH_APP_INSTALLATION_ID` are numeric, and `GH_APP_PRIVATE_KEY`
  contains the full PEM including `-----BEGIN/END-----` lines. Also verify
  the App is actually installed on `your-org/your-repo` (not just created).
- **`Bad credentials` from `gh`**: installation token expired mid-run
  (>1 hour). Re-run setup or split long routines into smaller tasks.
- **`pip install` slow / times out**: pin lighter requirements, or remove
  heavy deps not needed by the routine task.
- **Routine commits as "root"**: setup script's `git config` lines didn't
  run — usually means the script exited early due to a missing system tool.
  Check logs at https://claude.ai/code/routines/{ID}.
- **Issue labeled but routine ignored it**: check label spelling exactly
  matches `mobile-request` (case-sensitive on GitHub API).

## Security

- Auth uses a **GitHub App** scoped to `your-repo` only. Installation tokens
  are minted at the start of each run and expire in 1 hour — even a leaked
  token has tiny blast radius.
- The App's `.pem` **private key** is the high-value secret. Store as a secret
  in the env, never paste into chat or commit. If exposed: regenerate via
  App settings → Private keys, the old one stops working immediately.
- Never paste `.env` contents into chat — secrets get logged.
- A compromised env could push malicious code that auto-merges. Mitigations:
  require PR review for sensitive paths via CODEOWNERS; keep automerge
  limited to specific branch patterns (e.g. `mobile-request/*`).
- Rotate the App's private key periodically. App ID and installation ID
  are not secrets and don't need rotation.
