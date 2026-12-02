---
name: postgres-ops
description: >
  Safe-DDL and performance guide for PostgreSQL. Use when adding indexes,
  writing migrations, optimising slow queries with EXPLAIN, designing JSONB
  columns, or creating functions and materialized views on a live database.
---

# Postgres Operations

Examples use Alembic-style Python and plain SQL against an `orders` table; the rules apply to any migration tool.
Migrations live in `<MIGRATIONS_DIR>`.

## 0. Ground rules

- Treat every migration as if it runs on production tomorrow; dev databases can be rebuilt, production cannot.
- Migration order: before opening a PR, fetch the base branch and confirm the current head revision (`<MIGRATION_TOOL> heads`); never pick the next number from a stale directory listing.
- A CI step that fails when more than one migration head exists catches parallel branches; fix by rebasing, not by skipping the check.
- Use `JSONB`, never `JSON`, for evolving payloads. In SQLAlchemy `sa.JSON()` compiles to `JSON`; import `postgresql.JSONB` explicitly.

## 1. Index decisions

Check before adding:

```sql
-- Duplicate indexes
SELECT indrelid::regclass AS tbl, array_agg(indexrelid::regclass) AS dupes
FROM pg_index GROUP BY indrelid, indkey, indclass, indexprs, indpred
HAVING count(*) > 1;

-- Unused or rarely used indexes
SELECT relname, indexrelname, idx_scan, pg_size_pretty(pg_relation_size(indexrelid))
FROM pg_stat_user_indexes WHERE schemaname = 'public' ORDER BY idx_scan ASC;
```

| Index | Use for |
|-------|---------|
| B-tree | Equality and range on scalars; multi-column by leftmost prefix |
| Partial (`WHERE ...`) | A hot subset, e.g. `WHERE status = 'pending'` |
| Covering (`INCLUDE`) | Index-only scans with a small, stable select list |
| GIN `jsonb_path_ops` | JSONB containment (`@>`); smaller and faster |
| GIN `jsonb_ops` | Only if you need key-existence (`?`, `?|`, `?&`) |
| Expression | `(lower(email))`, `((data->>'kind'))`; must match the query exactly |

- `(a, b)` serves `WHERE a = ?` and `WHERE a = ? AND b = ?`, not `WHERE b = ?` alone.
- Skip the index on tables under ~10k rows with more writes than reads.
- Drop an index only after `idx_scan = 0` over a long window; use `DROP INDEX CONCURRENTLY`.

## 2. Online migrations

Migration tools usually wrap each revision in a transaction, which breaks `CREATE INDEX CONCURRENTLY`. In Alembic:

```python
def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_orders_pending", "orders", ["created_at"],
            postgresql_concurrently=True,
            postgresql_where=sa.text("status = 'pending'"),
            if_not_exists=True,
        )
```

Put one operation per autocommit revision.

| Operation | Safe? | Notes |
|-----------|-------|-------|
| `ADD COLUMN` nullable | Yes | Metadata only |
| `ADD COLUMN ... DEFAULT <constant>` | Yes (PG11+) | No rewrite |
| `ADD COLUMN ... DEFAULT random()` | No | Volatile default rewrites the table |
| `SET NOT NULL` on a big table | No | Full scan under exclusive lock; use the CHECK route below |
| `ALTER COLUMN TYPE` | Usually no | Rewrites; add new column, backfill, swap |
| `CREATE INDEX` | No | Blocks writes; use `CONCURRENTLY` |
| `DROP INDEX` | Brief lock | Use `CONCURRENTLY` |

Set a lock timeout on DDL touching hot tables so a blocked DDL fails instead of queueing all other queries behind it:

```python
op.execute("SET lock_timeout = '3s'")
op.execute("ALTER TABLE orders ADD COLUMN priority smallint")
```

### NOT NULL the safe way

1. `ADD COLUMN priority int` (nullable).
2. Backfill in batches, each its own transaction:
   ```sql
   WITH batch AS (SELECT ctid FROM orders WHERE priority IS NULL LIMIT 5000)
   UPDATE orders o SET priority = 0 FROM batch WHERE o.ctid = batch.ctid;
   ```
