# Agent task pool

**Single source of truth for "what's being worked on right now"** by any agent
(parallel Claude sessions, the cron routine, you on mobile/web).

## TL;DR — the protocol

```
# 1. Before starting any new work — check the pool
gh issue list --label ready --json number,title,labels

# 2. Claim by swapping the label + posting a [claim] comment with your ID
gh issue edit <N> --remove-label ready --add-label in-progress
gh issue comment <N> --body "[claim] <agent-id> @ $(date -u +%FT%TZ)"

# 3. Work, push commits / PRs referencing #<N> in messages

# 4. When done
gh issue close <N> --comment "[done] <agent-id> · <commit/PR ref>"

# 5. If you have to step away mid-task — release so someone else can pick up
gh issue edit <N> --remove-label in-progress --add-label ready
gh issue comment <N> --body "[release] <agent-id> · <where I left off>"
```

## Label semantics

| Label | Meaning |
|---|---|
| `ready` | Up for grabs. Pick the highest-priority one. Only on **open** issues. |
| `in-progress` | Claimed. See newest `[claim]` comment for who has it. Single-writer convention — don't double-claim. |
| `blocked` | Waiting on an external dep, info, or human decision. Stays open, drop `in-progress`. |
| `mobile-request` | Was filed from mobile; usually means "no deep context, do reasonable defaults". |
| `bot-done` | The cron routine closed its loop on this. |

`ready`, `in-progress`, `blocked` are **mutually exclusive** — never more than one on a single issue.

## Agent ID conventions

Use a short identifier in `[claim]` comments so anyone reading can tell who has the lock:

- `claude-bg-<jobid>` — Claude background session (job ID from the harness, e.g. `0ae66185`)
- `claude-fg-<short>` — Claude foreground/interactive session (use whatever short label is meaningful)
- `claude-routine-<runid>` — scheduled cron routine
- `human-<name>` — anything you're doing manually

## Adding a task

From phone / web: open an issue, body = whatever context the agent needs, label = `ready`. Done.

From a Claude session (yours or another's):
```
gh issue create --title "<imperative title>" --body "<context>" --label ready
```

If the task is itself a follow-up the current agent just discovered (e.g. "z-score bug found while fixing UI"), file it before continuing — that's how the pool stays the source of truth instead of TODOs in scattered comments.

## Stale lock detection

There is **no hard timeout** in this lightweight design. If an `in-progress` issue's last `[claim]` comment is older than ~24h with no other activity (commits, comments, PR linkage), assume the claimant abandoned it and move it back to `ready` with a `[release-stale]` comment. Don't kill someone else's active work without a comment to coordinate.

## Plan-first variant (for tasks that need design before code)

For non-trivial tasks where the author wants the agent to **propose first
and implement only after approval**, add the `needs-plan` label when
filing the issue. The agent then runs a two-phase workflow instead of
straight-to-code:

```
needs-plan  (author — one label is enough, no `ready` needed)
    │
    │ agent claims:
    │   gh issue edit <N> --remove-label needs-plan --add-label plan-review
    │   gh issue comment <N> --body "[claim] <agent-id> @ <ts>"
    │
    │ agent posts plan as a separate comment, prefixed [plan]:
    │   [plan] <agent-id> · saved to docs/superpowers/plans/<...>.md
    │
plan-review
    │
    │ human reviews, posts [approve] or [revise: <feedback>] as a comment
    │
    │ on [approve]:
    │   gh issue edit <N> --remove-label plan-review --add-label in-progress
    │
in-progress
    │
    │ agent (or fresh subagents per task) writes code, opens PR(s)
    │
done   (gh issue close --comment "[done] <agent-id> · <PR/commit>")
```

Label semantics for the plan-first phase:

| Label | Meaning |
|---|---|
| `needs-plan` | Author wants a plan posted before code. **Use instead of `ready`** — they are two separate filing states, not combined. |
| `plan-review` | A `[plan]` comment exists. Awaiting `[approve]` / `[revise]`. Replaces `ready` and `needs-plan` while in this state. |

`ready`, `needs-plan`, `plan-review`, `in-progress`, `blocked` are still mutually exclusive — issue is in exactly one workflow state at a time.

**Author decision tree:**
- "Just do it — I trust the agent's defaults" → label = `ready`
- "Tell me how you plan to do it first" → label = `needs-plan`

Agents picking up work query **both** label states:
```bash
gh issue list --label ready
gh issue list --label needs-plan
```

**Implementation handoff after `[approve]`:** the implementing agent
should follow the plan task-by-task. If the plan file references
`superpowers:subagent-driven-development`, spawn a fresh subagent per
task (clean context, focused review checkpoints). The plan-writer and
the implementer can be different Claude sessions — the plan file in
`docs/superpowers/plans/` is the handoff document.

**Revise loop:** if the human posts `[revise: …]`, the same (or any)
agent edits the plan file in `docs/superpowers/plans/`, commits the
update, and posts a fresh `[plan v2]` comment summarising what changed.
Label stays `plan-review` until `[approve]`.

---

## Why GitHub Issues, not a file in the repo

- Native UI everywhere: GitHub mobile, web, `gh` CLI. No `git pull` needed before reading.
- Label and assignee mutations are atomic at the API level — two agents racing to claim the same issue will see deterministic ordering, no merge conflicts.
- Doesn't pollute git history with claim/release commits.
- Plays with the existing `mobile-request` workflow and cron routine without extra wiring.

The local `docs/agent-activity.md` is **complementary**, not redundant: that file is the human-readable changelog of *what got done*, this issue tracker is the live *who's doing what right now* board.
