---
name: postgres-ops
disable-model-invocation: true
description: >
  Use when adding indexes, writing migrations, optimising queries, or designing
  schema / views / functions on Postgres in this repo. Covers safe online DDL
  (CONCURRENTLY in Alembic), index hygiene, EXPLAIN reading, JSONB indexing,
  function volatility, and matview refresh. Codifies decisions for a stack of
  Alembic + psycopg2 + Procrastinate, with JSONB-heavy tables.
---

# Postgres Operations

## When to invoke

Trigger this skill when work touches:

- `app/db/versions/*.py` — any Alembic migration
- `CREATE INDEX`, `ALTER TABLE`, `CREATE FUNCTION`, `CREATE [MATERIALIZED] VIEW`
- A query that is slow, missing an index, or returns row counts the planner mis-estimated
- Schema design for new JSONB columns (we use JSONB heavily — `events.payload`, `results.data`, etc.)
- Removing / consolidating indexes (check `pg_stat_user_indexes` first)

Skip for: SQLite-only code paths (legacy fallbacks), pure data backfills with no schema change, read-only ad-hoc queries against dev.

---

## Stack context

- Alembic migrations in `app/db/versions/NNN_*.py`, applied by `app/db/migrate.py` on every deploy.
- **Revision numbers stay sequential (`NNN_description.py`) for human scanning — but never pick `NNN` from `ls`.** In a past incident, two agents each eyeballed `ls app/db/versions/` at fork time, both landed on the same number, and both PRs merged back to back — a direct revision-id collision that broke `dev`'s migrate step. `ls` shows what existed when you forked, not what's on `dev` right now; another migration can land after your fork and before your merge.
  Right **before opening (or updating) your PR**, not at fork time:
  ```bash
  git fetch origin dev && git log origin/dev -1 -- app/db/versions/  # sanity-check nothing newer landed
  alembic heads   # against a freshly-fetched dev checkout — this is the real next down_revision
  ```
  Set `down_revision` to that head, and your file's `NNN` to head-number + 1. If someone else's migration merges between your last check and your merge, rebase: refetch, re-run `alembic heads`, bump your `down_revision` and filename number to match the new head — a normal rebase, not a special case.
  **CI backstop** (`test.yml`): a step runs `alembic heads` and fails the build if it returns more than one line. This is what actually prevents the incident from recurring — even if two agents both check heads at nearly the same instant and both pick the same next number, whichever PR's CI runs second (after the first one merges) will see two heads and fail, forcing a rebase before that PR can merge. Don't merge a PR whose CI shows this failing by disabling/skipping the check — rebase the migration.
- Drivers: `psycopg2` (sync, FastAPI), Procrastinate's `AiopgConnector` (async, worker).
- Dev DB can be rebuilt — **prod cannot**. Treat every `dev` PR as if it merges to prod tomorrow.
- JSONB is the **intended** default for evolving payloads (`events.payload`, `results.data`). ⚠️ **`sa.JSON()` compiles to `JSON`, not `JSONB`** — always import explicitly:
  ```python
  from sqlalchemy.dialects import postgresql
  sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False)
  ```
  Audit any older migrations that still use `sa.JSON()` and migrate them to JSONB. `JSON` stores text and re-parses on every read; `JSONB` is binary, indexable with GIN, and supports `@>` / `?` operators. Never mix.

---

## 1. Index decisions

**Before adding an index, run:**

```sql
-- Duplicates? Same (indrelid, indkey, indclass, indexprs, indpred) means same index.
SELECT indrelid::regclass AS table, array_agg(indexrelid::regclass) AS dupes
FROM pg_index GROUP BY indrelid, indkey, indclass, indexprs, indpred
HAVING count(*) > 1;

-- Is anything similar already there but unused?
SELECT relname, indexrelname, idx_scan, pg_size_pretty(pg_relation_size(indexrelid))
FROM pg_stat_user_indexes WHERE schemaname='public' ORDER BY idx_scan ASC;
```

**Pick the right type:**

