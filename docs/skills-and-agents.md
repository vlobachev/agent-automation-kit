# Skills, agents, and the per-turn context tax

Skills and plugins are cheap to add and easy to forget about. Left unmanaged
they quietly tax every turn of the main session, even when the orchestrator
never runs them itself. This doc explains the tax, the two mechanisms that
control it, and how this kit uses them on its own skills.

## The tax

Every skill under `.claude/skills/` (and every skill shipped by an enabled
plugin) has its `description:` frontmatter field loaded into the **main
session's system prompt on every turn** — that's how Claude Code decides
whether a skill might be relevant and offers to invoke it. This is by design
and is a good thing for the two or three skills the orchestrator actually
runs itself.

It stops being a good thing once the kit is fully hydrated: 7 skills
committed here plus up to ~14 more pulled by `scripts/install-skills.sh`
means the main session's system prompt is carrying ~21 skill descriptions on
every single turn, most of which the orchestrator will never invoke — it
delegates that work to a specialist subagent instead (`debugger`,
`devops`, `architect`, `coder`, …). Each of those descriptions is small, but
they add up, and they're paid on every turn of every session, forever,
whether or not the skill is ever used that day.

## Two mechanisms

### 1. `disable-model-invocation: true` — hide a skill from the main session

Add this key to a skill's `SKILL.md` YAML frontmatter:

```yaml
---
name: proxmox-debug
disable-model-invocation: true
description: >
  Debug Proxmox VE node/cluster incidents — hangs/freezes, unexpected
  reboots, lost quorum, ...
---
```

This stops the skill's description from being injected into the main
session's system prompt. The skill still exists and is still explicitly
invocable (via the `Skill` tool, or a slash command if it defines one) — it
just isn't auto-advertised every turn. Use this for any skill that is
single-owner: a specialist subagent's domain tool, not something the
orchestrator itself would reach for.

### 2. `skills:` on an agent — preload full skill bodies into a subagent

Add a `skills:` list to a subagent's definition frontmatter
(`.claude/agents/<name>.md`):

```yaml
---
name: debugger
model: sonnet
effort: high
skills:
  - proxmox-debug
  - prod-debug
---
```

When that subagent is spawned, the **full body** of each named skill (not
just its description) is injected directly into its context at startup — no
separate `Skill` tool call needed, no risk the subagent forgets to look it
up. Combine this with `disable-model-invocation: true` on the skill itself:
the skill disappears from the main session's per-turn tax and instead rides
along for free with the one subagent that actually needs it.

### Preloading is not free — the caveat

Preloading isn't a strictly-better option to reach for by default. The whole
`SKILL.md` body lands in the subagent's context on **every single run**,
whether or not that run actually needs it. For a short, frequently-used
skill this is a good trade. For a large or rarely-needed skill, force-
preloading it into every run of that subagent burns more context than
leaving it out and letting the subagent discover it on demand — via the
`Skill` tool, or a plain grep/read of `.claude/skills/` — when the task
actually calls for it. Default to *discoverable, not preloaded* for anything
you're not confident will be needed on most runs of that subagent.

## The plugin axis: `enabledPlugins`

The same tax applies to marketplace plugins, at a coarser grain: a plugin's
**entire skill catalog** loads into every session's context once the plugin
is enabled, regardless of whether the repo's work ever touches that domain.
`.claude/settings.json` carries an `enabledPlugins` key for this:

```json
"enabledPlugins": {}
```

This template ships it empty on purpose — a template has no product code, so
it has no basis for deciding which plugins are dead weight for you. In your
own repo, set specific plugins to `false` once you know a marketplace
plugin's catalog isn't relevant here, e.g. (illustrative only, not a
recommendation to actually add this):

```json
"enabledPlugins": {
  "claude-seo@agricidaniel-claude-seo": false
}
```

## Worked example: this kit's own mapping

Applying both mechanisms to the kit's 7 committed skills:

| Skill | `disable-model-invocation` | Preloaded into | Why |
|---|---|---|---|
| `proxmox-debug` | yes | `debugger` | Debugging methodology `debugger` owns; orchestrator never runs it directly. |
| `prod-debug` | yes | `debugger` | Same — live-incident triage is `debugger`'s job. |
| `coolify-debug` | yes | `devops` | Deploy-platform debugging; `devops` owns CI/CD and deploy issues. |
| `steel-browser` | yes | `devops` | Rendered-page verification after a deploy; paired with `coolify-debug` under the same owner. |
| `event-driven-patterns` | yes | `architect` | Architectural pattern reference; `architect` designs, doesn't implement. |
| `postgres-ops` | yes | `coder` | Schema/migration/query conventions `coder` applies while implementing. |
| `finish` | **no** (stays visible) | — | Worktree-lifecycle cleanup the orchestrator runs itself after a PR merges — this is exactly the kind of skill that belongs in the main session's per-turn tax, because the main session is the one that invokes it. |

## Rule of thumb

The orchestrator (main session) keeps **only lifecycle skills** directly
visible — worktree management, task-pool interaction, handoff, PR review:
things the orchestrator itself performs as part of running the process.
Everything domain- or specialist-shaped — debugging a specific platform,
architecture patterns, database operations, browser verification — belongs
either preloaded into the one subagent that owns that domain (if it's small
and used most runs) or left discoverable via `disable-model-invocation` (if
it's large or situational), but not visible to the orchestrator's own
per-turn system prompt.
