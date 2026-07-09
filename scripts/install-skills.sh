#!/usr/bin/env bash
# install-skills.sh — Fetch a curated set of THIRD-PARTY Claude Code skills
#
# Example selection for: Python + React + Docker + GitHub Actions
# Rejected (adapt to your stack): K8s, Terraform, Ansible, ArgoCD, AWS, Azure
#
# Total: 14 third-party skills from 5 sources — zero interaction, just run it.
# Edit the source list below to match your stack.
#
# NOTE: this script installs only THIRD-PARTY skills (they are gitignored and
# NOT committed). This repo's OWN custom skills (event-driven-patterns,
# postgres-ops, steel-browser, finish, prod-debug, coolify-debug, proxmox-debug)
# already live committed under .claude/skills/ — this script does not touch them.
#
# Usage:
#   cd <your-repo> && bash scripts/install-skills.sh
#
# No npm/npx needed — pure git clone + copy.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILLS_DIR="$REPO_ROOT/.claude/skills"
TMP="/tmp/cc-skills-install"

mkdir -p "$SKILLS_DIR"
rm -rf "$TMP"
mkdir -p "$TMP"

installed=0
failed=0

install_skill() {
  local name="$1" src="$2"
  if [ -d "$src" ] && [ -f "$src/SKILL.md" ]; then
    cp -r "$src" "$SKILLS_DIR/$name"
    echo "  ✓ $name"
    installed=$((installed + 1))
  elif [ -d "$src" ]; then
    # Directory exists but no SKILL.md — check for nested structure
    local nested
    nested=$(find "$src" -name "SKILL.md" -maxdepth 3 -print -quit 2>/dev/null)
    if [ -n "$nested" ]; then
      cp -r "$(dirname "$nested")" "$SKILLS_DIR/$name"
      echo "  ✓ $name (found nested)"
      installed=$((installed + 1))
    else
      echo "  ✗ $name — no SKILL.md found in: $src"
      failed=$((failed + 1))
    fi
  else
    echo "  ✗ $name — directory not found: $src"
    failed=$((failed + 1))
  fi
}

echo "=== Installing Claude Code skills ==="
echo "    Target: $SKILLS_DIR"
echo ""

# ─────────────────────────────────────────────
# 1. mattpocock/skills (5 skills) — dev workflow
#    Structure: skills/{engineering,productivity}/<name>/SKILL.md
# ─────────────────────────────────────────────
echo "▸ [1/5] mattpocock/skills — dev workflow"
git clone --depth 1 --quiet https://github.com/mattpocock/skills "$TMP/mattpocock" 2>/dev/null || {
  echo "  ⚠ clone failed"; true
}

install_skill "caveman"    "$TMP/mattpocock/skills/productivity/caveman"
install_skill "tdd"        "$TMP/mattpocock/skills/engineering/tdd"
install_skill "diagnose"   "$TMP/mattpocock/skills/engineering/diagnose"
install_skill "to-issues"  "$TMP/mattpocock/skills/engineering/to-issues"
install_skill "handoff"    "$TMP/mattpocock/skills/productivity/handoff"
echo ""

# ─────────────────────────────────────────────
# 2. akin-ozer/cc-devops-skills (4 skills) — Docker + GH Actions
#    Structure: devops-skills-plugin/skills/<name>/SKILL.md
# ─────────────────────────────────────────────
echo "▸ [2/5] akin-ozer/cc-devops-skills — Docker & GH Actions"
git clone --depth 1 --quiet https://github.com/akin-ozer/cc-devops-skills "$TMP/cc-devops" 2>/dev/null || {
  echo "  ⚠ clone failed"; true
}

DEVOPS_BASE="$TMP/cc-devops/devops-skills-plugin/skills"
install_skill "dockerfile-generator"      "$DEVOPS_BASE/dockerfile-generator"
install_skill "dockerfile-validator"      "$DEVOPS_BASE/dockerfile-validator"
install_skill "github-actions-generator"  "$DEVOPS_BASE/github-actions-generator"
install_skill "github-actions-validator"  "$DEVOPS_BASE/github-actions-validator"
echo ""

