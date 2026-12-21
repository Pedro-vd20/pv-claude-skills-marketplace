# Check 7. Reliability and failure modes

From the reliability pillars of the AWS and Azure Well-Architected
frameworks: design for failure, recover automatically, limit the blast
radius. The review question: **when the new dependency or component
fails, how much of the system goes down with it, and does it recover on
its own?**

## Questions to answer from the repo

- **What new dependency sits on the request path?** If it is down, does
  the feature fail, does the whole request fail, or does the system
  degrade gracefully?
- **Is there a new single point of failure?** One instance, one AZ, one
  leader, one queue with no redundancy, where availability is a driver.
- **How does it recover?** Health checks that reflect real readiness,
  restart policies, retries with backoff, DLQs, and resumable jobs.
- **How is overload handled?** Backpressure, bounded queues, load
  shedding, rate limits, and bulkheads, so one slow consumer or tenant
  doesn't take everything down.
- **Does data that must survive have a durable home?** Backups,
  point-in-time recovery, and replication for new stateful resources,
  plus a restore path if the drivers need one.

## Failure patterns

- **A cascading failure path:** a non-critical dependency (recommendations,
  analytics, a feature flag service) called synchronously on the critical
  path with no timeout or fallback. When it is slow, it ties up all
  workers.
- **Retry storm:** clients, SDKs, and services all retrying a struggling
  dependency, with no backoff, jitter, or circuit breaker, which keeps it
  down.
- **Health checks that lie:** a liveness probe that calls the DB (so a DB
  blip restarts every pod at once), or a readiness probe that returns OK
  before caches warm or migrations finish.
- **Unbounded in-memory queues or buffers** between producer and consumer,
  so a slow consumer grows memory until OOM instead of pushing back.
- **No dead-letter path** for failed async work, so failures are lost or
  block the queue (check 6).
- **New stateful resource without backup or redundancy:** a database,
  volume, or bucket defined in IaC with backups disabled, a single AZ, or
  `deletion_protection = false`, holding data the drivers say must
  survive.
- **Graceful shutdown missing:** a worker that drops in-flight jobs on
  SIGTERM (Kubernetes sends it on every deploy), no
  `terminationGracePeriodSeconds` long enough for the longest job, or a
  job that can't resume.
- **All replicas share a failure domain:** same node, same AZ, or a
  `PodDisruptionBudget` missing, so node maintenance takes all of them.
- **Background job failure is silent:** a cron or worker fails and nothing
  notices or retries (link to check 8 for alerting).

## Stock scenarios to walk

The new dependency is down for 5 minutes; it is slow rather than down;
one AZ fails; a pod is evicted mid-job; traffic doubles while a
dependency is degraded; the new datastore is deleted or corrupted.

## Evidence to cite

Client timeout and retry settings, fallback code, probes in manifests,
`terminationGracePeriodSeconds`, signal handlers, PDBs, IaC backup and
replication settings (`backup_retention_period`, `multi_az`, versioning),
queue DLQ config.
