# Check 2. Communication and integration

The fallacies of distributed computing (Deutsch and Gosling) are the
baseline. The network isn't reliable, latency isn't zero, bandwidth isn't
infinite, topology changes, and there is more than one administrator. A
call that used to be a function call and is now a network call inherits
all of them.

## Questions to answer from the repo

- **Which components talk to which, and how?** In-process call, local IPC
  or socket, a shared file or disk cache, HTTP/gRPC, WebSocket, a message
  broker (SQS, Kafka, RabbitMQ, Service Bus, Pub/Sub), Redis (as a cache,
  a queue, or pub/sub), or a DB table used as a queue.
- **Sync or async?** Does the caller need the answer now, or only need the
  work to happen eventually? Is the chosen style the one the driver needs?
- **What happens when the other side is slow or down?** Timeout, retry,
  fallback, queueing, or failing the request.
- **What delivery semantics does the channel give?** At-most-once (Redis
  pub/sub, fire-and-forget HTTP), at-least-once (most queues, webhooks), or
  ordered vs. unordered. Confirm from config (FIFO queue, Kafka partition
  key), not from memory.
- **How do callers find the service?** Hardcoded host, env var, DNS or
  service discovery, a load balancer. What happens when an instance moves?
- **Who owns the contract?** An API schema, an event schema, versioning,
  and both versions running during a deploy (check 8).

## Failure patterns

- **No timeout on a network call** on the request path, so a slow
  dependency hangs every worker (the client library's default is often
  infinite or minutes; confirm it in the client setup).
- **Retries that amplify:** retries without backoff and jitter, retries at
  several layers (client SDK, app, proxy) that multiply, or retrying a
  non-idempotent operation (check 6).
- **A chatty boundary:** N network calls per request where one batch call
  would do, now crossing a network or region. Report it only when it
  breaks a latency driver at the stated scale.
- **Sync chain:** service A calls B calls C synchronously on the user's
  path, so availability is the product of all three, and latency their
  sum. Check against the drivers.
- **Async used where the caller needs the result,** or sync used where the
  work could be queued, so a slow downstream blocks user requests.
- **At-most-once channel for must-deliver data:** Redis pub/sub, an
  in-memory queue, or `asyncio.create_task` / a thread with no persistence
  for work that must survive a restart.
- **A shared database as the integration point** between services that are
  meant to be separate (check 10): schema changes now break the other
  service.
- **A local disk or file used as a channel** between processes that may run
  on different machines after scaling.
- **New outbound dependency on a third-party API** in the hot path with no
  limit handling: rate limits, quotas, outages, and latency outside your
  control.
- **Payload growth:** an unbounded list in a response or message, or a
  message larger than the broker's limit (SQS 256 KB, Kafka default 1 MB;
  confirm against config).

## Stock scenarios to walk

The dependency times out; the dependency returns 503 for 2 minutes; the
dependency is slow (p99 10× normal); a message is delivered twice; a
message is delivered out of order; the consumer is down for an hour and
the backlog builds.

## Evidence to cite

Client construction (timeouts, retry policy, pool size), broker and queue
definitions in IaC (FIFO, visibility timeout, DLQ, retention), service
URLs in config, API and event schema files.
