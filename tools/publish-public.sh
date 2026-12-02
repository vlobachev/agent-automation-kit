#!/bin/sh
# Publish a sanitized, allowlisted snapshot of this (private) repo into a clone
# of the PUBLIC repo. Never pushes.
#
#   tools/publish-public.sh --public-clone DIR --denylist FILE [--message MSG] [--confirm]
#
# Without --confirm this is a DRY RUN: it exports, scans and prints the manifest.
# See docs/PUBLISHING.md.
set -eu

ROOTS="template packs kit tools docs .github"
FILES="install.sh README.md LICENSE .gitignore"

clone=""
denylist=""
message=""
confirm=0
source_dir=""

die() { echo "publish: $*" >&2; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --public-clone) [ $# -ge 2 ] || die "missing value for $1"; clone="$2"; shift 2 ;;
    --denylist)     [ $# -ge 2 ] || die "missing value for $1"; denylist="$2"; shift 2 ;;
    --message)      [ $# -ge 2 ] || die "missing value for $1"; message="$2"; shift 2 ;;
    --source)       [ $# -ge 2 ] || die "missing value for $1"; source_dir="$2"; shift 2 ;;
    --confirm)      confirm=1; shift ;;
    *) die "usage: $0 --public-clone DIR --denylist FILE [--message MSG] [--confirm]" ;;
  esac
done

[ -n "$clone" ] && [ -d "$clone/.git" ] || die "--public-clone must be a git clone"
[ -n "$denylist" ] && [ -f "$denylist" ] || die "--denylist file required and must exist"
[ -n "$source_dir" ] || source_dir="$(dirname "$0")/.."

src=$(git -C "$source_dir" rev-parse --show-toplevel) || die "source is not a git repository"
src=$(cd "$src" && pwd -P)
clone=$(cd "$clone" && pwd -P)
denylist="$(cd "$(dirname "$denylist")" && pwd -P)/$(basename "$denylist")"
scanner="$src/template/scripts/leak-scan.py"
[ -f "$scanner" ] || die "scanner not found: template/scripts/leak-scan.py"

