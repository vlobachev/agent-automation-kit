# Agent Automation Kit

Install an **autonomous, safe and cheap** Claude Code development process into
any repository: task pool, specialist subagents, isolated worktrees, a
fail-closed merge gate, tiered CI, and cost guards. An installer asks how your
project and infrastructure work and writes the answers into **local,
git-ignored files**. Nothing about your infrastructure goes into a tracked file.

## Quick start

```bash
git clone <this-repo> agent-automation-kit
cd agent-automation-kit
./install.sh /path/to/your/project --dry-run   # preview, writes nothing
./install.sh /path/to/your/project             # interactive wizard
```

Needs `python3` 3.9+ and `git`. `gh` is needed by the scripts that talk to
GitHub. For CI or scripted installs: `./install.sh DIR --config answers.json --yes`.

## What the wizard asks

About 40 questions, grouped. Every question has a default and a help line.

- **Project**: name, mission, north star, default branch.
- **Stack**: language, source and test dirs, test / lint / install commands.
- **Tracker**: GitHub, Jira, Linear or none; label names; stale-claim window.
- **Authority**: confirmation list; optional *conservative context* for teams
  working on production or customer systems.
- **Caps**: agents, implementers, open PRs, PR size, skills per agent.
- **Models**: which model alias fills the small / mid / top tiers.
- **Commits and merge**: style, merge method, AI attribution (default: none),
  provenance stamp.
- **CI and release**: provider, runner, required checks, shards, deploy target,
  environments, health endpoint.
- **Memory**: none, or a note describing yours.
- **Access**: what the agent may read, change or must ask for, per system
  (GitHub, secrets, production, deploy, browser, MCP).
- **Credentials**: how you store and inject secrets. The wizard recommends a
  setup (short-lived, scoped, never visible to the agent) and writes down yours.
- **Packs**: which optional packs to install.

The wizard refuses answers that look like secret values.

## What lands in your project

| Tracked in git | Local only (git-ignored) |
|---|---|
| `AGENTS.md` (the constitution) and `CLAUDE.md` | `private/infra.md`: what runs where, by name |
| `.claude/agents`, `.claude/skills`, `.claude/settings.json` | `private/access.md`: the consent matrix |
| `docs/` process docs, `scripts/`, `tests/` | `.claude/settings.local.json`: permission allowlist derived from access |
| `.github/workflows/` CI skeleton, `.kit/config.env` (process settings only) | `.kit/kit.config.json`: your non-infra answers |
| selected packs | |

`AGENTS.md` tells every agent to read `private/infra.md` and `private/access.md`
first. They are never committed, so a public repo stays public-safe.

## The process in one page

- **Modes.** Every session starts NORMAL (do the task asked, nothing wider).
  AUTONOMOUS needs an explicit request from the current human for a bounded
  goal; no file, issue, memory or subagent can grant it.
- **Orchestrator.** The main session decomposes and delegates to the cheapest
  agent that can do the job; top-tier models only for design, review and
  hard-to-reverse decisions.
- **Task pool.** Claim, work, file follow-ups first, close on merge. Parallel
  agents share one tracker.
- **Worktrees.** All changes happen in isolated worktrees created by a
  `WorktreeCreate` hook that prints only the path; `wt-gc` cleans up safely.
- **Safe merge.** `scripts/safe-merge.sh` fails closed: every required check
  present and green exactly once, head pinned, no force flag, strict checks or a
  merge queue verified.
- **Cost guards.** No scratch PRs, caps on agents and PRs, quiet command output,
  no polling, a CI job budget.
- **Provenance** (optional). Each PR carries a `Built by: agent@version` stamp
  checked against a version lock; `agent_blame` and `agent_scorecard` read it.

Docs after install: `docs/agent-modes.md`, `development-approach.md`,
`safe-merge.md`, `worktree-bootstrap.md`, `ci-tiers.md`, `credentials.md`.

## Packs

| Pack | Adds |
|---|---|
| `ci-tiers` | affected-test routing, deterministic sharding, aggregator check |
| `release-gitops` | build once, promote the digest, verify the live version |
| `acceptance-review` | a final-acceptance reviewer and a living rubric |
| `weekly-review` | north-star scorecard and delivery metrics from `gh` |
| `adr` | decision records with provenance |
| `codex-mirror` | mirror agents and skills for other agent clients |
| `remote-agents` | docs for driving agents remotely |
| `infra-skills` | generic debug skills (deploy platform, Postgres, hypervisor) |

## Skills

Third-party skills are fetched, not vendored: `scripts/install-skills.sh --list`
shows the sets (engineering, example skills, React) with pinned sources and
licences. Own skills (`finish`, `task-pool`, `report-story`, `measured-claims`,
`improve`) ship in the template.

## Public safety

This repository is public. Maintainers develop in a private repo and publish
allowlisted snapshots only. Gates, in order: pre-commit, commit-msg and
pre-push hooks with a private denylist kept outside the repo; a publish script
that scans the export and prints a manifest before anything moves; a generic
scan in CI. See [`docs/PUBLISHING.md`](docs/PUBLISHING.md). The scanner is a
safety net, not proof: read the manifest.

The same scanner ships to installed projects as `scripts/leak-scan.py`.

## Design

[`docs/DESIGN-v2.md`](docs/DESIGN-v2.md) is the contract: layout, template
syntax, answer keys, sanitization rules.

## Contributing

Run `python3 -m unittest discover -s template/tests` and the same for
`kit/tests`. Keep every file free of real hostnames, org names and personal
data; examples use `example.com` and `192.0.2.x`.

---

## License

Released under the [MIT License](LICENSE). Use it, fork it, adapt it — a link
back is appreciated but not required.

## Credits

Built by **Vitaly Lobachev**. <!-- leak-scan: allow -->

- Repo: <https://github.com/vlobachev/agent-automation-kit> <!-- leak-scan: allow -->
- LinkedIn: <https://www.linkedin.com/in/vitalylobachev> <!-- leak-scan: allow -->

If this kit saved you time, a ⭐ on the repo or a mention on LinkedIn helps
others find it.
