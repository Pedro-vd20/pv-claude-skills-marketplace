---
name: python-style
description: >
  Use when writing, reviewing, or refactoring Python code to keep it readable,
  well documented, strictly typed, and consistent. Encodes PEP 8 plus mandatory
  house rules: every variable explicitly typed, nullable values marked with
  `X | None`, repeated structured data modeled as a dataclass/class (never a raw
  dict/list), exceptions caught narrowly and logged before handling, functions
  kept flat (guard clauses, max 3 indentation levels), and docstrings documenting
  args, nullable returns, and raised exceptions. Invoke whenever the user asks to
  "make this PEP 8 compliant", "add type hints", "write docstrings", "clean up
  this Python", "handle exceptions", "reduce nesting", "style check", "review
  Python readability", or edits any .py file where style matters. Full PEP 8
  text is bundled at references/pep8.rst; fuller worked examples for the longer
  rules are at references/examples.md.
---

# Python Style (PEP 8)

Code is read far more often than it is written. Every rule here exists to make
the reader's job easier. This skill distills PEP 8 into actionable rules; for
exact wording or an uncovered case, read [references/pep8.rst](references/pep8.rst).
Fuller worked examples for the longer rules live in
[references/examples.md](references/examples.md).

> A Foolish Consistency is the Hobgoblin of Little Minds — consistency *within a
> module or function* beats blind rule-following. Use judgement when a rule would
> hurt readability. **Exception:** the MANDATORY sections below are house rules,
> not suggestions — judgement does not apply to them.

## Typing (MANDATORY)

Every variable, parameter, and return value **must** be explicitly typed, even
when the type is obvious — explicit types document intent, catch bugs early, and
save the reader from inferring what a value holds. **Only exception:** a value
from a library that exposes no types of its own (wrap it — see rule 4).

1. **Annotate every variable**, even obvious ones: `counter: int = 5`, not
   `counter = 0`.
2. **Annotate containers with their element types.** Default to lowercase
   builtins (`list[str]`, `dict[str, int]`) over `typing` aliases (`List`,
   `Dict`) — Python 3.9+ supports them natively and `typing` is soft-deprecating
   the aliases. Keep the old aliases only when matching a file that already uses
   them throughout. `Any` still comes from `typing` (no builtin equivalent).
3. **Mark nullable values explicitly** with `X | None`, not `typing.Optional[X]`
   — no import needed and it's where modern Python has converged. Same
   match-the-file exception as above.
   ```python
   fields: list[str] = ["name", "age"]       # not: fields: list = [...]
   middle_name: str | None = None            # not: Optional[str]
   ```
4. **Never pass loose structured data around — model it.** When data has a fixed
   (or nearly fixed) shape — an API response, a metadata bundle, a DB row —
   define a `dataclass` instead of moving a `dict`/`tuple`/`list` around.
   `dict[str, Any]` is allowed only at the boundary where you receive the raw
   object; convert to your typed model immediately and don't let the raw form
   leak further into the code.
   ```python
   @dataclass
   class User:
       id: int
       user_name: str

       @classmethod
       def from_dict(cls, data: dict[str, Any]) -> "User":
           return cls(id=data["id"], user_name=data["user_name"])
   ```
   The mirror image applies to outgoing data: build the `dict` only at the last
   moment, right before handing it to a request library. See
   [references/examples.md](references/examples.md) for a fuller nested example.
5. **Prefer `@dataclass` over a hand-written class** when it has no real
   behavior beyond `from_dict`/`to_dict`. Reserve plain classes for genuine
   behavior.
6. **Type both sides of a tuple unpack** — it can't carry inline annotations:
   ```python
   names: list[str]
   total: int
   names, total = get_names()      # not: names, total = get_names()  (untyped)
   ```

## Enums & constants (MANDATORY)

The dataclass rule applies to loose *values* too: a bare string/number with
specific meaning should be named so the meaning lives in the code, not the
reader's head. Keep constants and enums at the top of the file, under imports.

- **Fixed set of choices → `Enum`, never bare strings.** A raw `str` invites
  typos (`"acitve"`), gives no autocomplete, and can't be validated.
  ```python
  class Status(Enum):
      ACTIVE = "active"
      ARCHIVED = "archived"

  def set_status(user_id: int, status: Status) -> None: ...   # not: status: str
  ```
