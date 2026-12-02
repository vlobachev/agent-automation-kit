#!/usr/bin/env bash
# scripts/install-skills.sh — fetch third-party Claude Code skills, pinned.
#
# Third-party skills are NOT vendored in this repo. Each set below names an
# upstream repository pinned to a full commit SHA; the script fetches exactly
# that commit, checks the licence, copies the skill into .claude/skills/<name>
# and lists the copy in .gitignore (installed copies are never committed).
#
# Usage:
#   scripts/install-skills.sh --list
#   scripts/install-skills.sh --set engineering [--set react ...] [--dry-run]
#
# To bump a pin: resolve the new full SHA, re-read the upstream licence, edit
# the SHA below in a reviewed change.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_DIR="$ROOT/.claude/skills"
GITIGNORE="$ROOT/.gitignore"
MARKER=".kit-third-party"

SETS="engineering anthropic-examples react"

# set_info <set> -> "<repo> <sha> <licence-kind>"
set_info() {
  case "$1" in
    engineering)        echo "mattpocock/skills 9d775f407fb793553675fbe2c12749c89263825d repo-mit" ;;
    anthropic-examples) echo "anthropics/skills e4bb5d960d87126ff3b3a8af1a104b7db67560ba per-skill-apache" ;;
    react)              echo "vercel-labs/agent-skills 5a37a6329fbad3666c3207392a6a7c0110e92efb readme-mit" ;;
    *) return 1 ;;
  esac
}

# set_skills <set> -> lines "<dest-name> <path-inside-repo>"
set_skills() {
  case "$1" in
    engineering)
      local n
      for n in tdd to-spec to-tickets triage diagnosing-bugs codebase-design domain-modeling \
               improve-codebase-architecture prototype wayfinder implement implement-spec \
               code-review research wizard pr grill-with-docs; do
        echo "$n skills/engineering/$n"
      done
      for n in grilling grill-me handoff writing-for-agents; do
        echo "$n skills/productivity/$n"
      done ;;
    anthropic-examples)
      local n
      for n in frontend-design webapp-testing mcp-builder skill-creator doc-coauthoring claude-api; do
        echo "$n skills/$n"
      done ;;
    react)
      echo "react-best-practices skills/react-best-practices"
      echo "composition-patterns skills/composition-patterns" ;;
  esac
}

die() { echo "error: $*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: scripts/install-skills.sh [--list] [--dry-run] --set NAME [--set NAME ...]
  --list       show sets, upstream repos, pinned SHAs and skills
  --set NAME   install a set (engineering | anthropic-examples | react)
  --dry-run    print what would be fetched and installed; change nothing
USAGE
}

list_sets() {
  local s repo sha kind
  for s in $SETS; do
    read -r repo sha kind <<<"$(set_info "$s")"
    echo "$s  ($repo @ ${sha:0:12}, licence check: $kind)"
    set_skills "$s" | awk '{printf "    %s\n", $1}'
  done
}

# licence_of <srcdir> <kind> <skill-path> -> prints licence id, or nothing if not verified
licence_of() {
  local src="$1" kind="$2" path="$3"
  case "$kind" in
    repo-mit)
      [ -f "$src/LICENSE" ] && head -n1 "$src/LICENSE" | grep -q '^MIT License' && echo "MIT (repo LICENSE)" ;;
    per-skill-apache)
      if [ -f "$src/$path/LICENSE.txt" ] \
         && grep -q 'Apache License' "$src/$path/LICENSE.txt" \
         && grep -q 'Version 2.0' "$src/$path/LICENSE.txt"; then
        echo "Apache-2.0 (skill LICENSE.txt)"
      fi ;;
    readme-mit)
      [ -f "$src/README.md" ] && grep -A2 '^## License' "$src/README.md" | grep -qx 'MIT' && echo "MIT (repo README)" ;;
  esac
}

fetch_pinned() {
  local repo="$1" sha="$2" dest="$3"
  git init --quiet "$dest"
  git -C "$dest" fetch --quiet --depth 1 "https://github.com/$repo.git" "$sha"
  git -C "$dest" checkout --quiet FETCH_HEAD
  [ "$(git -C "$dest" rev-parse HEAD)" = "$sha" ] || die "fetched commit does not match pin for $repo"
}

ignore_entry() {
  local line=".claude/skills/$1/"
  touch "$GITIGNORE"
  grep -qxF "$line" "$GITIGNORE" || echo "$line" >> "$GITIGNORE"
}

install_set() {
  local set="$1" dry="$2" repo sha kind tmp src name path lic dest installed=0 skipped=0
  set_info "$set" >/dev/null || die "unknown set: $set (try --list)"
  read -r repo sha kind <<<"$(set_info "$set")"
  echo "== $set: $repo @ $sha"

  if [ "$dry" = 1 ]; then
    while read -r name path; do
      echo "  would install $name  <- $path"
    done < <(set_skills "$set")
    return 0
  fi

  tmp="$(mktemp -d)"
  src="$tmp/src"
  fetch_pinned "$repo" "$sha" "$src"
  mkdir -p "$SKILLS_DIR"

  while read -r name path; do
    dest="$SKILLS_DIR/$name"
    if [ ! -f "$src/$path/SKILL.md" ]; then
      echo "  skip $name: $path/SKILL.md not found upstream at this pin"; skipped=$((skipped + 1)); continue
    fi
    lic="$(licence_of "$src" "$kind" "$path" || true)"
    if [ -z "$lic" ]; then
      echo "  skip $name: licence not verified as redistributable at this pin"; skipped=$((skipped + 1)); continue
    fi
    if [ -e "$dest" ] && [ ! -f "$dest/$MARKER" ]; then
      echo "  skip $name: $dest exists and is not a third-party install"; skipped=$((skipped + 1)); continue
    fi
    rm -rf "$dest"
    cp -R "$src/$path" "$dest"
    printf '%s @ %s\n' "$repo" "$sha" > "$dest/$MARKER"
    ignore_entry "$name"
    echo "  ok   $name  [licence: $lic]"
    installed=$((installed + 1))
  done < <(set_skills "$set")

  rm -rf "$tmp"
  echo "  installed $installed, skipped $skipped"
}

main() {
  local dry=0 want=() list=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --set) [ $# -ge 2 ] || die "--set needs a name"; want+=("$2"); shift 2 ;;
      --list) list=1; shift ;;
      --dry-run) dry=1; shift ;;
      -h|--help) usage; exit 0 ;;
      *) usage >&2; die "unknown argument: $1" ;;
    esac
  done
  if [ "$list" = 1 ]; then list_sets; exit 0; fi
  [ "${#want[@]}" -gt 0 ] || { usage >&2; exit 2; }
  local s
  for s in "${want[@]}"; do install_set "$s" "$dry"; done
}

main "$@"
