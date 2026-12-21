# review-agents

Code-review agents. Currently: the **security review pipeline**, the
**readability reviewer**, the **correctness reviewer**, the
**first-principles reviewer**, and the **architecture reviewer**.

| Component | What it is |
|---|---|
| `skills/security-review-pipeline` | Entry point. Runs preflight → plan → scan → per-area reviewers → cross-area review → per-finding verifiers → gate |
| `agents/security-reviewer` | Reviews one area of a diff, applying only the checks relevant to it. Pipeline-only, read-only by construction (no shell) |
| `agents/security-finding-verifier` | Independently checks one candidate finding, starting from the assumption that it is false. Pipeline-only, no shell |
| `scripts/security-scan.sh` | Deterministic scanners: osv-scanner, gitleaks, semgrep |
| `scripts/security_plan.py` / `security_gate.py` | Diff splitting and the pass/fail coverage gate |
| `.mcp.json` | Bundles the `cve-mcp` server for CVE severity enrichment |
| `skills/readability-review-pipeline` | Entry point for readability review. Runs pre-pass → reviewer → gate |
| `agents/readability-reviewer` | Applies 13 readability rules and decides every pre-pass hit. Sonnet 5.5, pipeline-only, read-only (no shell). Rules and sources: [references/readability-review-research.md](references/readability-review-research.md) |
| `scripts/readability_prepass.py` / `readability_gate.py` | Deterministic checks (Python AST, ruff, lizard, comment patterns), best effort with WARNINGs when a linter is missing; and the pass/fail gate. Share `readability_rules.py`, and reuse `security_plan.py`'s git helpers |
| `agents/correctness-reviewer` | Checks the change does what its PR description, docstrings, and names say, then hunts 14 bug classes (loaded only when relevant) and enforces the owner's mutation rules M1–M4. Opus 5.5, standalone, read-only (no shell): give it a patch file. Checks: `references/correctness-checks/`; sources: [references/correctness-review-research.md](references/correctness-review-research.md) |
| `agents/first-principles-reviewer` | Audits the *design* of a plan (before coding) or a change (after coding): should each new component or requirement exist, which claims are hard, soft or assumptions, and whether a simpler design meets the goal. Also runs seven object model checks (O1–O7) on new or reshaped classes: definition, subtypes, fit with the existing hierarchy, responsibilities, speculative flexibility, invalid states, and misuse-resistant interfaces. Returns a JSON verdict for a code/review loop: `proceed`, `revise-design` (evidence-backed blockers only), `delete-requirement`, `needs-test` (the loop runs the requested measurement and re-invokes), or `needs-input`. Opus 5.5, read-only (no shell). **Requires the `coding-workflows` plugin**, whose `first-principles` skill it preloads; it stops with `needs-input` if the skill is missing. Object checks: `references/first-principles-checks/` |
| `agents/architecture-reviewer` | Reviews the architecture impact of a code or infrastructure change: hosting, communication, scaling across replicas, cache staleness and invalidation, datastore fit, distributed consistency (dual writes, idempotency, ordering, coordination), reliability, rollout, cost, and boundaries and ADR conformance. Gated: returns `NOT_APPLICABLE` for changes with no architecture decision. Builds a sourced context sheet first, so every finding is tied to a cited deployment fact (for example `replicas: 3`). Verdicts include `NEEDS_DECISION` when safety depends on an unanswered question such as expected scale. Opus 5.5, standalone, read-only (no shell): give it a patch file. Checks: `references/architecture-checks/`; sources: [references/architecture-review-research.md](references/architecture-review-research.md) |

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

## Readability review pipeline

### Setup (recommended)

Only `git` and `python3` are required. Install the linters for a complete
review:

```bash
pipx install ruff lizard   # or: brew install ruff, plus pipx install lizard
```

Without them the review still runs, in **best-effort** mode. The reviewer
checks the missing linter's rules by hand (ruff: R12 dead code in Python;
lizard: R1 length and R10 parameters in other languages). Findings keep
their usual severity, and each affected file also gets a WARNING.

**Severities:** MUST-FIX blocks the change, and SHOULD-FIX doesn't. WARNING
doesn't block it either (the review can still pass), but whoever ran the
review must show it to the user. The gate's JSON lists the warnings and
sets `needs_human_review: true`. The reviewer raises WARNINGs for:
- best-effort checks,
- files the pre-pass couldn't parse,
- anything else it couldn't review fully.

Optional repo overrides go in `.claude/readability-review.json`:

```json
{"max_function_lines": 60, "max_nesting_depth": 3, "max_parameters": 5,
 "max_comment_lines": 3, "exclude": ["migrations/*.py"]}
```

### Usage

```
/review-agents:readability-review-pipeline                  # current branch + uncommitted changes
/review-agents:readability-review-pipeline 123 --out .readability-review
```

For automated loops, always pass `--out`, then gate on the exit code:

```bash
python3 <plugin>/scripts/readability_gate.py --prepass .readability-review/prepass.json --result .readability-review/result.json
```

Any MUST-FIX finding (rules R1–R8) fails the gate. So does a missing git,
a pre-pass hit the reviewer didn't decide, a best-effort file without a
WARNING, or code changed after review. When `needs_human_review` is true,
show the `warnings` to a person even if the gate passed, or pass
`--block-on-warnings` to fail instead.

## Correctness reviewer

Standalone for now (no pipeline, verifier, or gate yet). It has no shell, so
give it a patch file of the change, including new files:

```bash
git add -N . && git diff main > /tmp/change.patch
```

Then ask Claude to run the `correctness-reviewer` agent on that patch, with
the PR description if there is one. It returns an intent ledger, the checks
it applied, findings with a concrete failure scenario for each, and a JSON
block. Any CRITICAL, HIGH, or MUST-FIX (mutation rules M1–M4) finding means
CHANGES_REQUESTED.

## Architecture reviewer

Standalone, like the correctness reviewer. Give it a patch file, plus
whatever context you have:

```bash
git add -N . && git diff main > /tmp/change.patch
```

Then ask Claude to run the `architecture-reviewer` agent on that patch.
Pass the PR description, paths to design docs or ADRs, and scale targets
(users, RPS, latency and availability goals) if you have them. Without
scale targets, scale findings come back conditional, and the expected
scale is listed as an open decision.

Verdicts: `NOT_APPLICABLE` (no architecture decision in the change),
`PASS`, `PASS_WITH_NOTES`, `NEEDS_DECISION` (a blocking question for a
person, not a fix), and `CHANGES_REQUESTED` (any CRITICAL or HIGH finding).
