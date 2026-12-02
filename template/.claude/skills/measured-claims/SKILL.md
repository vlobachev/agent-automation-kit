---
name: measured-claims
description: Discipline for numbers you produce yourself — measuring live systems, checking reproducibility, and reporting figures you can defend. Use when a deliverable rests on counts, rates or percentages you generated (scans, benchmarks, log aggregations, scraped populations) rather than on a cited source.
---

# Measured claims

A number you generated is a claim you will be asked to defend. The usual
failure is not arithmetic; it is measuring something other than what you
think you measured.

## Before reporting any figure

1. **Measure twice, at different times.** Report the figure only if it survives. If it moves, say by how much. Reproducibility is part of the result.
2. **Look for the degenerate case.** Near-zero results usually mean the measurement failed: a login wall or error page instead of the real response, an empty query, a filter that matched nothing. Treat "suspiciously clean" as "probably blocked" until shown otherwise.
3. **Keep a fingerprint per unit.** A title, byte count, row count or duration beside each measurement exposes the failures later. Without it, bad rows hide inside the mean.
4. **Separate population claims from per-unit claims.** Noise cancels in aggregate and not for one row. "8% of a 500-row sample failed validation" can be solid while "row 117 failed validation" is not.
5. **Name what the instrument cannot see.** A latency probe of one endpoint says nothing about other endpoints; a p95 from a quiet hour says nothing about peak load. State the blind spot next to the number.

## When reporting

- Give the denominator and the losses: attempted, succeeded, errored, excluded.
- Prefer a median plus a range over a mean alone when the distribution has a long tail.
- Say when a figure came from the vendor of the tool being used; it is the most favourable number available, not a neutral one.
- If a figure changed after a rerun, correct it plainly. A silently updated number destroys trust in every other number in the report.

## Long-running measurement jobs

- Write results incrementally, one line per unit, so a crash keeps the work and a rerun resumes.
- Give every in-process call its own deadline; a job without timeouts eventually hangs on one pathological unit and looks identical to "still working".
- Judge progress from artifacts (line count and file modification time), never from a viewer or dashboard.
- Clean up what the job allocated (connections, pages, temp files) on termination, not only on the happy path.
