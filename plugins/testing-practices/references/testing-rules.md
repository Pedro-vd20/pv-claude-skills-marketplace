# Testing Rules

The rules every test planned or written by the `write-tests` pipeline
follows. The test-planner applies all of them when it decides what to
test. The test-writer applies them when it turns the plan into code.

Where these rules and the repo's own conventions disagree on *style*
(file layout, naming, fixture style, assertion library), follow the
repo. Where they disagree on *substance* (what gets mocked, what gets
asserted, what gets covered), these rules win.

## Contents

1. [The stance: the code is guilty until proven innocent](#1-the-stance-the-code-is-guilty-until-proven-innocent)
2. [Unit tests](#2-unit-tests)
3. [Mocking and mock verification](#3-mocking-and-mock-verification)
4. [What to cover, in priority order](#4-what-to-cover-in-priority-order)
5. [Integration tests](#5-integration-tests)
6. [Performance tests](#6-performance-tests)
7. [Assertions](#7-assertions)
8. [Worked example](#8-worked-example)

---

## 1. The stance: the code is guilty until proven innocent

Assume the code under test was written by an intern or a badly outdated
model. Expect it to be full of bugs. A test suite that only confirms
what the code already does is worthless; the job is to find where it
is wrong.

- **Derive expected behavior from intent, never from the
  implementation.** Intent comes from function and parameter names,
  docstrings, type signatures, the PR or commit description, callers,
  existing tests, specs, and the documented behavior of the libraries
  it uses. Reading the implementation tells you *what branches exist*.
  It never tells you *what the right answer is*.
- **Never write a test by running the code and pasting its output in as
  the expected value.** That bakes the bug in.
- **A failing test that exposes a real bug is a success.** It stays in
  the suite, failing, and is reported. It is never weakened, skipped,
  or deleted to make the run green.
- **Hunt for these, because outdated models and juniors write them
  constantly:**
  - Names that don't line up: a parameter spelled one way and used
    another, a variable assigned under one name and read under
    another. These are `NameError`s on paths nobody ran.
  - Hallucinated or outdated APIs: methods that don't exist on that
    type (`str.starts_with`), library functions removed or renamed in
    the version the lockfile pins, wrong argument names or order.
  - Resources used after they are closed or deleted (temp files,
    connections, cursors, streams), or never closed.
  - Off-by-one and wrong comparison operators (`<` vs `<=`), wrong
    slice bounds, integer vs float division.
  - Unhandled `None`, empty input, empty collections, zero, negative
    numbers, and very large values.
  - Overly loose checks: a prefix match that accepts too much
    (`startswith("http")` also matches `httpfoo.csv`), case
    sensitivity, unanchored regexes, whitespace.
  - Error paths that swallow exceptions, catch too broadly, return a
    wrong default, or leave state half-written.
  - Mutable default arguments, mutating the caller's input, shared
    state between calls.
  - Async code that is never awaited; time zones and naive datetimes;
    string encoding (bytes vs text, `"w+"` vs `"wb+"`); file position
    not rewound after writing.
  - Branches that are unreachable, or reachable but untested, and
    parameters that are accepted but silently ignored.

## 2. Unit tests

Unit tests must be the **absolute bulk** of the suite. Minimize
expensive integration tests and maximize unit tests.

- **Organize unit tests by source file.** One unit test file covers
  exactly one source file. It tests only the code defined in that file.
  That keeps each test file small and makes it easy for the reviewer to
  see what is covered.
- **Isolate the file.** Every collaborator the file imports from
  *another* module is mocked: other local modules, and third-party
  libraries. The test exercises only the logic written in the file
  under test.
- **Keep real** the language's own standard library utilities and
  plain value types (`Path`, dataclasses, `json`, collections, string
  functions), **unless** they do network I/O, are slow, or are
  nondeterministic (clocks, randomness, UUIDs, environment). Those get
  mocked or pinned. Keeping cheap stdlib calls real is deliberate: it
  is what catches misuse of the stdlib, like reading a closed temp file
  or calling an attribute that doesn't exist.
- **Follow the repo's conventions** for where test files live, how
  they are named, and which runner, fixture style, and mocking library
  they use. If the repo has no unit tests, use the ecosystem default
  (pytest for Python, the existing JS runner from `package.json`, the
  standard `testing` package for Go, and so on). Never add a new
  dependency to make that possible.

## 3. Mocking and mock verification

- **Every test asserts every mock that is active during its run.** No
  exceptions. "Active" means any mock in place while the test runs,
  wherever it was created: in the test body, a decorator, a fixture
  (including autouse fixtures and `conftest.py`), `setUp`, or
  `beforeEach`. A mock that is set up but never asserted on hides the
  most common bug in glue code: calling a collaborator with the wrong
  arguments, the wrong number of times, or not at all.
- **Void methods are asserted too, especially void methods.** A method
  that returns nothing (`save`, `close`, `commit`, `send`, `publish`,
  `log`, `delete`, `flush`, `notify`) has no return value whose effect
  would show up in the result. Its call *is* its whole effect, so the
  call is the only thing that can catch a bug in it. Assert it exactly:
  `repo.save.assert_called_once_with(expected_record)`, not
  `assert repo.save.called`.
- **Assert exactly, not loosely.** For each active mock, assert the full
  set of calls the run should make: arguments and count together.
  - Exactly one call: `assert_called_once_with(...)`.
  - Several calls: compare the whole list, for example
    `assert mock.call_args_list == [call(a), call(b)]`. Checking only
    the last call or "any call" misses extra and missing calls.
  - Never just `assert_called()`, `.called`, or `toHaveBeenCalled()`
    with no arguments, unless the arguments truly can't be known (for
    example a generated ID). Then match its type (`ANY`,
    `expect.any(String)`), and still assert the count and every
    argument that can be known.
- **Assert the negative too.** Every active mock the run must *not*
  call (the local-file branch must not download; an error raised before
  the write must not commit) is asserted as not called. A mock is never
  left unasserted just because this test's path doesn't reach it.
- **Verify the order** when it matters (open before write, write before
  commit).
- **Mocks must enforce the real signature.** Use the strict form of
  your mocking library (`create_autospec` / `autospec=True` in Python,
  typed mocks in TypeScript, interface fakes in Go). A plain permissive
  mock accepts calls the real function would reject, so it hides
  hallucinated arguments.
- **Patch where the name is looked up**, not where it is defined (in
  Python, `module_under_test.name`, not `library.name`).
- **Mock return values must be realistic.** Model them on the real
  collaborator's documented return type, not on whatever the code
  under test happens to do with them.
- Don't mock the code under test. Don't assert only on mocks when the
  function also returns or changes something observable.

## 4. What to cover, in priority order

For every function or method the change adds or modifies:

1. **Happy path.** The main documented behavior, with realistic input.
2. **Branch coverage.** Every `if`/`else`, `match` arm, loop
   zero/one/many, early return, and short-circuit gets at least one
   test that takes it.
3. **Edge cases.** Boundaries (empty, zero, one, max, off-by-one
   neighbors), `None`/null, unusual but valid input (unicode, spaces,
   upper case, very long), and input that *almost* matches a condition.
4. **Error paths.** Every exception the code raises or should raise,
   every collaborator failure it should handle (the mock raises), and
   the state left behind after a failure.
5. **Suspected bugs.** A targeted test for each concrete bug you
   suspect from section 1, asserting the *correct* behavior.

When a change **modifies** existing behavior, update the existing tests
that assert the old behavior, and say why. When a change **removes**
behavior, remove the tests that only tested it, and say why. Never
change an existing test's expectation just because the new code
disagrees with it. Find out first which one is right; a changed test
expectation needs a reason grounded in the change's intent.

## 5. Integration tests

Integration tests check that real components work together. They catch
what unit tests structurally cannot: that the contracts the mocks
assumed actually hold.

- **Write few.** Write an integration test only for a boundary that the
  change adds or alters *and* that the unit tests mocked out, such as
  a new call into another module, a database query, a serializer and
  deserializer pair, or a CLI or HTTP entry point wired to its handler.
- **One integration test per boundary**, covering its happy path and
  its most important failure. Leave branch-by-branch coverage to the
  unit tests.
- **Use the repo's integration setup.** If the repo already has
  integration tests (a separate directory, marker, or command), follow
  that setup exactly. If it doesn't, write one only when the test can
  stand up everything it needs inside test code, using temp
  directories, in-memory databases, or local test servers the existing
  dependencies already provide. Never add infrastructure such as
  docker-compose files, CI config, or new dependencies. If a needed
  integration test can't be written under those limits, list it as
  not tested, with a reason.
- **Integration tests must be hermetic.** They never touch real
  external services, shared accounts, or production data. They clean
  up after themselves and pass when run in any order.

## 6. Performance tests

Performance tests take a different approach from correctness tests. Plan
one only when:

- the change makes an explicit performance claim (adds caching,
  batching, pagination, or an index, or says "O(n)" or "faster"), or
- the change touches a path the repo already benchmarks.

Then:

- **Prefer deterministic proxies over wall-clock time.** For example,
  the cache means the backing fetch runs once for N lookups, the batch
  sends one request per K items, the loop is linear (operation counts
  at n and 10n scale by about 10, not 100). These are ordinary unit
  tests with a `performance` category, and they never flake.
- **Wall-clock benchmarks** go only through the repo's existing
  benchmark harness (pytest-benchmark, `go test -bench`, JMH, and so
  on), in its existing location, and are never part of the regular
  unit run. Never assert a hard time threshold in a unit test.
- With no harness and no deterministic proxy, list the performance
  concern as not tested, with a reason.

## 7. Assertions

- Assert on **exact expected values** derived from intent, not on
  "truthy", "not None", or "no exception raised", unless that is the
  whole contract.
- **Every test asserts something.** A test that only calls the code
  checks nothing beyond "it didn't crash".
- One behavior per test. The name says the scenario and the expected
  outcome: `test_read_csv_downloads_url_before_loading`, not
  `test_read_csv_2`.
- For an error path, assert the exception type *and* the meaningful
  part of the message or error code, and assert what did or did not
  happen to collaborators before the failure.
- Tests are deterministic. Pin time, randomness, and environment. No
  sleeps, no ordering dependencies between tests, and no network.

## 8. Worked example

```python
'''
Module for processing local files or network downloads into csv files
'''

import web_driver import file_downloader # third party module
import tempfile # third party module
from csv_processor import process_csv, Dataframe    # third party module
from pathlib import Path # python standard lib

import .local_file_processor as local_prcs # local module

def read_csv(path: str, ingore_colums_names: bool = False) -> Dataframe
    if _is_url(path):
        with tempfile.TemporaryFile(mode='w+', encoding='utf-8') as temp:
            local_file_name: Path = temp.filename
            file_downloader(path, temp)
    else:
        local_file_name: Path = Path(path)

    loaded_date: bytes = local_prcs.load_data(local_file_name)
    return process_csv(loaded_data, ignore_cols=ignore_columns)


def _is_url(path: str) -> bool:
    return path.starts_with('http')
```

**What gets mocked:** `file_downloader`, `process_csv`, and
`local_prcs.load_data`, because they don't belong to this file. Each
uses autospec and has its arguments asserted. `tempfile` and `Path` stay
real: they are stdlib, cheap, and local, and keeping them real is what
exposes the temp-file bugs below.

**What an adversarial plan finds before writing a single assertion:**

| Suspected bug | How a test exposes it |
|---|---|
| `import web_driver import file_downloader` and `import .local_file_processor` are syntax errors; so is the missing `:` after the signature | Any test that imports the module fails at collection |
| Parameter is `ingore_colums_names`, body reads `ignore_columns` | Happy path raises `NameError` |
| Assigned `loaded_date`, read `loaded_data` | Happy path raises `NameError` |
| `str.starts_with` does not exist (it is `startswith`) | Every call raises `AttributeError` |
| `_is_url("http_exports/data.csv")` is True: a prefix check, not a scheme check | Edge case: a local path starting with "http" must not be downloaded. Assert `file_downloader` not called |
| `_is_url("HTTPS://x/y.csv")` is False | Edge case: scheme matching should be case-insensitive |
| `TemporaryFile` objects have no `filename` attribute | URL branch raises `AttributeError` with real `tempfile` |
| `load_data` reads the temp file *after* the `with` block closed and deleted it | URL branch: assert `load_data` receives a path that still exists and holds the downloaded bytes |
| Downloaded content is written but the file position is never rewound | Same test: the content read back must equal what the downloader wrote |
| The ignore-columns flag never reaches `process_csv` correctly | Assert `process_csv` called with `ignore_cols=True` when the flag is True, `False` by default |

**Resulting test list (unit, one file `tests/test_csv_reader.py`):**

1. Happy path, local file: `load_data` called once with `Path(path)`,
   `process_csv` called once with its return value and
   `ignore_cols=False`, `file_downloader` not called; returns
   `process_csv`'s result.
2. Happy path, URL: `file_downloader` called once with the URL and a
   writable file; `load_data` receives a path that exists and holds the
   downloaded content; `process_csv` called with `load_data`'s result.
3. Branch: the flag is True, so `process_csv` gets `ignore_cols=True`.
4. Edge: `"http_exports/data.csv"` is treated as local.
5. Edge: `"HTTPS://host/x.csv"` is treated as a URL.
6. Edge: empty string path (decide from intent: a clear `ValueError`,
   not a crash deep inside `load_data`).
7. Error: `file_downloader` raises, so the error propagates, and
   `load_data` and `process_csv` are not called.
8. Error: `load_data` raises `FileNotFoundError` for a missing local
   file, so it propagates and `process_csv` is not called.
9. `_is_url`: `"http://x"` and `"https://x"` are True; `"ftp://x"`,
   `"x.csv"`, and `""` are False.

Most of these will **fail** against this code. That is the point: each
failure is a bug report with a test attached.