- **Magic numbers/strings → named `UPPER_CASE` constants.** A literal whose
  value carries meaning (limit, threshold, key, URL) belongs in one named place.
  ```python
  MAX_RETRIES: int = 3
  for attempt in range(MAX_RETRIES):      # not: range(3)
  ```
  Self-evident literals (`0`, `1`, `""`, `-1` for "not found") don't need a name.

## Layout

- **4 spaces per level, never tabs,** never mixed. Prefer wrapping in parens
  over backslash continuation.
- **House rule:** when a call/definition doesn't fit one line, break it with one
  item per line, a trailing comma after every item, and the closing bracket
  dedented to the opening statement's indent:
  ```python
  foo = long_function_name(
      var_one,
      var_two,
  )
  ```
- **Line length:** 79 chars for code, 72 for docstrings/comments — unless the
  project's formatter config says otherwise; tooling wins over this default.
- **Blank lines:** 2 around top-level defs/classes, 1 around methods, sparing
  use inside functions to mark sections.
- **Binary operators:** break *before* the operator (Knuth style) so it stays
  next to its operand:
  ```python
  income = (gross_wages
            + taxable_interest)
  ```
- **Encoding:** UTF-8 always; declare it when reading/writing. ASCII, English
  words only.

## Nesting & control flow (MANDATORY)

Deep indentation signals a function doing too much — every nesting level is
another condition the reader must hold in their head.

**The 3-depth rule:** counting the function body as level 1, code must not go
more than one level beyond that (3 levels of indentation under the `def`). Go
deeper and the inner block is a separate responsibility — extract a helper.

```python
# Too deep - 4 levels nested under def.
def process(items: list[Item]) -> list[Result]:
    results: list[Result] = []
    for item in items:
        if item.is_valid:
            for field in item.fields:
                if field.enabled:                   # already past the limit
                    results.append(transform(field))

# Flat - the per-item work moved into a helper with its own nesting budget.
def process(items: list[Item]) -> list[Result]:
    results: list[Result] = []
    for item in items:
        results.extend(_results_for_item(item))
    return results

def _results_for_item(item: Item) -> list[Result]:
    if not item.is_valid:
        return []
    return [transform(f) for f in item.fields if f.enabled]
```

Three techniques keep every function under the limit — apply them, they're not
optional:

1. **Guard clauses.** Handle the failure case first and `return` immediately,
   so the main logic sits at the top indentation level instead of nested in an
   `if`.
2. **Un-nest chained conditions one at a time.** When several conditions must
   all hold, invert each into its own early-return guard instead of pyramiding
   `if`s — the happy path stays flat all the way down.
3. **Never assign inside a branch — return it from a helper.** Deciding *what a
   variable is* across several `if`/`else` arms risks an unset or wrong value
   once a case is added later. Push the decision into a small, testable helper
   that returns the value, then assign once from its result.
   ```python
   def split_words(phrase: str) -> list[str]:         # decision lives here
       return phrase.split(" ") if " " in phrase else [phrase]

   def capitalize_words(phrase: str) -> str:
       words: list[str] = split_words(phrase)         # assigned exactly once
       return " ".join(w.capitalize() for w in words)
   ```

See [references/examples.md](references/examples.md) for the guard-clause and
chained-condition before/after examples.

## Function signatures (MANDATORY)

1. **Never use a mutable default argument** (`[]`, `{}`, `set()`) — it's
   created once at definition time and shared across every call. Default to
   `None` and build the real value inside:
   ```python
   def add_item(item: str, items: list[str] | None = None) -> list[str]:
       if items is None:
           items = []
       items.append(item)
       return items
   ```
   For a dataclass field, use `field(default_factory=list)` instead of a bare
   mutable default.
2. **Make behavior-changing flags keyword-only.** Put a `*` before any
   boolean/mode argument so callers must name it — `find_user(id, True)` says
   nothing; `find_user(id, include_archived=True)` documents intent and can't
   be transposed with the next argument.
3. **Don't mutate the caller's arguments.** Build and return a new value
   instead of mutating a passed-in list/dict/object in place — that's an
   invisible side effect. Reserve in-place mutation for a method acting on its
   own object's state.
   ```python
   def normalize(names: list[str]) -> list[str]:
       return [n.strip().lower() for n in names]      # not: mutate names in place
   ```

## Imports

