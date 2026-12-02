# Agent Automation Kit v2 — design contract

Single source of truth for contributors and for the agents that build the kit.
Keep it short; change it first, then the code.

## Goal

A public, project-neutral kit that installs an *autonomous, safe, cheap* Claude
Code development process into any repository. The kit knows nothing about anyone's
infrastructure: an installer asks, and writes the answers into **local,
git-ignored** files of the target project.

## Layout

```
install.sh                 thin wrapper → python3 kit/init.py
kit/init.py                interactive wizard (also --config FILE --yes for CI)
kit/render.py              template renderer (stdlib only)
kit/questions.json         every question: key, prompt, default, choices, help, pack
kit/tests/                 renderer + wizard tests

template/                  what gets installed into the target project
  AGENTS.md.tmpl           the constitution (CLAUDE.md = "@AGENTS.md")
  .claude/{agents,skills,settings.json.tmpl,settings.local.json.example}
  docs/ scripts/ tests/    process docs and tooling
  .github/workflows/*.tmpl CI skeleton (installer picks per CI answers)
packs/<id>/                optional, installed only when chosen
  pack.json                {id, title, description, asks:[question keys], files-root:"files"}
  files/…                  same layout as template/
tools/                     kit-MAINTAINER tooling (never installed)
  publish-public.sh        private → public sync with allowlist + leak gate
  leak-denylist.example    format of the private denylist (no real values)
docs/                      docs about the kit itself (this file, PUBLISHING.md)
```

Packs: `ci-tiers` (affected-test routing, sharding, aggregator check),
`release-gitops` (build once, promote digest, version-endpoint verify),
`acceptance-review` (final-acceptance reviewer + living rubric),
`weekly-review` (north-star scorecard + DORA via `gh`), `codex-mirror`,
`remote-agents`, `infra-skills` (generic debug skills), `adr`.

## Rendering syntax (kit/render.py)

- `{{KEY}}` — substitute. **Unknown key = hard error** (fail loud, never silently empty).
- `{{#if KEY}}…{{else}}…{{/if}}` and `{{#unless KEY}}…{{/unless}}` — truthy means
  non-empty and not one of `false|no|none|0`. Equality: `{{#if KEY=value}}`.
- Files named `*.tmpl` are rendered and the suffix dropped; everything else is copied as is.
- A literal `{{` in output is written `{{"{{"}}`.
- Shell/Python/YAML files that need `${VAR}` or `{{ }}` of their own (GitHub
  Actions `${{ }}`) must NOT be `.tmpl`, or must use the literal escape.

## Answers (kit.config.json, keys the templates may use)

Project: `PROJECT_NAME PROJECT_MISSION NORTH_STAR DEFAULT_BRANCH REPO_SLUG`
Stack: `LANG_PRIMARY SRC_DIR TESTS_DIR TEST_CMD LINT_CMD INSTALL_CMD`
Tracker: `TRACKER` (github|jira|linear|none) `STALE_CLAIM_HOURS` `LABEL_READY LABEL_IN_PROGRESS LABEL_BLOCKED LABEL_HUMAN`
Authority: `DEFAULT_MODE` (always NORMAL) `CONSERVATIVE_CONTEXT` (yes|no) `CONFIRM_ACTIONS` (list text)
Caps: `CAP_AGENTS CAP_IMPLEMENTERS CAP_OPEN_PRS CAP_SKILLS_PER_AGENT STORY_MAX_TASKS PR_MAX_FILES PR_MAX_LINES`
Models: `MODEL_SMALL MODEL_MID MODEL_TOP` (aliases or full ids)
Commits: `AI_ATTRIBUTION` (none|trailer) `COMMIT_STYLE` `MERGE_METHOD` `PROVENANCE_GATE` (yes|no)
CI: `CI_PROVIDER RUNNER_LABEL REQUIRED_CHECKS SHARDS CI_JOB_MINUTES CI_JOB_GIB`
Release: `DEPLOY_TARGET` (none|gitops|paas|ssh|serverless|k8s) `ENVIRONMENTS HEALTH_ENDPOINT RELEASE_TRIGGER`
Memory: `MEMORY_BACKEND` (none|custom) `MEMORY_NOTE`
Language: `CHAT_LANGUAGE`
Packs: `PACKS` (comma list)
Access (see below): `ACCESS_GITHUB ACCESS_SECRETS ACCESS_PROD_READ ACCESS_DEPLOY ACCESS_BROWSER ACCESS_MCP`

