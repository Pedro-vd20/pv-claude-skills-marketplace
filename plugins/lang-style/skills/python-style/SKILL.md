---
name: python-style
description: >
  Use when writing, reviewing, or refactoring Python code to keep it readable,
  well documented, strictly typed, and consistent. This skill encodes PEP 8 (the
  official Python style guide) plus mandatory house rules: every variable must be
  explicitly typed, values that may be None must be explicitly nullable (prefer
  `X | None` over `typing.Optional`), repeated structured
  data must be a dataclass/class rather than a raw dict or list, exception
  handling must catch only expected errors, log them first, and keep the try body
  minimal, functions must stay flat (guard clauses / early returns, no more than
  3 indentation levels), and docstrings must document args, nullable returns, and
  the specific exceptions raised. Invoke whenever the user asks to "make this
  PEP 8 compliant", "add type hints", "write docstrings", "clean up this Python",
  "handle exceptions", "reduce nesting", "style check", "review Python
  readability", or edits any .py file where style matters. The full PEP 8 text is
  bundled at references/pep8.rst for deep lookups.
---

# Python Style (PEP 8)

Code is read far more often than it is written. Every rule here exists to make
the reader's job easier. This skill is the distilled, actionable form of PEP 8;
when you need the exact wording or a case not covered below, read
[references/pep8.rst](references/pep8.rst).

> A Foolish Consistency is the Hobgoblin of Little Minds - consistency *within a
> module or function* beats blind rule-following. When a rule would make code
> less readable, or the surrounding code already breaks it, use judgement. But
> the default is to follow every rule below.
>
> **Exceptions:** the typing rules in the next section are house rules, not PEP 8
> suggestions. They are **mandatory** - the "use judgement" latitude above does
> **not** apply to them.

## Typing (MANDATORY)

Every variable, parameter, and return value **must** be explicitly typed - even
when the type is obvious from the right-hand side. Explicit types are the single
biggest readability lever we have: they document intent, catch bugs before
runtime, and free the reader from inferring what a value holds.

**The only exception:** a value returned by an external library that does not
expose its own types. Type what you can (often by wrapping it - see rule 4).

### 1. Annotate every variable

```python
# Correct - typed even though the value makes the type obvious
counter: int = 5

# Wrong - no annotations, "it's clearly an int" is not an excuse.
counter = 0
```

### 2. Annotate containers, not just scalars

Base scalars (`int`, `str`, `float`, `bool`, `bytes`) annotate directly
Containers and composites must state their element types too - a bare `list` or
`dict` annotation is not enough.

**Default to the lowercase builtins** (`list`, `dict`, `set`, `tuple`), not the
capitalized `typing` aliases (`List`, `Dict`, `Set`, `Tuple`). Python 3.9+
supports the builtins directly and `typing` is soft-deprecating the aliases, so
`list[str]` is the forward-looking choice, not just "also fine."

**Exception - matching an existing file:** if the file you're editing already
uses the `typing` aliases throughout, keep using them for consistency *within
that file* rather than mixing both spellings. Don't introduce the old style
into a new file, and don't mix conventions within one file - convert the whole
file only if the user asks for that.

```python
counter: int = 5      # base scalar - direct

fields: list[str] = ["name", "age", "email"]      # correct - the default choice

# Only if this file already uses the typing aliases elsewhere:
fields: List[str] = ["name", "age", "email"]

# Wrong - element type omitted
fields: list = ["name", "age", "email"]
```

(`Any` still comes from `typing` - there's no builtin equivalent. `Optional[X]`
and `Union[X, Y]` both have native equivalents, `X | None` and `X | Y` on
3.10+; the same default-and-exception rule from above applies to them - see
rule 3.)

### 3. If a value may be None, mark it explicitly nullable

Never let a `None` hide inside an annotation that doesn't show it. **Default to
the native union syntax `X | None`**, not `typing.Optional[X]` - it needs no
import and is what modern Python converges on. Making the "this can be absent"
contract explicit forces callers to handle it, heading off `NoneType` errors
downstream.

```python
middle_name: str | None = None
result: ApiResponse | None = fetch(user_id)  # fetch may return None

# Only if this file already uses typing.Optional elsewhere:
from typing import Optional

middle_name: Optional[str] = None
```