3. `ADD CONSTRAINT priority_nn CHECK (priority IS NOT NULL) NOT VALID`.
4. `VALIDATE CONSTRAINT priority_nn` (no exclusive lock).
5. Optionally `SET NOT NULL` afterwards (cheap on PG12+ once validated).

### Expand-contract

- Expand first: additive, nullable or constant-default changes that old code tolerates.
- Deploy and verify the code that uses the new shape.
- Contract later in a separate migration: drop the old column or table only when nothing reads it.
- Never add the new shape and remove the old one in the same revision; that makes a code rollback fail against the changed schema.

## 3. Reading EXPLAIN

Use `EXPLAIN (ANALYZE, BUFFERS)`, not bare `EXPLAIN`.

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT * FROM orders WHERE customer_id = 42 AND created_at > now() - interval '1 day';
```

Read in this order:
1. `rows=` estimate vs `actual rows=`: more than 10x off means stale or correlated statistics; run `ANALYZE` or `CREATE STATISTICS`.
2. `loops=` on inner nodes: per-loop cost times loops.
3. `Seq Scan` over 100k+ rows with a selective filter: missing or unusable index.
4. `Sort Method: external merge Disk`: raise `work_mem` or supply sorted input via an index.
5. `Rows Removed by Filter` very large: predicate not in the index; consider a partial or expression index.
6. `Buffers: shared read` dominating `hit`: cold cache; `hit` dominating but slow means CPU, sort or join cost.

## 4. Functions and views

| Volatility | Meaning |
|------------|---------|
| `IMMUTABLE` | Same input, same output, no table reads; required for index expressions and generated columns |
| `STABLE` | Constant within a statement; may read tables |
| `VOLATILE` | Default; anything goes |

Choose the strictest correct one. A function that reads a table but is labelled `IMMUTABLE` silently returns stale values.

`REFRESH MATERIALIZED VIEW CONCURRENTLY` needs a unique index on the view (plain columns, no `WHERE`). Create that index in the same migration as the view.

## 5. JSONB

- Use `jsonb_path_ops` when only `@>`, `@?`, `@@` are needed.
  ```python
  op.create_index("ix_orders_meta", "orders", [sa.text("meta jsonb_path_ops")],
                  postgresql_using="gin", postgresql_concurrently=True)
  ```
- For one hot field, prefer a generated column with a B-tree index:
  ```sql
  ALTER TABLE orders ADD COLUMN kind_g text GENERATED ALWAYS AS (meta->>'kind') STORED;
  CREATE INDEX ix_orders_kind_g ON orders (kind_g);
  ```
- Do not GIN-index large nested documents speculatively; it can reach most of the table size.
- ORM filters such as `meta['kind'].astext == ...` need a matching expression or generated-column index.

## 6. Red flags

- `CREATE INDEX` without `CONCURRENTLY` in a production migration: blocks writes.
- `SET NOT NULL` on a large table: full scan under exclusive lock.
- Volatile default on `ADD COLUMN`: full rewrite.
- `SELECT *` on JSONB-heavy tables on hot paths: pulls every payload byte.
- DDL on a hot table without `lock_timeout`: queue pile-up and brown-out.
- Matview without a unique index: concurrent refresh fails.
- `IMMUTABLE` function that queries a table: wrong cached results.
- Two migrations on one table in one PR: partial failure leaves a half-applied state; sequence them deliberately.

## 7. Escalate to design review

Partitioning, full-text search beyond `ILIKE`, vector storage, custom aggregates, logical replication or major-version upgrades, and cross-table consistency needing a transactional outbox (see `event-driven-patterns`).

## References

- PostgreSQL docs: Using EXPLAIN, Function Volatility, GIN operator classes, REFRESH MATERIALIZED VIEW.
- Use The Index, Luke: EXPLAIN in PostgreSQL.
- Squawk: lint rules for unsafe migrations.
