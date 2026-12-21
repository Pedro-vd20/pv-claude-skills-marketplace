# Check 10. API and interface contracts

Interface faults (misused calls and parameters) are one of the main defect
types in IBM's Orthogonal Defect Classification. Confirm library behavior by
reading its source in the repo's environment or the repo's existing uses;
never decide a finding from memory alone.

## Calling other code

- **Ignored return values** of calls that don't mutate: `s.strip()`,
  `s.replace(a, b)`, `str.toUpperCase()`, `BigDecimal.add`, `date.replace`,
  `Optional.map`. Also ignoring a meaningful `bool` (`set.add`,
  `List.remove(Object)` in Java, `Lock.tryLock()`).
- **In-place vs. copy confusion:** `x = x.sort()` (sets `None`),
  `sorted` vs. `sort`, pandas `inplace=True` returning `None`, `reversed()`
  returning an iterator, `Array.prototype.sort` mutating and returning the
  same array.
- **Wrong arity or argument slot:** a positional argument landing in an
  optional parameter it wasn't meant for
  (`json.dumps(data, True)` sets `skipkeys`, not `indent`), a keyword argument the function doesn't accept (an
  error in Python, silently ignored in `**kwargs` wrappers and JS option
  objects).
- **Wrong input type to a correct function:** a string where bytes are
  expected, seconds where a `timedelta` is expected, a naive datetime where
  an aware one is expected, a list where a set is expected. 5.9% of
  LLM-code bugs are this (Tambon et al. 2024).
- **Documented preconditions violated:** `Map.of` with duplicate keys
  throws; `TimeZone.getTimeZone("bad")` silently returns GMT; `random.choice`
  on an empty sequence raises; a regex or format string that is invalid at
  runtime; `bisect` on an unsorted list; `zip` truncating when the lengths
  differ (Python before `strict=True`).
- **Silent defaults:** relying on a library default that differs from what
  the code assumes (no timeout in `requests`, `json.dumps` sorting keys or
  not, `Array.sort` sorting numbers as strings).

## Changing an interface

When the change alters a function's signature, return type, return values
(including when it returns `None` or empty), raised exceptions, side
effects, or meaning, **every caller is in scope**. `Grep` for all of them,
including dynamic uses (string names, reflection, serialization, templates).

- **Callers not updated:** a parameter added, removed, reordered, or
  renamed; a return type changed (`list` → generator, `dict` → object,
  value → `Optional`); a function that used to raise now returns `None`, or
  the reverse.
- **Overrides and implementations:** a missing `super()` call that the base
  class needs; an override whose signature or contract no longer matches the
  base; a subclass that breaks the base's invariants.
- **Ordering and equality contracts:** a comparator that isn't transitive or
  antisymmetric (`a - b` overflows; comparing on a field that can be NaN);
  `compareTo` inconsistent with `equals`.
- **Serialization and wire format:** a renamed or removed JSON field, a
  changed enum value, a new enum value old consumers can't parse, a changed
  default, a changed date format, field order in positional formats (CSV),
  a protobuf field number reused. Producers and consumers may deploy at
  different times.
- **Public API behavior change** without the PR saying so (also check 1,
  "unrequested behavior change").
