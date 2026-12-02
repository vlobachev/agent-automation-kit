# Weekly progress review

Scorecard for movement toward the north star in `AGENTS.md`. Aggregates only:
never personal data, account identifiers or secret values. Thresholds are
starting defaults for the human owner to revise.

## North-star metrics

Window: the last 7 days. An empty denominator is `n/a`, never 0%.
A denominator under 10 is reported with its count, not as a trend.

| Metric | Exact source | Green | Amber | Red |
|---|---|---|---|---|
| `<metric>` | `<query or command>` | `<green>` | `<amber>` | `<red>` |
| `<metric>` | `<query or command>` | `<green>` | `<amber>` | `<red>` |
| `<metric>` | `<query or command>` | `<green>` | `<amber>` | `<red>` |

## Launch gates

Binary: open or closed, with linked evidence. Healthy production alone does not close a gate.

| Gate | Source | Closed when |
|---|---|---|
| `<gate>` | `<tracker item or manual check>` | `<observable condition>` |

Status: GREEN closed; AMBER in progress with a dated next step; RED open and unowned or blocked on the human.

## Delivery

Definitions in [delivery-metrics](delivery-metrics.md).

| Measure | Source | Green | Amber | Red |
|---|---|---|---|---|
| Issues closed / opened | `gh issue list --state closed --search "closed:>=DATE" --limit 1000` and `created:>=DATE` | closed >= opened | opened up to 1.5x closed | opened > 1.5x closed |
| PRs merged | `gh pr list --state merged --search "merged:>=DATE" --limit 1000` | >= 1 | n/a | 0 |
| CI health | `gh run list --workflow <ci-workflow> --branch <default-branch> --limit 30` | >= 95% pass | 80-94% | < 80% |

Closed and merged are separate facts: a merged PR is not a closed task.

## Risks

Written by the reviewer each week. Each risk names its evidence and an owner.

## Decisions needed from the human

Only choices the agents cannot make and that block a gate or metric. Each item
states the default the agents take if no answer arrives.

- `<decision>`. Default if unanswered: `<default>`.

## Next week's top 3

Exactly three, ordered by the north star: first anything that clears a launch gate,
then anything that moves the north-star metric, then delivery health. Each is a
tracker link plus one sentence on the metric it should move.