- One import per line, after the module docstring, before globals.
- Prefer absolute imports; explicit relative (`from . import x`) is acceptable.
  Never wildcard import (`from module import *`).
- Order into 3 groups — stdlib, third-party, local — separated by a blank line.
  Within a group: `import x` lines before `from x import ...` lines, then
  alphabetical by module name.
  ```python
  import json
  import os
  from pathlib import Path

  import numpy
  from pandas import DataFrame
  ```
- A `from` import pulling in many names wraps one per line with a trailing
  comma, same style as the indentation rule above.

## Whitespace

- No space inside brackets, before `,`/`:`/`;`, or before a call/index bracket:
  `spam(ham[1], {eggs: 2})`, `dct["key"]` — not `spam( ham[ 1 ] )`.
- One space around binary operators/comparisons/assignment; never pad to
  align: `x: int = 1` and `long_variable: int = 3`, not aligned with extra
  spaces.
- No spaces around `=` for keyword args / unannotated defaults; spaces when an
  annotation is present: `def munge(sep: AnyStr = None, limit=1000):`.
- `->` always spaced on both sides. Annotation colon: no space before, one
  after.
- No trailing whitespace; exactly one trailing newline at end of file.

## Strings

- **House rule:** always double quotes `"..."`, matching black's
  normalization — except to avoid escaping an embedded quote
  (`'he said "hi'`).
- Triple-quoted strings (docstrings) always use `"""`.
- **House rule: embed values with f-strings, never `.format()` or `%`** —
  `f"Loaded {count} rows"`, not `"...".format(...)`.
  - **Security exception:** where interpolation is an injection vector (SQL,
    shell), use the library's parametrization instead:
    `cursor.execute("... WHERE id = %s", (user_id,))`, never an f-string.
  - **Logging exception:** use lazy `%s` interpolation —
    `logger.error("Request to %s failed: %s", url, error)` — so formatting is
    skipped when the level is disabled and aggregators group by template.

## Comments

- Comments must stay true to the code — a stale comment is worse than none.
- Complete sentences, capitalized, `#` + one space. Inline comments ≥2 spaces
  from code, and only when they add non-obvious information:
  `x = x + 1  # Compensate for border` (not `# Increment x`).
