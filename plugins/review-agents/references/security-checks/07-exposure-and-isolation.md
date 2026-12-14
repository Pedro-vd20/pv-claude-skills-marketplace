# Check 7. Minimal exposure & process isolation

Ask, for each new surface: **does it need to exist at this scope?**

- **Network ingress:**
  - Does this service or route need to be on the public internet, or only
    reachable internally or from specific callers?
  - Flag new public routes, `0.0.0.0` binds, `LoadBalancer` / `NodePort` /
    public IPs, open security-group rules (`0.0.0.0/0`), and debug, admin, or
    metrics endpoints on public routers.
- **Network egress:**
  - Does the process need open egress?
  - Prefer explicit allowlists. Note where a new component could reach cloud
    metadata (`169.254.169.254`) or internal services it has no reason to talk
    to.
- **Run-as identity:**
  - Containers and services should not run as root (`USER` in the Dockerfile,
    `runAsNonRoot`).
  - Flag `privileged: true`, added Linux capabilities, `hostNetwork`,
    `hostPID`, docker-socket mounts, and `sudo` in runtime code paths.
- **Filesystem scope:**
  - Mount or grant only the directories needed. Prefer read-only root
    filesystems.
  - Flag host-path mounts of `/`, home dirs, or credential directories, and
    `chmod 777` / `0o666`.
- **Isolation between workloads:**
  - Untrusted work (user code, file conversion, scraping, LLM tool execution)
    runs in a separate process, container, or user from the trusted service
    and its secrets.
  - Tenants don't share writable state they shouldn't.
- **Storage:** no new public buckets or objects (`public-read`, `allUsers`),
  and no permissive presigned-URL lifetimes.
- **CORS:** see check 11.

