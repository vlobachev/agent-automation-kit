---
name: improve
description: End-of-session retrospective that turns what the session actually cost into durable improvements — a repo doc or ADR, a skill edit, a helper script, or a short memory note. Use when the user says "/improve", "what did we learn", "capture the lessons", or at the close of a long or painful session.
argument-hint: "[optional: an area to focus on]"
---

# /improve — turn this session's costs into durable improvements

Recording one finding you already noticed is a quick note. This skill sweeps
the **whole session** for costs you did not notice while paying them: the
assumption asserted twice, the command rebuilt for the fifth time, the retry
that never had a chance.

Optional focus from the user:

```text
$ARGUMENTS
```

## 1. Read the local rules first

- Read `AGENTS.md` and any file it names as canon. **The repo's own rules win**; some forbid private memory for project facts.
- List existing skills (`.claude/skills/`), docs and the corrections log `docs/corrections.log` (one line per correction: date, category, what happened).
- If the repo defines a routing table for lessons, use it instead of the one below.

## 2. Sweep for six signals

| Signal | The tell |
|---|---|
| Repeated mistake | The same class of failure twice or more. Two is a pattern. |
| Failed assumption | A confident claim that a later tool call contradicted. |
| Unnecessary retry | A command re-run with small variations; the first failure carried skipped information. |
| Fragile shell command | A long inline incantation, or one reached for twice. That is a missing script. |
| Silent gap | Something found by luck or by a human, that nothing would have flagged. |
| Wrong-shaped instruction | A prompt or rule that produced the wrong behavior: ambiguous scope, a negation that inverted. |

For each candidate ask: **would this recur in a fresh session with no memory of
this one?** If not, it is session state; drop it.

## 3. Route each survivor to exactly one place

| What you found | Goes to |
|---|---|
| A fact or rule about the product, its data, decisions or how agents work here | a repo doc, or an ADR for a decision, via a PR |
| A procedure an agent got wrong or skipped | an edit to the existing skill (extend, do not add a sibling) |
| A command that is long, destructive or easy to get subtly wrong | a helper script with a test, and a line in the doc that describes the workflow |
| A personal, cross-repo, machine-local preference | a short memory note, never the repo |
| A correction from the user | one line in `docs/corrections.log` first, then route the cause |

Rules that hold:
- **Edit before adding.** A second file on the same topic is how a knowledge base dies.
- **Write the positive rule.** "Pass the namespace explicitly" beats "do not forget the namespace".
- **Root-cause, do not patch.** If the same trap caught two agents, the fix is a guardrail, not a warning. A check that fails beats a note that says "remember to check".

## 4. Keep it small and evidence-based

Every change cites what happened. No speculative rules for problems nobody
hit. Mark unverified findings as unverified, or leave them out.

## 5. Validate before claiming success

- Script: run it, including a failure path, and run its tests.
- Skill, rule or doc: re-read the file; confirm frontmatter parses.
- Memory note: confirm the file exists and the index points to it.
- Repo change: confirm it is on a branch, not sitting uncommitted.

## 6. Report

1. What changed (one line each, with path).
2. Why: the specific thing in this session.
3. Where it lives and why there.
4. What was deliberately **not** persisted, and why. This is how the user checks your filter.

## Never persist

Secrets or tokens in any form (including "redacted" ones that keep their
shape), raw logs, customer or personal data, ticket-specific state, and
anything unverified and unlabeled.
