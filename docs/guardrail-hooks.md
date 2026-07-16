# Deterministic guardrail hooks

The kit ships a small, project-neutral policy hook in
[`scripts/hook-policy.py`](../scripts/hook-policy.py). It complements the
probabilistic judgment of an agent with deterministic checks at three points:

| Event | Purpose | Failure behavior |
|---|---|---|
| `SessionStart` | Report repository and task-pool diagnostics as additional context | Advisory; never blocks startup |
| `PreToolUse` | Deny known destructive commands and writes to credential files | Structured `deny` decision with a reason |
| `PostToolUse` | Syntax-check edited Python and JSON files immediately | Exit `2`; Claude sees the validation error and must fix it |

## What is protected by default

The template denies:

- force-pushes, including `--force-with-lease`;
- `git reset --hard`;
- forced `git clean`;
- recursive forced `rm`;
- agent writes to `.env`, `.env.*`, `id_rsa`, and `id_ed25519` files;
  placeholder files ending in `.example`, `.sample`, or `.template` remain editable.

These defaults intentionally cover only broadly dangerous operations. Extend
`command_denial_reason()`, `protected_bash_write()`, and `PROTECTED_NAMES` for
your repository's policy, but keep project-specific hosts, customer names,
private paths, and credentials out of the reusable kit.

## Adoption and opt-in

This repository enables the hooks in `.claude/settings.json` so the kit tests
its own defaults. When adopting only part of the kit, opt in selectively by
copying the relevant `SessionStart`, `PreToolUse`, or `PostToolUse` entries and
`scripts/hook-policy.py` into your project settings. To disable a guardrail,
remove its event entry; do not leave a broken command in place. Project-local
settings remain authoritative, and no global plugin enablement is required.

## Authority and escalation

A denial is not an invitation to disguise the same operation. The agent must:

1. choose a safe alternative;
2. explain why the requested operation cannot be completed safely; or
3. escalate to the repository owner when an exceptional operation is truly
   necessary.

Do not add a universal bypass flag to the script. A human with repository
access can deliberately perform an exceptional command outside the agent
session after reviewing its scope.

## Optional structured audit log

Set an absolute path in the local environment:

```bash
export CLAUDE_GUARDRAIL_AUDIT_LOG="$HOME/.local/state/claude/guardrail.jsonl"
```

Each denial appends a JSON record containing timestamp, event, decision, tool
name, and reason. Raw commands and file contents are deliberately excluded to
avoid copying secrets into the audit trail. Keep the destination outside the
repository and apply appropriate filesystem permissions.

When the variable is unset, the hook writes no audit file.

## Focused checks are not CI

`PostToolUse` only provides fast syntax feedback for edited Python and JSON.
It does **not** prove that tests, lint, security checks, or deployment checks
pass. The authoritative shipping gate remains:

1. project test/lint commands;
2. GitHub Actions CI;
3. `scripts/safe-merge.sh` or the `merge-guard` agent reading the real CI
   result;
4. merge only after every required check is green.

Never weaken CI because a local hook passed.

## Customization

- Keep checks fast; hooks run in the interactive path.
- Prefer deterministic parsing over LLM calls.
- Fail closed on malformed hook input.
- Never log raw tool input by default.
- Add a behavior test in `tests/test_hook_policy.py` before adding a new rule.
- Run `python3 -m unittest discover -s tests -v` after every change.

If your project uses another language, add a narrowly scoped post-edit syntax
check for that file type. Full builds belong in CI, not in a per-edit hook.
