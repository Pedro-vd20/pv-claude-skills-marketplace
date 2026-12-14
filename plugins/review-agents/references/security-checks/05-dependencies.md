# Check 5. Dependencies & supply chain

- **Use the scan output.** Its "Dependency audit" section and the raw JSON
  files it lists are the only source of advisories. The scanner audits the
  **whole** lockfile, so most advisories it reports may already exist on the
  base branch. Keep only advisories for packages whose version this diff added
  or changed. Confirm against the lockfile's hunks in your patch.
- Each kept advisory is a regular finding:
  - Primary location: the lockfile line that pins the vulnerable version.
    `Grep` the lockfile for the package name and confirm the version on that
    line.
  - Secondary location: the manifest line that declares it.
  - Cite the advisory ID exactly as the tool printed it.
  - Under **Exploit**, say whether this app actually calls the vulnerable
    function. If you can't tell, write "reachability not confirmed".
- If a changed manifest has no lockfile (versions unresolved), list each new
  or changed dependency, with its manifest line, as "unverified, versions
  unresolved". Do not guess at CVEs. Never run installers or audit tools that
  resolve dependencies by installing them.

### Enrich each kept advisory with the CVE MCP server

osv-scanner says *which* versions have advisories. The `cve-mcp` tools say
*how dangerous* each one is. For every advisory kept above, take its CVE ID
(osv-scanner prints aliases in parentheses), then:

1. Call `triage_cve` with `depth="standard"`, or `bulk_cve_lookup` for
   several CVEs at once (up to 20). This gives CVSS, EPSS, CISA KEV status,
   and whether a public proof of concept exists. Use `check_kev_status`,
   `get_epss_score`, or `check_poc_availability` only to fill a gap.
2. For an advisory with **no CVE alias** (GHSA-only), call
   `scan_github_advisories` with the ecosystem and package instead.
3. Set severity from these rules, then apply reachability:

   | Signal (from the tools, not memory) | Severity |
   |---|---|
   | Base | Map CVSS: ≥ 9.0 CRITICAL, ≥ 7.0 HIGH, ≥ 4.0 MEDIUM, else LOW |
   | Listed in CISA KEV | At least HIGH |
   | Public PoC, or EPSS ≥ 0.10 | Raise one level (max CRITICAL) |
   | Package is dev/test-only (not shipped at runtime) | Cap at MEDIUM |
   | You confirmed the app never calls the vulnerable code | Cap at LOW, and say why |

   The 0.10 EPSS threshold is a starting point: roughly the top few percent
   of CVEs by predicted exploitation.
4. Cite the numbers in the finding's **Issue** line, e.g.
   `CVE-2020-8203 · CVSS 7.4 · EPSS 0.02 · KEV: no · PoC: yes (from cve-mcp)`.
5. **Only query public identifiers:** CVE and GHSA IDs, and public package
   names. Never send internal or private package names, internal hostnames,
   URLs, IPs, file hashes, or code to any `cve-mcp` tool. Its other tools,
   such as URL scanning and IP or hash reputation, are not granted to you, so
   don't look for workarounds.
6. If a `cve-mcp` call fails mid-review, don't fall back to memory. Keep the
   finding at its osv-scanner severity, and add "enrichment failed: <error>"
   to its Issue line.
- New dependencies:
  - Check that the name matches the intended, well-known package
    (typosquatting, e.g. `reqeusts`).
  - Check that it comes from the normal registry, not a git URL or tarball,
    unless that is justified.
  - Check that versions are pinned or locked.
  - Check that install scripts (`postinstall`) are not newly introduced
    without reason.
- **CI workflows:**
  - third-party Actions pinned to a commit SHA
  - no `pull_request_target` or `workflow_run` that checks out and runs PR code
    with secrets
  - no `${{ github.event.* }}` (titles, bodies, branch names) interpolated into
    `run:` scripts
  - `permissions:` set to the minimum
- Docker base images come from trusted sources and are pinned by tag, ideally
  by digest.

