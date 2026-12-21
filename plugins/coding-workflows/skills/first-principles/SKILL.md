---
name: first-principles
description: >
  Reason from first principles instead of by analogy for software
  decisions: question whether the requirement should exist, sort every
  claim into hard constraint, soft constraint or assumption (with
  evidence), work out the floor that only the hard constraints allow,
  rebuild the minimal design from them, then try to falsify it. Two
  modes: DECIDE (a new problem or a choice between approaches) and AUDIT
  (an existing design, architecture, plan, spec or PR approach). Use when
  the user says "first principles", "challenge my assumptions", "should
  this even exist", "is this design right", "is there a better way",
  "why do we do it this way", "build vs buy", "do we really need X",
  "it can't be done", or "industry standard says"; when a decision rests
  on "company X does it" or "best practice"; or before an architecture,
  data-model or other hard-to-reverse choice. Not for mechanical changes
  or work with a clear, settled spec.
argument-hint: "[decide|audit] <problem, design, file, or PR>"
---

# First Principles

Find the few things that are actually true about a problem. Build the
answer from those things, not from what is familiar. The output is a
**working note** the user can check line by line. Every decision in it
traces back to a hard constraint. Anything that rests only on an
assumption is labeled as such.

This skill is analysis. It doesn't implement. Hand the conclusion to
whatever implements it.

## Step 0: Gate: how much analysis does this deserve?

Choose a level and say which one you chose in one line.

| Level | When | What you do |
|---|---|---|
| **Skip** | Mechanical work (rename, format, move, bump a version) or a settled spec | Say first principles doesn't apply, and do the task. |
| **Light** | One obvious approach, a well-scoped change, easy to reverse | Steps 1, 4 and 7 only, a few lines each. |
| **Full** | Hard to reverse (architecture, data model, public API, infra, vendor); several approaches with non-obvious trade-offs; conflicting requirements; "it can't be done"; a solution that keeps feeling wrong | All steps. |

When unsure, use **Light** and go to **Full** if Step 4 finds a
load-bearing assumption.

Choose the mode from the request:

- **DECIDE:** there's a problem and no committed answer yet.
- **AUDIT:** there's an existing design, plan, spec, diff or system. Read
  it first. In an audit, "the accepted answer" in Step 2 is the thing
  under review.

## Step 1: Should it exist? (delete first)

Before optimizing anything, try to delete it. **Don't optimize what
should be removed.**

- Name the requirement, component or step, and **who imposed it**. A
  requirement with no owner is an assumption. A requirement with an
  owner can be waived by that owner, so record who could waive it.
- Ask what breaks if it's removed. Look for an actual consumer: a caller
  in the code, a user, a contract. "Someone might need it" doesn't
  count as a consumer.
- Red flags: "we've always had this step", "it's in the spec", "legal or
  compliance requires it" (verify it: get the clause or the person),
  "for future flexibility".

If deleting it survives scrutiny, stop. Write only the **Should it
exist?** and **Recommendation** sections of the note.

Done when: you've named the owner, named the consumer (or said there
isn't one), and given a keep or delete verdict.

## Step 2: State the goal, then the accepted answer

1. **Goal as an outcome.** Don't name any solution. Test: it would still
   make sense if every current tool disappeared. "Handle 5k orders/min
   with under 200 ms p99 and no lost orders" is a goal. "Move to Kafka"
   isn't one.
2. **Success criteria:** measurable, and decided *now*, before you have
   an answer you'd want to defend.
3. **Cause or symptom?** If the goal is to fix a pain, check whether the
   pain is the problem or a symptom of something upstream.
4. **The accepted answer:** what the team would do by default, or what
   the design under audit already does. List **every claim it rests
   on**: costs, limits, scale, "users want", "industry standard", "the
   framework requires".

Done when: the goal names no solution, the criteria are measurable, and
every claim behind the accepted answer is in a list.

## Step 3: Decompose

