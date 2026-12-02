#!/usr/bin/env bash
# Cut a release: compute the next vX.Y.Z and publish a GitHub Release on a commit of the default branch.
# Dry run by default; nothing is published without --apply.
# Usage: release_cut.sh [patch|minor|major] [--commit <sha>] [--apply] [--yes]
# Env:   REMOTE (origin)  BRANCH (remote default branch)  RELEASE_GATE_OVERRIDE=<reason> bypasses the gate loudly
# Gate:  if scripts/release_gate.sh exists it is run as `release_gate.sh <sha>`; a non-zero exit refuses the release.
set -euo pipefail

REMOTE="${REMOTE:-origin}"
BUMP="patch"
COMMIT=""
APPLY=0
YES=0

die() { echo "release: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    patch | minor | major) BUMP="$1" ;;
    --commit) shift; COMMIT="${1:-}"; [ -n "${COMMIT}" ] || die "--commit needs a sha" ;;
    --apply) APPLY=1 ;;
    --yes) YES=1 ;;
    *) die "unknown argument '$1'" ;;
  esac
  shift
done

if [ -z "${BRANCH:-}" ]; then
  BRANCH="$(git symbolic-ref --quiet --short "refs/remotes/${REMOTE}/HEAD" 2> /dev/null || true)"
  BRANCH="${BRANCH#"${REMOTE}"/}"
  BRANCH="${BRANCH:-main}"
fi

git fetch --quiet --tags --force "${REMOTE}" "${BRANCH}"
ref="${REMOTE}/${BRANCH}"
git rev-parse --verify --quiet "${ref}^{commit}" > /dev/null || die "${ref} not found"

sha="$(git rev-parse --verify "${COMMIT:-${ref}}^{commit}")" || die "unknown commit"
[[ "${sha}" =~ ^[0-9a-f]{40}$ ]] || die "commit did not resolve to a full sha"
git merge-base --is-ancestor "${sha}" "${ref}" || die "${sha} is not on ${ref}"

latest="$(git tag --list 'v*' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -t. -k1.2,1n -k2,2n -k3,3n | tail -n 1 || true)"
if [ -z "${latest}" ]; then
  next="v0.1.0"
else
  IFS=. read -r major minor patch <<< "${latest#v}"
  case "${BUMP}" in
    major) next="v$((major + 1)).0.0" ;;
    minor) next="v${major}.$((minor + 1)).0" ;;
    patch) next="v${major}.${minor}.$((patch + 1))" ;;
  esac
fi

echo "latest tag : ${latest:-none}"
echo "next       : ${next} (${BUMP})"
echo "commit     : ${sha}"

existing="$(git tag --points-at "${sha}" --list 'v*' | head -n 1)"
[ -z "${existing}" ] || die "nothing to release: ${sha:0:12} already has tag ${existing}"
if git rev-parse --verify --quiet "refs/tags/${next}" > /dev/null; then die "tag ${next} already exists"; fi

notes=()
gate="$(dirname "${BASH_SOURCE[0]}")/release_gate.sh"
if [ -x "${gate}" ]; then
  if ! "${gate}" "${sha}"; then
    [ -n "${RELEASE_GATE_OVERRIDE:-}" ] || die "gate refused ${sha:0:12} (override only with RELEASE_GATE_OVERRIDE=<reason>)"
    notes=(--notes "WARNING: released with the release gate overridden. Reason: ${RELEASE_GATE_OVERRIDE}")
  fi
fi

if [ "${APPLY}" != 1 ]; then
  echo "DRY RUN: add --apply to run: gh release create ${next} --target ${sha} --generate-notes --title ${next}"
  exit 0
fi

if [ "${YES}" != 1 ]; then
  read -r -p "Release ${next} -> ${sha:0:12}? [y/N] " answer
  case "${answer}" in y | Y) ;; *) die "aborted" ;; esac
fi

gh release create "${next}" --target "${sha}" --generate-notes --title "${next}" ${notes[@]+"${notes[@]}"}
echo "Released ${next}. The promote job waits for the production environment approval."
