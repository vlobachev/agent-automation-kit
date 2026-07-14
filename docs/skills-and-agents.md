# Skills, agents, and the per-turn context tax

Skills and plugins are cheap to add and easy to forget about. This doc
explains what actually costs context in the main session, what the two
per-skill frontmatter mechanisms do (and don't do), and the one lever that
genuinely shrinks the main session's per-turn prompt. Get this wrong and
you ship a template that silently breaks itself — see the worked example
below for exactly how.

Sources: [code.claude.com/docs/en/skills](https://code.claude.com/docs/en/skills)
(`disable-model-invocation`, "Control who invokes a skill") and
[code.claude.com/docs/en/sub-agents#preload-skills-into-subagents](https://code.claude.com/docs/en/sub-agents#preload-skills-into-subagents)
(the `skills:` frontmatter field). Verify against those pages before relying
on anything below — this file summarizes them, it doesn't replace them.

## The unavoidable cost: every model-invocable skill's description

Any skill Claude itself is allowed to invoke — i.e. every skill *without*
`disable-model-invocation: true` — has its `description:` frontmatter field
injected into the main session's system prompt on every turn, so Claude
knows what's available and can decide to load it. This is **unavoidable**
if you want any agent (main session or subagent) to be able to invoke the
skill on its own: the description has to be somewhere for the model to see
it before deciding whether to load the full body.

A fully-hydrated repo running this kit ends up with ~21 skills (7 committed
here + up to ~14 pulled by `scripts/install-skills.sh`) each paying this
cost, every turn, for as long as the skill stays model-invocable — which is
most of them, because most skills exist precisely so an agent can decide on
its own that a task needs them.

## `disable-model-invocation: true` — user-only, and NOT preloadable

Setting this in a skill's `SKILL.md` frontmatter:

```yaml
---
name: deploy
disable-model-invocation: true
description: Deploy the application to production
---
```

removes the description from the main session's per-turn prompt — but the
trade-off is total: **no agent, anywhere, can invoke this skill
automatically anymore.** Only a human can trigger it, by typing `/deploy`.
This is the documented purpose of the field: "workflows with side effects or
that you want to control timing, like `/commit`, `/deploy`, or
`/send-slack-message`. You don't want Claude deciding to deploy because your
code looks ready." (`docs/en/skills#control-who-invokes-a-skill`)

**Critically, this also makes the skill impossible to preload into a
subagent.** From the sub-agents doc: "You can't preload skills that set
`disable-model-invocation: true`, since preloading draws from the same set
of skills Claude can invoke. If a listed skill is missing or disabled,
Claude Code skips it and logs a warning to the debug log." That failure is
**silent** — no error, no CI signal, just a line in a debug log nobody
reads — which is exactly the trap this kit fell into in an earlier draft
(see the worked example below) and exactly why
`scripts/validate-frontmatter.py` now checks for this combination directly.

Use `disable-model-invocation: true` only for side-effectful, human-triggered
workflows — a deploy, a commit, a message send — never for a skill you also
want a subagent to preload or any agent to auto-invoke.

## `skills:` on an agent — preload, doesn't shrink anything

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
just the description) is injected directly into its context at startup —
no separate `Skill` tool call needed, no risk the subagent forgets to look
it up, fewer discovery turns. This is real and useful.

**What it does NOT do: shrink the main session's system prompt.** Preloading
draws from the same pool of model-invocable skills — the skill must stay
without `disable-model-invocation` for this to work at all, which means its
description keeps loading into the main session's prompt exactly as before.
`skills:` buys the subagent depth and speed; it does not remove anything
from the orchestrator's per-turn cost.

### Preloading is not free either

The whole `SKILL.md` body lands in the subagent's context on **every single
run** of that subagent, whether or not that particular run needs it. Good
trade for a short, frequently-needed skill; a bad one for something large or
only occasionally relevant — in that case, leave it off the `skills:` list
and let the subagent discover and invoke it on demand via the `Skill` tool
instead (it can still do this for any project/user/plugin skill not
explicitly listed).

## There is no scoped-visibility mechanism

To be explicit, because it's tempting to look for one: **there is no
supported way to make a skill's description visible to one subagent but
invisible to the main session's prompt.** `disable-model-invocation` is
global (hides it from every agent, including the subagent you wanted to
preload it into) and `skills:` doesn't hide anything from anyone. Don't
invent a workaround for this — it doesn't exist as of this writing; check
the docs above before assuming otherwise.

## The lever that actually shrinks the main session's prompt: plugins

`.claude/settings.json` carries an `enabledPlugins` key:

```json
"enabledPlugins": {}
```

A marketplace plugin loads its **entire skill catalog** (and any agents it
ships) into every session once enabled — this dwarfs whatever a repo's own
committed skills cost, because a plugin catalog can run into dozens of
skills you never asked for. This template ships `enabledPlugins` empty on
purpose: a template has no product code, so it has no basis for deciding
which plugins are dead weight for you. In your own repo, once you know a
marketplace plugin's catalog isn't relevant here, disable it explicitly
(illustrative only, not a recommendation to actually add this):

```json
"enabledPlugins": {
  "claude-seo@agricidaniel-claude-seo": false
}
```

The other half of the same lever: don't install skills you don't need in
the first place. `scripts/install-skills.sh` pulls ~14 third-party skills
from public repos — read its source list and only hydrate the ones this
repo's work actually touches.

## Worked example: what this kit ships, and a mistake it almost shipped

An earlier draft of this convention set `disable-model-invocation: true` on
all 6 domain skills below **and** listed them in their owner agent's
`skills:` preload — which, per the mechanism above, made all 6 silently
unreachable by the very subagents meant to use them (Claude Code would have
skipped each one and logged nothing but a debug-log warning). The corrected
mapping:

| Skill | `disable-model-invocation` | Preloaded into | Why |
|---|---|---|---|
| `proxmox-debug` | no | `debugger` | Debugging methodology `debugger` owns; kept model-invocable so preload works and any agent can still reach for it directly if needed. |
| `prod-debug` | no | `debugger` | Same — live-incident triage is `debugger`'s job. |
| `coolify-debug` | no | `devops` | Deploy-platform debugging; `devops` owns CI/CD and deploy issues. |
| `steel-browser` | no | `devops` | Rendered-page verification after a deploy; paired with `coolify-debug` under the same owner. |
| `event-driven-patterns` | no | `architect` | Architectural pattern reference; `architect` designs, doesn't implement. |
| `postgres-ops` | no | `coder` | Schema/migration/query conventions `coder` applies while implementing. |
| `finish` | no | — (main session runs it itself) | Worktree-lifecycle cleanup the orchestrator performs directly after a PR merges. It stays model-invocable rather than gaining `disable-model-invocation`: the main session both invokes it *and* is the one paying its description cost, so there's no mismatch to fix here — unlike a `/deploy`-style skill, nothing is gained by making it user-only. |

`scripts/validate-frontmatter.py` now enforces the fix mechanically: it
fails CI if any skill named in an agent's `skills:` list carries
`disable-model-invocation: true` in its own `SKILL.md` — the exact
silent-failure combination described above.

## Rule of thumb

- Preloading (`skills:`) is about giving a specific subagent depth and
  fewer discovery turns. It does not, and cannot, shrink the main session's
  per-turn prompt — don't reach for it expecting that effect.
- `disable-model-invocation: true` is about *who* may trigger a skill
  (human-only), not about hiding it from one agent while keeping it for
  another. Reserve it for side-effectful, human-timed actions, and never
  combine it with listing that same skill in any agent's `skills:` — the
  validator will catch it if you do, but don't rely on that; know the rule.
- The actual way to cut the main session's system-prompt cost is removing
  what's model-invocable in the first place: disable marketplace plugins
  you don't need (`enabledPlugins`) and don't install third-party skills
  the repo's work never touches (`scripts/install-skills.sh`). There is no
  finer-grained lever than that.
