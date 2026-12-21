# Check 9. Numeric

- **Integer overflow and wraparound** (C/C++, Java, Go, C#, Rust release
  builds): `int mid = (lo + hi) / 2` overflows for large indexes; multiplying
  two `int`s before widening (`long total = a * b`); a counter or ID near the
  type's limit. Python integers don't overflow, but NumPy and fixed-width
  types do.
- **Narrowing casts and truncation:** `(int) longId`, `int32(x)`, float to
  int truncating toward zero, `uint` underflow (`len(xs) - 1` when empty).
- **Signed/unsigned mixing:** comparisons that promote a negative to a huge
  unsigned value.
- **Integer vs. float division:** `/` truncates on integers in Java, C, C#,
  and Go (`1 / 2 == 0`); Python `//` floors toward negative infinity,
  while C truncates toward zero.
- **Float equality and NaN:** `==` on computed floats; `x == NaN` is always
  false (use `isnan`); NaN spreading silently through sums, sorts, and
  `max`.
- **Money in binary floats:** `0.1 + 0.2 != 0.3`. Currency belongs in
  integers of minor units or a decimal type. Also check the **rounding mode**:
  Python `round(2.5) == 2` (banker's rounding); half-up is usually what a
  pricing spec means; rounding each line item vs. the total gives different
  results.
- **Unit mismatch:** seconds vs. milliseconds (`time.sleep(500)` meant
  500 ms; JS `Date` and `setTimeout` use ms), bytes vs. KB vs. KiB, percent as
  `0.15` vs. `15`, degrees vs. radians, cents vs. dollars.
- **Division by zero:** a denominator that can be zero for a reachable input
  (empty list, zero total, zero elapsed time).
- **Comparisons that can never vary:** comparing a value against something
  outside its type's range (`byte b; if (b == 200)`), or `x >= 0` on an
  unsigned value.
- **Accumulated error:** summing many floats in a loop where precision
  matters; incrementing a float as a loop counter.
- **Percentages and ratios:** computing a percentage with integer division
  first (`done / total * 100` is `0` until done); a ratio inverted.
- **Order of operations:** `a / b * c` vs. `a / (b * c)`; missing
  parentheses in a formula from the spec.

**Evidence.** Give concrete numbers: the inputs, the computed result, and the
expected result.
