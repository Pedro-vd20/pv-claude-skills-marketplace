# Check 2. Wrong thing used

Single-token mistakes: the code is structurally right but names, picks, or
combines the wrong thing. These are the most common one-line bug fixes in
real projects (ManySStuBs4J, Karampatsis & Sutton, MSR 2020). Read each
changed expression and ask "is this the right one?"

- **Wrong variable or field** (the most common, ~13–15% of single-statement
  fixes): a similarly named variable used in place of the intended one.
  `if (x < 0) y = -y;`, `user.id` where `order.user_id` was meant,
  `start` reused where `end` was meant, the outer loop variable used inside
  the inner loop.
- **Wrong function with the same arguments** (~6%): `min`/`max`,
  `add`/`set`, `get`/`get_or_default`, `startswith`/`endswith`,
  `floor`/`ceil`, `any`/`all`, `append`/`extend`, `find`/`index`.
  `max(lo, min(hi, v))` written backwards clamps wrongly.
- **Swapped arguments of the same type:** `copy(dst, src)` for a
  `copy(src, dst)` API; `timedelta(minutes, hours)`;
  `assertEqual(actual, expected)` is harmless, but `range(end, start)` is not.
  Check the callee's parameter order whenever two arguments share a type.
- **Wrong receiver:** the right method on the wrong object.
  `other.close()` for `self.close()`, `request.user` vs. `obj.owner`.
- **Wrong operator:** `and`/`or`, `<`/`<=`, `+`/`-`, `==`/`!=`, `=` vs. `==`
  in languages where both compile, `is` vs. `==` (Python, for values),
  `&`/`&&`, `/` vs. `//`.
- **Missing or extra negation:** `if user.banned` where `if not user.banned`
  was meant; a double negative that cancels; an inverted guard clause that
  returns early on the success case.
- **Condition too broad or too narrow:** a missing or extra clause.
  `if a or b` where `a and b` was meant; a filter missing one of the PR's
  stated criteria.
- **De Morgan mistakes:** `not (a and b)` rewritten as `not a and not b`.
- **Copy-paste slips:** a duplicated block with one edit forgotten
  (`width = img.width; height = img.width`); identical branches; the same
  condition twice in an `if`/`elif` chain (`if a.x > b.x … elif a.x > b.x`);
  self-comparison `x == x`; self-assignment `a = a`.
- **Wrong constant or literal:** a wrong magic number, index, status code,
  key name, or swapped `True`/`False`. A dictionary key or field name string
  misspelled so it silently reads nothing (`row.get("adress")`).
- **Failed swap:** `a = b; b = a`.
- **Operator precedence:** `a & b == c` (parses as `a & (b == c)` in C, Java,
  and JS), `!a == b`, `x + y >> 1`, `-x ** 2` in Python (is `-(x ** 2)`),
  `a or b and c`, ternary inside string concatenation.
- **Shadowing:** a local name hides the field, parameter, import, or builtin
  the code meant to use (`list = ...`, `id = ...`, a loop variable named like
  the outer collection).

**Evidence.** Name both the wrong thing and the right one, and show why the
right one is right: the docstring, the surrounding code's pattern, the
parallel line it was copied from, or the callee's signature.
