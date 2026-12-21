# Correctness Reviewer: Checks and Sources

Where each check in `agents/correctness-reviewer.md` and
`references/correctness-checks/` comes from, and what is still open. The
agent does not load this file. It is for maintainers.

Research was done in December 2026 by one Opus research subagent. Items
marked **from tool docs** come from well-known rule names that were not
re-fetched during that run.

## The owner's requirements

| Item | Owner's requirement | Refinement from research |
|---|---|---|
| Intent check | Read PR description, docstrings, names, comments to learn what code is *meant* to do; check it does that | Misinterpreted intent is the largest bug class in LLM code (below), so it runs first, as an intent ledger. Sources ranked; disagreements between sources reported separately |
| Off-by-one in loops | — | Widened to all boundaries: slices, ranges, pagination, comparisons, 0/1-based indexing (check 3) |
| Non-exhaustive if/match | — | Added missing `else` returning implicit `None`, new enum variants, overlapping/gappy conditions, state machines, HTTP status ranges (check 3) |
| Race conditions | — | Split into atomicity, order, multi-variable, check-then-act across `await`, cross-process/DB (check 7), per Lu et al. |
| Deadlocks | — | Widened to blocking bugs: channels, pool exhaustion, lock held across I/O, non-reentrant re-acquire (check 7), per Tu et al. |
| Uncaught exceptions / IO exceptions | — | Merged and reframed as "error handling missing **or wrong**" plus external boundaries (check 5), per Yuan et al. |
| M1–M4 mutation rules | Stated directly by the owner (2026-12-20); see check 6 | None: these are requirements. Research only supplied the related bug classes at the bottom of check 6 (mutable defaults, late binding, aliasing) |

Owner decisions recorded in check 6:

- Immutability is a contract on behavior, not types. No defensive copies or
  read-only wrapper types are required in Python.
- Loop-scoped variables may mutate inside the loop; counters and
  accumulators may mutate in the loop and be used after it, but not mutated
  after it.
- Returning lock-guarded state needs no snapshot: a read-only comment, and
  the owner swaps references instead of mutating in place.
- Code as a whole treats lists as read-only.

## Empirical evidence

