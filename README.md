# Agent Automation Kit

This is a dump of my working setup for **autonomous development with Claude
Code** — the one where the agent works for hours without asking questions: it
picks up tasks itself, writes code, opens PRs, checks CI, and merges. It's a
**project-neutral template** (a typical stack — backend + frontend, e.g.
FastAPI + React), but the mechanics adapt to any stack in about an hour.

> The files are a template. Secrets (`.env`, keys, tokens) are NOT included.
> `settings.local.json.example` is a permissions allowlist — it contains no
> secrets; the hostnames/commands in it are placeholders, replace them with
> your own. Everywhere you see `<IN ANGLE BRACKETS>` or
> `your-org`/`your-repo`/`example.com` — that's a placeholder for your project.

---

## Why the agent runs for 12 hours without asking — the 5 ingredients

Autonomy isn't one trick, it's a combination of five things. Remove any one and
the agent starts asking questions or stalling.

| # | Ingredient | What it gives you | Files |
|---|-----------|----------|-------|
| 1 | **Shared task pool** (GitHub Issues) | The agent always has something to pick up next; multiple agents don't fight over the same task | `docs/agent-task-pool.md`, protocol in `AGENTS.md` |
| 2 | **`AGENTS.md` as the constitution** | Goal, rules, the right to self-merge, the "decide yourself, don't ask" policy | `AGENTS.md` |
| 3 | **Specialized subagents + routing** | The right model for the task (haiku on trivia, opus on architecture) — cheap and deep at the same time | `.claude/agents/*.md` (committed) |
| 4 | **Skills** | Ready-made procedures (TDD, diagnosis, plan→issues, PR review) — the agent doesn't reinvent the process | `.claude/skills/`, `scripts/install-skills.sh` |
| 5 | **Isolation + deterministic guardrails + safe merge + autocompact** | A worktree per task, local policy checks, a soft gate on red CI, and context that doesn't overflow over a long session | `.claude/settings.json`, `scripts/hook-policy.py`, `scripts/wt-*.sh`, `scripts/safe-merge.sh` |

And on top — **(6) a remote runner** (`docs/remote-agents/`): the same loop, but
kicked off by cron in Anthropic's cloud. Throw an issue from your phone → the
agent makes a PR overnight. This is "it works while I sleep".

---

## The core idea: autonomy through autonomy, not through omniscience

The most important thing isn't in the code, it's in one directive from
`AGENTS.md`:

> Default to autonomy: decide as developer + product owner + UX user.
> `ready` — clear enough; go straight to code. **Use this 90% of the time.**

The agent does NOT ask permission because:
1. It has a **measurable north-star** (you set your own in `AGENTS.md`). Any
   contested choice is resolved through it.
2. It is **explicitly granted the right to merge its own PRs** — but only after
   verifying CI is actually green (inspecting the logs, not "should pass").
3. Task states are mutually exclusive (`ready`/`in-progress`/`blocked`) — no
   ambiguity of "is this already taken?".
4. For a contested architectural choice there's the rare valve `needs-plan` → a
   plan file gets written instead of a question to the human.

Fewer points where the agent must stop and ask = longer autonomous runs.

---

## What's inside

```
agent-automation-kit/
├── README.md                    ← this file
├── AGENTS.md                    ← project constitution (adapt to yours);
│                                   CLAUDE.md is a symlink to it for tool compat
├── .claude/
│   ├── agents/                  ← 12 universal subagents + COWORK-PROMPTS
│   │   ├── architect.md  coder.md  debugger.md  devops.md  frontend.md
│   │   ├── product-manager.md  project-manager.md  reviewer.md  triage.md
│   │   ├── designer.md  investor.md  merge-guard.md
│   │   └── COWORK-PROMPTS.md
│   ├── skills/                  ← MY OWN custom skills (committed here)
│   │   ├── event-driven-patterns/  async / pub-sub / CQRS architecture
│   │   ├── postgres-ops/           migration/JSONB conventions + prod-safety checklist
│   │   ├── steel-browser/          drive a headless browser to verify rendered pages
│   │   ├── finish/                 finish/clean up a worktree after merge
│   │   ├── prod-debug/             live-incident triage (where it runs, SSH, docker)
│   │   ├── coolify-debug/          Coolify deploy-platform debugging
│   │   └── proxmox-debug/          Proxmox host/container debugging
│   │   (third-party skills are NOT committed — see below; see
│   │   docs/skills-and-agents.md for how most of the above are preloaded
│   │   into their owner subagent via `skills:` — a depth/speed win, not a
│   │   main-session context reduction)
│   ├── settings.json            ← hooks + autocompact + symlinkDirectories
│   └── settings.local.json.example  permissions allowlist (replace hostnames!)
├── docs/
│   ├── agent-task-pool.md       ← the task-pool PROTOCOL (read this first)
│   ├── engineering-rules.md     example of a hard domain rule
│   ├── guardrail-hooks.md       deterministic local policy + syntax checks
│   ├── safe-merge.md            soft gate on red CI
│   ├── worktree-bootstrap.md    how shared resources are handed to a worktree
│   └── remote-agents/           ← the REMOTE loop (cron in the cloud)
│       ├── README.md            full one-time setup (GitHub App, env, routine)
│       ├── routine-prompt.md    self-contained worker prompt
│       └── setup-script.sh      cold-start environment script
└── scripts/
    ├── install-skills.sh        fetches ~14 third-party skills from public repos
    ├── wt-new.sh                git worktree + symlinks for heavy resources
    ├── wt-finish.sh             tear down a merged worktree + branch
    ├── wt-bootstrap-symlinks.sh WorktreeCreate hook
    ├── hook-policy.py           deterministic PreToolUse/PostToolUse policy hook
    ├── safe-merge.sh            merge only on green CI
    └── validate-frontmatter.py  CI guardrail for agent/skill frontmatter + settings.json
```

