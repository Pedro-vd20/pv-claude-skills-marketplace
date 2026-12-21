# Check 3. Boundaries, branching, and iteration

## Boundary (off-by-one) errors, everywhere, not just loops

Walk each changed range, index, and comparison with the first value, the
last value, and one past the last.

- **Loop bounds:** `range(n)` vs. `range(1, n + 1)`; `i <= len(xs)` indexing
  past the end; `len(xs) - 1` dropping the last item; a `while` that
  terminates one iteration early or late.
- **Slices and substrings:** end index is exclusive in most languages
  (`s[a:b]`, `substring(a, b)`, `slice`), inclusive in some APIs; a `+1`
  added or missing at either end.
- **Inclusive vs. exclusive ranges** in APIs, date ranges ("until Friday"),
  SQL `BETWEEN` (inclusive), and the PR's wording.
- **Comparisons:** `<` vs. `<=` on thresholds ("at least 18", "more than 3
  retries", "expires at").
- **Fencepost counting:** the number of intervals vs. the number of points;
  pages = `ceil(total / size)`, not `total // size`.
- **Pagination:** offset = `page * size` vs. `(page - 1) * size`; the last
  partial page; an empty page; a page past the end.
- **0- vs. 1-based indexing:** SQL and Lua are 1-based; JS `getMonth()` is
  0-based; user-facing positions vs. array indexes.
- **Buffer sizes:** the null terminator; `n` bytes vs. `n` characters.
- **Binary search:** midpoint, termination, and whether `lo`/`hi` are
  inclusive.

## Edge inputs

- **Empty, one, many:** an empty collection, empty string, a single element,
  zero, negative, and very large values. `avg = sum(xs) / len(xs)` divides
  by zero on empty input; `xs[0]` raises on empty; `max([])` raises.
- **Modulo of negatives:** `%` is negative for negative operands in C, Java,
  JS, and Go (`(i - 1) % n` with `i = 0`); Python's isn't.

Missing corner cases are 15.3% of bugs in LLM-written code (Tambon et al.
2024).

## Non-exhaustive branching

- **Missing `else` / `default`:** a function that returns in every branch but
  one, so it implicitly returns `None`/`undefined`; a `switch` with no
  `default` over a value that can take other values.
- **Enums and unions:** a `match`/`switch` over an enum that doesn't handle
  every variant, especially a variant added in this change. Prefer the
  language's exhaustiveness check (Rust `match`, TS `never`, Python
  `assert_never`, Java sealed types); its absence is not a finding, the
  missing case is.
- **Overlapping or gappy conditions:** an `if`/`elif` chain whose ranges
  overlap (`x < 10`, `x < 5` — the second never fires) or leave a gap
  (`x < 0`, `x > 0` — zero falls through).
- **State machines:** a state or event with no transition, or a transition
  allowed from a state it shouldn't be.
- **Status and result codes:** handling only `200` (missing `201`, `204`), not
  separating `3xx`/`4xx`/`5xx`, treating every non-200 as the same failure.
- **Switch fall-through** without `break` (C, Java, JS) where it wasn't
  intended.

## Control flow

- **Unreachable code** after an early `return`, `raise`, `continue`, or
  `break` that the author clearly meant to run.
- **A loop that never loops:** an unconditional `return` or `break` in the
  first iteration.
- **Infinite loops and recursion:** a loop variable never updated on some
  path; recursion with no base case for some input; retry loops with no
  limit.
- **Short-circuit side effects:** `a() and b()` where `b` must always run.

## Iteration over collections

- **Order assumptions:** relying on the iteration order of sets, Go maps,
  Java `HashMap`, or unordered query results. (Python `dict` keeps insertion
  order; `set` does not.)
- **Exhausted iterators** consumed twice (Python generators, `map`, `zip`,
  `filter`, file objects, JS iterators): the second pass sees nothing.
- **Sort key or direction** wrong, or sort stability relied on where the
  algorithm isn't stable.
- **Duplicate keys** silently overwriting each other when building a dict or
  map from a list.
- **Loop variable leakage:** code after a loop relies on the loop variable's
  last value, which is unset when the collection is empty.

**Evidence.** Give the concrete boundary value and the wrong result, for
example "for `len(xs) == 0`, line 14 raises `IndexError`".
