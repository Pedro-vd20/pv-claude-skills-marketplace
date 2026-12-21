# First-principles skills: research notes

Researched December 2026. Seven public first-principles skills were read
and compared. These notes record what each contributes, what the
`first-principles` skill took from it, and what was left out on purpose.
They're community projects, not official Anthropic material.

## Common core

Almost all seven follow the same arc: **deconstruct → challenge →
reconstruct**. They split claims into truth versus belief, and they
warn against reasoning by analogy and against treating "industry
standard" as a truth. They differ in what each adds on top.

## The sources

### 1. danyuchn/first-principles-skill (v0.4.0)
<https://github.com/danyuchn/first-principles-skill>
- **Phase 0, Delete First.** Try to delete the requirement before
  analyzing it. Check whether its owner can waive it. "Don't optimize
  what should be removed."
- Five phases after that: essence, challenge assumptions (technical,
  business, resource and historical categories), ground truths, reason
  upward, validate.
- Ground-truth test: can't be decomposed further, provable not believed,
  violating it guarantees failure.
- Output short-circuit: if the verdict is delete, write only "should it
  exist?" and the conclusion.
- **Taken:** Step 1 (delete first, owner check), the decomposition test,
  the four assumption categories, the short-circuit, and the user's
  language with tables only above three rows.

### 2. awesome-skills/first-principles-skill (v0.2.0)
<https://github.com/awesome-skills/first-principles-skill/blob/main/SKILL.md>
- Same five phases as #1, without Phase 0. Assumption table with a
  Keep/Discard/Modify verdict.
- Three named traps: complexity, analogy, legacy.
- Explicit boundaries: it won't "dismiss all existing solutions as
  wrong", and it "reveals better reasoning, not perfect answers".
- **Taken:** the three traps, and the anti-contrarian boundary (became
  the "Contrarianism" anti-pattern).

### 3. v60samurai/first-principles
<https://github.com/v60samurai/first-principles>
- The strictest of the set. Seven steps, each with a **"Done when"**
  finish line.
- Goal stated as an outcome that would hold "if every existing tool
  disappeared".
- Every claim is binned Fact (with a source) or Assumption. "A fact
  needs a source."
- **Price the floor:** best achievable value from facts only. The gap to
  the accepted answer is the opportunity.
- At least one option must be structurally different, and each option
  names the assumption it drops.
- **Falsify:** for each option, name what kills it and the cheapest
  test.
- Signals-of-analogy table. Five whys: a chain that ends in a
  measurement is a fact, one that ends in "that's how it's done" is an
  assumption.
- "Irreducible in this context, not an absolute truth."
- Optional UserPromptSubmit hook that adds a note when trigger phrases
  appear.
- **Taken:** the "Done when" criteria, the solution-free goal test, the
  floor, the structural-option rule, kill condition and cheapest test,
  the signals table, the five-whys rule, the contextual-irreducibility
  rule, and most of the output template.

### 4. davisbuilds/dojo `first-principles`
<https://skills.lc/davisbuilds/dojo/davisbuilds-dojo-skills-first-principles-skill-md>
- Engineering-decision oriented, with no fact/assumption scheme.
- **Self-check gate:** full, lightweight or skip, depending on ambiguity
  and reversibility.
- Verification-driven: define "working" upfront, and use testable
  assertions with empirical validation.
- Engineering principles used as *lenses*, with a tension table (DRY
  versus readability, and so on).
- **Taken:** Step 0 gate, success criteria set before answering, and
  principles as lenses ("DRY with judgment").

### 5. jgmontoya/shaka `first-principles`
<https://skills.lc/jgmontoya/shaka/jgmontoya-shaka-defaults-system-skills-first-principles-skill-md>
- **Hard / Soft / Assumption** constraint classification, with evidence
  and a "what if removed?" challenge. "Only hard constraints are truly
  immutable."
- "Actual values, not market prices."
- Principles: function over form, rebuild don't patch. Anti-patterns:
  soft-constraint worship, market-price acceptance, form fixation.
- **Taken:** the three-type classification (merged with #3's
  sourced-fact rule), actual values, function over form, and those
  three anti-patterns.

### 6. mj-deving/pai-skills `firstprinciples`
<https://skills.lc/mj-deving/pai-skills/mj-deving-pai-skills-skills-thinking-firstprinciples-skill-md>
- Its content is nearly identical to #5.
- **Left out:** a *mandatory* startup `curl` notification to a local
  service ("This is not optional"), and a user-customization override
  directory. Neither is part of the reasoning. A skill shouldn't make
  network calls as a side effect.

### 7. danielmiessler/lifeos `FirstPrinciples`
<https://www.getclaudeskills.com/skills/first-principles-danielmiessler>
- The same three steps and constraint table as #5. "Decompose to AXIOMS,
  not just simpler components." "Challenge INHERITED assumptions
  specifically." "This is analysis, not implementation."
- Not for problems that need systems thinking or feedback loops.
- **Taken:** "analysis, not implementation".
- **Left out:** a mandatory `curl` to `localhost:31337/notify` before any
  action, and appending a JSONL execution log under `~/.claude/` after
  each workflow. Same reason as #6.

## What this skill adds beyond the sources

- **Software-specific evidence.** In a codebase, a Hard claim's source
  can be `file:line`, a query plan, CI timings or a grep for callers. A
  claim about the code that hasn't been checked against the code isn't
  Hard.
- **Measure rather than argue.** When the cheapest test is cheap and the
  tools are available, run it. This follows the marketplace's
  deterministic-verification principle
  ([agent-design-principles.md §6](../../../../skill-authoring/references/agent-design-principles.md)).
- **Contracts and the user's own words count as Hard.** Signed SLAs,
  laws, published APIs and explicit requirements are hard *in context*,
  once verified.
- **AUDIT mode.** Several sources mention design review, but none has a
  mode where the artifact under review is the "accepted answer". This
  skill has one.
- **Soft constraints carry an owner and a cost.** Instead of only
  "can change", a Soft constraint records who could waive it and what
  keeping it costs.

## Not built (yet)

- A UserPromptSubmit trigger hook, as in #3. The skill's description
  already covers the trigger phrases, so add a hook only if testing
  shows the skill doesn't trigger reliably.
- A script that checks the working note (Hard claims have evidence,
  options have kill conditions), in the style of `test_guard.py
  validate-plan`.

## Built on top of this skill

- `review-agents/agents/first-principles-reviewer.md` is a
  fresh-context, read-only reviewer for code/review loops. It preloads
  this skill and runs it in AUDIT mode. It adds the loop rules (only
  evidence blocks, settled claims stay settled, requirement owners
  decide deletions) and a JSON verdict. The method stays here, in one
  place.
