# Acceptance rubric

A **living** list of rules the final-acceptance reviewer checks. Every rule is
a rejection that already happened (or one we decided never to repeat), numbered
so a verdict can cite it.

## Format

```
N. rule — why — example
```

- Numbers are permanent. Never renumber; retire a rule by marking it `(retired)`.
- One rule, one check. If a rule needs "and", split it.
- Add the example that would have caught it.

## Process rule

**Every human complaint about the product becomes a numbered rule in the same
session it is raised.** Fix the instance, then add the rule, so the reviewer
catches the class of defect next time.

## Rules

1. A primary action must show its result where the user is looking — the user should not have to scroll, switch tabs or reload to learn that it worked — example: a "Save" button that updates a list two screens below leaves the user unsure anything happened.
2. A control must look like what it does — navigation reads as a link, an action reads as a button; one filled primary action per view — example: a link-styled control that silently deletes data.
3. Every state is designed — empty, loading, error and partial states say what happened and what to do next — example: an empty table with only column headers.
4. <next rule — why — example>

## Retired

(none)