- For docstrings, see [Docstrings](#docstrings-mandatory) below.

## Docstrings (MANDATORY)

A docstring saves the reader from reading the body — type hints already say
*what type*; the docstring says what it *means*, when it may be absent, and
how it fails. Don't restate types.

- **Required** on every module/class/function unless name + signature already
  make behavior unambiguous (e.g. a dataclass's `from_dict`,
  `get_name(self) -> str`). When in doubt, write one.
- **Format (PEP 257):** triple double-quotes; one-liner on a single line;
  multi-line is a 1-2 line summary, blank line, details, closing `"""` on its
  own line.
- **Must cover, when applicable:**
  1. **Args** — each argument's *meaning*; always call out flags that change
     behavior and args that may be `None`.
  2. **Returns** — what the result *means*; always state when it can be
     `None`.
  3. **Raises** — every exception the function may raise, naming specific
     types.

```python
def find_user(user_id: str, *, include_archived: bool = False) -> User | None:
    """Look up a single user by ID.

    Args:
        user_id: The user's unique ID. Must be non-empty.
        include_archived: When True, archived users are eligible to match.

    Returns:
        The matching user, or None if no active user has that ID.

    Raises:
        ValueError: If user_id is empty.
    """
```

Skip a section only when it doesn't apply — never omit the `Returns`
nullability note when the return type includes `| None`.

## Naming

| Kind | Convention | Example |
|---|---|---|
| Package / module | short, `lowercase` (`_` allowed) | `httplib`, `my_module` |
| Class / exception | `CapWords` (exceptions end in `Error`) | `ApiResponse`, `HttpServerError` |
| Function / variable / method | `lower_case_with_underscores` | `parse_now` |
| Constant | `UPPER_CASE_WITH_UNDERSCORES` | `MAX_OVERFLOW` |
| Type variable | `CapWords`, short (`_co`/`_contra` suffixes) | `T`, `VT_co` |

- `self` for instance methods, `cls` for classmethods. Never `l`, `O`, `I` as
  names.
- `_single_leading` = internal use; `__double_leading` = name mangling;
  `trailing_` to dodge a keyword clash. Don't invent `__dunder__` names.
- Declare public API with `__all__`; prefix internal names with `_`.
- **Descriptive names** — spell words out (`user_count`, not `uc`); single
  letters only for tiny conventional scopes (comprehension index, `x`/`y`
  coords).
- **Booleans read as yes/no questions** — prefix `is_`/`has_`/`should_`/`can_`:
  `is_active`, not `active`/`flag`.

## Programming recommendations

- Compare to `None` with `is`/`is not`, never `==`.
- Empty sequences are falsy: `if not seq:`, not `if len(seq) == 0:`.
- Don't compare booleans with `==`/`is`: `if greeting:`, not
  `if greeting == True:`.
- Use `isinstance(obj, int)`, not `type(obj) is int`.
- Use `.startswith()`/`.endswith()`, not slicing, for prefix/suffix checks.
- Use `def f(x): ...`, never `f = lambda x: ...`.
- Use `with` for resource cleanup.
- Prefer a comprehension over a manual `append` loop while it stays simple
  (one `for`, at most one `if`) — nested `for`s or complex logic belong in an
  explicit loop or helper: `names = [u.name for u in users if u.is_active]`.
- **`match`/`case` over a long `if`/`elif` chain** when dispatching on a
  value's shape or an enum's variants — it reads top-to-bottom as the set of
  cases, and structural patterns (`case Point(x=0, y=0):`) avoid repeated
  attribute access.

## Exceptions (MANDATORY)

A `try` block is a claim about *which* lines can fail and *how* — keep it
narrow.

1. **Catch only expected exceptions — never bare `except Exception`/`except:`.**
   Name the specific type(s); a tuple if several share a response. A broad
   catch swallows bugs (typos, unintended `KeyError`s) into silent or
   mislabeled behavior. Bare `except:` is worse — it also traps
   `KeyboardInterrupt`/`SystemExit`.
   ```python
   try:
       config = Config.from_dict(raw)
   except KeyError as error:
       logger.error("Config missing required key: %s", error)
       raise ConfigError("Incomplete configuration") from error
   ```
2. **Log the error first, before reacting.** The first line in every `except`
   records what went wrong — an error caught but never surfaced is a bug
   that's never found. Prefer `logger.exception(...)` to capture the
   traceback.
3. **Keep the `try` body to the minimum lines that can raise.** Setup and the
   success path go outside it (in `else` or after) — a fat `try` masks *which*
   line failed and can misattribute an unrelated exception to the wrong
   handler.
   ```python
   try:
       value = collection[key]
   except KeyError:
       logger.exception("Key %r not found", key)
       return default
   else:
       return transform(value)       # a KeyError here is NOT swallowed above
   ```
   **The one exception:** a deliberate graceful-failure boundary (e.g. a
   request handler turning any unhandled error into a controlled 5xx) may
   wrap a large span — still log first. See
   [references/examples.md](references/examples.md).
- Also: use `raise X from Y` to chain, `raise X from None` to replace; derive
  custom exceptions from `Exception` (name them `...Error`); prefer the
  OS-error hierarchy over inspecting `errno`; never `return`/`break`/`continue`
  out of `finally`.

## Annotations (PEP 484 / 526)

- Function annotations use PEP 484 syntax; `->` spaced both sides.
- Variable annotations: no space before the colon, one after; spaces around
  `=` when there's a value: `label: str = "<unknown>"`, not `label:str` /
  `label : str`.

## Trailing commas

- Mandatory for one-element tuples: `FILES = ("setup.cfg",)`.
- When each item is on its own line, add a trailing comma with the closing
  bracket on the next line (eases diffs); otherwise, no trailing comma on the
  same line as the closing bracket.

## Modern idioms

- **`pathlib` over `os.path`** — typed, composable path objects:
  `Path(base_dir) / "config" / "settings.json"`.
- **Immutability when data shouldn't change** — `tuple` over `list` for a
  fixed sequence; `@dataclass(frozen=True, slots=True)` for value objects, so
  mutation is a hard error and instances use less memory.
- **`field(default_factory=...)`** for mutable dataclass defaults (see
  Function signatures rule 1).
- **`Self` (PEP 673, `typing.Self` on 3.11+)** as the return type of
  fluent/builder methods and classmethod constructors, instead of a
  hardcoded class name — it stays correct under subclassing:
  `def with_name(self, name: str) -> Self: ...`.
- **`match`/`case`** for structural dispatch — see Programming
  recommendations above.
