# Check 5. Data storage choice and modeling

Pick the store from the **access patterns and guarantees**, not from
preference. The review question: **does the chosen store and model serve
this workload's reads, writes, consistency, and latency at the expected
volume?**

## Questions to answer from the repo

- **Which store, and for what?** Relational (Postgres, MySQL, SQL Server,
  SQLite), document (MongoDB, Cosmos DB, Firestore), key-value (DynamoDB,
  Redis), wide-column (Cassandra), search (Elasticsearch, OpenSearch),
  time-series, object storage, a graph DB, or plain files.
- **Read-heavy or write-heavy?** The ratio and the peak write rate, if
  stated. Read-heavy suggests indexes, read replicas, and caching (check
  4). Write-heavy suggests append-friendly models, batching, partitioning,
  and watching index count and write amplification.
- **What are the queries?** Lookups by key, range scans, ad-hoc filters,
  joins, aggregations, full-text search. A NoSQL store is chosen for known
  key access patterns; ad-hoc queries and joins usually favor SQL.
- **How latency-sensitive is each path?** User-facing p99, or a batch job.
  Where is the store relative to the caller (same region, same AZ)?
- **What consistency does the workload need?** Transactions across rows
  or entities, uniqueness constraints, read-after-write, or eventual
  consistency. What does the store give under the configured settings
  (DynamoDB eventually consistent reads by default; read replicas lag)?
  Confirm from config.
- **How will data grow, and how long is it kept?** Retention, archival,
  and partitioning or sharding keys.

## Failure patterns

- **Store doesn't fit the access pattern:** a document or key-value store
  for a workload that needs ad-hoc filters, joins, or multi-entity
  transactions (now done in application code, non-atomically). Or a
  relational table used as a high-volume queue or time-series append log
  without the indexing and partitioning that needs.
- **A guarantee assumed but not provided:** uniqueness enforced by
  check-then-insert in code instead of a unique constraint or conditional
  write; read-after-write assumed on an async replica or an eventually
  consistent read; ordering assumed on a store that doesn't keep it.
- **Reads routed to replicas** for a flow that writes then immediately
  reads (replication lag shows the old value).
- **Partition or shard key mismatch:** queries that must scan every
  partition, or a key that concentrates writes (a hot partition, check 3).
- **Missing index** for a new query on a table that is large or will grow
  large, on a latency-sensitive path. Report it only with the query, the
  table's growth, and the path's driver.
- **Unbounded growth:** no TTL, retention, or archival for logs, events,
  or sessions that accumulate per user or per request.
- **Schema migrations unsafe on a live table:** a lock-taking `ALTER` on a
  large table, a backfill in one transaction, or a column dropped while
  the old version still reads it (check 8 covers versions; flag the
  locking and backfill here).
- **SQLite or local files in a multi-instance or networked setting:**
  SQLite on network file systems or shared between containers; file
  stores without locking.
- **Polyglot sprawl:** a new store type added for one feature an existing
  store already serves. Report as a tradeoff (ops cost, consistency
  between stores), linking check 6 if data spans both.
- **Large blobs in the database** that belong in object storage, or the
  reverse for data that needs querying.

## Stock scenarios to walk

Data grows 100×; peak write rate doubles; a read replica lags 5 s; two
requests insert the same unique thing at once; the migration runs on the
production-size table while traffic continues.

## Evidence to cite

DB engine and version in IaC or compose, connection and read-replica
routing in client setup, models and migrations, indexes and constraints,
queries in the diff, ADRs on the store choice.