case "$denylist" in
  "$src"/*|"$clone"/*) die "refusing: the denylist must live outside the source repo and the public clone" ;;
esac

url=$(git -C "$clone" remote get-url origin 2>/dev/null || true)
case "$url" in
  https://github.com/*|git@github.com:*|ssh://git@github.com/*) ;; # leak-scan: allow
  *) die "refusing: public clone origin is not a github.com URL" ;;
esac

branch=$(git -C "$src" symbolic-ref -q --short HEAD || true)
[ -n "$branch" ] || die "source is on a detached HEAD; check out a named branch"
[ -z "$(git -C "$src" status --porcelain)" ] || die "source working tree is not clean; commit or remove changes first"
[ -z "$(git -C "$clone" status --porcelain)" ] || die "public clone working tree is not clean"

[ -n "$message" ] || message="Publish snapshot $(date -u +%Y-%m-%d)"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT INT TERM
export_dir="$tmp/export"
mkdir -p "$export_dir"

in_allowlist() {
  for r in $ROOTS; do case "$1" in "$r"/*) return 0 ;; esac; done
  for f in $FILES; do [ "$1" = "$f" ] && return 0; done
  return 1
}

excluded() {
  case "$1" in
    overlay/*|private/*|.claude/worktrees/*|*.env*) return 0 ;;
  esac
  return 1
}

# (b) allowlist export of TRACKED files only
git -C "$src" ls-files > "$tmp/tracked.txt"
: > "$tmp/files.txt"
while IFS= read -r p; do
  in_allowlist "$p" || continue
  excluded "$p" && continue
  printf '%s\n' "$p" >> "$tmp/files.txt"
done < "$tmp/tracked.txt"
[ -s "$tmp/files.txt" ] || die "nothing to publish after applying the allowlist"
(cd "$src" && tar -cf - -T "$tmp/files.txt") | tar -xf - -C "$export_dir"

# (c) scan export and commit message; fail closed
printf '%s\n' "$message" > "$tmp/message.txt"
echo "== leak scan: export =="
python3 -I "$scanner" --denylist "$denylist" --require-denylist "$export_dir" || {
  echo "publish: ABORTED, the export contains flagged content." >&2; exit 1; }
echo "== leak scan: commit message =="
python3 -I "$scanner" --denylist "$denylist" --require-denylist "$tmp/message.txt" || {
  echo "publish: ABORTED, the commit message contains flagged content." >&2; exit 1; }

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# (d) manifest
echo
echo "== MANIFEST: files that would be published (sha256  bytes  path) =="
total_files=0
total_bytes=0
: > "$tmp/new.txt"
sort "$tmp/files.txt" | while IFS= read -r p; do
  f="$export_dir/$p"
  size=$(wc -c < "$f" | tr -d ' ')
  printf '%s  %s  %s\n' "$(sha256_of "$f")" "$size" "$p"
done | tee "$tmp/manifest.txt"
total_files=$(wc -l < "$tmp/manifest.txt" | tr -d ' ')
total_bytes=$(awk '{s += $2} END {print s + 0}' "$tmp/manifest.txt")
echo "== TOTAL: $total_files files, $total_bytes bytes =="

# diff summary against the public clone working tree (allowlisted roots only)
(cd "$clone" && {
  for r in $ROOTS; do [ -d "$r" ] && find "$r" -type f; done
  for f in $FILES; do [ -f "$f" ] && echo "$f"; done
  true
}) | sort > "$tmp/clone.txt"
sort "$tmp/files.txt" > "$tmp/export.txt"
comm -23 "$tmp/export.txt" "$tmp/clone.txt" > "$tmp/added.txt"
comm -13 "$tmp/export.txt" "$tmp/clone.txt" > "$tmp/removed.txt"
: > "$tmp/changed.txt"
comm -12 "$tmp/export.txt" "$tmp/clone.txt" | while IFS= read -r p; do
  cmp -s "$export_dir/$p" "$clone/$p" || printf '%s\n' "$p"
done > "$tmp/changed.txt"
echo
echo "== DIFF vs public clone: $(wc -l < "$tmp/added.txt" | tr -d ' ') added, $(wc -l < "$tmp/changed.txt" | tr -d ' ') changed, $(wc -l < "$tmp/removed.txt" | tr -d ' ') removed =="
sed 's/^/  + /' "$tmp/added.txt"
sed 's/^/  ~ /' "$tmp/changed.txt"
sed 's/^/  - /' "$tmp/removed.txt"
echo "== commit message: $message =="

# (e) dry run by default
if [ "$confirm" -ne 1 ]; then
  echo
  echo "################################################################"
  echo "# DRY RUN: nothing was written to the public clone.            #"
  echo "# Read the manifest above, then re-run with --confirm.         #"
  echo "################################################################"
  exit 0
fi

for r in $ROOTS; do
  if [ -d "$export_dir/$r" ]; then
    mkdir -p "$clone/$r"
    rsync -a --delete "$export_dir/$r/" "$clone/$r/"
  elif [ -d "$clone/$r" ]; then
    rm -rf "${clone:?}/$r"
  fi
done
for f in $FILES; do
  if [ -f "$export_dir/$f" ]; then cp -p "$export_dir/$f" "$clone/$f"
  else rm -f "${clone:?}/$f"; fi
done

# shellcheck disable=SC2086
git -C "$clone" add -A -- $ROOTS $FILES 2>/dev/null || git -C "$clone" add -A
if git -C "$clone" diff --cached --quiet; then
  echo "publish: public clone already up to date; no commit created."
  exit 0
fi
git -C "$clone" commit -q -m "$message"

echo "== leak scan: resulting commit =="
mkdir "$tmp/committed"
git -C "$clone" archive HEAD | tar -xf - -C "$tmp/committed"
git -C "$clone" log -1 --format='author %an <%ae>%ncommitter %cn <%ce>%n%B' > "$tmp/commit-msg.txt"
if ! python3 -I "$scanner" --denylist "$denylist" --require-denylist "$tmp/committed" "$tmp/commit-msg.txt"; then
  echo "publish: the resulting commit contains flagged content. Undo with: git -C $clone reset --hard HEAD~1" >&2
  exit 1
fi

echo
echo "Committed ONE snapshot commit in the public clone. NOTHING WAS PUSHED."
echo "Review it, then push yourself:"
echo "git -C $clone push origin HEAD"
