# Worked examples

These show the expected level of detail. The numbers are illustrative.
In a real run, every Hard claim has a real source.

---

## Example 1: DECIDE, "Should we split into microservices?"

Context: a 3-person team with one Django monolith. Deploys are slow and
the codebase "feels tangled". The proposal is 6 services on Kubernetes.

## First principles: service architecture  (mode: DECIDE, level: Full)

### Should it exist?
The requirement is "move to microservices". The owner is the tech lead.
There's no external consumer: no customer or contract asks for
services. The real pains are slow deploys and a tangled codebase.
Verdict: the *requirement* is deleted and replaced by the goal below.

### Goal
Ship changes safely and quickly with 3 engineers. Success criteria:
deploy under 10 min, under 5% of deploys rolled back, and a change in
billing doesn't require reading the catalog code.

### Accepted answer
6 services, Kubernetes, one database per service, async events between
them.

### Claims
| Claim | Type | Evidence / owner / cheapest test |
|---|---|---|
| Deploys take 40 min | Hard | CI logs, median of the last 50 runs |
| 30 of the 40 min is the test suite, run serially | Hard | CI timing breakdown |
| Microservices make deploys faster | Assumption | The slow part is tests, not deploy units. Test: parallelize the suite. |
| Codebase is tangled | Assumption | Test: an import graph between apps (an hour of work) |
| "Netflix/Uber do it" | Soft (analogy) | Their constraint was hundreds of teams. We have one team. |
| 3 engineers, no on-call rota | Hard | Headcount |
| Each service adds an ops surface (deploy, monitoring, on-call) | Hard | It's in the nature of a network boundary |

### Floor
Deploy time ≈ the longest parallel test shard plus a 4-min build. With 4
shards that's 30/4 + 4 ≈ 11.5 min, with no architectural change. The
accepted answer's operational cost is 6 deploy pipelines for 3 people.
The gap is almost all convention.

### Options
| Option | Built on | Assumption it drops or relies on | Kill condition | Cheapest test |
|---|---|---|---|---|
| A. Modular monolith: enforce app boundaries with an import linter, parallelize tests | CI timing, headcount | Drops "deploys need separate units" | Import graph shows boundaries can't be cut | Run the import-graph script |
| B. Extract only billing as a service | Billing has its own compliance cadence (Soft, owned by finance) | Relies on billing's boundary already being clean | Billing shares more than 5 tables with the core | Count FK joins |
| C. Full split (accepted answer) | Analogy | Relies on ops capacity we don't have | 3 people can't run 6 services on-call | n/a |

### Recommendation
A, then reconsider B if finance's cadence becomes a Hard requirement.
Key insight: the pain was the test suite, not the architecture. This
changes if the team grows past roughly 3 independent groups. Next step:
shard the tests (1 day).

---

## Example 2: AUDIT, "Review this PR that adds a Redis cache in front of the product API"

## First principles: product API cache  (mode: AUDIT, level: Full)

### Should it exist?
The owner is the PR author, and the consumer is the product page. The
pain is a p99 of 900 ms on `/products/:id`. The cache stays for now,
pending the claims below.

### Goal
p99 under 200 ms on product reads, with stale prices never shown for
more than 60 s (pricing team, quoted in ticket PRICE-12: Hard).

### Accepted answer (the PR)
Redis with a 5-min TTL, invalidated on write via pub/sub.

### Claims
| Claim | Type | Evidence / owner / cheapest test |
|---|---|---|
| The slow part is the database | Assumption | The PR has no profile. Test: run `EXPLAIN ANALYZE` on the product query. |
| Query does a seq scan on `variants` (2M rows) | Hard | Measured once we ran it: no index on `variants.product_id` |
| 5-min TTL is acceptable | Assumption, and it **violates a Hard constraint** | PRICE-12 says 60 s |
| Pub/sub invalidation is reliable | Assumption | Redis pub/sub is fire-and-forget, so a dropped message means stale data until the TTL |

### Floor
With the index, the query is about 3 ms (measured on staging). The p99
floor is network plus render, about 60 ms. No cache is needed to meet
the goal.

### Options
| Option | Built on | Assumption it drops or relies on | Kill condition | Cheapest test |
|---|---|---|---|---|
| A. Add the index, no cache | Measured query plan | Drops "need a cache" | p99 still above 200 ms after the index | Deploy the index to staging and load test |
| B. PR as written | Assumption the DB is the bottleneck | Relies on 5-min staleness being OK | Already killed by PRICE-12 | n/a |
| C. Index plus a 30 s in-process cache for the hot 1% | Index, and a traffic skew we'd need to measure | Relies on skewed traffic | Traffic is flat | Check the top-N product share in the access logs |

### Recommendation
Request changes. Use A first. As written, the PR breaks the 60 s
staleness requirement, and it adds an unreliable invalidation path to
fix a missing index. Key insight: the cache was treating a symptom. This
changes if p99 stays above 200 ms after the index.

---

## Example 3: delete-first, "Make the feature-flag service highly available"

## First principles: feature-flag HA  (mode: AUDIT, level: Light)

### Should it exist?
The requirement is 99.99% availability for the in-house flag service.
The owner is a platform team OKR from 2023, and nobody on the current
team owns it. The consumers: 4 services read flags at startup only
(`grep` finds no runtime reads). When the flag service is down, those
services fall back to their bundled defaults (`flags/client.py:41`). An
outage of the flag service therefore breaks nothing users see.

Verdict: delete the HA requirement. Keep the service.

### Recommendation
Don't build HA. Key insight: the startup-only reads and the bundled
defaults already make the flag service non-critical. This changes if a
service starts reading flags per request. Add a test that fails if
anyone does.
