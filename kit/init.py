#!/usr/bin/env python3
"""Agent Automation Kit installer wizard (stdlib only, Python 3.9+).

  python3 kit/init.py --target DIR [--config FILE] [--yes] [--overwrite]
                      [--dry-run] [--packs a,b]
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import guard  # noqa: E402
import policy  # noqa: E402
import render as R  # noqa: E402

KIT_ROOT = HERE.parent
CONFIG_ENV_KEYS = ["WORKFLOW_NAME", "REQUIRED_CHECKS", "MERGE_METHOD", "PROVENANCE_GATE",
                   "DEFAULT_BRANCH", "POLL_SECONDS", "MAX_POLLS", "SHARED_LINKS"]
PRIVATE_DERIVED = ("INFRA_TABLE", "ACCESS_MATRIX", "CRED_RECOMMENDATIONS")
# (key, parent key, parent value(s) that make it relevant)
CONDITIONAL = {
    "ACCESS_SECRETS_NAME": ("ACCESS_SECRETS", {"env-vars", "secrets-cli"}),
    "ACCESS_PROD_READ_NAME": ("ACCESS_PROD_READ", {"ssh-logs", "cloud-profile", "kube-readonly"}),
    "ACCESS_DEPLOY_CMD": ("ACCESS_DEPLOY", {"agent-command"}),
    "ACCESS_BROWSER_URL": ("ACCESS_BROWSER", {"hosted-url"}),
    "ACCESS_MCP_NAMES": ("ACCESS_MCP", {"servers"}),
    "MEMORY_NOTE": ("MEMORY_BACKEND", {"custom"}),
}
NAME_ONLY_KEYS = {"ACCESS_PROD_READ_NAME", "CRED_STORE_NAME"}


class InstallError(Exception):
    pass


def load_questions() -> List[Dict[str, Any]]:
    return json.loads((HERE / "questions.json").read_text(encoding="utf-8"))


def load_packs() -> Dict[str, Dict[str, Any]]:
    packs = {}
    for pj in sorted((KIT_ROOT / "packs").glob("*/pack.json")):
        data = json.loads(pj.read_text(encoding="utf-8"))
        data["_dir"] = pj.parent
        packs[data["id"]] = data
    return packs


def split_list(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        items = str(value or "").split(",")
    return [i.strip() for i in items if i.strip()]


def normalize(q: Dict[str, Any], value: Any) -> str:
    if q["key"] == "INFRA_SYSTEMS":
        return "\n".join(policy.infra_lines(value))
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return "" if value is None else str(value).strip()


def validate(q: Dict[str, Any], value: str) -> Optional[str]:
    """Return an error message, or None when the value is acceptable."""
    key = q["key"]
    if q.get("choices") and value not in q["choices"]:
        return "%s must be one of: %s" % (key, ", ".join(q["choices"]))
    found = guard.secret_findings(value)
    if found:
        return guard.reject_message(key, found)
    if key in NAME_ONLY_KEYS and value and not policy.TOKEN_RE.match(value):
        return "%s must be a single name (letters, digits, . _ - @ :), not a command or value" % key
    return None


def relevant(q: Dict[str, Any], answers: Dict[str, Any], packs: List[str]) -> bool:
    if q.get("pack") and q["pack"] not in packs:
        return False
    cond = CONDITIONAL.get(q["key"])
    if cond and str(answers.get(cond[0], "")) not in cond[1]:
        return False
    if q["key"] == "CRED_STORE_NAME" and answers.get("CRED_STORE") in ("not-sure", "ci-secrets-only", "env-vars"):
        return False
    return True


def ask(q: Dict[str, Any], current: str, inp=input, out=print) -> str:
    key = q["key"]
    while True:
        out("\n%s" % q["prompt"])
        if q.get("help"):
            out("  (%s)" % q["help"])
        if q.get("choices"):
            out("  choices: %s" % " | ".join(q["choices"]))
        if q.get("multiline"):
            lines: List[str] = []
            out("  one per line, empty line to finish [%s]" % ("keep previous" if current else "none"))
            while True:
                ln = inp("  > ").strip()
                if not ln:
                    break
                lines.append(ln)
            value = "\n".join(lines) if lines else current
        else:
            raw = inp("  [%s] > " % current).strip()
            value = raw if raw else current
        err = validate(q, value)
        if err:
            out("  ! " + err)
            continue
        return value


def collect(questions, config: Dict[str, Any], interactive: bool, packs_override: Optional[str],
            inp=input, out=print) -> Dict[str, str]:
    known = {q["key"] for q in questions}
    for k in config:
        if k not in known:
            out("warning: ignoring unknown config key %s" % k)
    answers: Dict[str, str] = {}
    for q in questions:
        k = q["key"]
        if k in config:
            answers[k] = normalize(q, config[k])
        else:
            answers[k] = normalize(q, q["default"])
    if packs_override is not None:
        answers["PACKS"] = ", ".join(split_list(packs_override))
    if answers["CRED_ROTATION"] != "human-only":
        raise InstallError("CRED_ROTATION must be human-only")
    section = None
    for q in questions:
        k = q["key"]
        packs = split_list(answers.get("PACKS"))
        if not relevant(q, answers, packs):
            continue
        if interactive and not (k == "PACKS" and packs_override is not None) and k != "CRED_ROTATION":
            if q["section"] != section:
                section = q["section"]
                out("\n== %s ==" % section)
            if k == "CRED_AGENT_VISIBILITY":
                out("\n  note: choosing 'all' is discouraged; 'never' is the safe default.")
            answers[k] = ask(q, answers[k], inp, out)
        else:
            err = validate(q, answers[k])
            if err:
                raise InstallError(err)
    return answers


def tracked_answers(questions, answers: Dict[str, str]) -> Dict[str, str]:
    infra = {q["key"] for q in questions if q.get("infra")}
    return {k: v for k, v in answers.items() if k not in infra}


def write_file(path: Path, data: str, rel: str, overwrite: bool, dry_run: bool, rep: R.Report,
               mode: Optional[int] = None) -> None:
    dest = path
    if dest.is_symlink():
        rep.skipped_symlinks.append(rel)
        return
    if dest.exists():
        if dest.read_text(encoding="utf-8") == data:
            rep.unchanged.append(rel)
            return
        if not overwrite:
            rep.skipped_existing.append(rel)
            return
        rep.overwritten.append(rel)
    else:
        rep.written.append(rel)
    if dry_run:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(data, encoding="utf-8")
    if mode is not None:
        os.chmod(str(dest), mode)


def config_env_text(answers: Dict[str, str]) -> str:
    assert not [k for k in CONFIG_ENV_KEYS if k.startswith(("ACCESS_", "CRED_", "INFRA_", "MEMORY_"))]
    lines = ["# Generated by the kit installer; read by scripts. Process keys only."]
    for k in CONFIG_ENV_KEYS:
        lines.append("%s=%s" % (k, shlex.quote(answers.get(k, ""))))
    return "\n".join(lines) + "\n"


def merge_gitignore(target: Path, wanted_text: str, dry_run: bool) -> bool:
    gi = target / ".gitignore"
    existing = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    have = {ln.strip() for ln in existing}
    missing = [ln for ln in wanted_text.splitlines()
               if ln.strip() and not ln.startswith("#") and ln.strip() not in have]
    if not missing:
        return False
    if not dry_run:
        block = ["", "# agent-automation-kit: local-only files (never commit)"] if existing else \
                ["# agent-automation-kit: local-only files (never commit)"]
        gi.write_text("\n".join(existing + block + missing) + "\n", encoding="utf-8")
    return True


def leak_check(target: Path, files: List[str]) -> List[str]:
    scanner = target / "scripts" / "leak-scan.py"
    if not scanner.is_file():
        return []
    paths = [str(target / f) for f in files
             if not f.startswith("private/") and f != ".claude/settings.local.json"
             and (target / f).is_file()]
    findings: List[str] = []
    for i in range(0, len(paths), 200):
        proc = subprocess.run([sys.executable, "-I", str(scanner)] + paths[i:i + 200],
                              capture_output=True, text=True)
        if proc.returncode == 1:
            findings += [ln for ln in proc.stdout.splitlines() if ln.strip()]
    return findings


def install(target: Path, answers: Dict[str, str], questions, packs_avail, overwrite: bool,
            dry_run: bool, out=print) -> Dict[str, Any]:
    rep = R.Report()
    tracked = tracked_answers(questions, answers)
    chosen = split_list(answers.get("PACKS"))
    for pid in chosen:
        if pid not in packs_avail:
            raise InstallError("unknown pack: %s (available: %s)" % (pid, ", ".join(sorted(packs_avail))))
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)
    # 1. template, then packs (infra answers are withheld: a tracked file cannot reference them)
    tpl = KIT_ROOT / "template"
    rep.merge(R.render_tree(tpl, target, tracked, overwrite,
                            exclude=["private-templates", ".gitignore.tmpl"], dry_run=dry_run))
    for pid in chosen:
        root = packs_avail[pid]["_dir"] / packs_avail[pid].get("files-root", "files")
        rep.merge(R.render_tree(root, target, tracked, overwrite, dry_run=dry_run))
    # 2. .kit config (no infra free text)
    cfg = dict(tracked)
    cfg["KIT_VERSION"] = "2"
    write_file(target / ".kit" / "kit.config.json", json.dumps(cfg, indent=2, sort_keys=True) + "\n",
               ".kit/kit.config.json", overwrite, dry_run, rep)
    write_file(target / ".kit" / "config.env", config_env_text(answers), ".kit/config.env",
               overwrite, dry_run, rep)
    # 3. private files (all answers visible, git-ignored)
    priv = dict(answers)
    priv["INFRA_TABLE"] = policy.infra_table(answers.get("INFRA_SYSTEMS"))
    priv["ACCESS_MATRIX"] = policy.access_matrix(answers)
    priv["CRED_RECOMMENDATIONS"] = policy.recommendations_text(answers)
    for name in ("infra.md", "access.md"):
        src = tpl / "private-templates" / (name + ".tmpl")
        if src.is_file():
            text = R.render(src.read_text(encoding="utf-8"), priv, name="private-templates/%s.tmpl" % name)
            write_file(target / "private" / name, text, "private/" + name, overwrite, dry_run, rep, 0o600)
    # 4. local permissions
    settings = json.dumps(policy.build_settings_local(answers), indent=2) + "\n"
    write_file(target / ".claude" / "settings.local.json", settings, ".claude/settings.local.json",
               overwrite, dry_run, rep)
    # 5. .gitignore
    gi_src = tpl / ".gitignore.tmpl"
    gi_changed = False
    if gi_src.is_file():
        gi_changed = merge_gitignore(target, R.render(gi_src.read_text(encoding="utf-8"), tracked, ".gitignore.tmpl"), dry_run)
    # 6. leak self-check (warn only)
    touched = rep.written + rep.overwritten + rep.unchanged
    findings = [] if dry_run else leak_check(target, touched)
    return {"report": rep, "gitignore_changed": gi_changed, "leak_findings": findings}


def summary(target: Path, answers: Dict[str, str], res: Dict[str, Any], dry_run: bool, out=print) -> None:
    rep: R.Report = res["report"]
    out("\n== %s ==" % ("Dry run: nothing written" if dry_run else "Installed"))
    out("  written %d, overwritten %d, unchanged %d, kept existing %d, symlinks skipped %d" % (
        len(rep.written), len(rep.overwritten), len(rep.unchanged),
        len(rep.skipped_existing), len(rep.skipped_symlinks)))
    for f in rep.skipped_existing:
        out("  kept existing (use --overwrite to replace): %s" % f)
    if res["leak_findings"]:
        out("\n  WARNING: leak self-check reported findings in files that will be committed:")
        for ln in res["leak_findings"][:20]:
            out("    " + ln)
    out("\nRecommended credential setup")
    for lvl, txt in policy.recommendations(answers):
        out("  %s %s" % ("[WARNING]" if lvl == "WARN" else "-", txt))
    out("\nNext steps")
    out("  1. Repo settings: require strict status checks (branch up to date) or a merge queue, with the")
    out("     required check(s): %s" % answers.get("REQUIRED_CHECKS"))
    out("  2. cd %s && python3 scripts/sync_agent_config.py --write" % shlex.quote(str(target)))
    out("  3. First run: start a NORMAL session, read AGENTS.md, run the test command once, open one small PR.")
    out("  4. Local, git-ignored files: private/infra.md, private/access.md, .claude/settings.local.json")
    out("     Review them; they were written from your answers and are never committed.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Install the Agent Automation Kit into a project.")
    ap.add_argument("target_pos", nargs="?", help="target directory (same as --target)")
    ap.add_argument("--target")
    ap.add_argument("--config", help="JSON file with answers")
    ap.add_argument("--yes", action="store_true", help="do not prompt; use config + defaults")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--packs", help="comma-separated pack ids")
    args = ap.parse_args(argv)
    target = Path(args.target or args.target_pos or ".").resolve()
    questions = load_questions()
    packs = load_packs()
    config: Dict[str, Any] = {}
    if args.config:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    interactive = not args.yes
    if interactive and not sys.stdin.isatty():
        print("stdin is not a terminal: pass --yes (and optionally --config).", file=sys.stderr)
        return 2
    try:
        if interactive:
            print("Agent Automation Kit installer. Press Enter to accept the default in brackets.")
            print("WARNING: answers about infrastructure are written to git-ignored private/ files only.")
        answers = collect(questions, config, interactive, args.packs)
        res = install(target, answers, questions, packs, args.overwrite, args.dry_run)
    except (InstallError, R.RenderError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    summary(target, answers, res, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
