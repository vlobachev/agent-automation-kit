# Remote agents

A generic guide to running scheduled or remote agents: an isolated agent
session that starts from a schedule or trigger, clones the repo, does one
bounded task and opens a PR.

## What a remote agent is

- Started by a cron schedule, a one-time trigger or an event.
- Runs in an ephemeral sandbox with a fresh clone; no state between runs.
- Has an allowed-tool list, injected credentials and optional connectors.
- Can read code, edit, run tests, open PRs and comment on issues, within the
  permissions its credentials grant.

Keep two things separate:

| Entity | What it is |
|---|---|
| Environment | Long-lived config: secrets, connectors, setup script. Reused by many routines. |
| Routine | A schedule + a prompt + a reference to one environment. |

## Flow

```
issue created with a trigger label
    -> schedule fires
    -> agent clones repo, reads AGENTS.md
    -> picks one eligible issue, claims it
    -> implements, opens PR, comments on the issue
    -> your normal CI and review take over
```

## Setup

1. **Environment.** Create one in your platform. Paste
   [`setup-script.sh`](./setup-script.sh) as its setup script and fill the
   `<REPO_NAME>`, `<INSTALL_CMD>` and `<TEST_CMD>` placeholders.
2. **Credentials.** Inject them through your platform's secret mechanism.
   Never put key material in the prompt, the setup script or the repo. Prefer
   short-lived, repo-scoped tokens, and add only what the routine needs. See
   `docs/credentials.md`.
3. **Labels.** Create the labels the prompt uses (`ready`, `in-progress`).
4. **Routine.** Create a routine with a schedule, the environment, the repo, an
   allowed-tool list and the prompt from
   [`routine-prompt.md`](./routine-prompt.md).

## Operating

- Start with a low frequency and one issue per run.
- Trigger a run manually to test before relying on the schedule.
- Read each run's log; fix the setup script when the environment misbehaves.
- Each run costs tokens comparable to an interactive session of the same size.
- Cold start is dominated by dependency installation; trim what the routine
  never needs.

## Self-hosted alternative

An always-on worker reacting to webhooks gives lower latency and shared caches
at the cost of hosting and weaker isolation between runs. Use a fresh
`git worktree` per job, and keep credentials in the host's secret store.

## Troubleshooting

- **"command not found" in setup**: check the shebang and `set -euo pipefail`.
- **git push or `gh` fails**: the injected token is missing, expired or not
  scoped to this repo.
- **Commits authored by root**: setup exited before the `git config` lines.
- **Issue ignored**: label spelling must match exactly.

## Security

- Least privilege: one repo, minimal permissions, short-lived tokens.
- Never paste secrets into chat, prompts or issues.
- Require review on sensitive paths (CODEOWNERS) so an agent cannot ship
  unreviewed changes there.
- Rotate credentials on a schedule.
