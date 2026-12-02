"""Derived policy: credential recommendations, consent matrix, local permissions."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

TOKEN_RE = re.compile(r"^[A-Za-z0-9._@:-]+$")

# (predicate, level, text). Vendor-neutral and table-driven; level WARN is shown first.
RECOMMENDATIONS: List[Tuple[Any, str, str]] = [
    (lambda a: a["CRED_STORE"] == "not-sure", "REC",
     "Development: keep secrets in a git-ignored dotenv file loaded by a directory-environment tool. "
     "Production: keep them only in the CI secret store. The agent never sees production values."),
    (lambda a: a["CRED_STORE"] == "dotenv-gitignored", "REC",
     "Keep the dotenv file out of git and out of the worktree shared links; use a separate file per environment."),
    (lambda a: a["CRED_STORE"] == "env-vars", "REC",
     "Export variables in the shell that starts the session instead of a file the agent can read."),
    (lambda a: a["CRED_STORE"] == "os-keychain", "REC",
     "Inject values through a wrapper command into the child process only; never print them."),
    (lambda a: a["CRED_STORE"] in ("cloud-secrets-manager", "self-hosted-secrets-manager"), "REC",
     "Log in yourself before the session, use a read-only scoped identity, and never let the agent list or print entries."),
    (lambda a: a["CRED_STORE"] == "ci-secrets-only", "REC",
     "Good for production. For local development use a git-ignored dotenv file with development-only values."),
    (lambda a: a["CRED_TOKEN_SCOPE"] == "broad", "WARN",
     "Broad tokens: a leaked token can do far more than the task needs. "
     "Narrower alternative: fine-grained, per-repository, least-privilege tokens."),
    (lambda a: a["CRED_TOKEN_SCOPE"] == "not-sure", "REC",
     "Prefer fine-grained, per-repository tokens limited to the actions the agent needs."),
    (lambda a: a["CRED_SHORT_LIVED"] in ("no", "not-sure"), "REC",
     "Prefer short-lived tokens (hours, not months) so a leak expires on its own."),
    (lambda a: a["CRED_AGENT_VISIBILITY"] == "all", "WARN",
     "The agent can see every credential: values can end up in logs and transcripts. "
     "Narrower alternative: dev-only (development values) or never (a human runs privileged steps)."),
    (lambda a: a["CRED_AGENT_VISIBILITY"] == "dev-only", "REC",
     "Expose only development-scope values; keep production values out of the agent's environment."),
    (lambda a: a["CRED_BOT_IDENTITY"] in ("personal-token", "not-sure"), "REC",
     "Use a separate bot or app identity for git and the tracker so its rights can be limited and revoked on their own."),
    (lambda a: a["CRED_INJECTION"] == "pre-exported-env", "REC",
     "Pre-export only the variables the task needs, in the session shell."),
    (lambda a: True, "REC",
     "Rotation and revocation stay with a human; the agent never rotates or revokes without explicit approval."),
]


def recommendations(a: Dict[str, Any]) -> List[Tuple[str, str]]:
    hits = [(lvl, txt) for pred, lvl, txt in RECOMMENDATIONS if pred(a)]
    return sorted(hits, key=lambda h: 0 if h[0] == "WARN" else 1)


def recommendations_text(a: Dict[str, Any]) -> str:
    lines = []
    for lvl, txt in recommendations(a):
        lines.append("- %s%s" % ("**WARNING** " if lvl == "WARN" else "", txt))
    return "\n".join(lines)


def infra_lines(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        raw = [str(v) for v in value]
    else:
        raw = str(value or "").replace(";;", "\n").splitlines()
    return [ln.strip() for ln in raw if ln.strip()]


def infra_table(value: Any) -> str:
    rows = []
    for ln in infra_lines(value):
        cells = [c.strip() for c in ln.split("|")][:4]
        cells += [""] * (4 - len(cells))
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows) or "| (none listed) | | | |"


def access_matrix(a: Dict[str, Any]) -> str:
    gh = a["ACCESS_GITHUB"]
    gh_change = {"read-only": "nothing", "issues-pr-write": "issues, branches, PRs",
                 "merge-release": "issues, branches, PRs, merges, releases"}[gh]
    gh_ask = "merging, releasing" if gh != "merge-release" else "force operations"
    prod_read = {"none": "nothing", "ssh-logs": "logs via the named ssh alias",
                 "cloud-profile": "via the named read-only cloud profile",
                 "kube-readonly": "via the named read-only kube context"}[a["ACCESS_PROD_READ"]]
    deploy = {"none": ("nothing", "any deploy or production write"),
              "ci-only": ("nothing directly; CI deploys after merge", "anything that bypasses CI"),
              "agent-command": ("only the named deploy command", "any other production write")}[a["ACCESS_DEPLOY"]]
    secrets = {"none": "nothing", "env-vars": "variables exported by the human",
               "secrets-cli": "via the logged-in secrets tool, named entries only"}[a["ACCESS_SECRETS"]]
    browser = {"none": "nothing", "local-playwright": "local pages",
               "hosted-url": "the named hosted browser"}[a["ACCESS_BROWSER"]]
    mcp = "the named servers" if a["ACCESS_MCP"] == "servers" else "nothing"
    rows = [
        ("GitHub", "issues, PRs, CI", gh_change, gh_ask, "force-push, bypass required checks"),
        ("Secrets", secrets, "nothing", "any new secret", "print or log values, rotate or revoke"),
        ("Production", prod_read, "nothing", "any change", "write without approval"),
        ("Deploy", "status", deploy[0], "each deploy", deploy[1]),
        ("Browser / UI", browser, "nothing", "new sites", "logging in with real accounts"),
        ("MCP / memory", mcp, "nothing", "new servers", "storing secrets or personal data"),
    ]
    return "\n".join("| " + " | ".join(r) + " |" for r in rows)


def _tok(value: Any) -> str:
    v = str(value or "").strip()
    return v if TOKEN_RE.match(v) else ""


def build_settings_local(a: Dict[str, Any]) -> Dict[str, Any]:
    allow = [
        "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git fetch:*)",
        "Bash(git branch:*)", "Bash(gh issue list:*)", "Bash(gh issue view:*)",
        "Bash(gh pr list:*)", "Bash(gh pr view:*)", "Bash(gh pr checks:*)",
        "Bash(gh run list:*)", "Bash(gh run view:*)",
    ]
    for key in ("TEST_CMD", "LINT_CMD"):
        cmd = str(a.get(key) or "").strip()
        if cmd:
            allow.append("Bash(%s:*)" % cmd)
    gh = a["ACCESS_GITHUB"]
    if gh in ("issues-pr-write", "merge-release"):
        allow += ["Bash(gh issue create:*)", "Bash(gh issue edit:*)", "Bash(gh issue comment:*)",
                  "Bash(gh pr create:*)", "Bash(gh pr comment:*)", "Bash(git add:*)",
                  "Bash(git commit:*)", "Bash(git push:*)"]
    if gh == "merge-release":
        allow += ["Bash(gh pr merge:*)", "Bash(gh release create:*)"]
    prod = a["ACCESS_PROD_READ"]
    name = _tok(a.get("ACCESS_PROD_READ_NAME"))
    if name:
        if prod == "ssh-logs":
            allow += ["Bash(ssh %s journalctl:*)" % name, "Bash(ssh %s tail:*)" % name,
                      "Bash(ssh %s docker logs:*)" % name]
        elif prod == "cloud-profile":
            allow += ["Bash(aws --profile %s logs:*)" % name]
        elif prod == "kube-readonly":
            allow += ["Bash(kubectl --context %s get:*)" % name,
                      "Bash(kubectl --context %s logs:*)" % name,
                      "Bash(kubectl --context %s describe:*)" % name]
    if a["ACCESS_DEPLOY"] == "agent-command":
        cmd = str(a.get("ACCESS_DEPLOY_CMD") or "").strip()
        if cmd:
            allow.append("Bash(%s:*)" % cmd)
    if a["ACCESS_BROWSER"] == "local-playwright":
        allow.append("Bash(npx playwright test:*)")
    tool = _tok(a.get("CRED_STORE_NAME"))
    if a["CRED_INJECTION"] == "wrapper-command" and tool:
        allow.append("Bash(%s run:*)" % tool)
    deny = [
        "Read(./.env)", "Read(./.env.*)", "Read(**/*.pem)", "Read(**/*secret*)", "Read(./.kit/secrets*)",
        "Bash(printenv:*)", "Bash(env:*)", "Bash(cat .env:*)", "Bash(cat .env.*:*)",
        "Bash(git push --force:*)", "Bash(git push -f:*)", "Bash(rm -rf:*)",
        "Bash(kubectl delete:*)", "Bash(kubectl apply:*)", "Bash(kubectl exec:*)",
        "Bash(terraform apply:*)", "Bash(terraform destroy:*)",
    ]
    ask = ["Bash(export:*)", "Bash(declare -x:*)", "Bash(set:*)", "Bash(echo $:*)"]
    return {"permissions": {"allow": allow, "deny": deny, "ask": ask}}
