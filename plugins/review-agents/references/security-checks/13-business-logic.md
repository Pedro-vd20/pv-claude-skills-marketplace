# Check 13. Business logic & concurrency

- Check-then-act on balances, quotas, inventory, coupons, or one-time tokens
  uses atomic updates, row locks, or unique constraints. Otherwise parallel
  requests can double-spend.
- Multi-step flows (checkout, onboarding, approval) enforce step order on the
  server. A client can't skip to the final step.
- Numeric inputs reject negative, zero, or overflow values where those would
  invert the logic (negative quantity → refund).

Report only with a concrete interleaving or request sequence. Theoretical races
are excluded.

