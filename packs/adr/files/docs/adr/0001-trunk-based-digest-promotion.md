---
id: 0001
title: Trunk-based development with digest promotion
status: accepted
date: 2026-01-01
proposed_by: architect@1.0.0 · top-tier · example-skills
approved_by: human owner
gates: critic pass yes (example); acceptance read yes (example)
links: example-app tracker item
---

# 0001: Trunk-based development with digest promotion

Example record showing the shape. Replace the content with your own decision.

## Context

- Two long-lived branches (integration and release) caused back-merges and conflict rework.
- Rebuilding per environment means prod runs an artifact nobody tested.
- Full-suite CI on every PR gave slow feedback.

## Decision

One long-lived branch, `main`. Build once, promote the same artifact by digest.

- **PR tier:** fast, affected tests plus smoke. Full suite on `main`, nightly, and at promotion.
- **Main to dev:** every merge builds one image and pins its digest in the dev environment.
- **Dev to prod:** promotion copies that exact digest to prod after the full gate and a soak on dev.
  The promotion is a reviewable change; merging it is the release.
- **Separate per environment:** secrets, databases and accounts. Dev never reads prod credentials.
- **Schema changes are expand/contract:** additive in release N, destructive only in N+1 after prod runs N.
- **No relaxed network rules on dev.** Same egress and safety gates as prod.
- **Rollback:** promote the previous digest, only when no schema change separates the two; otherwise roll forward.

## Alternatives

- **Long-lived integration and release branches:** back-merges, a second branch to keep alive; more rework.
- **Main is prod, full suite per PR:** safe but slow feedback.
- **Rebuild per environment:** prod runs an untested artifact.
- **Preview environment per PR:** too costly at this scale; revisit later.

## Consequences

- "Is it live" means the digest running in prod, not branch ancestry.
- A regression only the full suite sees is caught at `main` or promotion, not at the PR.
- Release cadence becomes an explicit human decision.
- Measure: lead time, CI runs per PR, rework share, change failure rate, time to restore.

## Kill criteria

- Change failure rate stays above target for four weeks after rollout.
- Rework share does not drop versus the pre-change baseline.
- Dev soak stops catching defects that prod then shows.
