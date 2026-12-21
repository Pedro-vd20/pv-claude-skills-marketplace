# Check 9. Cost and efficiency

From the cost optimization pillar. The review question: **does this change
add cost that grows faster than the value it delivers, or that has no
upper bound?** Report only cost the diff makes visible. Don't estimate
dollar amounts you can't derive from cited config.

## Questions to answer from the repo

- **What new resources does it create?** Instance types and counts,
  managed services, always-on vs. on-demand, storage tiers.
- **What scales with usage?** Paid API calls per request (LLM calls, SMS,
  third-party APIs), function invocations, egress, log volume, storage per
  user.
- **Is there an upper bound?** Autoscaling max, quotas, budgets, retention
  policies, and rate limits on paid calls.

## Failure patterns

- **Unbounded autoscaling** (no max, or a max far beyond the drivers) on a
  path an attacker or a retry storm can drive.
- **A paid call per request with no cache or limit** on a hot path:
  LLM or third-party API calls inside a loop or per page view.
- **Cross-region or cross-AZ traffic** added on a high-volume path (a
  service in one region reading a DB or bucket in another), or NAT gateway
  egress for traffic that could use a VPC endpoint.
- **No retention:** logs, events, object versions, backups, or snapshots
  kept forever.
- **Always-on resources for bursty or rare work:** a provisioned cluster
  or a large instance for a nightly job, where the repo already uses
  serverless or scheduled scaling elsewhere.
- **Debug-level logging or high-cardinality metrics** enabled in
  production config on a high-volume path.
- **Over-provisioned for the drivers:** multi-region or a large cluster
  for an internal tool. Report as a tradeoff only.

## Evidence to cite

IaC instance types, counts, and autoscaling bounds; storage lifecycle
rules; log level and retention config; the loop or handler that makes the
paid call.

## Don't report

Pricing opinions ("Aurora is expensive") and micro-savings. Report cost
only when it is unbounded, scales with users faster than the drivers
allow, or contradicts a stated budget.
