# Delivery metrics (DORA and flow)

Goal: see how fast a claimed task becomes code running in production, and which
stage costs the time. All data comes from the tracker, `gh` and CI timestamps.

## Definitions

Flow: task claim, first commit, PR open, CI, merge, release, verified deploy.

| Metric | Start | End | Source via `gh` |
|---|---|---|---|
| Lead time for changes | first commit date in the PR | first successful release run at or after merge | `gh api repos/<owner>/<repo>/pulls/<n>/commits`, `gh run list --workflow <release>` |
| Claim-to-merge | earliest `[claim]` comment on the linked issue | PR `mergedAt` | `gh api repos/<owner>/<repo>/issues/<n>/comments` |
| Deploy frequency | n/a | successful release runs per day | `gh run list --workflow <release> --json conclusion,createdAt` |
| Change failure rate | n/a | failed release runs / decided release runs, plus revert or hotfix PRs | `gh run list`, PR titles |
| Time to restore | first failed release of a streak | next successful release (open streak: now) | `gh run list` |
| CI queue vs run | job `created_at` to `started_at` (queue); `started_at` to `completed_at` (run) | per job | `gh api repos/<owner>/<repo>/actions/runs/<id>/jobs` |
| Conflict rework | count of "merge default branch into" commits per PR | n/a | PR commits |
| Flaky rate | (workflow, sha) pairs with a failure that later passed with no new commit / pairs with any failure | n/a | `gh run list` |
| WIP | open PRs now | n/a | `gh pr list --state open --limit 200` |

Limits: attribute deploys by time (first green release after merge), not ancestry;
exclude bot PRs; always pass `--limit` so truncation cannot skew a count.

## Decision thresholds

Starting values; the human owner revises them.

| Signal | Threshold | Action |
|---|---|---|
| Open restore time | > 1 h | Release incident beats new merges |
| Merged but not deployed | > 5 | Freeze merges until the release is green |
| Change failure rate (14d) | > 15% | Add a pre-merge deploy smoke or staging verify |
| CI queue vs run per job | queue > run | Add runners or shard that job |
| Slowest required job run | > `<CI budget>` | Shard tests or reuse verification |
| PRs with default-branch merges | > 20% | Merge queue or serialize per area; smaller PRs |
| CI runs per PR (p85) | > 3 | Find the failing job; fix the flake or add a local pre-check |
| Flaky share of failures | > 10% | Quarantine and file a task per flaky test |
| WIP open PRs | > 2x merges per day | Stop starting; finish open PRs |
| Lead time (p85) | > 24 h | Find which stage owns the tail |
