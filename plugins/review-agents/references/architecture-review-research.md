# Architecture Reviewer: Checks and Sources

Where each part of `agents/architecture-reviewer.md` and
`references/architecture-checks/` comes from, and what is still open. The
agent doesn't load this file. It's for maintainers.

Research was done on 2026-12-20: web searches, plus one fetch subagent that
read the agent and skill files and papers marked **read** below. Items
marked **from search snippet** weren't opened in full.

## The owner's requirements

| Owner's question | Where it lives | Refinement from research |
|---|---|---|
| 1. Where are things hosted (cloud, server, desktop)? | Check 1, context sheet Q1 | Added worker-process count as replicas, ephemeral runtimes, two versions live during rolling deploys, region placement |
| 2. How do things communicate (network, local disk, Redis)? | Check 2, context sheet Q2 | Framed by the fallacies of distributed computing; added delivery semantics, timeouts, retry amplification |
| 3. How many users; how does it scale (autoscale, Docker, Kubernetes)? | Check 3, context sheet Q3, Step 2 drivers | "Unknown scale" becomes an open decision rather than an assumption; connection-pool math; autoscaling on the wrong metric |
| 4. Stale caches; invalidation across replicas | Check 4 | Race list from the Redis consistency article (below) plus stampede mitigations; lossy pub/sub; cache keyed wrongly across users |
| 5. SQL or NoSQL; read- vs. write-heavy; latency | Check 5 | Choose by access pattern and guarantee; replica lag; uniqueness by constraint, not code |
| 6. Distributed systems: scaling, syncing, coordinating | Check 6 | Dual write and outbox, idempotency at workflow level, sagas, ordering, cron on every replica, leases and fencing, clock skew |
| Only relevant when the code involves architecture decisions | Step 0 relevance gate (triggers T1–T6), NOT_APPLICABLE verdict | — |
| Code changes or infrastructure changes | T1 trigger; Step 1 reads IaC; infra caution in Step 5 | LLMs misjudge infra and deployment most often (ADR-violation paper), so confidence is capped when modules are unread |