| Index | Use for |
|-------|---------|
| B-tree (default) | Equality + range on scalar columns, leftmost-prefix multi-column |
| Partial (`WHERE …`) | "Hot" subset of rows — e.g. `WHERE delivered_push = FALSE` |
| Covering (`INCLUDE`) | Index-only scans when SELECT list is small + stable |
| GIN + `jsonb_path_ops` | JSONB containment (`@>`) — smaller + faster than default `jsonb_ops` |
| GIN + `jsonb_ops` | Only if you need key-existence (`?`, `?|`, `?&`) — costs 2-3× the size |
| Expression | `(lower(email))`, `((data->>'sector'))` — must match query exactly |

**Multi-column rule:** leftmost-prefix wins. `(a, b)` serves `WHERE a=?` and `WHERE a=? AND b=?` but **not** `WHERE b=?` alone. Order columns by selectivity-when-queried, not by alphabet.

**Don't add an index if** the table has < ~10k rows and writes outnumber reads — Postgres seq-scans tiny tables faster than index lookups, and every index taxes every INSERT.

---

## 2. Online migrations (Alembic, prod-safe)

Alembic wraps each revision in a transaction. That breaks `CREATE INDEX CONCURRENTLY` and `ALTER TYPE … ADD VALUE`. Use `autocommit_block`:

```python
def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_events_unsent",
            "events",
            ["created_at"],
            postgresql_concurrently=True,
            postgresql_where=sa.text("delivered_push = FALSE"),
            if_not_exists=True,
        )
```

**Anything before the `autocommit_block` is committed when the block opens.** Put one operation per autocommit revision — easier rollback.

**Safe vs unsafe DDL (PG11+):**

| Operation | Safe? | Notes |
|-----------|-------|-------|
| `ADD COLUMN NULL` (no default) | Safe | Metadata-only |
| `ADD COLUMN … DEFAULT <const>` | Safe (PG11+) | No rewrite for non-volatile defaults |
| `ADD COLUMN … DEFAULT random()` | **Unsafe** | Volatile default → full table rewrite |
| `ALTER COLUMN … SET NOT NULL` | **Unsafe on big tables** | Full table scan under AccessExclusive — backfill + use `CHECK (col IS NOT NULL) NOT VALID`, then `VALIDATE CONSTRAINT` |
| `DROP COLUMN` | Safe (metadata-only), but mind app code reading it |
| `ALTER COLUMN TYPE` | Usually rewrites — avoid on prod tables, prefer add-new-column + backfill + swap |
| `CREATE INDEX` (without CONCURRENTLY) | **Unsafe on prod** | Blocks writes |
| `DROP INDEX` | Brief AccessExclusive — use `DROP INDEX CONCURRENTLY` |

**Always set `lock_timeout` for DDL on big tables:**

```python
op.execute("SET lock_timeout = '3s'")
op.execute("ALTER TABLE events ADD COLUMN priority smallint")
```

### 2a. Expand-contract is a hard rule, not a preference

If your deploy platform **auto-rolls back a failed deploy** (e.g. by force-pushing a deploy pointer back to the last known-good commit and redeploying it), a rollback redeploys **old application code against whatever schema state migrations left behind** — which may be a *newer* schema than the old code expects, including a partially-applied migration if the failure happened mid-`migrate`.

This is only safe if every migration stays **expand-contract**:

1. **Expand first.** Add the new column/table/index as purely additive —
   nullable, or with a non-volatile default (see the safety table above).
   Old code must keep working unmodified against the expanded schema.
2. **Deploy and verify the code that uses the new shape** before doing
   anything destructive. Only after that code has been running successfully
   (i.e. survived at least one deploy-rollback window) is it safe to move to
   step 3.
3. **Contract last, in a separate migration/PR.** Drop the old
   column/constraint/table only once nothing still reads/writes the old
   shape. Never combine "add new shape" and "remove old shape" in the same
   revision — that pair is exactly what turns a code-rollback into a broken
   deploy, because the rolled-back old code would hit a schema it no longer
   understands.

Alembic revisions are transactional per-revision, which bounds the damage of
a crash mid-migration to "this one revision didn't finish" — it does not
protect you if a single revision itself removes something old code needs.
Expand-contract is what makes rollback safe; treat any revision that adds and
removes in the same file as a red flag.

A blocked DDL holding `AccessExclusive` queues every subsequent query behind it → cascade outage. Better to fail-and-retry than queue forever.

**NOT NULL the right way:**

