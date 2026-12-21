# Check 4. Null, None, and missing values

NULL dereference is a CWE Top 25 entry and the flagship check of Infer and
SpotBugs. In dynamic languages its cousins are `AttributeError`,
`TypeError: 'NoneType'`, and `undefined is not a function`.

- **Dereference on some path:** a value that can be absent is used without a
  check on at least one path. `user = repo.find(id); user.name`. Trace every
  source of the value: a function that returns `None` on "not found", an
  optional field, a nullable column, an optional parameter defaulting to
  `None`.
- **Falsy vs. missing** (Python, JS): `0`, `""`, `[]`, and `False` treated as
  missing. `if not limit: limit = 100` turns `limit=0` into 100;
  `x || default` in JS does the same; `if value:` skips a legitimate zero.
  Use `is None` / `??`.
- **Lookup misses:**
  - `dict[key]` / `map[key]` raising on a missing key (or returning the zero
    value silently in Go);
  - `.get()` returning `None`/`null` that flows into arithmetic or a call;
  - `find()` returning `-1` and then used as an index:
    `i = s.find(":"); s[i + 1:]` silently returns the whole string;
  - `.first()`, `next(iter(...))`, `re.match()` returning `None`, `[0]` on a
    possibly empty result.
- **Unchecked unwraps** on values that can really be absent: Rust
  `.unwrap()`/`.expect()`, Swift/Kotlin/TS `!`, Java `Optional.get()`.
  Fine on values proven present; a finding on user input, external data, or
  a lookup.
- **Optional chaining that hides failures** (JS/TS, Kotlin, C#): `a?.b?.c`
  yields `undefined`, which then flows into arithmetic (`NaN`), string
  building (`"undefined"`), or a write that stores nothing.
- **Partially constructed objects:** a field read before it's set on some
  path (constructor ordering, `__init__` that returns early, lazy fields).
- **External data shape:** JSON, API responses, and DB rows used as if every
  key is present and every value has the expected type. A missing key is the
  null case here.

**Not a finding:** a value the type system, a prior check, or a caller
guarantees is present. Confirm the guarantee by reading it, and cite it if
you dismiss a candidate on that basis.
