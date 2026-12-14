# Security Reviewer: Architecture

Researched and decided December 2026. This records why the security review is
built the way it is, so it isn't re-litigated from memory. It is the companion
to [security-review-research.md](security-review-research.md), which covers
*what* is checked. This doc covers *how* the work is split across contexts.

## Decision

Use **one reviewer agent** that loads per-check detail only when the check
applies, plus **one fresh-context verifier per candidate finding**, plus a
**deterministic scanner pre-pass**. Do **not** use one agent per checklist.

```
security-review-pipeline (skill, runs in the main loop; the only entry point for automation)
 ├─ scripts/security_plan.py       deterministic: size, split decision, areas → plan.json
 ├─ preflight                       required CLIs + cve-mcp present, or fail closed
 ├─ scripts/security-scan.sh       deterministic: osv-scanner, gitleaks, semgrep (fixed set)
 ├─ agents/security-reviewer × areas, in parallel
 │                                 Opus, mode=candidates; triage → load applicable checks → candidates
 ├─ agents/security-reviewer (cross-area, only if boundary notes cross areas)
 ├─ agents/security-finding-verifier × candidates, in parallel
 │                                 Sonnet; refute-by-default, sees only claim + location
 └─ scripts/security_gate.py       deterministic: freshness + coverage + verdict → exit code
```

| Part | Status | Files |
|---|---|---|
| 1. Single reviewer loading checks on demand | Built | `agents/security-reviewer.md`, `references/security-checks/NN-*.md` |
| 2. Verifier per finding | Built | `agents/security-finding-verifier.md`, `skills/security-review-pipeline/SKILL.md` |
| 3. Splitting large diffs by code area | Built | `scripts/security_plan.py`, `scripts/security_gate.py`, area and cross-area modes in the reviewer |
| 4. Deterministic scanner pre-pass | Built | `scripts/security-scan.sh` |

## Why not one agent per checklist

- **The checks depend on each other.** One endpoint usually triggers
  checks 9 (authn), 2 (authz), 8 (PII), and 1 (service calls). All of them
  rely on the same understanding of the repo's auth machinery. Anthropic:
  multi-agent doesn't fit "domains that require all agents to share the same
  context or involve many dependencies between agents"
  ([multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)).
- **Splitting by problem type loses detail between agents.** Agents "split
  by problem type… engage in a 'telephone game'". In one comparison a single
  loop ran about 2× faster than the multi-agent version
  ([when to fold subagents](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop)).
- **Cost.** Multi-agent systems use about 15× the tokens of chat, against
  about 4× for a single agent
  ([multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)).
  Fifteen checklist agents would each read the same diff again.
- **Triage already prunes the work.** A typical PR triggers 3–5 checks, so a
  per-check orchestrator would add coordination without saving much.

## Why load checks on demand (part 1)

