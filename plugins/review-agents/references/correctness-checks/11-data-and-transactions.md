# Check 11. Data, DB, and transactions

Performance issues (N+1 queries, missing indexes, full scans) are **not**
correctness findings here unless they cause a timeout on realistic data.

- **Missing transaction:** several related writes that must succeed or fail
  together run outside one transaction. Order row and order items inserted
  separately; a failure between them leaves an order with no items.
- **Lost update / read-then-write:** a value read, changed in application
  code, and written back without a row lock (`SELECT … FOR UPDATE`), an
  atomic update (`UPDATE … SET n = n - 1 WHERE n > 0`), or an optimistic
  version check. Two concurrent requests overwrite each other. Also a PUT or
  PATCH with no version or ETag check when concurrent edits are expected.
- **Isolation assumptions:** code assumes serializable behavior under the
  database's actual default (usually READ COMMITTED): a uniqueness check
  done in code instead of with a unique constraint; a count read and then
  relied on.
- **Side effects inside a transaction that may roll back:** an email, HTTP
  call, queue message, or file write sent before the commit. The transaction
  rolls back; the email already went out. Use an outbox or after-commit
  hook.
- **Non-idempotent consumers:** a queue consumer, webhook handler, or retry
  path that processes a duplicate delivery twice under at-least-once
  delivery. Needs a dedupe key or an idempotent write.
- **Pagination without a stable order:** `LIMIT/OFFSET` without a
  deterministic `ORDER BY` (with a unique tiebreaker) skips or duplicates
  rows; offset pagination over a table being written to shifts pages.
- **SQL NULL semantics:** `col != 'x'` excludes rows where `col` is NULL;
  `NOT IN (subquery)` returns nothing if the subquery yields a NULL;
  `COUNT(col)` skips NULLs; `= NULL` is never true.
- **ORM surprises:** lazy loading after the session closes; a bulk `update()`
  or `delete()` that skips model hooks, validation, or `updated_at`; a query
  built but never executed; `get_or_create` races without a unique
  constraint.
- **Schema and migration changes:** a non-null column added without a
  default to a table with rows; a rename or drop that breaks code still
  running during a rolling deploy; a backfill that runs before the code that
  writes the new column; a data migration that isn't safe to re-run.
- **Wrong scope of a write:** an `UPDATE` or `DELETE` whose `WHERE` clause is
  missing a condition (tenant, user, status), so it touches more rows than
  intended.
- **Caching:** a cache not invalidated on every write path to its source;
  invalidation before the write commits (a reader refills the cache with
  the old value).
