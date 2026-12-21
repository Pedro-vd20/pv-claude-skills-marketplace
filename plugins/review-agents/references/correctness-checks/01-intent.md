# Check 1. Intent vs. behavior

Applied during Step 2 (the intent ledger) on every change. Misreading the
requirement is the largest single class of bugs in LLM-written code (20.8%,
Tambon et al. 2024), so look for each of these in every changed unit.

- **Different behavior.** The code does something plausible but different
  from what the PR, docstring, or name says. `get_active_users()` returns all
  users; the docstring says "inclusive" but the code uses `<`; `sort_by_date`
  sorts ascending when the PR says newest first.
- **Partial implementation.** A stub, `TODO`, `pass`, `NotImplementedError`,
  hard-coded return, or only the happy path, where the PR or docstring claims
  the full behavior. `def validate(x): return True  # TODO`. Also: the PR
  lists three cases and the code handles two.
- **Overfit to the examples.** Works only for the inputs in the tests or the
  PR description: special-casing a test value (`if n == 3: return 6`), or
  logic that only holds for the example's shape (one item, one currency, one
  timezone).
- **Unrequested behavior change.** The diff changes semantics nobody asked
  for: a default value, ordering, rounding, an error that used to be raised
  and now isn't (or the reverse), a field dropped from an output, a case that
  used to be handled. Highest risk in "refactor" and "cleanup" PRs, which
  claim identical behavior: diff the old and new behavior path by path.
- **Name lies.** `is_*`/`has_*` with side effects; `get_*` that creates or
  mutates; `try_*`/`safe_*` that raises; `validate_*` that silently fixes
  input instead of rejecting it; `delete_*` that soft-deletes when the PR says
  hard delete (or the reverse).
- **Docstring lies.** Check each documented claim separately:
  - **Returns:** the code returns what is documented on every path, including
    the documented `None`/empty case, and never returns an undocumented
    `None`.
  - **Raises:** each documented exception is actually raised under the
    documented condition, and the code doesn't raise undocumented ones for
    ordinary input (including ones that escape from callees).
  - **Args:** documented units, ranges, and defaults match the code
    (`timeout` in seconds vs. milliseconds; default `None` meaning "all").
  - **Side effects:** documented "does not modify" holds (see check 6).
- **Comment lies.** An inline comment describes logic the line doesn't do
  (`# retry 3 times` above a loop that runs 4; `# skip deleted` above a filter
  that keeps them).
- **Hallucinated API.** A call to a function, method, keyword argument, or
  attribute that doesn't exist in the installed version: `df.sort(by=...)`,
  `requests.get(url, retry=3)`, `list.push`. Confirm by reading the library
  source in the repo's environment or its existing uses in the repo; never
  from memory alone.
- **Contract with the tests.** If tests in the change assert behavior that
  contradicts the docstring or PR, report the disagreement and which side
  the code follows.

**How to report.** Cite both sides: the claim (with its source and location)
and the code that departs from it. When sources disagree and you can't tell
which is right, put it under "Needs human check", not in findings.
