#!/bin/bash
# Throwaway end-to-end test for tools/publish-public.sh. Uses only temp dirs; never pushes.
set -euo pipefail

here=$(cd "$(dirname "$0")/.." && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "ok: $*"; }

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
G() { git -c commit.gpgsign=false -c core.hooksPath=/dev/null "$@"; }

src="$tmp/source"
pub="$tmp/public"
deny="$tmp/denylist.txt"
printf 'acme-corp\nallow:LICENSE\n' > "$deny"

mkdir -p "$src/template/scripts" "$src/tools" "$src/docs" "$src/overlay" "$pub"
cp "$here/template/scripts/leak-scan.py" "$src/template/scripts/"
cp "$here/tools/publish-public.sh" "$src/tools/"
echo "hello kit" > "$src/README.md"
echo "doc" > "$src/docs/a.md"
echo "private notes" > "$src/overlay/notes.md"
echo "MIT, Copyright acme-corp" > "$src/LICENSE"
G -C "$src" init -q -b main
G -C "$src" add -A
G -C "$src" commit -q -m "init"

G -C "$pub" init -q -b main
G -C "$pub" remote add origin https://github.com/example-org/example-public.git

run() { sh "$src/tools/publish-public.sh" --public-clone "$pub" --denylist "$deny" "$@"; }

# (i) planted denylisted name blocks publish
echo "internal ACME-CORP deploy notes" > "$src/docs/leak.md"
G -C "$src" add -A
G -C "$src" commit -q -m "plant leak"
if run > "$tmp/out1.txt" 2>&1; then fail "planted leak did not block publish"; fi
grep -q "ABORTED" "$tmp/out1.txt" || fail "no abort message"
pass "denylisted name blocks publish"

# remove the leak, keep the overlay file
G -C "$src" rm -q docs/leak.md
G -C "$src" commit -q -m "remove leak"

# (ii) overlay/ excluded, (iii) manifest in dry run
run > "$tmp/out2.txt" 2>&1 || { cat "$tmp/out2.txt"; fail "clean dry run failed"; }
grep -q "MANIFEST" "$tmp/out2.txt" || fail "no manifest"
grep -q "DRY RUN" "$tmp/out2.txt" || fail "dry run banner missing"
if grep -q "overlay/" "$tmp/out2.txt"; then fail "overlay file listed in manifest"; fi
[ -z "$(G -C "$pub" log --oneline 2>/dev/null || true)" ] || fail "dry run created a commit"
pass "overlay excluded, manifest printed, dry run writes nothing"

# a tracked env file is excluded too
echo "K=v" > "$src/docs/x.env"
G -C "$src" add -f docs/x.env
G -C "$src" commit -q -m "env"
run > "$tmp/out3.txt" 2>&1 || fail "dry run with env file failed"
if grep -q "x.env" "$tmp/out3.txt"; then fail "env file in manifest"; fi
G -C "$src" rm -q docs/x.env
G -C "$src" commit -q -m "drop env"

# --confirm: one commit, nothing pushed, overlay absent
run --confirm --message "Publish snapshot test" > "$tmp/out4.txt" 2>&1 || { cat "$tmp/out4.txt"; fail "confirm failed"; }
[ "$(G -C "$pub" rev-list --count HEAD)" = "1" ] || fail "expected exactly one commit"
[ ! -e "$pub/overlay" ] || fail "overlay copied to public clone"
[ -f "$pub/README.md" ] || fail "README missing in public clone"
grep -q "NOTHING WAS PUSHED" "$tmp/out4.txt" || fail "no no-push notice"
grep -q "git -C .* push" "$tmp/out4.txt" || fail "push command not printed"
[ -z "$(G -C "$pub" for-each-ref refs/remotes)" ] || fail "something was pushed"
pass "confirm creates a single commit, no push"

# denylist inside the source is refused
cp "$deny" "$src/docs-denylist.txt"
if sh "$src/tools/publish-public.sh" --public-clone "$pub" --denylist "$src/docs-denylist.txt" >/dev/null 2>&1; then
  fail "denylist inside source accepted"
fi
pass "denylist inside source refused"

echo "ALL PASSED"
