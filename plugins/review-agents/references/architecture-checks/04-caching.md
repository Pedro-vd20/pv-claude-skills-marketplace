# Check 4. Caching and staleness

Every cache is a second copy of the data that is allowed to be wrong for
a while. The review question is always the same pair: **how stale can it
get, and is that acceptable for this data?** Then: **how does a write on
one replica reach the cache copies on the others?**

## Questions to answer from the repo

- **What kind of cache?** In-process memo (`lru_cache`, a module dict, a
  Guava or Caffeine cache), local disk, shared (Redis, Memcached), CDN or
  reverse proxy, HTTP cache headers, or client-side (browser, desktop
  app, mobile).
- **What is cached, and what is its source of truth?** Who writes the
  source, and through which code paths? Include writers outside this
  service: admin tools, other services, migrations, batch jobs.
- **How does an entry become fresh again?** TTL only, explicit delete or
  update on write, event-driven (pub/sub, CDC, keyspace notifications), or
  versioned keys.
- **How stale is acceptable?** Is it stated (PR, ADR, product
  requirement)? If not, that's an open decision whenever the data is
  user-visible or money- or permission-related.
- **What happens on a miss, at scale?** How many callers can miss at once,
  and what does each do?
- **How big can it get?** A bound and an eviction policy, keyed by
  something that grows with users or data.

## Failure patterns

- **Local cache, many replicas, write-side invalidation.** A write
  invalidates the cache on the replica that handled it, but other replicas
  keep serving the old value until TTL. Every in-process cache in a
  multi-replica service needs either TTL-only semantics that the drivers
  accept, or a broadcast (Redis pub/sub, a message bus, versioned keys
  checked against a shared store).
- **Broadcast invalidation is lossy.** Redis pub/sub and keyspace
  notifications are fire-and-forget. A replica that is reconnecting or
  restarting misses the message and stays stale until TTL. Keep a TTL
  backstop, or use a durable stream and reconcile on reconnect.
- **TTL is longer than you think.** The worst case is the TTL plus
  propagation, and plus lazy expiry on some stores. Redis reclaims expired
  keys lazily and by sampling, though a read of an expired key still
  misses. CDN and browser caches also obey `Cache-Control` you may not
  control.
- **Delete-then-write race (cache-aside).** Writer A deletes the key and is
  about to update the DB. Reader B misses, reads the old DB row, and puts
  it in the cache. Then A commits. The cache now holds the old value with
  no invalidation coming. Mitigations: delete after commit (plus a
  delayed second delete), version or timestamp checks on cache fill, or
  lease tokens (Memcache-style).
- **Reordered fills:** two concurrent fills race, and the older snapshot
  wins. Mitigation: compare-and-set with a version.
- **Write-through partial failure:** the DB write succeeds and the cache
  write fails (or the reverse), and nothing reconciles. Write-behind loses
  writes if the cache dies before flushing.
- **Cache stampede (thundering herd):** a hot key expires and every replica
  and request recomputes it at once against the DB. Mitigations: per-key
  lock or single-flight, stale-while-revalidate, or probabilistic early
  refresh (X-Fetch). Matters when the key is hot and the recompute is
  expensive.
- **Caching per-user or per-tenant data under a shared key**, so users see
  each other's data. That's CRITICAL. Includes CDN caching of responses
  that vary by auth without `Vary` or `private`.
- **Caching negative results or errors** with the normal TTL, so a
  transient failure is served for the whole TTL.
- **Unbounded in-process cache** keyed by user, request, or query, which
  grows until the process is OOM-killed.
- **Read-your-writes broken:** a user updates something, the next request
  hits a different replica or a cached read, and the user sees the old
  value. Acceptable or not depending on the drivers.
- **Cache as the source of truth by accident:** data written only to Redis
  with no persistence configured, then lost on eviction or restart.
- **Desktop and client caches:** stale after a server-side change with no
  invalidation signal; a cache file format that a new app version can't
  read.

## Stock scenarios to walk

A write on replica A, then a read on replica B; a replica reconnecting to
Redis while an invalidation is published; a hot key expiring under peak
load; Redis restarting or evicting under memory pressure; two writers
updating the same key.

## Evidence to cite

Cache construction (size, TTL), every write path to the source of truth
(`Grep` for the table or model), invalidation calls, Redis config
(`maxmemory-policy`, persistence), CDN and `Cache-Control` settings.
