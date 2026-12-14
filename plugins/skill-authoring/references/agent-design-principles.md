# Agentic Engineering: Guiding Principles for Skills, Agents, MCP, and Deterministic Verification

Researched December 2026, sourced primarily from Anthropic's own documentation and
engineering posts (secondary sources are explicitly labeled). Read this before
building a new skill, agent, or MCP integration for this marketplace — it's the
decision framework behind the plugin categories already chosen
(`lang-style`/`testing-practices` as skills, `review-agents` as dedicated agents,
`coding-workflows` as the place verification gates live).

## Contents

1. [Skills vs. Agents — which one to write](#1-skills-vs-agents--which-one-to-write)
2. [When to deploy a subagent](#2-when-to-deploy-a-subagent)
3. [Choosing a model for a subagent](#3-choosing-a-model-for-a-subagent)
4. [MCP vs. subagent](#4-mcp-vs-subagent)
5. [Popular MCP servers for software development](#5-popular-mcp-servers-for-software-development)
6. [Combining agents with deterministic scripts](#6-combining-agents-with-deterministic-scripts)

---

## 1. Skills vs. Agents — which one to write

**Default to a Skill.** A Skill is the right tool when the need is domain
expertise — procedural knowledge, rules, and judgment calls a specialist would
hold — not a separate execution context: "use Skills when the agent needs to
know how a team does work, like the steps, rules, and judgment calls a
specialist subagent's prompt used to hold."
([Anthropic: When to fold subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop))

Anthropic's Applied AI team found, across several enterprise deployments, that
**a single agent with skills frequently outperformed both the
one-prompt-for-everything design and the dedicated-subagent design** on
quality, and often at lower cost and latency per task. (Same source.) This is
a direct argument against reaching for a new subagent by default — the base
case should be "load a skill into the existing loop," not "spin up a
specialist."

Why skills scale cheaply: progressive disclosure. Only a skill's name and
description preload into the system prompt; the full `SKILL.md` and any
bundled reference files load only when the task calls for them, so
comprehensive reference material "incurs no context penalty until actually
read."
([Agent Skills best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices))
Skills "package domain expertise as reusable, modular components that
generalist agents can dynamically load" — composability over proliferating a
specialized agent per use case.
([Equipping agents for the real world with Agent Skills](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills))

**Write an Agent (subagent) instead when the task genuinely needs:**
- Its own **isolated context window** — so noisy exploration (search results, test output, logs) doesn't pollute the main thread.
- A genuinely distinct **system prompt or persona** — e.g. a review agent whose entire job is to *not* inherit the implementer's reasoning.
- Hard **tool-permission boundaries** enforced per task — e.g. a read-only review agent that structurally cannot edit files.

Claude Code's own docs state the rule of thumb directly: choose Skills over
subagents whenever "you want reusable prompts or workflows that run in the
main conversation context rather than isolated subagent context."
([Claude Code subagents docs](https://code.claude.com/docs/en/sub-agents))

**How this maps onto this marketplace:** `lang-style` and `testing-practices`
are correctly skills — they're procedural knowledge the main loop should load
on demand, not a reason to isolate context. `review-agents` are correctly
dedicated agents — a fresh reviewer that doesn't inherit the implementer's
reasoning is the one case this research explicitly calls out as justified.

---

## 2. When to deploy a subagent

The primary rationale for a subagent is **context isolation, not division of
labor by role.** Anthropic's Claude Code best-practices post recommends
subagents mainly during investigation: "This is the part of the workflow
where you should consider strong use of subagents, especially for complex
problems," to "verify details or investigate particular questions," which
"preserve[s] context availability without much downside."
([Claude Code: Best practices for agentic coding](https://www.anthropic.com/research/claude-code-best-practices))

**Good uses:**
- **Verification that shouldn't share the implementer's blind spots.** "Have one Claude review the first Claude's work" — "this separation often yields better results than having a single Claude handle everything." (Same source.)
- **Side-quests whose detailed output you don't need in the main thread** — gathering context, running searches, reading large files — a subagent absorbs the verbose output and returns only the distilled answer.

**Costs to weigh before spawning one:**
- **Cold start** — a non-forked subagent "starts fresh and may need time to gather context" (no shared history).
- **Lossy handoffs** — detail gets lost in the back-and-forth between agents.
- **Multiplied context cost** — "running many subagents that each return detailed results can consume significant context," so parallel fan-out isn't free.
([Claude Code subagents docs](https://code.claude.com/docs/en/sub-agents); [When to fold subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop))

**The explicit over-use warning:** organizations that give every team its own
subagent "end up with hundreds of overlapping subagents with no enforced
standards," and one benchmark found a single-agent loop ran **roughly 2x
faster** than an equivalent multi-agent harness.
([When to fold subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop))

That source gives three legitimate triggers for reaching for a subagent —
treat anything outside this list as a reason to fold the work back into a
skill or the main loop instead:

1. Measurable quality degradation from context bloat in a single loop.
2. Tasks that genuinely need to run in parallel with fresh, disposable context windows.
3. A single agent struggling to pick the right tool/skill amid conflicting instructions.

---

## 3. Choosing a model for a subagent

Current model lineup (Anthropic Claude API, cached against the model catalog
as of this research):

| Model | ID | Context | Input / Output $ per MTok | Positioning |
|---|---|---|---|---|
| **Fable 5** | `claude-fable-5` | 1M | $10 / $50 | Anthropic's most capable widely-released model, for the most demanding reasoning and longest-horizon agentic work |
| **Opus 5** | `claude-opus-5` | 1M | $5 / $25 | Default flagship — complex agentic coding and long-horizon work at half Fable's cost |
| **Sonnet 5** | `claude-sonnet-5` | 1M | $3 / $15 (intro $2/$10 through 2026-08-31) | Near-Opus quality on coding/agentic work at a lower price — the workhorse tier |
| **Haiku 4.5** | `claude-haiku-4-5` | 200K | $1 / $5 | Fastest and cheapest — simple, high-volume, latency-sensitive work |

**Correction to a common assumption:** "Fable" is not a lightweight or cheap
tier — it's the opposite. It's Anthropic's **most capable and most expensive**
model, intended for the hardest reasoning and the longest-horizon agentic
runs; individual requests on hard tasks can run many minutes.
(Anthropic Claude API model catalog / migration guide, platform.claude.com)

**Anthropic's own guidance explicitly names subagents in the *effort* dimension**
— a separate lever from model choice: "Use a minimum of `high` for
intelligence-sensitive work, `max` when correctness matters more than cost,
and **`low` for subagents or simple tasks**."
([Effort parameter docs](https://platform.claude.com/docs/en/build-with-claude/effort))
This means subagent cost has two independent knobs — which model tier, and
what effort level within that model — and both are worth tuning rather than
assuming "cheaper model" is the only lever.

**Practical mapping for Claude Code subagents** (synthesis, not an official
rule — validate against your own cost/quality tradeoffs):

- **Simple, mechanical, high-volume subagent** (a quick format check, a one-off lookup) → **Haiku 4.5**, low effort.
- **Default for most review/workflow subagents** (code review, test-writing, spec analysis — most of this marketplace's `review-agents`) → **Sonnet 5**.
- **The hardest reasoning step in a chain** (deep security audit, architecture review, root-causing a gnarly production bug) → **Opus 5**.
- **Reserve Fable 5** for a subagent you've specifically identified as bottlenecked by reasoning depth on a genuinely long-horizon task — it's the most expensive tier and runs longest per turn, so it should be a deliberate choice, not a default upgrade.

---

## 4. MCP vs. subagent

**What each actually is.** MCP is a client-server protocol: an MCP host (e.g.
Claude Code) runs one MCP client per connected server; servers expose
**tools, resources, and prompts** over JSON-RPC via stdio (local) or
Streamable HTTP (remote) transport. Any MCP-compatible client — Claude Code,
Claude Desktop, VS Code, Cursor, etc. — can reuse the same server.
([MCP Architecture](https://modelcontextprotocol.io/docs/learn/architecture);
[Anthropic: Introducing MCP](https://www.anthropic.com/news/model-context-protocol))

A Claude Code **subagent** is a separate Claude instance with its own context
window, system prompt, and tool allowlist, defined as a markdown file under
`.claude/agents/`. It's Claude-Code-specific — not portable to other MCP
hosts — and exists to isolate context/reasoning, not to expose a capability
to other tools.
([Claude Code subagents docs](https://code.claude.com/docs/en/sub-agents))

**Decision framework:**
- **Use an MCP server** when the capability is access to an external system (an API, a database, a SaaS product) that other tools/clients — not just this Claude Code session — would also want to call, or that needs a persistent/stateful connection.
- **Use a subagent** when the capability is a Claude-specific workflow needing isolated reasoning/context that doesn't need to be exposed outside this session.
- **Use a skill** (no new tool access at all) when it's pure procedural knowledge.

**Tradeoffs documented by Anthropic/MCP:**

| Dimension | MCP server | Subagent |
|---|---|---|
| Reusability | Only mechanism usable by *other* MCP hosts besides Claude Code — the core value proposition of the protocol | Claude-Code-specific |
| Context/token cost | Every connected server's tool schemas load into context; Claude Code docs recommend tool search or only connecting servers you actively use | Context cost is per-invocation, scoped to that subagent's own window |
| Latency | Per-request/connection overhead; long-running calls (>2 min) auto-background | Initialization + inter-agent handoff latency |
| Security surface | Untrusted servers — especially ones fetching external content — are a documented prompt-injection/exfiltration vector; mitigate with deny-rules (`denyMcpTools`) and scoping | Scoped via `tools`/`disallowedTools` allowlists and `permissionMode`, enforced per agent |
| Statefulness | The MCP data-layer protocol is explicitly stateless per request | N/A — scoped to the subagent's own run |
| Maintenance | Needs connection/reconnect/backoff logic and version negotiation | Just markdown + YAML, reusable by filesystem scope |

([Claude Code MCP docs](https://code.claude.com/docs/en/mcp);
[Claude Code subagents docs](https://code.claude.com/docs/en/sub-agents))

**Not mutually exclusive:** a subagent can be scoped its own MCP servers —
even ones hidden from the main thread, to avoid polluting its context — and
skills can preload into a subagent's startup context.
([Claude Code subagents docs](https://code.claude.com/docs/en/sub-agents))

---

## 5. Popular MCP servers for software development

Official/maintained servers worth knowing about for a coding-focused setup:

- **GitHub** — repos, issues, PRs, Actions via GitHub's API. [github/github-mcp-server](https://github.com/github/github-mcp-server)
- **Atlassian** (Jira/Confluence/Bitbucket/Compass) — official remote MCP, OAuth 2.1. [atlassian/atlassian-mcp-server](https://github.com/atlassian/atlassian-mcp-server)
- **Linear** — official remote MCP for issue tracking, read-write or read-only mode. [linear.app/docs/mcp](https://linear.app/docs/mcp)
- **Sentry** — official MCP for errors, traces, performance data. [docs.sentry.io/ai](https://docs.sentry.io/ai/)
- **Playwright** (Microsoft, official) — real-browser automation/testing. [microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp)
- **Figma Dev Mode MCP** — structured design context for AI-generated code. [developers.figma.com](https://developers.figma.com/docs/figma-mcp-server/local-server-installation/)
- **Context7** (Upstash) — up-to-date library/framework documentation lookup by ID. [upstash/context7](https://github.com/upstash/context7)
- **Filesystem, Git, Memory, Sequential Thinking, Fetch** — active official reference servers: local file access, local repo read/manipulate, cross-session knowledge-graph storage, structured multi-step reasoning scaffolds, and web content retrieval, respectively. [modelcontextprotocol/servers](https://github.com/modelcontextprotocol/servers)

**Caveat — check before depending on these:** Slack, Puppeteer, PostgreSQL,
SQLite, GitLab, Google Drive/Maps, Brave Search, and Redis were official
reference servers but have been **archived**
([modelcontextprotocol/servers-archived](https://github.com/modelcontextprotocol/servers-archived)).
Slack is reportedly maintained externally now, but that could not be
independently verified against a primary source. Postgres/SQLite have no
single verified official successor — check the
[official MCP Registry](https://registry.modelcontextprotocol.io/) for
current maintained alternatives before building on either.

---

## 6. Combining agents with deterministic scripts

**Core principle:** give the model an external, falsifiable target rather
than trusting its self-report. This is the single highest-leverage practice
Anthropic names for agentic coding: "Claude performs best when it has a clear
target to iterate against — a visual mock, a test case, or another kind of
output."
([Claude Code: Best practices for agentic coding](https://www.anthropic.com/research/claude-code-best-practices))

**Pattern 1 — separate the verifier from the implementer.** The same source
recommends "having one Claude review the first Claude's work" — "this
separation often yields better results than having a single Claude handle
everything." This is the agent-level version of the principle; §2 above
covers when that verifier should be a subagent.

**Pattern 2 — hooks as a mechanical, model-independent gate.** Claude Code's
hooks system defines exact exit-code semantics:

| Exit code | Effect |
|---|---|
| `0` | Success (optionally with structured JSON control) |
| `2` | **Hard block** — a `PreToolUse` hook blocks the tool call outright; a `UserPromptSubmit` hook rejects the prompt. The hook's stderr is fed back to Claude as the reason. |
| other non-zero | Non-blocking failure, logged for the user but doesn't halt execution |

([Claude Code hooks reference](https://code.claude.com/docs/en/hooks))

The two hook types play different roles:
- **`PreToolUse`** runs *before* the tool call — the right place for a hard gate that must never be crossed (e.g. blocking a `git push`/`git commit` tool call until the type-checker and test suite both pass).
- **`PostToolUse`** runs *after* the tool call already succeeded — it can't undo the edit, so `exit 2` here only reports the failure back to Claude as feedback for the next turn, not a retroactive block. The docs' own example is exactly this: a `PostToolUse` hook matched on `Edit|Write` that runs a lint check after every file write.

**Pattern 3 — the explore → plan → code → commit workflow's verification
step.** Claude is told to run the deterministic check (tests, build, lint)
and *confirm* pass/fail, rather than asserting success in prose — the test
runner or compiler is the gate, not the model's narrative. (Same best-practices
source.)

**Concrete examples for this marketplace:**

- A `PostToolUse` hook running `ruff`/`mypy` (or the equivalent for other
  languages as `lang-style` grows) after every edit, feeding failures back to
  Claude automatically. This **complements**, not replaces, the `lang-style`
  skill — the skill teaches *why* and *what* the style is; the hook enforces
  it mechanically on every write, independent of whether the model remembers
  to apply it.
- A `PreToolUse` hook blocking any `git commit`/`git push` tool call until
  `pytest`/`tsc --noEmit` (or the project's equivalent) passes — the
  deterministic backstop for the `coding-workflows` spec-to-PR agent, so the
  loop structurally cannot claim "done" against a red test suite.
- More generally: whenever an agent in `review-agents` or `coding-workflows`
  claims a task is complete, prefer wiring that claim to a command it (or a
  hook) can actually run — compiler, linter, test suite — over trusting the
  agent's own judgment that the work is finished. This is the single
  principle behind every example above; hooks are just the mechanical,
  always-on way to enforce it versus relying on a prompt instruction alone.

---

## Sources

- [Claude Code: Best practices for agentic coding](https://www.anthropic.com/research/claude-code-best-practices)
- [Agent Skills best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)
- [Equipping agents for the real world with Agent Skills](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills)
- [Claude Code subagents docs](https://code.claude.com/docs/en/sub-agents)
- [When to fold subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop)
- [Claude Code hooks reference](https://code.claude.com/docs/en/hooks)
- [MCP Architecture](https://modelcontextprotocol.io/docs/learn/architecture)
- [Anthropic: Introducing MCP](https://www.anthropic.com/news/model-context-protocol)
- [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)
- [Official MCP Registry](https://registry.modelcontextprotocol.io/)
- [modelcontextprotocol/servers](https://github.com/modelcontextprotocol/servers) (and [servers-archived](https://github.com/modelcontextprotocol/servers-archived))
- [Effort parameter docs](https://platform.claude.com/docs/en/build-with-claude/effort)
- Anthropic Claude API model catalog (platform.claude.com/docs/en/about-claude/models/overview)