- Performance degrades as input grows, and related but irrelevant content
  ("distractors") hurts most. Results were "significantly higher" on focused
  prompts than full ones
  ([Chroma, Context Rot](https://www.trychroma.com/research/context-rot)).
  Checks that don't apply to a diff are exactly that kind of distractor.
- Instruction-following degrades as the number of instructions grows, with a
  bias toward instructions that appear earlier
  ([IFScale](https://arxiv.org/abs/2507.11538)). The checklists hold about
  150 sub-points in total. With on-demand loading, a review sees roughly
  30–50 of them.
- "Find the smallest set of high-signal tokens", and use just-in-time,
  progressive disclosure
  ([effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)).
- **Mechanism:** the agent body references
  `${CLAUDE_PLUGIN_ROOT}/references/security-checks/NN-*.md`. The plugins
  reference documents `${CLAUDE_PLUGIN_ROOT}` substitution in agent markdown
  bodies. A `Glob` fallback covers copies of the agent outside the plugin.

## Why a separate verifier per finding (part 2)

- A separate context is clearly justified for verification that "shouldn't
  share the implementer's blind spots"
  ([Claude Code best practices](https://www.anthropic.com/research/claude-code-best-practices)).
  Anthropic's own `claude-code-security-review` rescores each candidate in a
  separate parallel call with a cutoff of 8/10 (see research doc, S1/S4).
- A read-only review avoids Cognition's main objection to multi-agent setups,
  conflicting implicit *write* decisions
  ([Don't build multi-agents](https://cognition.com/blog/dont-build-multi-agents)).
  Verifiers only read.
- The verifier gets the claim, location, and exploit, but **not** the finder's
  reasoning. Refute-by-default and the claim restatement come from Trail of
  Bits' insecure-defaults and fp-check skills (research doc, S23/S24).
- **Thresholds:** the finder reports candidates at ≥6/10 (Anthropic's finder
  drops below 0.7). The verifier applies the final ≥8 cutoff. A failed
  verifier never drops a finding; Anthropic's filter likewise keeps findings
  when filtering fails.
- **Models:** the reviewer runs on Opus (deep reasoning over the whole
  change). Verifiers run on Sonnet (one narrow question per finding, and
  there can be many of them). If verifiers are seen wrongly refuting real
  findings, raise them to Opus first.
- **Where orchestration lives:** in a main-loop skill rather than inside the
  reviewer, because nested spawning from a plugin subagent couldn't be
  confirmed from verbatim documentation.

## Why a deterministic pre-pass (part 4)

- "Give the model an external, falsifiable target rather than trusting its
  self-report" (see `skill-authoring/references/agent-design-principles.md`
  §6). Advisory lookups and secret pattern matching are mechanical. Tools do
  them reliably; models hallucinate CVE IDs.
- **Scanner output is candidates only.** The scanners audit whole lockfiles
  and whole changed files, so the reviewer filters hits to lines the diff
  changed and verifies them like any other lead.
- **Safety:** the script installs nothing, writes only to its output
  directory, and redacts secrets (`gitleaks --redact`).
- **Fixed tool set, fail closed** (decided December 2026). An earlier
  version ran whichever scanners were installed, with per-ecosystem
  fallbacks (npm audit, pip-audit, and others). That made results depend on
  who ran the review, so it was rejected. Now:
  - git, jq, python3, osv-scanner, gitleaks, and semgrep are all
    **required**. A missing tool stops the review with install instructions
    (exit 3).
  - A scanner error also stops it (exit 4).
  - osv-scanner alone covers every lockfile ecosystem.
  - Tool versions are printed with every scan.
  - Remaining variance: tool versions, and the semgrep registry ruleset.
    Pin `SEMGREP_CONFIG` to a local rules file to remove the latter.

## CVE enrichment via `cve-mcp` (December 2026)

[mukul975/cve-mcp-server](https://github.com/mukul975/cve-mcp-server) is
bundled through the plugin's `.mcp.json` and required by preflight.

- **What it is used for:** osv-scanner decides *which* dependency versions
  have advisories (deterministic). `cve-mcp` adds *how dangerous* each one
  is: CVSS, EPSS, CISA KEV, and public PoC, via `triage_cve` and
  `bulk_cve_lookup`.
- **Severity rule** (check 5, also used by the verifier):
  - start from CVSS,
  - KEV-listed means at least HIGH,
  - a public PoC or EPSS ≥ 0.10 raises one level,
  - dev-only caps at MEDIUM,
  - code confirmed unreachable caps at LOW.

  The EPSS threshold is provisional.
- **Verifier:** the verifier re-checks dependency advisories with the same
  tools, instead of being unable to confirm them.
- **Least privilege:** agents list 8 read-only CVE tools in `tools:`. URL,
  IP, hash, and threat-intel tools aren't granted. Plugin subagents ignore
  `mcpServers` frontmatter, so the server is plugin-wide. The plugin README
  gives deny rules for the unused tools in the main session.
- **Risks accepted and mitigated:**
  - Third-party code with network access: install from a reviewed, pinned
    commit.
  - Data egress: public CVE/GHSA IDs and package names only.
  - Rate limits: optional `NVD_API_KEY`.
  - Token exposure: a dedicated no-scope `CVE_MCP_GITHUB_TOKEN`, never the
    user's main token.
- **Unverified:**
  - The exact plugin MCP tool-name prefix comes from summarized docs, and
    there is no live install yet.
  - The license is ambiguous (MIT vs. Apache-2.0).

## Splitting large diffs and enforcing it in automated loops (part 3)

**Principle:** anything that *must* happen is enforced by code, not by
prose. An orchestrator told "split if too large" judges size inconsistently
and sometimes skips steps. So the split decision, the split itself, and the
completeness check are deterministic. Models only review and verify.

**How the diff is split** (`security_plan.py`):

- **What counts:** only reviewable changes. Lockfiles count as zero lines;
  generated files, docs, tests, and binaries are excluded and listed with a
  reason. Untracked files are included.
- **When to split:** if the reviewable change exceeds the budget, which
  defaults to **1,500 changed lines or 30 files per area**. A repo can
  override this in `.claude/security-review.json`.
- **Infra and supply chain** (IaC, CI, containers, IAM/K8s/CloudFormation
  YAML detected by content, manifests, lockfiles) always form their own
  area(s) when splitting. They share little context with app code and are
  where checks 5, 6, 7, and 10 apply.
- **App code** is grouped by the nearest package manifest (the service) and
  its top-level source directory (e.g. `services/orders/src/api`). Groups
  are packed into areas in path order and never split unless a group alone
  exceeds the budget. An oversized group is chunked in path order, and a
  single file over budget gets its own area.
- **Context files:** every area gets the repo's auth, middleware, policy,
  and routing files as read-only context.
- **Cross-area changes:** area reviewers report findings only in their own
  files, but list interactions with other areas as **Boundary notes**. A
  single cross-area reviewer (checks 1, 2, 3, 9) runs only when a note
  points into another area.

**How the loop is forced to split** (defense in depth):

1. **One entry point.** Workflows call `security-review-pipeline`, never the
   reviewer directly. The reviewer's description says so.
2. **The plan decides.** The orchestrator spawns exactly one reviewer per
   entry in `plan.json`. Counting array entries is reliable; judging size is
   not.
3. **The reviewer refuses oversized input.** Without an assigned area it
   runs the planner's `--summary`, and over budget it returns
   `NEEDS_SPLIT` instead of a partial review. If the planner is unavailable
   it measures with `git diff --numstat` and still fails closed.
4. **The gate checks completeness.** `security_gate.py` compares
   `result.json` against `plan.json` and fails on:
   - any unreviewed area,
   - a failed cross-area review,
   - a verdict that contradicts the findings,
   - CHANGES_REQUESTED,
   - **code that changed after the plan** (a digest of the full diff,
     including untracked files).

   The outer loop acts on the gate's exit code, not on the model's prose.
   The pipeline's own artifact directory is left out of the digest, so it
   may live inside the repo.

**Provisional:** the 1,500-line / 30-file budget is a starting point, not
a sourced number. Tune it on real PRs, for example by comparing findings
from split and unsplit reviews of the same diffs.

**Not yet done:**
- Wiring the gate into the specs-to-PR workflow (#8).
- A hook that runs the gate when the agent finishes, for setups that don't
  go through #8.

## Audit against `agent-design-principles.md` (December 2026)

The pipeline was checked against
[skill-authoring/references/agent-design-principles.md](../../skill-authoring/references/agent-design-principles.md).

| Principle (section) | Before | Change |
|---|---|---|
| Review agents justify a subagent through **hard tool boundaries**, "a read-only review agent that structurally cannot edit files" (§1) | Reviewer and verifier had `Bash`, so read-only was only an instruction | **Removed `Bash` from both.** The planner writes `patches/full.patch` and `patches/<area>.patch` (`--patch-dir`), and the agents read those. Their tools are now Read, Grep, Glob, and read-only `cve-mcp` lookups, so they are read-only by construction. |
| Keep deterministic checks outside the model (§6) | The reviewer had a standalone mode that ran its own tool check, size guard, and scan, duplicating the pipeline | **Pipeline-only reviewer.** All deterministic steps (preflight, plan, patches, scan, gate) run only in the pipeline. Called directly, the reviewer returns `WRONG_ENTRY`. |
| Avoid conflicting instructions in one agent (§2 trigger 3) | Five branching modes: standalone/candidates × area/cross-area/none, plus size-guard fallbacks | Two modes remain (area, cross-area), with one reporting threshold (≥ 6, verifiers apply ≥ 8). The reviewer prompt went from 520 to 443 lines. |
| Effort is a separate cost lever; use at least `high` for intelligence-sensitive work (§3) | No `effort` set | `effort: high` on both agents. Security judgment is intelligence-sensitive. |
| Model per role (§3) | Opus reviewer, Sonnet verifier | Unchanged. This matches the mapping: Opus for "deep security audit", Sonnet for focused review work. |
| Subagents cost context when they return detailed results (§2) | Area reports were unconstrained prose | Reviewer output is told to be terse (no preamble or narration, detail only in findings). The agents can't write files, so returning a reference instead of the text isn't possible. |
| Skills for procedural knowledge, agents for isolation (§1) | — | Already compliant. The orchestrator is a skill in the main loop. The per-check detail is loaded on demand. Agents exist only for fresh context (reviewer) and unbiased verification (verifier). |
| Descriptions drive invocation (§1, progressive disclosure) | The reviewer said "use proactively", inviting direct calls that bypass the gates | Both agent descriptions now say "Internal to security-review-pipeline. Do not invoke directly." The skill is the single trigger surface. |
| Verifier separate from implementer (§6 pattern 1) | — | Already compliant (part 2). |

**Not applied:** a `PreToolUse` hook that blocks `git push` or `gh pr merge`
until `security_gate.py` passes (§6 pattern 2). A plugin-level hook would
fire in every repo where the plugin is installed. It belongs in the #8
specs→PR workflow, which owns the merge step.