### 4. Never pass around loose structured data - model it

When data has a **fixed (or nearly fixed) set of fields** - an API response,
a metadata bundle, a database row - do **not** move it around as a `dict`,
`tuple`, or `list` where the reader has to remember which keys exist or what each
position means. Define a `dataclass` (or class) so every field is named and typed.

`dict[str, Any]`, `list[Any]`, and bare `Any` are allowed **only** at the
boundary - the moment you receive or read the raw object. Validate it and
convert to your typed model immediately; the raw form must not leak further into
the code.

You may choose to give each response type a `from_dict` classmethod that does the key-lookups in
one place. Nested objects convert through their own `from_dict`, so the mapping
from raw JSON to typed fields lives entirely at the boundary:

```python
from dataclasses import dataclass
from typing import Any

@dataclass
class User:
    id: int
    user_name: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "User":
        return cls(id=data["id"], user_name=data["user_name"])

@dataclass
class BlogPost:
    id: int
    title: str
    content: str
    author: User | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BlogPost":
        author_data: dict[str, Any] | None = data.get("author")
        return cls(
            id=data["id"],
            title=data["title"],
            content=data["content"],
            author=User.from_dict(author_data) if author_data else None,
        )

def get_blog_post(post_id: int) -> BlogPost | None:
    raw_data: dict[str, Any] | None = fetch_post_from_api(post_id)
    if raw_data is None:
        return None

    return BlogPost.from_dict(raw_data)
```

The mirror image applies to *outgoing* data: build a `dict[str, Any]` only at
the very last moment, to hand to the request library - never carry that dict
around as your working representation.

### 5. Prefer `dataclass` when there's no real behavior

If a class has no methods tied to its data - or its only methods are `from_dict`
/ `to_dict` - make it a `@dataclass`, not a hand-written class. Reserve plain
classes for types with genuine behavior.

### 6. Type both sides of a tuple unpack

Unpacking a multi-value return can't carry inline annotations, so declare the
variables on their own lines first.

```python
# Wrong - unpacked variables are untyped.
names, total = get_names()

# Correct - declare the types, then unpack.
names: list[str]
total: int
names, total = get_names()
```

## Enums & constants (MANDATORY)

The dataclass rule says "don't pass loose *structures* around." The same logic
applies to loose *values*: a bare string or number that means something specific
should be named, so the meaning lives in the code instead of in the reader's head.

Constants and enums should be organized at the top of the file, right under imports.

### Fixed set of choices → `Enum`, never bare strings

When a value is one of a known, closed set - a status, a mode, a category - model
it as an `Enum`. A raw `str` invites types (`"acitve"`), gives no autocomplete,
and forces every reader to hunt for the valid values.

```python
from enum import Enum

class Status(Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"
    PENDING = "pending"


def set_status(user_id: int, status: Status) -> None:
    ...


set_status(user, Status.ACTIVE)   # valid values are discoverable and checked

# Wrong - a bare string; nothing stops set_status(user, "acitve").
def set_status(user_id: int, status: str) -> None:
    ...
```

### Magic numbers & strings → named constants

A literal whose value carries meaning (a limit, a threshold, a key, a URL) must
be a module-level `UPPER_CASE` constant. The name explains the value, and a
change happens in one place.

```python
MAX_RETRIES: int = 3
REQUEST_TIMEOUT_SECONDS: float = 30.0

for attempt in range(MAX_RETRIES):    # not: range(3)
    ...
```

Genuinely self-evident literals (`0`, `1`, `""`, `-1` for "not found") don't need
a name - reserve constants for values whose *meaning* isn't obvious from context.

## Layout

### Indentation
- **4 spaces per level. Never tabs.** Never mix tabs and spaces.
- Continuation lines: use Python's implicit joining inside `()`, `[]`, `{}`.
  Prefer wrapping in parentheses over backslash continuation.
