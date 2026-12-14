# Check 9. Authentication on every action

- Every new endpoint, action, resolver, or job trigger is covered by the auth
  middleware or decorator, **or** is intentionally public. If it is public,
  that must be clear from the code (e.g. an explicit `@public` / `AllowAny`).
  Check middleware ordering: routes registered before the auth middleware
  bypass it.
- Session and token handling:
  - JWT signature verified with an explicit algorithm allowlist (no `none`,
    and no key taken from the token header via `jku` / `kid` without pinning)
  - `exp` / `nbf` / `aud` checked
  - sessions rotated on login and invalidated on logout and password change
  - session IDs and tokens come from a CSPRNG
- Password reset, magic links, and invite tokens are single-use, expire, are
  bound to the account, and are compared in constant time. Responses don't
  enumerate accounts where the repo avoids that elsewhere.
- Sensitive actions (changing email, password, MFA, or payout details)
  re-verify the user where the repo's existing flows do.