Added from frameworks (not in the owner's list): reliability (check 7),
operability and versioned rollout (check 8), cost (check 9), boundaries
and ADR conformance (check 10). Check 10 also covers the scope note on
`tmp/checklist.md` item #4: module boundaries, coupling, layering, and
consistency with existing architecture, without overlapping the
first-principles reviewer.

## Frameworks

| Source | Used for |
|---|---|
| AWS Well-Architected Framework, six pillars ([docs](https://docs.aws.amazon.com/wellarchitected/latest/framework/definitions.html), [overview](https://aws.amazon.com/architecture/well-architected/)) | Checks 7 (reliability: recover automatically, test recovery), 8 (operational excellence: operations as code), 9 (cost: consumption model, bounded spend). Security and sustainability pillars are left to other reviewers or out of scope |
| Azure Well-Architected Framework ([docs](https://learn.microsoft.com/azure/well-architected/what-is-well-architected-framework)) | Same pillars, cross-check |
| SEI ATAM ([collection](https://sei.cmu.edu/library/architecture-tradeoff-analysis-method-collection/), [Wikipedia](https://en.wikipedia.org/wiki/Architecture_tradeoff_analysis_method)) | Quality-attribute scenarios (Step 2: source, stimulus, environment, response, measure); the risk / tradeoff / open-decision split (Step 4); sensitivity points as "the decision that a driver hinges on" |
| Microsoft Code-With Engineering Playbook, NFR capture guide ([GitHub](https://github.com/microsoft/code-with-engineering-playbook/blob/main/docs/design/design-patterns/non-functional-requirements-capture-guide.md)) | Treat quality attributes as requirements with a source; "unknown" is a finding about the requirements, not a reason to guess |
| OpenUP architecture checklist ([archive](https://profs.etsmtl.ca/cfuhrman/openupbasic/publish/openup_basic/guidances/checklists/architecture,_17PYUNd6EdmIm-bsRSNCgw.html)), **from search snippet** | "Do performance targets reflect real constraints, not arbitrary ones": the Do-not-report rule against over-engineering |
| Design Gurus senior system-design checklist ([post](https://designgurus.substack.com/p/the-senior-engineers-system-design)), **from search snippet** | "A gap that is a conscious decision is healthy; one that is an oversight is dangerous": the tradeoff category, and "already accepted in an ADR" as a tradeoff, not a finding |
| Fallacies of distributed computing (Deutsch, Gosling) | Check 2 framing |
| CAP and PACELC | Check 6 partition and normal-case consistency questions |

## Caching and distributed-systems sources

| Source | Used for |
|---|---|
| Redis, "Cache consistency: strategies to keep data fresh" ([blog](https://redis.io/blog/cache-consistency-strategies/)), **read**, vendor content | Check 4 race list: TTL stale window, lazy expiry, delete-then-write race between instances, reordered fills, write-through partial failure, write-behind loss, pub/sub missing events on reconnect, CDC at-least-once. The article omits fixes for the delete-then-write race and stampede; those come from the next two rows |
| Wikipedia, "Cache stampede" ([article](https://en.wikipedia.org/wiki/Cache_stampede)) | Per-key lock, probabilistic early expiration (X-Fetch) |
| Meta engineering, cache invalidation ([post](https://engineering.fb.com/2022/06/08/core-data/cache-invalidation/)), **from search snippet** | Cache consistency is measurable and fails at scale; lease and version mitigations |
| Upstash, replicated local cache backed by Redis ([post](https://upstash.com/blog/replicated-cache-backed-by-redis)), **from search snippet** | Durable stream instead of pub/sub when missed invalidations matter |
| Rutgers distributed systems notes ([page](https://people.cs.rutgers.edu/~pxk/classes/417/notes/engineering-distributed-systems.html)), **from search snippet** | Safe retries need timeouts, backoff with jitter, and idempotent operations |
| "Idempotency in distributed systems: beyond retry safely" ([post](https://aloknecessary.github.io/blogs/idempotency-distributed-systems)), **from search snippet** | Idempotency keys at the workflow level, not per HTTP call |
| Outbox and saga write-ups ([DZone](https://dzone.com/articles/reliable-event-driven-architecture-patterns), [dev.to](https://dev.to/igornosatov_15/the-outbox-pattern-a-love-letter-to-eventual-consistency-3ch3)), **from search snippet** | Dual write, outbox relay, saga steps must be idempotent |

Not fetched: Kleppmann's *Designing Data-Intensive Applications*, the
original Deutsch fallacies, and Richardson's microservices.io pattern
catalog. Check 5 and 6 items that match them (replication lag,
read-your-writes, fencing tokens, outbox, saga) are standard, but cite
those primary sources if this file is ever published.

## LLM evidence: what LLMs get wrong in architecture review

| Source | Finding | How the agent uses it |
|---|---|---|
| "LLMs detecting ADR violations", arXiv 2602.07609 ([abs](https://arxiv.org/abs/2602.07609)), **read** | 980 ADRs from 109 repos. Labels: compliant, not compliant, code insufficient to answer. Of 305 human-checked judgments, 92 were wrong. 42% of the errors were on infrastructure and deployment decisions (Terraform, Docker, Kubernetes, CI/CD). By type: 45% semantic misreading (partial compliance called full), 28% missing implicit context, 18% missing domain knowledge | The three-way ADR verdict in check 10, with "insufficient evidence" preferred on infra. Step 5's extra care and confidence cap for IaC findings. The "Unknown" facts rule |
| "Supporting architecture evaluation for ATAM scenarios with LLMs", arXiv 2506.00150 ([abs](https://arxiv.org/abs/2506.00150)), **read** | Copilot found more risks, sensitivity points, and tradeoffs than student teams, but accuracy wasn't measured against ground truth, and it included out-of-scope tradeoffs | Use the ATAM decomposition. Treat LLM recall as high and precision as unproven, hence refute-by-default verification and the Do-not-report list |
| DRAFT, arXiv 2504.08207; design rationale generation, arXiv 2504.20781; ADR context strategies, arXiv 2604.03826; arXiv 2403.01709 (**from abstracts**) | Prompting alone gives mediocre design decisions. Retrieval of the repo's own prior decisions improves fidelity a lot | Step 1 searches for ADRs and design docs before judging; check 10 judges against them |

## Existing LLM agents and skills compared

| Agent or skill | Borrowed | Rejected |
|---|---|---|
| VoltAgent `architect-reviewer` ([file](https://raw.githubusercontent.com/VoltAgent/awesome-claude-code-subagents/main/categories/04-quality-security/architect-reviewer.md)), **read** | Reversibility as a review axis (one-way vs. two-way doors, check 10); the architecture-smells list as a prompt | Flat checkbox lists with no evidence requirement ("scalability requirements met"); a fabricated-looking metric in its sample output ("40% improvement"); Write/Edit tools on a reviewer; calls a "context manager" tool that doesn't exist |
| GitHub awesome-copilot `azure-well-architected-review` skill ([file](https://raw.githubusercontent.com/github/awesome-copilot/main/skills/azure-well-architected-review/SKILL.md)), **read** | Checkable items that name their verification (setting names, e.g. `minimumTlsVersion`), used in each check's "Evidence to cite"; IaC vs. code drift (check 1); a fixed severity rubric; a fallback when IaC is missing | Azure-only; reviews live resources (this agent has no shell and is diff-scoped); no confidence or "unverified" state |
| wshobson `code-review-ai:architect-review` ([plugin page](https://b33eep.github.io/claude-code-setup/reference/external-plugins/code-review-ai)) | — | **Not read** (the raw path returned 404). Framed as architectural consistency of code changes. Re-check if the file is found |
| Tessl reviews of public `architect-review` skills ([example](https://tessl.io/registry/skills/github/popey/claude-code-skills/architect-review)), **from search snippet** | — | Their criticism shaped the agent's main failure mode: buzzword categories (clean architecture, microservices, DDD) instead of concrete actions; massive generic template dumps |
| Other skills (`oimiragieo/agent-studio` architecture-review, `duc01226/easy-claude` review-architecture, `borghei` cs-architecture-reviewer), **from search snippet** | easy-claude draws rules from project docs rather than general knowledge, which matches Step 1 and check 10 | Not read in full |

## Design choices

- **Relevance gate (Step 0).** The owner's requirement. Also it keeps a
  generic architecture pass off logic-only diffs, where LLM reviewers
  produce the most noise.
- **Context sheet with sources.** Most architecture findings are only true
  given a deployment fact (replica count, hosting). Forcing a source per
  fact stops the agent from assuming the single-process or multi-replica
  case to suit the finding.
- **Conditional findings and open decisions.** Without stated scale, the
  owner's question 3 has no answer from code. The agent asks it, with what
  each answer implies, instead of guessing.
- **NEEDS_DECISION verdict.** Separates "the change is wrong" from "the
  change depends on a decision nobody made", which a code/review loop
  should route to a person, not to a fixing agent.
- **Read-only, Opus 5.5, effort high,** matching the correctness and
  first-principles reviewers.
- **Overlap rules** with correctness (in-process races vs. cross-replica
  races), security (vulnerabilities vs. placement), and first-principles
  (whether something should exist vs. its impact).

## Open items

- No eval set yet. Seed one from repos with known incidents:
  per-replica cache, cron in every pod, dual write, non-idempotent consumer.
- No verifier agent or gate script yet, unlike the security pipeline.
- Read the wshobson agent file once its path is found, and compare.