- **House rule (narrows PEP 8):** when a call or definition doesn't fit on one
  line, break it with **one item per line, indented one level, a trailing comma
  after every item (including the last), and the closing bracket back at the
  indent of the opening statement.** The dedented closing bracket is what
  visually separates the arguments from the code that follows.

  ```python
  foo = long_function_name(
      var_one,
      var_two,
      var_three,
      var_four,
  )

  def long_function_name(
      var_one,
      var_two,
      var_three,
      var_four,
  ):
      print(var_one)
  ```

  ```python
  # Wrong: aligned with the opening delimiter (do not use this style).
  foo = long_function_name(var_one, var_two,
                            var_three, var_four)

  # Wrong: no trailing comma, closing) not on its own dedented line.
  foo = long_function_name(
      var_one,
      var_two)
  ```

### Maximum line length
- **79 characters** for code; **72 characters** for docstrings and comments.
  *If the project's formatter config (e.g. a line length in `pyproject.toml`)
  sets a different limit, follow the project - the tooling wins over this
  default*

### Blank lines
- **2 blank lines** around top-level function and class definitions.
- **1 blank line** around method definitions inside a class.
- Use blank lines *sparingly* inside functions to mark logical sections.

### Binary operator line breaks
Break **before** a binary operator (Knuth style) - operators stay next to their
operands:

```python
income = (gross_wages
          + taxable_interest
          - ira_deduction)
```

### Source encoding
- UTF-8, **always** declare encoding when reading or writing output.
- Code should only use ASCII characters, English words only.

## Nesting & control flow (MANDATORY)

Deep indentation is the clearest visual signal that a function is doing too much.
Every level of nesting is another condition the reader must hold in their head to
understand the line in front of them. Keep functions flat.

### The 3-depth rule

Counting the function body as the first level, code **must not exceed a third
level of indentation beyond the `def`.** If you need to go deeper, the inner
block is a separate responsibility - **extract it into a helper function.**

```python
# Too deep - logic buried three levels under `def`. Extract a helper
def process(items: list[Item]) -> list[Result]:
    results: list[Result] = []                        # depth 1, the body of the function
    for item in items:
        if item.is_valid:                             # depth 2 - 2 indent levels from def
            for field in item.fields:                 # depth 3 - function must NOT exceed beyond this
                if field.enabled:                     # depth 4 - this function is too complex
                    results.append(transform(field))  # depth 5
    return results


# Flat - the per-item work moved into a helper that owns its own nesting budget.
def process(items: list[Item]) -> list[Result]:
    results: list[Result] = []                                    # depth 1
    for item in items:
        maybe_result: list[Result] = _results_for_item(item)  # depth 2
        if maybe_result:
            results.extend(maybe_result)                          # depth 3 - maximum allowed
    return results


def _results_for_item(item: Item) -> list[Result]:
    if not item.is_valid:   # short circuit reduces depth
        return []
    return [                # list comprehension allows for less depth
        transform(field)
        for field in item.fields
        if field.enabled
    ]
```

To stay under that limit, apply the three techniques below on every function -
they are not optional.

### 1. Short-circuit with early returns (guard clauses)

Handle the failure/edge cases up front and `return` immediately, so the main
logic sits at the top indentation level instead of nested inside an `if`.

```python
# Wrong - the real work is nested under a condition
def run_logic(input_str: str | None) -> bool:
    if input_str is not None:
        # complex logic here with possible further nesting - harder to read
        return results
    return False


# Correct - reject the bad case first, then the main logic un-nested
def run_logic(input_str: str | None) -> bool:
    if input_str is None:
        return False

    # complex logic here - flatter and more readable
    return results
```

### 2. Rule out bad results one at a time to un-nest chained `if`s

When several conditions must all hold, don't pyramid them. Invert each into its
own guard clause that returns early; the happy path stays flat all the way down.

```python
# Wrong - each new condition adds a level of nesting.
def run_logic(input_str: str | None) -> bool:
    if input_str:
        regex_match: re.Match[str] | None = DATE_PATTERN.match(input_str)
        if regex_match:
            return is_valid_date(regex_match.group())

    return False


# Correct - short circuit every check, so the main logic never indents
def run_logic(input_str: str | None) -> bool:
    if not input_str:
        return False

    regex_match: re.Match[str] | None = DATE_PATTERN.match(input_str)
    if not regex_match:
        return False

    return is_valid_date(regex_match.group())
```

### 3. Never assign a value inside a condition - return it from a helper

Don't branch to decide *what a variable is* and assign it in each arm. Every time
a branch is later added, removed, or modified, one of the assignments is easy to miss, and a
variable can end up unset or wrong. Push the branching into a small helper whose
**return value** is the decision, then assign once from its result. The caller
reads a straight line, and the helper is independently testable.