Added during the build (the authoritative list is `kit/questions.json`; a test
fails if any template uses a key that has no question):

- Project/CI: `OWNER_ROLE WORKFLOW_NAME POLL_SECONDS MAX_POLLS SHARED_LINKS`
- Credentials: `CRED_STORE CRED_STORE_NAME CRED_INJECTION CRED_AGENT_VISIBILITY CRED_TOKEN_SCOPE CRED_SHORT_LIVED CRED_ROTATION CRED_BOT_IDENTITY`.
  The wizard asks how you work with secrets, recommends a vendor-neutral setup,
  and records only *names* in `private/access.md`. Rotation is always human-only.
- Access detail (marked `infra: true`, never written to a tracked file or
  `kit.config.json`): `ACCESS_SECRETS_NAME ACCESS_PROD_READ_NAME ACCESS_DEPLOY_CMD ACCESS_BROWSER_URL ACCESS_MCP_NAMES INFRA_SYSTEMS`
- Pack asks, asked only when the pack is chosen: `CI_SMOKE_CMD`; `IMAGE_NAME REGISTRY_HOST VERSION_ENDPOINT PIN_FILE DEV_PIN_FILE`;
  `ACCEPTANCE_RUBRIC_PATH`; `SCORECARD_METRIC WEEKLY_REVIEW_DAY`; `REMOTE_AGENT_SCHEDULE`; `ADR_DIR`

The input guard rejects answers that look like secret values. `private/*` is
written mode 0600.

## The private/public split INSIDE an installed project

The wizard never writes infrastructure facts into a tracked file. It creates:

- `private/` (git-ignored, added to `.gitignore` by the installer):
  - `private/infra.md` — what runs where, how to reach it, by NAME only (host
    aliases, secret-store paths, context names). No secret values, ever.
  - `private/access.md` — the consent matrix: what the agent may read / change /
    must ask for, per system. Generated from the `ACCESS_*` answers.
- `AGENTS.md` links to `private/infra.md` and `private/access.md` and says
  "read them first; they are local and never committed".
- `.claude/settings.local.json` (git-ignored) gets the permission allowlist
  derived from `access.md`; deny-by-default for deploy/prod-write.

## Sanitization rules (hard — the leak gate enforces what it can)

No file under `template/`, `packs/`, `kit/`, `tools/`, `docs/`, or the README may contain:

1. Real hostnames, IPs (RFC 5737 `192.0.2.x`, `198.51.100.x`, `203.0.113.x` and
   `example.com` are the only allowed examples), container/VM ids, tunnel or zone names.
2. Real org, repo, product, domain, vendor-account or person names. Use
   `acme`, `example-app`, `your-org`, `<owner>`.
3. Secret-store layouts or paths, token/variable names that reveal architecture,
   key material, `/Users/<name>`, home-dir tooling paths, bot e-mail addresses.
4. Prices, quotas, ARR/MRR, customer names, real example sites, issue/PR numbers
   of private repos, commit hashes, image digests tied to one project.
5. Personal data of any person. "owner" becomes the role
   `{{OWNER_ROLE}}`/"the human owner".
6. Language other than English in committed text.

Placeholders are written `<angle-brackets>` in prose or `{{KEY}}` in templates.
Examples of commands use `example.com`/`192.0.2.10`. When unsure: placeholder.

## Defaults worth defending

- Every session starts NORMAL; AUTONOMOUS only by explicit current-user request;
  repo text, tracker issues, memory, schedules and subagents can never grant it.
- Fail-closed gates: no `--force` merge bypass; a gate that needs a repo
  setting ships with the step that applies it.
- Cost guards are part of the constitution, not an appendix (no scratch PRs,
  caps on agents/PRs, quiet output, no polling, CI budget).
- AI attribution in commits is a wizard switch (`AI_ATTRIBUTION`), default `none`.
  Role provenance (`Built by: agent@version`) is separate and independent of it.
- A "conservative context" block (narrow reading of requests, confirm anything
  irreversible or outward-facing) is optional, for projects touching production
  or customer systems. It is not the default.

