#!/usr/bin/env python3
"""Fail if a tree contains anything that looks like private infrastructure, secrets or personal data.

Usage:
  leak-scan.py [PATH ...]                 scan paths (default: .)
  leak-scan.py --denylist FILE PATH       also flag every literal/regex line in FILE
  LEAK_DENYLIST=FILE leak-scan.py PATH    same, via env var

The generic rules below ship with the public kit. The denylist (your real
hostnames, org names, project names, people) must live OUTSIDE the public repo.
Matches are printed redacted: file:line, rule, and a masked preview. The real
value is never echoed, so a CI log cannot leak what the scanner found.

Suppress a deliberate placeholder with `leak-scan: allow` on the same line.
Exit codes: 0 clean, 1 findings, 2 usage error.
"""
from __future__ import annotations

import argparse
import fnmatch
import ipaddress
import os
import re
import sys
from pathlib import Path

ALLOW_MARK = "leak-scan: allow"
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".claude/worktrees"}
SKIP_FILES = {".git"}  # a worktree's `.git` is a file holding an absolute path
MAX_BYTES = 2_000_000

# (rule, regex). Compiled once; ordered cheap -> expensive.
RULES: list[tuple[str, re.Pattern[str]]] = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("aws-access-key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("api-key", re.compile(r"\b(sk|rk|pk)-[A-Za-z0-9_-]{24,}\b")),
    ("bearer-literal", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{24,}")),
    ("secret-assignment", re.compile(
        r"(?i)\b(password|passwd|secret|token|api[_-]?key|access[_-]?key)\b\s*[:=]\s*['\"]?"
        r"(?![<{$]|\s|['\"]|changeme|example|placeholder|your[-_]|xxx|\*\*\*|none|null|true|false)"
        r"[A-Za-z0-9/+_.=-]{16,}")),
    ("home-path", re.compile(r"(?<![A-Za-z0-9_])(/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|C:\\Users\\[A-Za-z0-9._-]+)")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")),
    ("internal-hostname", re.compile(
        r"\b[a-z0-9-]+(\.[a-z0-9-]+)*\.(internal|local|lan|home|corp|intra|ts\.net)\b")),
    ("vault-or-secret-path", re.compile(r"\b(secret|kv|vault)/(data/|metadata/)?[A-Za-z0-9_.-]{2,}/[A-Za-z0-9_./-]{2,}")),
]
# Generic account names that are fine in /home/<name> and C:\Users\<name>.
SAFE_HOME_USERS = {"user", "username", "runner", "ubuntu", "claude", "vscode", "node", "you", "me", "agent", "root", "app"}
# `settings.local`, `.env.local` etc. look like internal hostnames but are file names.
FILE_STEMS = {"env", "settings", "application", "config", "appsettings", "next", "vite", "tsconfig", "package", "docker-compose"}
IPV4 = re.compile(r"(?<![\d.])(\d{1,3}\.){3}\d{1,3}(?![\d.])")

# Emails/hosts that are obviously placeholders.
SAFE_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "users.noreply.github.com", "anthropic.com"}
SAFE_EMAILS = {"noreply@anthropic.com", "noreply@github.com"}


def mask(s: str) -> str:
    s = s.strip()
    return (s[:2] + "…" + s[-1:] + f" ({len(s)} chars)") if len(s) > 6 else "…"


def ip_is_private(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    # RFC 5737 documentation ranges are safe placeholders.
    for doc in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"):
        if ip in ipaddress.ip_network(doc):
            return False
    if ip.is_loopback or ip.is_unspecified:
        return False
    return ip.is_private or ip.is_link_local


ALLOW_FILES: list[str] = []  # globs from `allow:<glob>` denylist lines (denylist rules only)


def load_denylist(path: str | None) -> list[tuple[str, re.Pattern[str]]]:
    if not path:
        return []
    out: list[tuple[str, re.Pattern[str]]] = []
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("allow:"):  # e.g. `allow:LICENSE` — a deliberate public attribution
            ALLOW_FILES.append(line[6:].strip())
            continue
        # `re:` prefix = regex; otherwise a case-insensitive literal.
        pat = re.compile(line[3:], re.I) if line.startswith("re:") else re.compile(re.escape(line), re.I)
        out.append(("denylist", pat))
    return out


def iter_files(roots: list[Path]):
    for root in roots:
        if root.is_file():
            yield root, root.name  # explicit file: only its own name can leak, not its location
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            here = Path(dirpath)
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and str(here / d) not in SKIP_DIRS]
            for name in filenames:
                if name not in SKIP_FILES:
                    yield here / name, str((here / name).relative_to(root))


def scan_file(path: Path, deny: list[tuple[str, re.Pattern[str]]], rel: str):
    try:
        if path.stat().st_size > MAX_BYTES:
            return
        data = path.read_bytes()
    except OSError:
        return
    if b"\0" in data[:4096]:
        return  # binary
    if any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(rel, "*/" + g) or path.name == g for g in ALLOW_FILES):
        deny = []  # explicitly allowed file: generic secret rules still apply
    # File names can leak too.
    for rule, pat in deny:
        if pat.search(rel):
            yield 0, "denylist-in-filename", mask(rel)
    text = data.decode("utf-8", errors="replace")
    for lineno, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARK in line:
            continue
        for rule, pat in RULES:
            m = pat.search(line)
            if not m:
                continue
            val = m.group(0)
            if rule == "home-path" and re.split(r"[/\\]", val)[2].lower() in SAFE_HOME_USERS:
                continue
            if rule == "internal-hostname" and val.split(".")[0].lower() in FILE_STEMS:
                continue
            if rule == "email":
                dom = val.rsplit("@", 1)[1].lower()
                if val.lower() in SAFE_EMAILS or dom in SAFE_EMAIL_DOMAINS or dom.endswith(".example"):
                    continue
            yield lineno, rule, mask(val)
        for m in IPV4.finditer(line):
            if ip_is_private(m.group(0)):
                yield lineno, "private-ip", mask(m.group(0))
        for rule, pat in deny:
            m = pat.search(line)
            if m:
                yield lineno, rule, mask(m.group(0))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--denylist", default=os.environ.get("LEAK_DENYLIST"))
    ap.add_argument("--require-denylist", action="store_true",
                    help="exit 2 if no denylist is given (use in the publish pipeline)")
    args = ap.parse_args()
    if args.require_denylist and not args.denylist:
        print("leak-scan: --require-denylist set but no denylist provided", file=sys.stderr)
        return 2
    if args.denylist and not Path(args.denylist).is_file():
        print(f"leak-scan: denylist not found: {args.denylist}", file=sys.stderr)
        return 2
    deny = load_denylist(args.denylist)
    findings = 0
    scanned = 0
    for f, rel in iter_files([Path(p) for p in args.paths]):
        scanned += 1
        for lineno, rule, preview in scan_file(f, deny, rel):
            findings += 1
            print(f"{f}:{lineno}: {rule}: {preview}")
    mode = f"{len(deny)} denylist entries" if deny else "generic rules only"
    print(f"leak-scan: {scanned} files, {findings} findings ({mode})", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
