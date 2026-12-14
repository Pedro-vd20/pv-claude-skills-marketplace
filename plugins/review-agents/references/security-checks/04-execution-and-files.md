# Check 4. User-controlled execution & file handling

- **Uploads:**
  - extension *and* content type validated against an allowlist
  - size limits enforced
  - files stored outside the webroot, with server-generated names
  - never executed, and never served with an executable or HTML content type
    from the app origin
- **Archives:** extraction checks every entry path for zip-slip (`../`,
  absolute paths, symlinks), and limits total size and entry count
  (decompression bombs).
- **User-supplied code, scripts, plugins, expressions, or templates:** run in
  a real sandbox. That means a separate process or container with no network,
  a read-only filesystem, a non-root user, CPU, memory, and time limits, and no
  access to secrets or the host environment. An in-process "safe eval" or
  string-blacklist is not a sandbox.
- Spawned processes do not inherit secrets they don't need (scrub env vars).
- The executable and interpreter are fixed by the server, never chosen from
  user input.

