# Check 14. Configuration and feature flags

- **Missing or wrong defaults:** an env var or config key read with no
  default where it may be unset (`os.environ["X"]` raises; `os.getenv("X")`
  returns `None` that flows on); a default that differs between code paths
  or from the documented one.
- **Parsing config values:** every env var is a string. `bool("false")` and
  `bool("0")` are `True` in Python; `int(os.getenv("PORT"))` raises when
  unset; `"10s"` vs. `10`; comma-separated lists with spaces; JS
  `process.env.X === "true"` checks.
- **Feature flags:** a flag applied on one path but not its sibling (the API
  path checks it, the batch job or background worker doesn't); a flag
  evaluated once at import time when it's meant to change at runtime; the
  "off" path broken because only the "on" path was changed; inverted flag
  logic (`if not flags.new_checkout` running the new code).
- **Hard-coded environment values:** `localhost`, ports, file paths, bucket
  names, or URLs that only work on the author's machine or in one
  environment.
- **Config read at the wrong time:** read at import or startup before it is
  loaded; cached so a reload has no effect; read per request when it's
  expensive and expected to be stable.
- **Precedence:** CLI flag vs. env var vs. config file vs. default applied in
  a different order than documented.
- **Units and formats in config:** timeout in seconds vs. milliseconds (also
  check 9); relative paths resolved against the current working directory
  instead of the config file's directory.
