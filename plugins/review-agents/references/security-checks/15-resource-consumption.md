# Check 15. Resource consumption (narrow)

Report only when a **new public or unauthenticated** path allows unbounded
cost: no page-size cap, no upload size limit, unbounded GraphQL depth, or paid
third-party or LLM calls with no rate limit or quota. Maximum severity is
MEDIUM. General DoS and missing rate limits on authenticated internal
endpoints are excluded.