**Skills come in two kinds.** My **own** custom skills are committed under
`.claude/skills/` (the ones listed above). **Third-party** skills are NOT
committed — they're pulled by `scripts/install-skills.sh` from public repos
(mattpocock, trailofbits, secondsky, etc.). See that script for the source list
and which skills come from where. This keeps the repo free of vendored copies
you don't own; run the script to hydrate them locally (they're gitignored).

**Every model-invocable skill's description loads into the main session's
system prompt on every turn** — a fully-hydrated repo (7 committed + ~14
third-party) pays that cost ~21 times over. This is unavoidable for any
skill an agent can invoke on its own; it is NOT something `skills:`
preloading fixes (preloading buys a subagent depth, not the orchestrator a
smaller prompt), and `disable-model-invocation` only helps by making a
skill human-only — which also makes it unpreloadable, a combination that
fails silently if you get it wrong. See
[`docs/skills-and-agents.md`](docs/skills-and-agents.md) for what each
mechanism actually does, and `enabledPlugins` in `.claude/settings.json`
for the lever that does shrink the main session's prompt (disabling
marketplace plugin catalogs you don't need).

---

## How to deploy it for yourself

```bash
# 1. Copy the structure into your repository
cp -R agent-automation-kit/{docs,scripts,AGENTS.md} <your-repo>/
cp -R agent-automation-kit/.claude <your-repo>/

# 2. Install skills (agents are already committed under .claude/agents/)
cd <your-repo>
bash scripts/install-skills.sh      # fetches third-party skills from git

# 3. Rewrite AGENTS.md for your project — this is 80% of the adaptation work:
#    - your own "north-star" (what the project exists for at all)
#    - your own agent routing table
#    - your own rules (PR size, what not to touch, how to merge)

# 4. Set up the allowlist
cp .claude/settings.local.json.example .claude/settings.local.json
#    replace hostnames/commands with your own; drop what's not in your stack

# 5. Create the labels in your issue tracker
gh label create ready
gh label create in-progress
gh label create blocked
gh label create needs-plan
gh label create mobile-request   # for the remote cron

# 6. (optional) bring up the remote loop — see docs/remote-agents/README.md
```

### What you MUST rewrite for yourself
- **`AGENTS.md`** — the whole thing. North-star, routing, rules, infra. All the
  placeholders in `<ANGLE BRACKETS>` are up for replacement.
- **`.claude/agents/*.md`** — ships with 12 universal agents (`coder`,
  `reviewer`, `architect`, `debugger`, `devops`, `frontend`, `triage`,
  `project-manager`, `product-manager`, `designer`, `investor`,
  `merge-guard`). Add your own domain agents as needed.
- **`.claude/settings.local.json`** — allowlist for your commands/hosts.
- **`docs/engineering-rules.md`** — an example of a "hard invariant rule";
  replace it with your own (or delete it).
- The debug skills (`prod-debug`, `coolify-debug`, `proxmox-debug`) are full of
  `<PLACEHOLDER>` hosts/IPs/container ids — fill them in with your infra, or
  delete the ones you don't use.

### What transfers almost unchanged
- `docs/agent-task-pool.md` — the pool protocol (just tweak the `agent-id`
  conventions if you like).
- `scripts/install-skills.sh`, `scripts/wt-*.sh`, `scripts/safe-merge.sh`.
- `.claude/settings.json` — worktree hooks + autocompact.
- `.claude/skills/` — my custom skills are domain-neutral templates.
- `docs/remote-agents/*` — change the repo/environment name and secrets.

---

## Two notes that save hours

1. **The autocompact threshold.** `.claude/settings.json` sets
   `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE: "40"` — the agent compacts context earlier
   than the default. For long autonomous sessions this is critical: otherwise it
   hits the context limit halfway through a task. Tune it to your task length.

2. **The "quiet command" pattern.** If verbose commands print 1000+ lines they
   overflow the agent's context; make `--quiet`/`--json-out` variants that write
   output to a file (the agent reads the file on demand). Otherwise the agent
   goes "blind" on a long session. This is a general principle — see the dev
   commands section in `AGENTS.md`.

---

*A project-neutral template. The autonomy skeleton (task pool, agents, skills,
worktree isolation, safe merge, remote loop) is domain-independent — fill in the
placeholders and adapt it to your stack.*

---

## License

Released under the [MIT License](LICENSE). Use it, fork it, adapt it — a link
back is appreciated but not required.

## Credits

Built by **Vitaly Lobachev**.

- Repo: <https://github.com/vlobachev/agent-automation-kit>
- LinkedIn: <https://www.linkedin.com/in/vitalylobachev>

If this kit saved you time, a ⭐ on the repo or a mention on LinkedIn helps
others find it.
