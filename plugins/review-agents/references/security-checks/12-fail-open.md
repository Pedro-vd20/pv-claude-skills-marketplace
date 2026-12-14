# Check 12. Fail-open & insecure defaults

- Auth and validation errors **deny**: no `except: return True`, no swallowed
  exceptions that continue into the protected action, and no
  `if not policy: allow`.
- Security settings default to the secure value when config is missing
  (`REQUIRE_AUTH` defaulting to `false` and `DEBUG=True` by default are
  findings).
- Debug, admin, and test toggles are not reachable in production builds.
- Multi-step writes that must be atomic use a transaction, so a mid-way
  failure doesn't leave a privileged or inconsistent state.

