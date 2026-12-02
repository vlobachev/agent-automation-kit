# Decision records

Every architecture, product or process idea that is hard to reverse gets a
record here before its spec or code. Specs and PRs link it.

- Files are `NNNN-<slug>.md`, numbered in order.
- **Never delete a record.** Mark it `rejected` or `superseded` and link the successor.
- A proposal by a mid-tier agent is re-proposed by a top-tier agent or the human before acceptance.

## Template

```
---
id: NNNN
title:
status: proposed | accepted | rejected | superseded
date: YYYY-MM-DD
proposed_by: <agent>@<version> · <model> · <skills>
approved_by: <role or person>
gates: critic pass yes/no + link; acceptance read yes/no + link
links: tracker items, PRs, incidents
---
```

Body: Context, Decision, Alternatives, Consequences, Kill criteria.

- **Kill criteria:** the measurable condition under which this decision is revisited.

## Index

- [0001 Trunk-based development with digest promotion](0001-trunk-based-digest-promotion.md)