```python
# Wrong - `words` is assigned inside each branch; add a third case and it's
# easy to forget an arm, leaving `words` unbound.
def capitalize_words(phrase: str) -> str:
    if " " in phrase:
        words: list[str] = phrase.split(" ")
    else:
        words: list[str] = [phrase]

    return " ".join([word.capitalize() for word in words])


# Correct - the decision lives in a helper that returns the value; the caller
# assigns exactly once.
def split_words(phrase: str) -> list[str]:
    if " " not in phrase:
        return [phrase]

    return phrase.split(" ")


def capitalize_words(phrase: str) -> str:
    words: list[str] = split_words(phrase)
    return " ".join([word.capitalize() for word in words])
```

This also keeps a variable's type and value defined in one place - reinforcing
the typing rules - instead of being repeated (and potentially diverging) across
branches.

## Function signatures (MANDATORY)

How a function is *called* is part of its readability. These rules stop a whole
class of bugs at the signature.

### 1. Never use mutable default argument

A default argument like `[]`, `{}`, or `set()` is created **once** at the definition time, and
**shared across every call** - so one call's mutations leak into the next. Default
to `None` and build the real value inside.

```python
# Wrong - the same list is reused on every call; appends accumulate across calls.
def add_item(item: str, items: list[str] = []) -> list[str]:
    items.append(item)
    return items


# Correct - None sentinel, fresh list per call
def add_item(item: str, items: list[str] | None = None) -> list[str]:
    if items is None:
        items = []

    items.append(item)
    return items
```

For a dataclass field, the equivalent is `field(default_factory=list)` - never a
bare mutable default:
```python
from dataclasses import dataclass, field


@dataclass
class Cart:
    items: list[str] = field(default_factory=list)  # not `items: list[str] = []`
```

### 2. Make behavior-changing flags keyword-only

Put a `*` before any boolean or mode argument so callers must name it. A bare
`True` at a call site says nothing; the keyword documents intent and the argument
order can't be transposed by accident.

```python
# Correct - the flag must be named at the call site
def find_user(user_id: str, *, include_archived: bool = False) -> User | None:
    ...


find_user(user_id, include_archived=True)   # intent is obvious

# Wrong - what does True mean here? and it's easy to swap with the next arg.
find_user(user_id, True)
```

(This is why the docstring example's `find_user` uses `*` - flags are always
keyword-only.)

### 3. Don't mutate the caller's arguments

Mutating a passed-in list, dict, or object in place is a side effect the caller
can't see from the signature. Build and return a new value instead; reserve
in-place mutation for a method acting on its own object's state.

```python
# Wrong - the caller's list is modified as a surprise side effect.
def normalize(names: list[str]) -> list[str]:
    for i in range(len(names)):
        names[i] = names[i].strip().lower()

    return names


# Correct - produce a new list; the input is left untouched.
def normalize(names: list[str]) -> list[str]:
    return [name.strip().lower() for name in names]
```

## Imports
- One import per line. At the top of the file, after the module docstring,
  before globals.
- Prefer **absolute** imports. Explicit relative (`from . import x`) is acceptable.
- **Never** wildcard import (`from module import *`).
- Imports should be ordered into 3 groups: stdlib, third-party, local imports.
  Each of these groups should be separated by one new line. Within these subgroups,
  imports should be ordered first by `import module` and then by `from module import ...`.
  Lastly, within these order by module name alphabetical.

  ```python
  import json                   # first import stdlib
  import os
  import sys                    # within the `import x` section, modules ordered alphabetically
  from pathlib import Path      # `import x` imports go before `from x import ...`

  import numpy                  # next come third party
  import requests
  from pandas import DataFrame
  ```
- When a single `from` import pulls in many names, wrap them one per line with a
  trailing comma (same style as the indentation rule above):

  ```python
  from x import (
      a,
      b,
      c,
  )
  ```

## Whitespace
- No space immediately inside brackets, before a comma/colon/semicolon, or
  before a call/index bracket:
  ```python
  spam(ham[1], {eggs: 2})     # not: spam( ham[ 1 ], { eggs: 2 } )
  dct["key"] = lst[index]     # not: dct ["key"] = lst [index]
  foo = (0,)                  # not: bar = (0, )
  ```
