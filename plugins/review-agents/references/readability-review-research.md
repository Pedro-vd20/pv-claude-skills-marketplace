# Readability Reviewer: Rules and Sources

Where each rule in `agents/readability-reviewer.md` comes from, what was
left out and why, and what is still provisional. The agent does not load
this file. It is for maintainers.

Research was done in December 2026 by two Sonnet research subagents: one on
LLM-written comments, one on general code readability. The research agents
could not open some sources (PDFs, books), and those are marked
**unverified** below. Treat unverified items as expert consensus, not as
checked citations.

## The owner's hard rules (R1–R8)

R1–R8 are the owner's requirements, stated directly. Research only refined
how they are detected:

| Rule | Owner's requirement | Refinement from research |
|---|---|---|
| R1 | Functions ≤ 60 lines | Extracted parts should sit at one level of abstraction (Clean Code, via [study notes](https://rob-richardson.gitbook.io/software-engineering/clean-code/3-functions); the kernel's "do one thing", [Linux kernel coding style](https://www.kernel.org/doc/html/latest/process/coding-style.html)) |
| R2 | Descriptive variable names | Name length scales with scope; no letter-dropping abbreviations; no type in the name ([Google Python guide](https://google.github.io/styleguide/pyguide.html), [kernel style](https://www.kernel.org/doc/html/latest/process/coding-style.html), [Google review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html)). Positive boolean names (Boswell & Foucher, *The Art of Readable Code*, **unverified**) |
| R3 | Descriptive method names, private included | Names tell the truth and follow command–query separation; one word per concept (Clean Code, via [study notes](https://rob-richardson.gitbook.io/software-engineering/clean-code/3-functions), secondary) |
| R4 | Full annotations in dynamic languages, no exceptions (`Any` when the type can't be known) | Mirrors `lang-style/python-style`'s typing rules (pre-declare unpack targets). Annotates `self`/`cls` as well, and replaces lambdas with parameters by `def` |
| R5 | Docstrings on public API | Interface, not implementation ([Ousterhout, CS190 notes on comments](https://web.stanford.edu/~ouster/cgi-bin/cs190-winter18/lecture.php?topic=comments)). Don't restate the signature ([PEP 257](https://peps.python.org/pep-0257/)). Don't repeat annotated types; no return section for `None`; the raises section matches the contract ([Google Python guide](https://google.github.io/styleguide/pyguide.html)). Summary isn't "This method…" ([Google Java guide §7.2](https://google.github.io/styleguide/javaguide.html)). Trivial accessors need no doc ([Google Java guide §7.3.1](https://google.github.io/styleguide/javaguide.html)) |
| R6 | Declare near use | Flag when first use is more than 10 lines after the declaration, with unrelated statements between (confirmed by the owner) |
| R7 | Succinct, local, why-only comments | See the LLM comment failure modes below |
| R8 | DRY | Extended to re-implementing existing repo helpers (see R8 evidence). Tests may repeat for clarity (DAMP) |

### LLM comment failure modes (added to R7)

| Failure mode | Source |
|---|---|
| Narrating the edit ("now uses", "added for the fix") | [Cursor forum thread](https://forum.cursor.com/t/how-to-tell-the-model-not-write-unnecessary-comments/105136); [dev.to, "The comments are not for you"](https://dev.to/juliantellez/the-comments-are-not-for-you-1jp) |
| Mentioning the user, request, or task | [dev.to, "The comments are not for you"](https://dev.to/juliantellez/the-comments-are-not-for-you-1jp) |
| Resume notes for the agent itself | same |
| Stale comments next to changed code | [dev.to, "Comments considered harmful"](https://dev.to/newellpaul/comments-considered-harmful-3oc2): in a small probe (two fixtures, ten runs per model, so anecdotal), later sessions "fixed" correct code to match a stale comment |
| Restating the code | [Ousterhout](https://web.stanford.edu/~ouster/cgi-bin/cs190-winter18/lecture.php?topic=comments); [Stack Overflow blog](https://stackoverflow.blog/2021/12/23/best-practices-for-writing-code-comments/); [Google Python guide](https://google.github.io/styleguide/pyguide.html) |
| Comment instead of extracting a block | [Stack Overflow blog](https://stackoverflow.blog/2021/12/23/best-practices-for-writing-code-comments/) |
| Comments added to code the change didn't modify | Community summaries of Claude Code's system prompt (**secondary**; see [Piebald-AI/claude-code-system-prompts](https://github.com/Piebald-AI/claude-code-system-prompts)) |
| Structured TODOs | [Google Python guide](https://google.github.io/styleguide/pyguide.html) |
| Hedging, emoji, promotional words, banners | **House rules.** No authoritative source found; they follow from "comments should dispel confusion" ([Stack Overflow blog](https://stackoverflow.blog/2021/12/23/best-practices-for-writing-code-comments/)) |

## Added rules (R9–R13, SHOULD-FIX)

These rules are additions, not owner requirements, so they never block on
their own.

- **R9 Flat control flow.**
  - Max 3 nesting levels: [Linux kernel coding style](https://www.kernel.org/doc/html/latest/process/coding-style.html), which matches `python-style`.
  - Cognitive complexity: SonarQube's default threshold is 15 (rule S3776), clang-tidy's is 25 ([clang-tidy docs](https://clang.llvm.org/extra/clang-tidy/checks/readability/function-cognitive-complexity.html)). An LLM can't score it reliably by hand, so the agent applies it only as a qualitative "branchy and nested" signal. The [Sonar whitepaper](https://www.sonarsource.com/docs/CognitiveComplexity.pdf) wasn't readable, so the increment rules are **unverified**.
  - A 2026 study ranks excessive complexity the top readability issue in LLM code ([arXiv 2605.13280](https://arxiv.org/pdf/2605.13280), excerpt only, **unverified**).
- **R10 Readable conditions and expressions.**
  - Nested ternaries and multi-clause comprehensions: [Google Python guide](https://google.github.io/styleguide/pyguide.html).
  - Explaining variables: Boswell & Foucher (**unverified**).
  - Flag arguments and parameter count: Clean Code, via [study notes](https://rob-richardson.gitbook.io/software-engineering/clean-code/3-functions), with a [counterpoint](https://bugzmanov.github.io/cleancode-critique/chapter_35).
  - Magic numbers: matches `python-style`.
- **R11 No over-engineering or needless defensive code.**
  - "Be especially vigilant about over-engineering": [Google review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html).
  - Pass-through methods are a design red flag: [Ousterhout, modular design notes](https://web.stanford.edu/~ouster/cgi-bin/cs190-winter18/lecture.php?topic=modularDesign).
  - LLM verbosity drift: [arXiv 2511.13972](https://arxiv.org/pdf/2511.13972v1.pdf), excerpt only, **unverified**.
  - LLM code has more smells than human reference solutions: [arXiv 2510.03029](https://arxiv.org/abs/2510.03029).
- **R12 No dead code.** Commented-out code is a widely cited Clean Code heuristic (**not fetched**).
- **R13 The diff contains only the change.**
  - Don't mix large style changes with functional changes, and keep the file's existing conventions: [Google review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html).

**R8 evidence for reusing repo helpers.**

- GitClear's 2025 report (211M changed lines) found:
  - copy/pasted lines rose from 8.3% to 12.3% between 2021 and 2024,
  - "moved" lines, a proxy for refactoring, fell from 25% to under 10%.

  Sources: [GitClear](https://www.gitclear.com/write_only_mode_ai_research), [DevClass](https://www.devclass.com/ai-ml/2025/02/20/ai-is-eroding-code-quality-states-new-in-depth-report/1626250).
- GitClear sells code analytics, so it has an interest in this finding. DORA 2024 reported a conflicting result.

## Considered and left out

- **Formatter territory:** line length, indentation, import order, blank lines. Formatters enforce these deterministically.
- **Local-variable count** (kernel: 5–10): noisy, and largely covered by R1 and R6.
- **Function ordering (stepdown rule):** no objective test; unverified source.
- **File length cap:** no sourced number.
- **Long call chains, "clever" one-liners beyond R10:** no threshold in any source.
- **Test structure (arrange/act/assert):** belongs to the planned `testing-practices` skill.
- **Mutable shared state:** a design concern, for the design and architecture agent (#4).
- **Docstring imperative vs. descriptive mood:** sources disagree ([PEP 257](https://peps.python.org/pep-0257/) prefers imperative; Google allows either if consistent). The agent defers to the file's existing style instead.

## Owner decisions (December 2026)

- **R1:** the 60 lines are counted after the docstring. Decorators and the
  docstring are not counted.
- **R4:** no exceptions. Annotate everything, using `Any` when the type
  can't be known, such as a value from an unannotated third-party module.
  Two places can't take an annotation at all:
  - comprehension variables, whose type comes from the annotated iterable;
  - `except … as e`, whose type is the class the clause names.
  Lambdas with parameters are replaced by an annotated `def`.
- **R6:** more than 10 lines between declaration and first use, with
  unrelated statements in between.
- **Effort:** `medium`.

## Open questions and provisional choices

- **R10 parameter limit of 5.** Clean Code says more than 3 needs justification; linters default to 5–7.
- **Model and effort.** Pinned to `claude-sonnet-5-5` with `effort: medium`, both the owner's choice. Revisit if trial runs miss findings.
- **Large diffs.** No splitting yet. The agent reviews the whole patch in one context. If that proves too much, reuse `scripts/security_plan.py`'s area split and pass a `Scope` per area.
- **No verifier.** Readability findings are cheaper to check than security findings, so there is no refute-by-default verifier. Revisit if real runs show many false positives.
- **Pre-pass coverage.** Instance attributes (`self.x = …`) and non-Python dynamic languages are still left to the agent for R4. Nesting (R9) is exact only for Python. The R7 phrase lists are first drafts; tune them on real PRs.

## Audit against `agent-design-principles.md` (December 2026)

The agent was checked against
[skill-authoring/references/agent-design-principles.md](../../skill-authoring/references/agent-design-principles.md).

| Principle (section) | Status | Notes |
|---|---|---|
| An agent, not a skill, only for isolation, a distinct persona, or hard tool boundaries (§1) | Compliant | All three apply: a fresh reviewer that doesn't share the implementer's reasoning, and a read-only tool boundary. |
| Read-only enforced by construction (§1) | Compliant | `tools: Read, Grep, Glob` and a `disallowedTools` backstop. Input arrives as a patch file, since the agent has no shell. |
| Verifier separate from implementer (§6 pattern 1) | Compliant | The agent sees only the patch and the repo, never the author's reasoning. No per-finding verifier (see open questions). |
| Model per role (§3) | Compliant | Sonnet, the documented default for review subagents. Pinned to `claude-sonnet-5-5`. |
| Effort as a separate lever (§3) | Deliberate deviation | The doc says use at least `high` for intelligence-sensitive work and `low` for simple subagents. The owner chose `medium`: readability is less intelligence-sensitive than security. Revisit if trial runs miss findings. |
| Subagent results cost the caller's context (§2) | Compliant | Terse output: no preamble, one line per "Why" cell, repeated violations of one rule grouped into one finding. |
| Avoid instruction overload (§2 trigger 3) | Acceptable | 13 rules, about 390 lines, all of which apply to most source files. On-demand loading (like the security checks) would save little. Revisit if non-Python language detail grows. |
| Wire claims to a command, not the model's judgment (§6) | **Fixed** | `readability_prepass.py` measures R1, R4, R5, R9, and R10 exactly for Python (AST), R1 and R10 for other languages (lizard), R12 via ruff, and R7 comment patterns. Without ruff or lizard it runs in best-effort mode with WARNINGs; without git it fails closed. Exact hits can't be dismissed. `readability_gate.py` checks freshness, that every hit was decided, severity tiers, and verdict consistency. The agent is pipeline-only, like the security reviewer. |

**Applied in this audit:**
- R1 computes length from `Read` line numbers with an explicit formula
  instead of counting by eye, for languages the pre-pass doesn't cover.
- A deterministic pre-pass plus a gate, chosen by the owner.
- **Missing linters (owner's decision, revised).** At first the pipeline
  failed closed without ruff and lizard. The owner then chose best effort:
  - the pre-pass marks the run DEGRADED and lists the rules and files the
    missing linter would have checked;
  - the agent checks those by hand, and its findings keep their usual
    severity;
  - each affected file gets a WARNING;
  - the gate requires those warnings but doesn't fail on them, and sets
    `needs_human_review` so they reach a person (`--block-on-warnings`
    restores fail-closed).

  Only a missing git still stops the run, because there is no diff without
  it. This trades the security pipeline's "reproducibility beats
  convenience" for availability, with the gap made visible.
- Python enum members are exempt from R4's variable check, because the
  typing spec forbids annotating them.