| Source | Used for |
|---|---|
| Yuan et al., "Simple Testing Can Prevent Most Critical Failures", OSDI '14 ([;login: summary](https://www.usenix.org/publications/login/feb15/yuan), [project](https://www.eecg.utoronto.ca/failureAnalysis/)) | 92% of catastrophic failures from mishandled explicitly-signalled errors; 35% trivial (empty/log-only handler, abort on general exception, TODO in handler). Basis of check 5 |
| Karampatsis & Sutton, ManySStuBs4J, MSR '20 ([paper](https://ar5iv.arxiv.org/html/1905.13334)) | Frequencies of single-statement bugs: wrong variable ~13–15%, wrong function same args ~6%, literal ~4%, swapped args, wrong receiver, operator, negation. Basis of check 2 |
| Lu et al., "Learning from Mistakes", ASPLOS '08 ([pdf](https://www.cs.columbia.edu/~junfeng/08fa-e6998/sched/readings/concurrency-bugs.pdf)) | Atomicity and order violations dominate; 34% multi-variable; 92% triggered by ordering ≤ 4 accesses. Basis of check 7 and the "concrete interleaving" requirement |
| Tu et al., Go concurrency study, ASPLOS '19 ([pdf](https://songlh.github.io/paper/go-study.pdf)) | 58% of Go blocking bugs are message passing. Channel items in check 7 |
| Tambon et al., bugs in LLM-generated code, 2024 ([arXiv](https://arxiv.org/html/2403.08937v2)) | Misinterpretation 20.8%, missing corner case 15.3%, hallucinated object, placeholders, prompt-biased, wrong input type 5.9%. Basis of check 1 |
| CodeRabbit, AI vs. human PRs ([blog](https://coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report)), vendor data | ~1.75× logic issues, ~2× error-handling and concurrency issues in AI-co-authored PRs |
| IBM Orthogonal Defect Classification ([overview](https://en.wikipedia.org/wiki/Orthogonal_Defect_Classification)) | Top-level frame: Assignment, Checking, Algorithm, Timing, Interface. Check 10 covers Interface |
| Mäntylä & Lassenius, TSE '09 ([summary](https://mmantyla.github.io/wiki/What+Types+of+Defects+Are+Really+Discovered+in+Code+Reviews%253F.html)) | ~75% of human review findings are evolvability, not functional. Why the agent excludes style and performance explicitly |
| CWE Top 25, 2025 ([list](https://cwe.mitre.org/top25/archive/2025/2025_cwe_top25.html)) | NULL dereference (check 4), integer overflow (check 9), use-after-free (check 8) |

## Tools whose rule sets informed the checks

- **Error Prone** ([bug patterns](https://errorprone.info/bugpatterns)):
  reference equality on boxed values, `equals` without `hashCode`, `== NaN`,
  impossible comparisons, ignored return values, `DeadException`, infinite
  recursion, unmodified loop conditions, invalid timezone IDs.
- **Infer** ([issue types](https://fbinfer.com/docs/all-issue-types)): null
  dereference, resource leak, deadlock, lock consistency, uninitialized
  values, dead stores.
- **Clippy `correctness`** ([index](https://clippy.rust-lang.org/master/index.html)):
  impossible comparisons, failed swaps, `async_yields_async`, char vs. byte
  indexes; `eq_op`, `ifs_same_cond`, `never_loop` (from tool docs).
- **flake8-bugbear / ruff** ([README](https://raw.githubusercontent.com/PyCQA/flake8-bugbear/main/README.rst)):
  B006 mutable defaults, B023 late binding, B904 `raise … from`; B012
  `return` in `finally` (from tool docs).
- **ESLint / typescript-eslint** (from tool docs): `use-isnan`,
  `no-self-compare`, `no-unsafe-finally`, `require-atomic-updates`,
  `no-floating-promises`, `no-misused-promises`,
  `switch-exhaustiveness-check`.
- **SpotBugs** (from tool docs): CORRECTNESS and MT_CORRECTNESS categories,
  double-checked locking, inconsistent synchronization.

## Review methodology

| Practice | Source | Where in the agent |
|---|---|---|
| Diff-scoped; pre-existing issues separate | Anthropic `/code-review` ([source](https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/plugins/code-review/commands/code-review.md)), Qodo PR-Agent ([prompt](https://raw.githubusercontent.com/qodo-ai/pr-agent/main/pr_agent/settings/pr_reviewer_prompts.toml)) | Hard rules |
| Concrete trigger scenario per finding | Qodo (9–10 = "verified + concrete trigger"); community reviewer agents | Step 5 claim sentence |
| Confidence rubric with a cutoff | Anthropic security-review (drop < 0.7, [prompts](https://raw.githubusercontent.com/anthropics/claude-code-security-review/main/claudecode/prompts.py)); Qodo bands | Step 5: report ≥ 7, at most 3 at 5–6 |
| Independent per-finding verification | Anthropic `/code-review` | **Not built yet** (see open items) |
| Explicit do-not-report list | Anthropic, Qodo | "Do not report" |
| Rare trigger lowers severity, not confidence | Qodo | Step 5, condition 2 |
| Developer action as the metric | Google Tricorder ([CACM](https://6826.csail.mit.edu/2020/papers/google-analysis-cacm.pdf)) | Open item: measure dismissal rate |

## Open items

- **Pipeline and verifier.** The security reviewer has a planner, a
  refute-by-default verifier per finding, and a deterministic gate. The
  correctness reviewer runs standalone and self-verifies. Its JSON block is
  shaped so a `correctness-finding-verifier` and `correctness_gate.py` can
  be added without changing it. Until then, it reports at ≥ 7 rather than
  ≥ 6.
- **M1 overlap with linters.** `prefer-const`-style M1 findings are skipped
  when the repo's linter enforces them. Revisit if that proves too lenient.
- **Evaluation.** No eval set yet. Seed one from this repo's bug-fix commits
  (the SStuB approach) and track the share of findings acted on.
