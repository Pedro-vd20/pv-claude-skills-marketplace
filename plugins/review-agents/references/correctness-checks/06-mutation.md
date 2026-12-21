# Check 6. Mutation and ownership (owner rules M1–M4)

**Default: all data is immutable.** Mutation is the exception and has to be
justified. M1–M4 are the owner's rules, not suggestions: a violation is a
**MUST-FIX** finding even without a demonstrated failure. If it also causes a
concrete failure, report the bug's severity and tag the rule.

Immutability is a **contract on behavior, not on types.** Where the language
makes immutable types cheap (Rust, TS `readonly`, Java records, `final`), use
them. Where it doesn't (Python), a plain `list` or `dict` is fine as long as
nothing mutates it once it's published. **Code as a whole treats lists as
read-only.**

## M1. Immutable by default

New variables, fields, and data structures use immutable forms where the
language makes that idiomatic and cheap: `const`, `final`, `val`, no needless
`mut`, a frozen dataclass or record for fixed records. A Python `list` that
nobody mutates after it's built passes.

**Allowed mutation:**

- **Loop-scoped variables** (indexes, flags, `prev`/`cur` trackers) may change
  inside the loop and are used only inside it.
- **Counters and accumulators** (`count += 1`, `total += x`,
  `results.append(...)`) may change inside the loop and be read or returned
  after it. Once the loop ends, they are frozen.

**Violations:**

- A variable reassigned to mean something different later (`status = "x"`,
  then reassigned in an unrelated branch): split it, or compute it once with
  a conditional expression.
- A loop variable read after the loop to mean "last item processed" (also a
  check 3 bug when the collection can be empty).
- A counter or accumulator mutated after its loop ends.
- `let`/`var`/`mut` on a binding that is never reassigned, when the repo's
  linter doesn't already enforce it.

## M2. Only the builder mutates

The function that **creates** a value may mutate it while building it. Once
the value is **published** — returned, passed as an argument, stored on
`self` or in a global, put in a collection, or sent to another thread or
task — every receiver treats it as read-only.

**Not a violation:** returning a plain mutable value, for example
`return self._items` as a Python `list`. No defensive copy and no
`tuple`/`Sequence` wrapper is needed.

**Violations, receiver side** (the finding lands on the mutating line):

- mutating a parameter: `items.append(x)`, `opts["k"] = v`, `obj.field = v`;
- mutating a value returned by another function;
- mutating a value read from shared state, config, a cache, or a module
  constant;
- calling an in-place method on any of them: `.sort()`, `.reverse()`,
  `.update()`, `.pop()`, `.clear()`, `.setdefault()`, `del x[k]`,
  `x[i] = v`, `x += [...]` (in-place for lists).

**Violations, owner side:**

- mutating a value after publishing it, for example appending to a list
  after it was returned, stored on another object, or passed to another
  function that kept it.

**Fix:** the receiver builds a new value: `[*items, x]`, `{**opts, "k": v}`,
`sorted(items)`, `dataclasses.replace(obj, field=v)`, spread or `with`
expressions.

## M3. One mutation point

When mutation really is needed — a queue, cache, buffer, connection pool,
counter shared across calls, state machine — all writes to that state go
through **one owner**: a single class, module, or function with named
operations (`enqueue`/`dequeue`, `get`/`put`, `transition`).

**Violations:**

- two or more places in the code write to the same mutable state;
- code outside the owner reaches in directly (`worker.queue.append(...)`,
  `obj._state = ...`, writing to another module's global);
- the owner hands out its internal mutable structure so others can mutate
  it.

**Justification required:** new mutable shared state outside the accepted
categories (queue, cache, buffer, pool, framework-required such as ORM
models, I/O handles) needs a comment saying why mutation is necessary. No
comment is a MUST-FIX.

## M4. Concurrent mutation needs locks

If an M3 mutation point can be reached by more than one thread, task,
process, or goroutine, the owner guards it:

- **Every access** — reads included — goes through the same lock, or the
  state is a thread-safe primitive (`queue.Queue`, `asyncio.Queue`, atomics,
  channels, `ConcurrentHashMap`).
- **Compound operations** (check-then-act, read-modify-write, multi-field
  updates that keep an invariant) happen under **one** lock acquisition. Two
  separately locked calls are a violation.
- **Async code** uses an async lock (`asyncio.Lock`) when state is read
  before an `await` and written after it.
- **Release on every path:** `with`, `try/finally`, or `defer`; never a bare
  `acquire()`/`release()`.
- **No lock held across slow I/O or an unrelated `await`** (see check 7 for
  deadlocks).
- **The GIL is not a lock.** `counter += 1` and
  `if k not in d: d[k] = v` are not atomic.

**Returning lock-guarded state.** No snapshot copy or tuple is required. It
needs a comment or docstring documenting the returned value as read-only,
and every caller must treat it as read-only (M2). The owner **never mutates
a published list in place**: to change it, it builds a new value under the
lock and swaps the reference (`self._items = [*self._items, x]`). A caller's
reference then never changes underneath it, so reading it outside the lock
is safe. An in-place `self._items.append(x)` after `self._items` has been
returned violates M2 and, under concurrency, is a race. Internal structures
that must be mutated in place (a `deque` behind `enqueue`/`dequeue`) are
never returned; callers get items, not the structure.

## Related mutation bugs (report with severity, not as rule findings)

- **Mutable default arguments** (Python): `def f(x, acc=[])` shares one list
  across calls. Also defaults computed once at definition (`def f(t=time())`).
- **Late-binding closures** over a loop variable: `[lambda: i for i in
  range(3)]` all return 2 (Python, JS `var`, Go before 1.22).
- **Aliasing and shallow copies:** `cfg = DEFAULTS; cfg["x"] = 1` changes
  `DEFAULTS`; `copy()` of nested structures shares the inner ones;
  `[[0] * n] * m` creates `m` references to one row.
- **Mutating a collection while iterating it:** `for k in d: del d[k]`
  (RuntimeError in Python, `ConcurrentModificationException` in Java,
  skipped items in JS).
- **Stale derived state:** a cache, counter, index, or denormalized field not
  updated on every path that changes its source (item removed, `count` not
  decremented).
- **Equality and hashing:** `__eq__` without `__hash__` (Python), `equals`
  without `hashCode` (Java), a mutable object used as a dict key or set
  member and then mutated, reference vs. value equality (`==` on boxed
  `Integer` in Java, `===` on objects in JS).
- **Discarded results of non-mutating calls** on immutable values:
  `s.strip()`, `s.replace(a, b)`, `date.replace(...)` with the result
  ignored. (Also check 10.)
- **In-place vs. copy confusion:** `x = x.sort()` sets `x` to `None`; pandas
  `inplace=True` returns `None`.
