"""Tiny template renderer for the kit (stdlib only, Python 3.9+).

Syntax (see docs/DESIGN-v2.md):
  {{KEY}}                          substitute; an unknown key is a hard error
  {{#if KEY}}..{{else}}..{{/if}}   truthy = non-empty and not false|no|none|0
  {{#if KEY=value}}                equality against the answer text
  {{#unless KEY}}..{{/unless}}
  {{"{{"}}                         a literal {{ in the output
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

FALSY = {"", "false", "no", "none", "0"}
KEY_RE = r"[A-Za-z_][A-Za-z0-9_]*"
TOKEN_RE = re.compile(r'\{\{"\{\{"\}\}|\{\{(.*?)\}\}', re.S)
IF_RE = re.compile(r"^#if\s+(%s)(?:=(.*))?$" % KEY_RE, re.S)
UNLESS_RE = re.compile(r"^#unless\s+(%s)$" % KEY_RE)
KEY_ONLY_RE = re.compile(r"^(%s)$" % KEY_RE)
SKIP_NAMES = {".DS_Store", "__pycache__"}


class RenderError(Exception):
    """Raised for unknown keys, malformed tags or unsafe destinations."""


def to_text(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        return ", ".join(to_text(v) for v in value)
    if value is None:
        return ""
    return str(value)


def is_truthy(value: Any) -> bool:
    return to_text(value).strip().lower() not in FALSY


# AST nodes: ("text", str) | ("var", key, pos) | ("if", key, eq, negate, then, else, pos)
Node = Tuple[Any, ...]


def _line_of(src: str, pos: int) -> int:
    return src.count("\n", 0, pos) + 1


def _parse(src: str, name: str) -> List[Node]:
    root: List[Node] = []
    # stack of (kind, key, eq, pos, then_list, else_list, in_else)
    stack: List[List[Any]] = []
    cur: List[Node] = root
    last = 0

    def err(msg: str, pos: int) -> RenderError:
        return RenderError("%s:%d: %s" % (name, _line_of(src, pos), msg))

    for m in TOKEN_RE.finditer(src):
        if m.start() > last:
            cur.append(("text", src[last:m.start()]))
        last = m.end()
        if m.group(1) is None:  # literal escape
            cur.append(("text", "{{"))
            continue
        tag = m.group(1).strip()
        pos = m.start()
        im, um = IF_RE.match(tag), UNLESS_RE.match(tag)
        if im or um:
            if im:
                key, eq, neg, kind = im.group(1), im.group(2), False, "if"
                eq = eq.strip() if eq is not None else None
            else:
                assert um is not None
                key, eq, neg, kind = um.group(1), None, True, "unless"
            then: List[Node] = []
            els: List[Node] = []
            stack.append([kind, key, eq, neg, pos, then, els, cur, False])
            cur = then
        elif tag == "else":
            if not stack or stack[-1][8] or stack[-1][0] != "if":
                raise err("{{else}} outside {{#if}}", pos)
            stack[-1][8] = True
            cur = stack[-1][6]
        elif tag in ("/if", "/unless"):
            want = tag[1:]
            if not stack or stack[-1][0] != want:
                raise err("unexpected {{%s}}" % tag, pos)
            kind, key, eq, neg, opos, then, els, parent, _ = stack.pop()
            parent.append(("if", key, eq, neg, then, els, opos))
            cur = parent
        elif KEY_ONLY_RE.match(tag):
            cur.append(("var", tag, pos))
        else:
            raise err("invalid tag {{%s}} (use {{\"{{\"}} for a literal)" % tag, pos)
    if stack:
        raise err("unclosed {{#%s %s}}" % (stack[-1][0], stack[-1][1]), stack[-1][4])
    if last < len(src):
        cur.append(("text", src[last:]))
    return root


def _lookup(answers: Dict[str, Any], key: str, name: str, src: str, pos: int) -> Any:
    if key not in answers:
        raise RenderError("%s:%d: unknown key %s" % (name, _line_of(src, pos), key))
    return answers[key]


def _eval(nodes: List[Node], answers: Dict[str, Any], name: str, src: str, out: List[str]) -> None:
    for node in nodes:
        kind = node[0]
        if kind == "text":
            out.append(node[1])
        elif kind == "var":
            out.append(to_text(_lookup(answers, node[1], name, src, node[2])))
        else:
            _, key, eq, neg, then, els, pos = node
            val = _lookup(answers, key, name, src, pos)
            cond = (to_text(val).strip() == eq) if eq is not None else is_truthy(val)
            if neg:
                cond = not cond
            _eval(then if cond else els, answers, name, src, out)


def render(text: str, answers: Dict[str, Any], name: str = "<string>") -> str:
    out: List[str] = []
    _eval(_parse(text, name), answers, name, text, out)
    return "".join(out)


def template_keys(text: str, name: str = "<string>") -> set:
    """Every key a template references (for consistency checks)."""
    keys: set = set()

    def walk(nodes: List[Node]) -> None:
        for n in nodes:
            if n[0] == "var":
                keys.add(n[1])
            elif n[0] == "if":
                keys.add(n[1])
                walk(n[4])
                walk(n[5])

    walk(_parse(text, name))
    return keys


def safe_dest(dst_root: Union[str, Path], rel: Union[str, Path]) -> Path:
    """Resolve rel under dst_root; refuse anything that lands outside it."""
    root = Path(os.path.realpath(str(dst_root)))
    rel_p = Path(rel)
    if rel_p.is_absolute() or ".." in rel_p.parts:
        raise RenderError("refusing path outside destination: %s" % rel)
    target = Path(os.path.realpath(str(root / rel_p)))
    if target != root and root not in target.parents:
        raise RenderError("refusing to write outside destination: %s" % rel)
    return root / rel_p


class Report:
    def __init__(self) -> None:
        self.written: List[str] = []
        self.overwritten: List[str] = []
        self.unchanged: List[str] = []
        self.skipped_existing: List[str] = []
        self.skipped_symlinks: List[str] = []

    def merge(self, other: "Report") -> None:
        for f in ("written", "overwritten", "unchanged", "skipped_existing", "skipped_symlinks"):
            getattr(self, f).extend(getattr(other, f))


def render_tree(
    src_dir: Union[str, Path],
    dst_dir: Union[str, Path],
    answers: Dict[str, Any],
    overwrite: bool = False,
    exclude: Sequence[str] = (),
    dry_run: bool = False,
) -> Report:
    """Render src_dir into dst_dir. `exclude` holds top-level relative paths to skip."""
    src = Path(src_dir)
    dst = Path(dst_dir)
    report = Report()
    if not src.is_dir():
        return report
    excluded = {e.strip("/") for e in exclude}
    for dirpath, dirnames, filenames in os.walk(str(src), followlinks=False):
        rel_dir = os.path.relpath(dirpath, str(src))
        rel_dir = "" if rel_dir == "." else rel_dir
        keep = []
        for d in sorted(dirnames):
            rel = os.path.join(rel_dir, d)
            if d in SKIP_NAMES or rel in excluded:
                continue
            if os.path.islink(os.path.join(dirpath, d)):
                report.skipped_symlinks.append(rel)
                continue
            keep.append(d)
        dirnames[:] = keep
        for fn in sorted(filenames):
            rel = os.path.join(rel_dir, fn)
            if fn in SKIP_NAMES or rel in excluded:
                continue
            sp = Path(dirpath) / fn
            if sp.is_symlink():
                report.skipped_symlinks.append(rel)
                continue
            is_tmpl = fn.endswith(".tmpl")
            out_rel = rel[: -len(".tmpl")] if is_tmpl else rel
            dp = safe_dest(dst, out_rel)
            if is_tmpl:
                try:
                    text = sp.read_text(encoding="utf-8")
                except UnicodeDecodeError as exc:
                    raise RenderError("%s: not valid UTF-8 (%s)" % (rel, exc))
                data = render(text, answers, name=rel).encode("utf-8")
            else:
                data = sp.read_bytes()
            if dp.is_symlink():
                report.skipped_symlinks.append(out_rel)
                continue
            if dp.exists():
                if dp.read_bytes() == data:
                    report.unchanged.append(out_rel)
                    continue
                if not overwrite:
                    report.skipped_existing.append(out_rel)
                    continue
                report.overwritten.append(out_rel)
            else:
                report.written.append(out_rel)
            if dry_run:
                continue
            dp.parent.mkdir(parents=True, exist_ok=True)
            dp.write_bytes(data)
            shutil.copymode(str(sp), str(dp))
    return report
