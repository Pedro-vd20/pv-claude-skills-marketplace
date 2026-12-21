# Check 6. Distributed consistency and coordination

As soon as one operation spans two systems (a DB and a queue, two
services, a cache and a DB, two regions), there is no shared transaction,
and every step can fail independently, be retried, or be seen in a
different order. The review question: **for each operation that spans
systems, what state is left when it fails halfway, and what happens when a
step runs twice?**

## Questions to answer from the repo

- **List every cross-system operation** in the change: write to A, then
  B. For each: what happens if the process dies between A and B? If B
  fails? If the whole operation is retried?
- **What delivery semantics does each channel have** (check 2)? With
  at-least-once delivery, every consumer must be idempotent.
- **Where is coordination needed?** Exactly one replica doing a job (cron,
  migrations, a scheduler), mutual exclusion across replicas, leader
  election, or ordering per entity.
- **What consistency does each consumer of the data need?** Strong,
  read-your-writes, monotonic, or eventual (with what bound)?
- **What happens during a network partition** between the components?
  Which side keeps working? (CAP for the partition case; PACELC for the
  normal-case latency vs. consistency tradeoff.)

## Failure patterns

- **Dual write:** commit to the DB, then publish an event or call another
  service, in two steps. A crash, deploy, or error between them loses the
  event, or the reverse order publishes an event for data that never
  committed. Fix: a transactional outbox (event row in the same
  transaction, published by a relay), change data capture, or making the
  event the source of truth.
- **Non-idempotent consumer on at-least-once delivery:** a message
  processed twice charges twice, emails twice, or double-increments.
  Fix: an idempotency key with a unique constraint, a processed-message
  table, or naturally idempotent writes (upsert, set-not-add).
- **Idempotency at the wrong level:** each HTTP call is idempotent but a
  multi-step workflow retried mid-way redoes completed steps or leaves a
  partial state. The key must cover the whole business operation.
- **Saga without compensation or idempotent steps:** a multi-service
  workflow that fails at step 3 leaves steps 1–2 done, with no
  compensating action and no record to resume from.
- **Ordering assumed, not guaranteed:** consumers that apply "updated"
  before "created", or two updates to one entity out of order, on a queue
  without per-key ordering (standard SQS, multiple Kafka partitions with
  no key, parallel consumers). Fix: per-entity partition key, version
  numbers with last-writer-wins on version, or commutative updates.
- **Every replica runs the cron.** An in-process scheduler (APScheduler,
  `setInterval`, Spring `@Scheduled`, Celery beat in every pod) in a
  multi-replica service runs the job N times. Fix: a platform cron
  (Kubernetes CronJob, EventBridge), a single scheduler deployment, or a
  DB or Redis lock with a lease.
- **Distributed lock without a lease or fencing:** a Redis `SETNX` with no
  expiry deadlocks when the holder dies. A lock with expiry but no fencing
  token lets a paused holder (GC, network stall) keep writing after its
  lease is gone.
- **Wall-clock time for ordering across machines:** "latest timestamp
  wins" with clocks on different hosts, or TTLs and leases computed on one
  machine and checked on another. Clock skew reorders events.
- **Cross-service read-modify-write:** read from service A, decide, write
  to service B, with no version check, so concurrent requests overwrite
  each other.
- **Poison messages:** a message that always fails is retried forever,
  blocking the queue or partition, with no dead-letter queue or max
  receive count.
- **Multi-region writes** without a conflict-resolution strategy.

## Stock scenarios to walk

The process dies between step 1 and step 2; the same message arrives
twice; two messages for one entity arrive in reverse order; two replicas
fire the same scheduled job at once; the lock holder pauses for 30 s; the
network between the service and the broker drops for a minute.

## Evidence to cite

The exact lines of each step of the cross-system operation, the
transaction boundaries, queue definitions (FIFO, DLQ, `maxReceiveCount`,
visibility timeout), consumer code, unique constraints, scheduler
definitions, and lock acquisition code.
