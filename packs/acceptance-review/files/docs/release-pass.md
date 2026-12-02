# Release pass

One batched pass before a release, instead of heavy review on every PR.
Authority to release stays with the human owner; see `docs/agent-modes.md`.

## Checklist

1. **Reviewer on risky diffs.** Run `reviewer` only on the diffs that touch core logic, security, data, permissions or migrations. Fix blockers.
2. **One QA sweep of dev.** Run `qa` once against the deployed release candidate on dev. Fix regressions it reports, then redeploy to dev.
3. **Acceptance review.** Run `acceptance-reviewer` on dev. It operates the product and returns `SHIP` or `FIX FIRST`.
4. **Loop on FIX FIRST.** Fix every blocker, redeploy to dev, re-run only what the fix could affect. Turn each new class of defect into a numbered rule in `docs/acceptance-rubric.md` in the same session.
5. **SHIP before release.** Release only after a `SHIP` verdict on the exact candidate that will be promoted. A changed candidate needs a fresh verdict.
6. **Close out.** Check that each shipped item is closed in the tracker, or name the single blocker keeping it open.

## Not in the pass

- Per-PR acceptance review: it is slow and expensive; the pass exists to batch it.
- Tiny changes (docs, copy fixes, config with no user-visible effect): ship through the normal PR gates.