- One space around binary operators, comparisons, booleans, and assignment.
  Do **not** align assignments with extra spaces.
  ```python
  x: int = 1
  long_variable: int = 3      # not padded to align with x
  ```
- Around low-priority operators you may add space for grouping; keep it symmetric
  and never more than one space: `hypot2 = x*x  + y*y`.
- **No** spaces around `=` for keyword args / unannotated defaults;
  **do** use spaces when an annotation is present:
  ```python
  def munge(sep: AnyStr = None, limit=1000): ...    # annotated: spaces; plain: none
  ```
- `->` always surrounded by spaces. Annotation colon: no space before, one after
  (`x: int`)
- No trailing whitespace on any lines, only one allowed is newline character at the end
  of the file.

## Strings
- **House rule (PEP 8 leaves this open):** always use **double quotes** `"..."`.
  Never single quotes. This matches black's normalization.
  ```python
  name = "widget"   # not: name = 'widget'
  ```
  The one exception PEP 8 already grants: to avoid escaping an embedded quote,
  use the other delimiter - prefer `'he said "hi'` over `"he said \"hi\""`.
- Triple-quoted strings (docstrings) always use `"""`.
- **House rule: embed values with f-strings - never `.format()` or `%`.**
  ```python
  message = f"Loaded {count} rows from {table}"   # not: "...".format(...) or "%s" % ...
  ```
  **Security exception:** where interpolation would be an injection vector (SQL,
  shell), do **not** f-string the value in. Use the library's parametrization -
  e.g. `%s` placeholders passed to the DB driver, which escapes them:
  ```python
  cursor.execute("SELECT * FROM reviews WHERE user_id = %s", (username,))
  # NOT: cursor.execute(f"SELECT * FROM reviews WHERE user_id = {username}")
  ```
- **Logging is the other exception - use lazy `%s` interpolation, not f-strings.**
  Pass the values as trailing arguments and let the logging library interpolate
  only if the record is actually emitted. This skips the formatting work when the
  level is disabled and lets log aggregators (Sentry, CloudWatch, ...) group
  records by their constant template instead of seeing every interpolated string as unique.
  ```python
  logger.error("Request to %s failed: %s", url, error)      # correct
  # NOT: logger.error(f"Request to {url} failed: {error}")
  ```

# Comments
- Comments must stay true to the code - a stale comment is worse than none.
- Complete sentences, capitalized, `#` + single space. Inline comments ≥2 spaces
  from the code, and only when they add non-obvious information:
  ```python
  x = x + 1     # Compensate for border (not: # Increment x)
  ```