Break the accepted answer into its constituent parts, one or two levels
below where it's usually discussed. Examples: request → network hops,
serialization, queries, locks, compute. "Service" → deploy unit, team
boundary, failure domain, data owner. "Cost" → the resources actually
consumed.

For each part, record its **actual value**, not its market price or
reputation. Use measured latency, real row counts, actual traffic,
actual bills, and actual headcount. If you don't have a value and can
get one cheaply, get it: run the query, read the config, check the
benchmark, grep the callers. Otherwise mark it unknown.

Done when: every part has a value or is marked unknown.

## Step 4: Classify every claim

Give each claim from Steps 2 and 3 exactly one type, with its evidence.

| Type | What it is | Evidence it needs | Can it change? |
|---|---|---|---|
| **Hard** | Physics, math, a measurement, a verified contract (signed SLA, law, published API, the user's own explicit words) | A source: a measurement, `file:line`, doc link, clause, or quote | No. Design around it. |
| **Soft** | A choice or policy: team convention, existing architecture, vendor default, org rule, budget split | Who owns it, and who could waive it | Yes, at a cost. Price the cost. |
| **Assumption** | Unvalidated belief: "users won't accept", "it won't scale", "too slow", "we'll need it later" | None yet. Name the cheapest test. | Unknown until tested. |

Tools for sorting:

- **Five whys.** Ask why the claim is true, repeatedly. A chain that ends
  in a measurement or a law is Hard. A chain that ends in "that's how
  it's done", "X does it" or "I don't know" is not Hard.
- **Decomposition test.** A Hard constraint can't be broken down
  further, can be proven and not just believed, and breaks the goal if
  violated. If a claim fails any of the three, it isn't Hard.
- **Signals of analogy:** see the table at the bottom. Each signal means
  the claim needs a type, not acceptance as is.

Rules:

- **Only Hard constraints are immutable.** A Soft constraint isn't a law
  of nature. Don't defend it as one.
- **No source, not Hard.** Being confident isn't evidence. If you can't
  cite it, it's an Assumption.
- A Hard constraint is irreducible *in this context*. It isn't an
  absolute truth. Note its scope ("at our current 10 GB", "under the
  current contract").
- Cover all four areas: technical (scale, latency, consistency), business
  (users, revenue, compliance), resource (people, time, money, skills)
  and historical (why it was first built this way, and whether that
  still holds).

Done when: every claim has a type and evidence, or a named test if it's
an Assumption.

## Step 5: Price the floor

Using **only the Hard constraints**, work out the best achievable value
of whatever the goal measures: latency, cost, effort, number of
components, lines of code. Show the arithmetic. Example: 5k orders/min
is 83/s; at 2 KB each that's 166 KB/s, which a single Postgres instance
handles comfortably.

The **gap** between the floor and the accepted answer is the
opportunity. It's also the measure of how much of the accepted answer
is convention. A small gap means convention was right, and you can say
why.

If the goal has nothing to measure, say so, and use the smallest set of
parts that meets every Hard constraint as the floor.

Done when: the floor is a number or a minimal parts list, with the
working shown.

## Step 6: Rebuild

1. **Start minimal.** Begin with the smallest design that meets every
   Hard constraint and the success criteria.
2. **Add one layer at a time.** Each addition names the Hard constraint
   or criterion it serves. Something justified only by a Soft constraint
   or an Assumption is marked as such, and the cost of keeping it is
   stated.
3. **Give at least two options.** One must depart *structurally* from
   the accepted answer: a different shape, not a parameter change. The
   accepted answer can be one of the options, and it often wins.
4. Each option names the **assumption it drops** or relies on.
5. Use engineering principles as lenses, not as truths: YAGNI, KISS,
   separation of concerns, DRY *with judgment* (duplication is cheaper
   than the wrong abstraction), composition over inheritance. When they
   conflict, the Hard constraints and the success criteria decide.
6. **Function over form.** Improve what the thing *does*, not the shape
   it currently has.

Done when: there are at least two options, one of them structural, each
fully traced to constraints.

## Step 7: Try to break it

For each option, and especially the one you recommend:

- **Trace:** every decision points to a Hard constraint, or is marked as
  resting on a Soft constraint or Assumption. Those marks are the weak
  links.
- **Kill condition:** name which assumption, if false, makes the option
  fail.
- **Cheapest test:** the fastest way to find out. Examples: a benchmark,
  a spike, a query against production data, asking the requirement's
  owner, a two-day prototype. When the test is cheap and you have the
  tools, **run it** instead of reasoning about it. A measurement beats
  an argument.
- **Stress:** at ten times the scale, with the main dependency down, or
  with the key person gone, what fails first?

Done when: every option has a kill condition and a cheapest test, and
the recommendation says what would make you change it.

## Output: the working note

Write in the user's language. Use plain sentences. Use tables only where
there are more than three rows. With **Light**, keep only Goal, Claims
(short) and Recommendation.

```markdown
## First principles: <topic>  (mode: DECIDE|AUDIT, level: Light|Full)

### Should it exist?
<Requirement, owner, consumer, verdict. If delete: go straight to Recommendation.>

### Goal
<Outcome with no solution named.> Success criteria: <measurable list>.

### Accepted answer
<What we'd do by default / what the design under audit does.>

### Claims
| Claim | Type | Evidence / owner / cheapest test |
|---|---|---|

### Floor
<Best achievable from Hard constraints only, with the working. Gap to the accepted answer.>

### Options
| Option | Built on | Assumption it drops or relies on | Kill condition | Cheapest test |
|---|---|---|---|---|

### Recommendation
<The choice and the one-sentence key insight: which assumption was limiting us,
or why the convention holds here. Trade-offs accepted. What would change this
recommendation. Next step: run test X / ask owner Y / implement.>
```

## Signals of analogy

When you hear one of these, give the claim a type in Step 4. Don't
accept it as is.

| Signal | Ask |
|---|---|
| "We've always done it this way" | What was the original reason, and does it still hold? |
| "Industry standard / best practice" | What problem was it the standard for? Do we have that problem? |
| "Company X does it" | What were X's constraints? Do we share them (scale, team size, money)? |
| "Everyone uses X for this" | What does X do here that a simpler thing doesn't? |
| "It can't be done" / "too slow" | Does it break a Hard constraint, or has it just not been tried? What's the number? |
| "We'll need it later" | Who needs it, when, and what does adding it later cost compared with now? |
| "Too simple to work" | Which Hard constraint does the simple version violate? |
| "It's in the spec" / "compliance requires it" | Who owns it? Show the clause. |
| "That's what it costs" | Market price or the actual resources consumed? |

## Anti-patterns

- **Analogy trap:** copying another team's or company's solution without
  their constraints.
- **Complexity trap:** keeping a component without testing whether
  removing it breaks the core goal.
- **Legacy trap:** keeping a decision after the conditions that justified
  it have gone.
- **Soft-constraint worship:** treating a choice as if it were physics.
- **Market-price acceptance:** taking a quoted cost, estimate or
  "standard" setup as the floor.
- **Form fixation:** polishing the current shape instead of asking what
  the function needs.
- **Contrarianism:** rejecting a convention *because* it's conventional.
  The goal is to know why, not to be different. Often the convention
  wins, and the note says why.
- **Endless analysis:** re-deriving everything on a reversible decision.
  Respect the gate.
- **Unsourced Hard claims:** calling something a fact without evidence,
  including facts about this codebase that you haven't read.

## Further reading (load only when needed)

- [references/software-examples.md](references/software-examples.md):
  three worked notes (DECIDE microservices, AUDIT a caching layer,
  delete-first on a feature flag system). Read before your first Full
  analysis in a session, or when unsure how detailed a note should be.
- [references/first-principles-research.md](references/first-principles-research.md):
  the seven public skills this one was built from, what was taken from
  each, and what was left out and why.
