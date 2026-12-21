# Object model checks (O1–O7)

**Applies when** the plan or change introduces a type (class, dataclass,
record, struct, interface, protocol, enum, base class), or changes an
existing type's responsibilities, state, hierarchy or public methods.

The question: **does each type represent one real thing, make its rules
impossible to break, and give callers an interface that's hard to
misuse?**

Judge only what the change introduces. A method added to a class that is
already too large is in scope. The rest of that class isn't.

## Before the checks

For each type in scope, write down from the code or plan:

- **Purpose:** one sentence, without "and".
- **State:** its fields, and which can change after construction.
- **Invariants:** what must always be true, with the source of each one:
  the goal, a docstring, a validation, a schema, or code that relies on
  it (`file:line`). An invariant you only suspect is an Assumption.
- **Callers:** Grep for them. In a plan, use the planned callers.

If a plan doesn't give enough detail to judge a check, mark it `unclear`
and name the missing detail in one advisory. Don't invent the class.

## O1. Is the object well defined?

- It stands for one concept, named the way the domain or repo names it.
- Its fields belong together: they describe the same thing, change
  together, and are needed together.
- It's clear what makes two instances equal: their values (`Money`) or an
  identity (`Account`).

**Signals:** the purpose needs an "and"; vague names (`Manager`, `Data`,
`Info`, `Helper`) hiding the concept; groups of fields used by different
methods; bare primitives where units or formats can be mixed up
(`amount: float` with no currency); the same loose dict or tuple passed
around instead of a type.

## O2. Is this the right abstraction? Are edge cases really subtypes?

Look for one class covering several variants: the same `type`, `kind` or
`is_x` check repeated across methods, or fields that are only meaningful
for some variants.

| What you see | Better shape |
|---|---|
| Several methods branch on the same variant, and it's fixed for the object's lifetime | Subclasses, or a tagged union where the language favors it |
| Only one behavior varies, or several vary independently | Composition: pass in the behavior |
| The variant changes during the object's lifetime | Explicit states with named transitions. An object can't change its subclass |
| One branch in one place | Leave it. A branch is cheaper than a hierarchy |

A subclass must work everywhere its parent does. One that raises "not
supported", ignores an inherited method, or tightens its preconditions is
the wrong abstraction.

## O3. Does it fit the hierarchy the repo already has?

Search before judging: Grep for the concept and its synonyms, for types
with similar fields, and for base classes, protocols and their
implementations near the change.

- **Duplicate:** an existing type already represents this concept.
- **Missed parent:** sibling types share a base or protocol, and this one
  reimplements it or skips it.
- **Forced parent:** it inherits only to reuse code and isn't a kind of
  the parent. It should hold the other object instead.

Two types with similar fields aren't duplicates if they mean different
things or change for different reasons (an API payload and a domain
object). Cite the existing type, or say what you searched for.

## O4. Are its responsibilities well defined?

A class that manages bank transfers shouldn't also change card PINs.

For each public method, ask: does it serve the stated purpose, use the
class's own state or protect its invariants? Would a different team or
business rule cause it to change?

**Signals:** methods that share no state or invariant with the rest;
dependencies used by only one method; domain rules mixed with
persistence, transport or formatting where the repo keeps them apart.

Coordinating several collaborators is one responsibility: a transfer
service that calls accounts, a ledger and notifications is fine. Don't
ask for one class per method.

## O5. Is the abstraction only there for "future flexibility"?

For every interface, base class, factory, generic parameter, hook or
config option, name what uses the flexibility **today**.

Counts as a use: a second implementation, a second planned one in the
goal, a caller that needs substitution, or a boundary the repo
consistently puts behind an interface (such as external SDKs). A test
double counts only if the repo already tests that way. "We might need it"
doesn't count.

Also compare the cost of adding it later. For internal code it's usually
a small refactor, so wait. For a published API or stored format it can be
high, so say so.

## O6. Can it be in an invalid state?

Immutable is always preferred: validate at construction, then never
change. Mutation needs a reason (queue, cache, buffer, pool, state
machine, framework-managed models).

**At construction**, for any type: can it be built with a combination of
fields that breaks an invariant? For example `status="paid"` with
`paid_at=None`, or two booleans where only three of the four combinations
make sense.

**After construction**, for a mutable type: list the states and which
transitions are allowed. Then try to reach a forbidden state with:

- public setters, or fields the caller can write directly;
- methods called in a different order, twice, or after `close()`;
- an operation that fails between two field updates;
- a half-built object that needs `init()` or `load()` before it's usable;
- concurrent calls, when the repo shows it's shared.

**Fixes, in order of preference:** make the invalid state impossible to
write (separate types per state, an enum instead of booleans, one
optional object instead of several optional fields); validate in the
constructor or factory; make it immutable and return a new object for
each change; if it must be mutable, keep one owner whose named
transitions reject invalid moves.

Immutability is a **contract on behavior, not on types.** A plain Python
`list` field that nobody mutates is fine. Don't ask for tuples or
defensive copies. Line-level mutation (rules M1–M4) belongs to the
correctness reviewer. Report here only what the type's *design* allows.

## O7. Is the interface at the right level?

It should be **easy to use correctly and hard to misuse** for the
class's purpose.

**Ordered operations.** If steps must happen in order, the class owns the
order. Callers must not have to know it.

```python
# Misusable: nothing stops a caller from skipping the check
if service.has_sufficient_balance(source, amount):
    service.debit(source, amount)
    service.credit(target, amount)

# Safe: one operation checks, debits and credits as a unit
service.transfer(source, target, amount)  # raises InsufficientFundsError
```

The first version is also racy: the balance can change between the check
and the debit. Exposing a read-only `available_balance()` for display is
fine, as long as `transfer` does its own check.

When the caller truly must control the steps, make the order impossible
to get wrong: each step returns the type the next step requires
(`authorize()` returns an `Authorization`, and only that can be
captured), or a context manager handles setup and cleanup.

**Other signals:**

- **Too low-level:** every caller repeats the same sequence; docs say
  "call X first"; internal steps, connections or storage details are
  public.
- **Too high-level:** callers bypass it, or it hides a failure, cost or
  side effect they must handle.
- **Easy to misuse:** swappable parameters of the same type
  (`transfer(a, b, amount)` called positionally), flags that change the
  meaning of a call, or failures reported only through a return value
  that's easy to ignore.

## What can block

Everything else is an advisory.

| Check | Blocks only with this evidence |
|---|---|
| O3 | The existing type's `file:line`, plus proof that it means the same thing and that the two would have to be kept in sync |
| O4 | The unrelated methods, plus proof that they share no state, invariant or purpose with the class |
| O6 | A sourced invariant, plus the exact constructor call or sequence of public calls that breaks it |
| O7 | A sourced precondition or order, plus the exact sequence of public calls that violates it without being rejected |

O1 and O2 are judgment calls, so they're advisories. O5 is an advisory
unless it meets the agent's floor rule (basis 3).

`required_change` is the smallest fix: make a method private, move one
method, or validate in the constructor. It isn't a new hierarchy.

## Don't report

- Data carriers (DTOs, config, API payloads) for having no behavior.
- Framework-required shapes: mutable ORM models, no-argument
  constructors, serializer classes.
- Misuse that needs private members, reflection or ignored type errors.
- A function that could be a class, or the reverse, when both are fine.
- Pattern names as a reason ("should use Strategy"). Name the problem.