- For docstrings, see [Docstrings](#docstrings-mandatory) below.

## Docstrings (MANDATORY)

A docstring exists to save the reader from reading the body. Type hints already
state *what type* each value is - a docstring's job is to explain what it
*means*, when it may be absent, and how the function can fail. Do not restate the
types; add the information the signature cannot express.

### When a docstring is required
Every module, class, and function/method gets a docstring **unless** its name and
typed signature already make the behavior unambiguous. The bar for skipping is
high - reserve it for self-describing helpers like a dataclass's `from_dict` /
`to_dict`, or `get_name(self) -> str`. When in doubt, write one.

### Formatting (PEP 257)
- Triple double-quotes `"""`.
- One liner: text and closing `"""` on the same line - `"""Return the parsed row."""`.
- Multi-line: a 1-2 line summary, a blank line, then the details; closing `"""`
  on its own line.

### What a docstring MUST cover

When you write one, document all three of the following that apply:
1. **Args** - describe each argument's *meaning*, not its type. Always call out
  an argument that **changes behavior** (flags, modes, toggles) and one that
  **may be `None`**, stating what `None` does / means.
2. **Returns** - describe what the result *means logically*, not just its shape.
  **Always** state when it can be `None` and what a `None` return signifies.
3. **Raises** - list every exception the function may raise and the condition
  that triggers it, **naming the specific exception types**. Pay special
  attention to validations performed inside the function.

```python
def find_user(user_id: str, *, include_archived: bool = False) -> User | None:
    """Look up a single user by ID

    Args:
        user_id: The user's unique ID. Must be non-empty
        include_archived: When True, archived users are eligible to match;
            when False (default), archived users are treated as absent.

    Returns:
        The matching user, or None if no active user has that ID (archived
        users count as absent unless include_archived is True).

    Raises:
        ValueError: If user_id is empty
        ConnectionError: If the user store is unreachable.
    """
    if not user_id:
        raise ValueError("user_id must be non-empty")
    ...
```

Skip a section only when it genuinely doesn't apply - no args, nothing raised.
Never omit the `Returns` note about nullability when the return type includes
`| None`.

## Naming

| Kind | Convention | Example |
|---|---|---|
| Package / module | short, `lowercase` (module may use `_`) | `httplib`, `my_module` |
| Class / exception | `CapWords` (exceptions end in `Error`) | `ApiResponse`, `HttpServerError` |
| Function / variable / method | `lower_case_with_underscores` | `parse_now` |
| Constant | `UPPER_CASE_WITH_UNDERSCORES` | `MAX_OVERFLOW` |
| Type variable | `CapWords`, short (`_co` / `_contra` suffixes) | `T`, `VT_co` |

- First arg of instance methods is `self`; of class method, `cls`.
- Never use `l`, `O`, `I` as single-character names.
- `_single_leading` = internal use. `__double_leading` = name mangling.
  `trailing_` to dodge a keyword clash (`class_`). Don't invent `__dunder__` names.
- Declare public API with `__all__`; prefix internal names with a single `_`.

**Descriptive names.** Names should say what a thing *is* or *does*. Spell words
out. - `user_count`, not `uc` or `n`. Single letters are fine only for tiny,
conventional scopes (a comprehension index, `x`/`y` coordinates). A good name
removes the need for a comment.

**Boolean names read as yes/no questions.** Prefix them with `is_`, `has_`,
`should_`, `can_`, so the value's meaning is unmistakable at the call site.

```python
is_active: bool = user.status is Status.ACTIVE      # not: active / flag / status_ok
has_permissions: bool = "admin" in user.roles
if should_retry(response):
    ...
```

## Programming recommendations
- Compare to `None` with `is` / `is not`, never `==`. Beware `if x` when you mean
  `if x is not None`.
- `if foo is not None:` - not `if not foo is None:`.
- Empty sequences are falsy: `if not seq:` - not `if len(seq) == 0:`.
- Don't compare booleans with `==` / `is`: `if greeting:` - not `if greeting == True:`.
- Use `isinstance(obj, int)`, not `type(obj) is int`.
- Use `.startswith()` / `.endswith()`, not slicing, for prefix/suffix checks.
- Use `def f(x): ...` never `f = lambda x: ...`.
- Use `with` for resource cleanup.
- Prefer a comprehension over a manual `append` loop when building a list/dict/set
  from an iterable - but only while it stays **simple** (one `for`, at most one
  `if`). If you'd need nested `for`s or complex logic, use an explicit loop or a
  helper; an unreadable comprehension is worse than the loop it replaced.
  ```python
  names = [user.name for user in users if user.is_active]   # clear
  # NOT:
  # names = []
  # for user in users:
  #     if not user.is_active:
  #         continue
  #     names.append(user.name)
  ```

## Exceptions (MANDATORY)

A `try` block is a claim about *which* lines can fail and *how*. Keep that claim
precise: catch only what you expect, react to it immediately, and wrap as few
lines as possible so a bug never hides behind a handler meant for something else.

### 1. Catch only expected exceptions - never bare `except Exception`

Name the specific exception(s) a line can raise. A broad `except Exception`
(or bare `except:`) swallows bugs - typos, `KeyError`s, failures you never
intended to handle - and turns them into silent or mislabeled behavior. If
several types share a response, list them in a tuple.

```python
# Correct - only the failure we anticipate.
try:
    config: Config = Config.from_dict(raw)
except KeyError as error:
    logger.error("Config missing required key: %s", error)
    raise ConfigError("Incomplete configuration") from error

# Correct - a few related failures handled together
try:
    response: Response = client.get(url)
except (ConnectionError, TimeoutError) as error:
    logger.error("Request to %s failed: %s", url, error)
    raise

# Wrong - catch-all hides unexpected bugs behind an unrelated handler
try:
    config: Config = Config.from_dict(raw)
except Exception:
    return None
```

(Bare `except:` is even worse - it also traps `KeyboardInterrupt` and
`SystemExit`. The single legitimate use of a broad catch is rule 3's graceful
top-level boundary, and even there you log and re-raise or return a controlled
error, never silently continue.)

### 2. Log or print the error first, before anything else

The first statement in every `except` block records what went wrong - a
`logger.error` / `logger.exception` (or `print` where no logger exists) that
includes the exception. An error that is caught but never surfaced is a bug that
will never be found. Only after logging do you recover, translate, or re-raise.

```python
# Correct - the failure is recorded before we react to it
try:
    value: int = int(raw_value)
except ValueError as error:
    logger.error("Could not parse %r as int: %s", raw_value, error)
    value = 0

# Wrong - the exception is silently discarded.
try:
    value: int = int(raw_value)
except ValueError:
    value = 0
```

Prefer `logger.exception(...)` inside the handler when you want the full
traceback captured automatically.

### 3. Keep the `try` body to the minimum lines that can raise

Only the statement(s) that can actually throw the caught exception belong inside
`try`. Setup, and anything to run on success, goes outside it - in the `else`
clause or after the block. A fat `try` masks *which* line failed and lets one
handler catch exceptions from code it was never meant to guard.

```python
# Correct - only the risky lookup is guarded; success path is in `else`.
try:
    value: str = collection[key]
except KeyError as error:
    logger.exception("Key %r not found: %s", key, error)
    return default
else:
    return transform(value)     # A KeyError here would NOT be swallowed above


# Wrong - the whole body is wrapped, so a KeyError from transform()
# gets misattributed to the lookup
try:
    value: str = collection[key]
    return transform(value)
except KeyError:
    return default
```

**The one exception:** a deliberate *graceful-failure boundary* may wrap a large
span - e.g. an entire request handler wrapped so any unhandled error becomes a
controlled 5xx instead of a crash. This is the sanctioned place for a broad
catch, and it still obeys rule 2 (log first):

```python
def handle_request(event: dict[str, Any]) -> Response:
    try:
        return process(event)     # the whole operation is the unit of failure
    except Exception as e:
        logger.exception("Unhandled error processing request: %s", e)
        return Response(status=500, body="Internal Server Error")
```

### Also (from PEP 8)
- Use `raise X from Y` to chain; `raise X from None` to deliberately replace,
  carrying over the relevant detail.
- Derive custom exceptions from `Exception`, not `BaseException`; name them
  `...Error`.
- Prefer the OS-error hierarchy (`FileNotFoundError`, ...) over inspecting
  `errno`.
- Don't `return`/`break`/`continue` out of a `finally` - it cancels any
  in-flight exception.

## Annotations (PEP 484 / 526)
- Function annotations use PEP 484 syntax; `->` surrounded by spaces.
- Variable annotations: no space before the colon, one space after; spaces around
  `=` when there's a value.
  ```python
  code: int
  label: str = "<unknown>"      # not: code:int / code : int / result: int=0
  ```

## Trailing commas
- Mandatory for one-element tuples: `FILES = ("setup.cfg",)`.
- When each item is on its own line, add a trailing comma and put the closing
  bracket on the next line (eases diffs). Don't put a trailing comma on the same
  line as the closing bracket otherwise.

## Modern stdlib idioms
- **`pathlib` over `os.path`.** Use `Path` objects for filesystem paths - they're
  typed, composable, and read far better than the nested string calls.
  ```python
  from pathlib import Path

  config_path: Path = Path(base_dir) / "config" / "settings.json"
  text: str = config_path.read_text()
  # not: os.path.join(base_dir, "config", "settings.json") + open(...).read()
  ```
- **Make data immutable when it shouldn't change.** Prefer a `tuple` over a `list`
  for a fixed sequence, and freeze value-object dataclasses with
  `@dataclass(frozen=True)` so accidental mutation is a hard error.
  ```python
  from dataclasses import dataclass


  @dataclass(frozen=True)
  class Point:
      x: int
      y: int
  ```
- **`field(default_factory=...)`** for mutable dataclass defaults - see
  [Function signatures](#function-signatures-mandatory) rule 1.
