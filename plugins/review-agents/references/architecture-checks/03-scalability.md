# Check 3. Scalability and capacity

The question is not "is this scalable?" in general. It is "**does this
change still work at the number of users and replicas this system must
serve?**" Use the stated scale, or the scale implied by config (HPA max,
`max_size`). If neither exists, the scale finding is conditional, and the
expected scale becomes an open decision.

## Questions to answer from the repo

- **How many users, requests, and records?** Stated targets, an HPA or
  ASG max, or a data-volume hint (a backfill over "all orders").
- **Is the changed component stateless?** Can any instance serve any
  request? If not, what pins requests (sticky sessions), and what happens
  when that instance goes away?
- **How does it scale?** Horizontally by replicas (autoscaling on what
  metric), vertically by instance size, by function concurrency, by
  partitions or consumers, or not at all (a single scheduler, a desktop
  app).
- **What is the shared bottleneck?** The DB, its connection limit, a single
  queue partition, a lock, a third-party rate limit, a single leader.
- **How does the cost per request grow** with data size or users: O(1),
  O(n) scan, O(n²), or an unbounded fan-out?

## Failure patterns

- **State in process memory in a horizontally scaled service:** sessions,
  rate-limit counters, WebSocket subscriber lists, job progress, "seen"
  sets, local locks. Each replica sees only its own copy. With N replicas,
  a per-process rate limit allows N× the limit.
- **Connection math:** pool size × workers per pod × max replicas (plus
  serverless concurrency) exceeds the DB's `max_connections` or the
  proxy's limit. Compute it from cited numbers, and report the arithmetic.
- **Autoscaling that can't help:** scaling on CPU when the bottleneck is
  the DB or I/O wait; scaling consumers past the number of partitions;
  scaling a component that holds a global lock.
- **Unbounded work per request:** a load-everything query, an unpaginated
  endpoint, a fan-out to every user, or an in-memory sort of a whole table
  that grows with users or data.
- **A singleton that becomes a ceiling:** one scheduler or leader process
  doing work that grows with users, or a single Redis instance holding all
  state with no plan for when it fills.
- **Hot keys and partitions:** a partition key or cache key that all
  traffic shares (a global counter, a `tenant_id` where one tenant
  dominates, a timestamp-prefixed key).
- **No resource limits or requests** on a new container, so one pod can
  starve its node, or autoscaling has no signal.
- **Over-scaling for the drivers:** Kubernetes, sharding, or a cluster for
  a single-user desktop tool or an internal app with 20 users. Report it
  only as a tradeoff, and only if it costs something real (ops burden,
  money).

## Stock scenarios to walk

Replicas go from 1 to the configured max; traffic bursts to 10× normal; a
replica is killed mid-request; data grows 100× (for queries and
in-memory work); a large tenant arrives.

## Evidence to cite

`replicas`, HPA `minReplicas`/`maxReplicas`/metrics, gunicorn/uvicorn
worker counts, pool sizes in DB client setup, DB `max_connections` (RDS
parameter group or instance class), queue partition counts, resource
`requests`/`limits`.