1. `ADD COLUMN x int` (nullable)
2. Backfill in batches — Postgres has no `UPDATE … LIMIT`, use a CTE on `ctid` or a key-range loop, each batch its own tx:
   ```sql
   -- ctid pattern (works for any table)
   WITH batch AS (
     SELECT ctid FROM events
      WHERE priority IS NULL
      LIMIT 5000
   )
   UPDATE events e SET priority = 0
     FROM batch WHERE e.ctid = batch.ctid;
   -- or key-range: UPDATE events SET priority=0 WHERE id BETWEEN $lo AND $hi AND priority IS NULL;
   ```
3. `ADD CONSTRAINT x_not_null CHECK (x IS NOT NULL) NOT VALID`
4. `VALIDATE CONSTRAINT x_not_null` (seq-scan but no exclusive lock)
5. Optionally `SET NOT NULL` later (cheap once the validated constraint exists, PG12+)

---

## 3. Query optimisation

**Always read `EXPLAIN (ANALYZE, BUFFERS)` — not bare EXPLAIN.** Plain EXPLAIN shows planner guesses; ANALYZE shows reality; BUFFERS shows IO cost.

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT … FROM events WHERE entity_id = 'abc123' AND created_at > now() - interval '1 day';
```

**What to look at, in order:**

1. **`rows=` estimate vs `actual rows=`** — > 10× off → bad stats / correlated columns. Fix with `ANALYZE`, `CREATE STATISTICS`, or rewrite. **This is the single highest-value reading** — most weird plans come from the planner picking the wrong join order because cardinalities are wrong.
2. **`loops=`** on inner nodes. Cost = per-loop × loops. A "cheap" Nested Loop run 100k times is not cheap.
3. **`Seq Scan` on > 100k rows** with a selective filter → missing/unused index.
4. **`Sort Method: external merge Disk: …kB`** → bump `work_mem` or rewrite to avoid the sort (index that returns pre-sorted, or `LIMIT` + index).
5. **`Rows Removed by Filter: <huge>`** → predicate not pushed into index; consider partial or expression index.
6. **`Buffers: shared read=…` dominates `hit=…`** → cold cache, real IO; index helps. If `hit` dominates and it's still slow → CPU/sort/join cost.

---

## 4. Functions & views

**Volatility matters more than you think — it gates inlining, caching and use in index expressions.**

| Marker | Meaning | Use when |
|--------|---------|----------|
| `IMMUTABLE` | Same input → same output forever, no DB reads | Pure math: `round(x, 2)`, `lower(text)` |
| `STABLE` | Constant within a single statement, may read DB | `now()`, lookup helpers, anything reading rows |
| `VOLATILE` (default) | Anything goes | Writes, `random()`, `clock_timestamp()` |

Pick the **strictest** category that's correct. `IMMUTABLE` is required for use in an index expression or generated column. **But:** mislabelling a function as IMMUTABLE when it reads a table → silent wrong results that survive restarts (the value gets cached in the plan).

**Materialized views**: `REFRESH MATERIALIZED VIEW CONCURRENTLY` requires **a unique index on the matview** (covering all rows, column names only, no WHERE, no expression). Add that index in the same migration that creates the matview — otherwise prod refresh takes an AccessExclusive lock.

---

## 5. JSONB

Our `events.payload`, `results.data` etc. are JSONB. Rules:

- **Default to `jsonb_path_ops`** when only `@>`, `@?`, `@@` are used. Indexes are ~30% the size of `jsonb_ops` and faster for containment.
  ```python
  op.create_index(
      "ix_events_payload",
      "events",
      [sa.text("payload jsonb_path_ops")],
      postgresql_using="gin",
      postgresql_concurrently=True,
  )
  ```
- Use `jsonb_ops` **only** if you need key-existence operators (`?key`, `?|`, `?&`).
- For **a single hot field** that's always queried, prefer a **generated column** with a B-tree index over a full GIN:
  ```sql
  ALTER TABLE events ADD COLUMN event_type_g text
    GENERATED ALWAYS AS (payload->>'event_type') STORED;
  CREATE INDEX ix_events_event_type_g ON events(event_type_g);
  ```
  Cheaper at read time and plays nicely with leftmost-prefix multi-column indexes.
- Don't index huge nested objects "just in case" — GIN on JSONB can hit 60-80% of table size with default ops.

---

## 6. Red flags (one-liners)

- `CREATE INDEX` without `CONCURRENTLY` in a prod migration — **Why:** AccessExclusive blocks all writes for the duration; minutes of stalled inserts cascade into API 5xx.
- `ALTER TABLE … SET NOT NULL` on a multi-million-row table — **Why:** Full scan under AccessExclusive; use `CHECK … NOT VALID` then `VALIDATE`.
- `ADD COLUMN … DEFAULT random()` (or any VOLATILE) — **Why:** Defeats the PG11+ fast-default optimisation and rewrites the whole table.
- `SELECT *` from a JSONB-heavy table over SSE — **Why:** Pulls every payload byte across the wire; SELECT the columns you actually use.
- A new index on a table with < 10k rows and write-heavy workload — **Why:** Seq scan is already cheap; you're just taxing every INSERT.
- Function marked `IMMUTABLE` that does `SELECT … FROM …` — **Why:** Planner caches the result in the plan and ships wrong data.
- New matview without a unique index — **Why:** First prod `REFRESH CONCURRENTLY` will fail; the non-concurrent fallback locks readers.
- `idx_scan = 0` after 30+ days on a sizeable index — **Why:** Dead weight slowing writes; confirm with devs then `DROP INDEX CONCURRENTLY`.
- No `lock_timeout` on a DDL touching a hot table — **Why:** A long-running query holds an AccessShare lock; your DDL queues, every subsequent query queues behind your DDL, the API browns out.
- ORM `.filter(JSON.payload['x'].astext == ...)` without a matching expression / generated-column index — **Why:** Planner can't use a GIN here, falls back to seq scan.
- Two migrations touching the same table in one PR — **Why:** Each runs in its own tx; partial failure leaves you mid-state. Squash or sequence them explicitly.

---

## 7. Escalation triggers (go to `architect`)

Don't solve these in a single PR — they need a plan:

- **Partitioning** (`events` and other high-volume tables once you exceed ~100M rows or need cheap drops by time)
- **Full-text search** beyond `ILIKE '%foo%'`
- **`pgvector`** / embedding storage
- **Custom aggregates** or complex window-function rewrites that change result semantics
- **Logical replication** / blue-green schema for a major version upgrade
- **Cross-table consistency** requirements that suggest needing a transactional outbox (see `event-driven-patterns`)

---

## References

- Postgres docs — [Using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html), [Function Volatility](https://www.postgresql.org/docs/current/xfunc-volatility.html), [GIN Operator Classes](https://www.postgresql.org/docs/current/gin-builtin-opclasses.html), [REFRESH MATERIALIZED VIEW](https://www.postgresql.org/docs/current/sql-refreshmaterializedview.html)
- Use The Index, Luke — [EXPLAIN in PostgreSQL](https://use-the-index-luke.com/sql/explain-plan/postgresql/getting-an-execution-plan)
- postgres.ai (Nikolay Samokhvalov) — [Zero-downtime schema migrations: lock_timeout & retries](https://postgres.ai/blog/20210923-zero-downtime-postgres-schema-migrations-lock-timeout-and-retries), [How to find unused indexes](https://postgres.ai/docs/postgres-howtos/performance-optimization/indexing/how-to-find-unused-indexes)
- Crunchy Data — [Indexing Materialized Views](https://www.crunchydata.com/blog/indexing-materialized-views-in-postgres)
- pganalyze — [Understanding Postgres GIN Indexes](https://pganalyze.com/blog/gin-index), [EXPLAIN BUFFERS in Nested Loops](https://pganalyze.com/blog/5mins-explain-analyze-buffers-nested-loops)
- Squawk — [require-concurrent-index-creation](https://squawkhq.com/docs/require-concurrent-index-creation), [ban-concurrent-index-creation-in-transaction](https://squawkhq.com/docs/ban-concurrent-index-creation-in-transaction)
- GoCardless — [Zero-downtime Postgres migrations — the hard parts](https://gocardless.com/blog/zero-downtime-postgres-migrations-the-hard-parts/)
- PostgreSQL Wiki — [Index Maintenance](https://wiki.postgresql.org/wiki/Index_Maintenance)
- Alembic issue #277 — [CREATE INDEX CONCURRENTLY](https://github.com/sqlalchemy/alembic/issues/277)