# ─────────────────────────────────────────────
# 3. NeoLabHQ/context-engineering-kit (1 skill) — PR review
#    Structure: plugins/review/skills/review-pr/SKILL.md
# ─────────────────────────────────────────────
echo "▸ [3/5] NeoLabHQ/context-engineering-kit — code review"
git clone --depth 1 --quiet https://github.com/NeoLabHQ/context-engineering-kit "$TMP/neolab" 2>/dev/null || {
  echo "  ⚠ clone failed"; true
}

install_skill "review-pr" "$TMP/neolab/plugins/review/skills/review-pr"
echo ""

# ─────────────────────────────────────────────
# 4. secondsky/claude-skills (3 skills) — React + Tailwind frontend
#    Structure: plugins/<name>/skills/<name>/SKILL.md
# ─────────────────────────────────────────────
echo "▸ [4/5] secondsky/claude-skills — React & Tailwind frontend"
git clone --depth 1 --quiet https://github.com/secondsky/claude-skills "$TMP/secondsky" 2>/dev/null || {
  echo "  ⚠ clone failed"; true
}

install_skill "react-best-practices"       "$TMP/secondsky/plugins/react-best-practices/skills/react-best-practices"
install_skill "react-composition-patterns"  "$TMP/secondsky/plugins/react-composition-patterns/skills/react-composition-patterns"
install_skill "tailwind-v4-shadcn"          "$TMP/secondsky/plugins/tailwind-v4-shadcn/skills/tailwind-v4-shadcn"
echo ""

# ─────────────────────────────────────────────
# 5. trailofbits/skills (1 skill) — modern Python
#    Structure: plugins/modern-python/skills/modern-python/SKILL.md
# ─────────────────────────────────────────────
echo "▸ [5/5] trailofbits/skills — modern Python"
git clone --depth 1 --quiet https://github.com/trailofbits/skills "$TMP/trailofbits" 2>/dev/null || {
  echo "  ⚠ clone failed"; true
}

install_skill "modern-python" "$TMP/trailofbits/plugins/modern-python/skills/modern-python"
echo ""

# ─────────────────────────────────────────────
# Custom skills — NOT installed here
#   This repo's own skills (event-driven-patterns, postgres-ops, steel-browser,
#   finish, prod-debug, coolify-debug, proxmox-debug) are committed directly
#   under .claude/skills/ and are already present. This script only fetches
#   third-party skills.
# ─────────────────────────────────────────────

# ─────────────────────────────────────────────
# Cleanup
# ─────────────────────────────────────────────
rm -rf "$TMP"

echo "=== Done ==="
echo ""
echo "  Installed: $installed skills"
echo "  Failed:    $failed skills"
echo "  Location:  $SKILLS_DIR/"
echo ""
echo "  Skills by category:"
echo ""
echo "  TOKEN SAVERS:"
echo "    caveman                  — compressed output (~75% fewer tokens)"
echo ""
echo "  DEV WORKFLOW:"
echo "    tdd                      — red-green-refactor loop"
echo "    diagnose                 — structured debugging"
echo "    to-issues                — plan → GitHub Issues"
echo "    handoff                  — agent session transfer"
echo ""
echo "  FRONTEND (React 19 + Tailwind 4):"
echo "    react-best-practices     — React patterns & best practices"
echo "    react-composition-patterns — component composition & reuse"
echo "    tailwind-v4-shadcn       — Tailwind v4 + Vite + React setup"
echo ""
echo "  BACKEND (Python 3.12):"
echo "    modern-python            — uv, ruff, pytest, modern tooling"
echo ""
echo "  DEVOPS:"
echo "    dockerfile-*             — generate & validate Dockerfiles"
echo "    github-actions-*         — generate & validate GH Actions"
echo ""
echo "  CODE QUALITY:"
echo "    review-pr                — multi-agent PR review"
echo ""
echo "  CUSTOM (committed in this repo, not installed here):"
echo "    event-driven-patterns, postgres-ops, steel-browser, finish,"
echo "    prod-debug, coolify-debug, proxmox-debug"
echo ""
echo "  To verify: ls \$SKILLS_DIR/"
