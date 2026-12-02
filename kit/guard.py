"""Input guard: reject free-text answers that look like secret values."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import List

SECRET_RULES = {
    "private-key", "github-token", "aws-access-key", "slack-token",
    "api-key", "bearer-literal", "secret-assignment",
}

# Fallback when template/scripts/leak-scan.py is not next to the kit.
_FALLBACK = [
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
]


def _load_rules():
    path = Path(__file__).resolve().parent.parent / "template" / "scripts" / "leak-scan.py"
    try:
        spec = importlib.util.spec_from_file_location("_kit_leak_scan", str(path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        rules = [(n, p) for n, p in mod.RULES if n in SECRET_RULES]
        if rules:
            return rules
    except Exception:
        pass
    return _FALLBACK


RULES = _load_rules()


def secret_findings(text: str) -> List[str]:
    """Names of the secret rules the text matches (never the matched value)."""
    return sorted({name for name, pat in RULES if pat.search(text or "")})


def reject_message(key: str, rules: List[str]) -> str:
    return ("The answer for %s looks like a secret value (%s). Enter the NAME of the "
            "variable, tool or secret-store entry instead; values never belong here."
            % (key, ", ".join(rules)))
