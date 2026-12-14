# Security Reviewer: Research & Design Rationale

Researched December 2026 as the basis for
[`agents/security-reviewer.md`](../agents/security-reviewer.md). It records
where each check, exclusion, and threshold in that agent came from, so future
edits can be made against the sources rather than from memory. Source keys
(S1…) resolve in [Sources](#sources).

## Requirement origin

The owner required checks 1–8, plus authentication on every action and process
isolation:

1. Service-to-service authn/authz
2. Per-actor data access authorization
3. Untrusted input
4. User-controlled execution
5. Dependency vulnerabilities
6. Least privilege
7. Minimal exposure
8. PII exposure

They also required that **checks are applied only when relevant to the
change**. For example, a new endpoint triggers checks 1/2/8, and a UI-only
fix triggers nothing.

Checks 9–15 were added from the research below.

## Checks added beyond the owner's eight

| Agent check | Rationale | Sources |
|---|---|---|
| 3 (expanded): named injection sinks, XSS, deserialization, SSRF, XXE, path traversal | Generic "validate input" is too vague to review against. Every source enumerates specific sinks. CWE-79 (XSS) is #1, CWE-89 (SQLi) and CWE-78 (OS command) are in the top 10, and CWE-22, CWE-502, CWE-918 are in the 2025 Top 25. | S1, S9, S12, S14 V1, S17, S18 |
| 9: Authentication on every action, sessions, tokens | JWT/session flaws are OWASP API2 and ASVS V7/V9/V10. Middleware ordering is a common bypass. | S1, S13, S14 |
| 10: Secrets & cryptography | Hardcoded and insecure-fallback secrets, weak hashing, non-CSPRNG tokens, disabled TLS verification | S1, S9 A04, S14 V11, S18, S23 |
| 11: Browser trust boundaries (CSRF/CORS/cookies/postMessage) | CWE-352 is #3 in the 2025 Top 25. Covered by ASVS V3. | S14, S17, S18, S23 |
| 12: Fail-open & insecure defaults | New OWASP A10:2025 "Mishandling of Exceptional Conditions", plus Trail of Bits' insecure-defaults methodology | S9 A02, S11, S23 |
| 13: Business logic & concurrency | ASVS V2. Restricted to concrete request sequences per Anthropic's "no theoretical races" exclusion. | S1, S14 |
| 14: LLM / AI features | OWASP LLM Top 10 (2025): improper output handling, excessive agency, system-prompt leakage | S15, S16 |
| 15: Resource consumption (narrow) | OWASP API4/API6, CWE-770. Narrowed to unauthenticated costly paths because Anthropic excludes general DoS as noise. | S1, S13, S17 |

## Sharpening applied to the original eight

- **1:**
  - Token audience validation (ASVS 9.2.3–9.2.4)
  - Confused-deputy checks that authorize on the *originating* user
    (ASVS 8.3.3)
  - Treating third-party API responses as untrusted (API10)
  - SSRF as the egress side of service trust (API7)
- **2:** split into BOLA/IDOR (API1, CWE-639), BFLA (API5, CWE-862/863), and
  BOPLA/mass assignment (API3, ASVS 8.2.3).
- **4:** extension and content validation, zip-slip, decompression bombs, and
  storage outside the webroot (ASVS V5; CWE-434 is #12).
- **5:** widened to supply chain: Action SHA pinning, `pull_request_target`,
  expression injection, typosquatting (S10 A03:2025, S21).
- **6:** `GITHUB_TOKEN` scope (S21). LLM excessive agency (S15 LLM06).
- **7:** public bucket ACLs, `0o777`, debug endpoints, CORS (S13 API9, S23).
- **8:**
  - Header logging is dangerous and URL logging is generally safe (S4).
  - Error and stack-trace leakage (CWE-209, S11).
  - Return only required fields (ASVS 15.3.1).

## Relevance & false-positive control: what was adopted

| Agent mechanism | Adopted from |
|---|---|
| Diff-scoped: report only issues introduced by the change | Anthropic claude-code-security-review (S1, S2) |
| Skip generated, test, and docs files | S1, S3, S5 |
| Learn the repo's existing security machinery first, then flag bypasses | Anthropic's three-phase method (S1) |
| Triage table mapping change signals to checks, with N/A recorded | Trail of Bits differential-review risk triage (S22); the research recommended trigger-based gating |
| Refute-by-default verification with five conditions | Trail of Bits insecure-defaults verifier (S23) |
| One-sentence claim restatement before scoring | Trail of Bits fp-check, where "half of false positives collapse at this step" (S24) |
| Confidence ≥ 8/10 to report | Anthropic's 1–10 rescoring with a cutoff of 8 (S1) |
| Exclusion list (DoS, theoretical races, client-side authz, path-only SSRF, React XSS precedent, etc.) | S1 hard exclusions and precedents, S3 regex pre-filter |
| Severity tiers tied to exploitability | S1 HIGH/MEDIUM/LOW definitions, extended with CRITICAL |
| Concrete exploit scenario per finding | S1 output schema (`exploit_scenario`), S22 |

### Deliberate deviations from Anthropic's defaults

- **Outdated dependencies.** Anthropic excludes these (S1 rule 9) because SCA
  tools cover them. The owner explicitly requires check 5, so the agent runs
  locally available audit tools (`npm audit`, `pip-audit`, `osv-scanner`, …)
  on changed manifests. It refuses to cite CVEs from memory.
- **Resource exhaustion.** Anthropic excludes it entirely. Kept here as a
  narrow, MEDIUM-capped check 15, per OWASP API4.
- **Log exposure.** Anthropic excludes log spoofing and non-PII sensitive
  data. The agent keeps that exclusion but treats **PII and credentials in
  logs** as a first-class finding (owner requirement 8).
- **"Needs human verification" bucket.** HIGH-if-real findings at confidence
  6–7 are surfaced separately rather than silently dropped. This is a
  middle ground between Anthropic's hard cutoff and missing real issues.

## Sources

- S1 https://github.com/anthropics/claude-code-security-review/blob/main/.claude/commands/security-review.md
- S2 https://github.com/anthropics/claude-code-security-review/blob/main/claudecode/prompts.py
- S3 https://github.com/anthropics/claude-code-security-review/blob/main/claudecode/findings_filter.py
- S4 https://github.com/anthropics/claude-code-security-review/blob/main/claudecode/claude_api_client.py
- S5 https://github.com/anthropics/claude-code-security-review/blob/main/claudecode/github_action_audit.py
- S6 https://github.com/anthropics/claude-code-security-review/blob/main/README.md
- S7 https://github.com/anthropics/claude-code-security-review/tree/main/examples
- S8 https://support.claude.com/en/articles/11932705-automated-security-reviews-in-claude-code
- S9 https://top10.owasp.org/2025
- S10 https://top10.owasp.org/2025/0x00_2025-Introduction/
- S11 https://top10.owasp.org/2025/A10_2025-Mishandling_of_Exceptional_Conditions/
- S12 https://top10.owasp.org/2021
- S13 https://api-security.owasp.org/editions/2023/en/0x11-t10
- S14 OWASP ASVS 5.0.0: https://github.com/OWASP/ASVS/tree/master/5.0/en
- S15 https://genai.owasp.org/llm-top-10/
- S16 https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/
- S17 https://cwe.mitre.org/top25/archive/2025/2025_cwe_top25.html
- S18 https://docs.semgrep.dev/contributing/contributing-to-semgrep-rules-repository
- S19 https://github.com/github/codeql/blob/main/misc/suite-helpers/code-scanning-selectors.yml
- S20 https://docs.github.com/en/code-security/code-scanning/managing-your-code-scanning-configuration/codeql-query-suites
- S21 https://docs.github.com/en/actions/reference/security/secure-use
- S22 https://github.com/trailofbits/skills/tree/main/plugins/differential-review
- S23 https://github.com/trailofbits/skills/tree/main/plugins/insecure-defaults
- S24 https://github.com/trailofbits/skills/tree/main/plugins/fp-check

**Not covered by this research:** Snyk Code and Google's secure code review
guidance. The OWASP Code Review Guide and Microsoft SDL pages yielded no
usable checklist.
