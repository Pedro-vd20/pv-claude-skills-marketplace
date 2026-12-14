# review-agents

Code-review agents. Currently: the **security review pipeline**.

| Component | What it is |
|---|---|
| `skills/security-review-pipeline` | Entry point. Runs preflight → plan → scan → per-area reviewers → cross-area review → per-finding verifiers → gate |
| `agents/security-reviewer` | Reviews one area of a diff, applying only the checks relevant to it. Pipeline-only, read-only by construction (no shell) |
| `agents/security-finding-verifier` | Independently checks one candidate finding, starting from the assumption that it is false. Pipeline-only, no shell |
| `scripts/security-scan.sh` | Deterministic scanners: osv-scanner, gitleaks, semgrep |
| `scripts/security_plan.py` / `security_gate.py` | Diff splitting and the pass/fail coverage gate |
| `.mcp.json` | Bundles the `cve-mcp` server for CVE severity enrichment |

Design and sources: [references/security-reviewer-architecture.md](references/security-reviewer-architecture.md).

## Setup (required)

The review **fails closed**: if any tool below is missing, it stops and
lists what to install, rather than running with less coverage. That keeps
results the same for everyone who runs it.

### 1. Analysis CLIs

```bash
brew install jq osv-scanner gitleaks semgrep   # plus git and python3
```

Without Homebrew:
- osv-scanner: `go install github.com/google/osv-scanner/v2/cmd/osv-scanner@latest`
- gitleaks: [release binaries](https://github.com/gitleaks/gitleaks/releases)
- semgrep: `pipx install semgrep`

Check with `scripts/security-scan.sh --check-tools`.

For fully reproducible static analysis, pin the semgrep rules. The default
`p/default` registry ruleset changes over time. Set `SEMGREP_CONFIG` to a
local rules file checked into your repo.

### 2. CVE MCP server (`cve-mcp`)

[mukul975/cve-mcp-server](https://github.com/mukul975/cve-mcp-server) adds
CVSS, EPSS, CISA KEV, and proof-of-concept data to dependency findings. It
isn't published to PyPI, so install it from a clone **pinned to a commit you
have reviewed**. It is third-party code that runs on your machine with
network access:

```bash
git clone https://github.com/mukul975/cve-mcp-server ~/.local/share/cve-mcp-server
git -C ~/.local/share/cve-mcp-server checkout <reviewed-commit-sha>
pipx install ~/.local/share/cve-mcp-server   # puts `cve-mcp` on PATH (Python 3.10+)
```

The plugin's `.mcp.json` starts it as `cve-mcp` over stdio. Restart Claude
Code after installing.

**API keys.** Both are optional, but strongly recommended to avoid rate
limits. Set them in your shell environment:

| Variable | Used for | Without it |
|---|---|---|
| `NVD_API_KEY` | NVD CVE lookups | 5 requests / 30 s |
| `CVE_MCP_GITHUB_TOKEN` | GitHub advisories and PoC search; passed to the server as `GITHUB_TOKEN` | 60 requests / hour |

Use a **dedicated, fine-grained GitHub token with no repository access**.
Public data needs no scopes. The separate variable name keeps your main
`GITHUB_TOKEN` from being handed to a third-party process.

**Tool scope.** The server exposes about 28 tools. The review agents are
granted only the read-only CVE lookups:
- `triage_cve`, `bulk_cve_lookup`, `lookup_cve`
- `get_epss_score`, `check_kev_status`, `check_poc_availability`
- `scan_github_advisories`, `get_cwe_info`

The rest (URL submission, IP and hash reputation, Shodan, passive DNS, and
others) send data to third parties and have no place in code review. Plugin
MCP servers are also visible to your main session, so deny those tools in
your user settings (`~/.claude/settings.json`):

```json
{
  "permissions": {
    "deny": [
      "mcp__plugin_review-agents_cve-mcp__urlscan_check",
      "mcp__plugin_review-agents_cve-mcp__virustotal_lookup",
      "mcp__plugin_review-agents_cve-mcp__shodan_host_lookup",
      "mcp__plugin_review-agents_cve-mcp__lookup_ip_reputation",
      "mcp__plugin_review-agents_cve-mcp__check_ip_noise",
      "mcp__plugin_review-agents_cve-mcp__passive_dns_lookup",
      "mcp__plugin_review-agents_cve-mcp__search_malware",
      "mcp__plugin_review-agents_cve-mcp__search_iocs",
      "mcp__plugin_review-agents_cve-mcp__check_ransomware",
      "mcp__plugin_review-agents_cve-mcp__search_exploits"
    ]
  }
}
```

**What leaves your machine:** CVE/GHSA IDs and public package names, sent to
NVD, FIRST (EPSS), CISA, OSV, and GitHub. The agents are told never to send
internal package names, hostnames, URLs, IPs, or code. The server caches
results in `~/.cve-mcp/`.

**Known caveats** (as of December 2026):
- The README and the GitHub sidebar disagree on the license (MIT vs.
  Apache-2.0). Check `LICENSE` at your pinned commit.
- The README's env-var names differ in places from `.env.example`.
  Verify `NVD_API_KEY` and `GITHUB_TOKEN` against the code at your commit.
- The tool-name prefix `mcp__plugin_review-agents_cve-mcp__` follows Claude
  Code's documented plugin naming. If the agents report `cve-mcp` missing
  even though `/mcp` shows it connected, check the actual tool names there
  and update the `tools:` lines in `agents/*.md`.

## Usage

```
/review-agents:security-review-pipeline                  # current branch + uncommitted changes
/review-agents:security-review-pipeline 123 --out .security-review
```

For automated loops, always pass `--out`, then gate on the exit code:

```bash
python3 <plugin>/scripts/security_gate.py --plan .security-review/plan.json --result .security-review/result.json
```

If preflight failed, `<out>/preflight.json` explains why and there is no
`result.json`, so the gate fails.
