---
name: report-story
description: Write any report, analysis summary or investigation result as one clear story with only the most important numbers, not a data dump. Use for reports, post-mortems, metrics reviews, cost or capacity analyses, ticket reports and chat summaries, especially for readers who skim.
---

# Report as a story

People skim. Write so that reading only the first line and the bold text gives
the whole story.

## Shape

1. **One-line verdict first.** The answer in plain words ("4 servers hold up fine; 3 is possible but tight").
2. **Storyline in 3-5 short beats**, in order of cause and effect:
   - what changed and why
   - what we feared
   - what actually happened (the 3-5 numbers that matter, each with its everyday meaning)
   - what is odd or unresolved
   - what decision is needed now
3. **Only the numbers that carry the story.** One number per point, compared with "before". Rank by importance; cut the rest.
4. **At most one tiny table** (before / after, up to 4 rows). No percentile lists, no per-day dumps.
5. **Details last**, in a section called just "Details", or in a separate file.
6. **Close with the ask**: the one decision or action, plus a recommendation.

## Style

- Plain words first; the technical term once, in brackets after.
- Short sentences, bullets over paragraphs, **bold** only the key point, a few signpost marks at most.
- Say what was not checked in one line, not a methods essay.
- Chat tools that render no tables: one bullet per row.
- Every ticket and PR mention is a full clickable link.

## Never in the report itself

The reader must not see the method. No headings like "the story in 5 steps",
numbered step labels or mention of this skill. The story is the structure; it
is not announced.

## Check before sending

Could someone read only the first line and the bold text and get the whole
story? If not, cut.
