# Testing Rules

The rules every test planned or written by the `write-tests` pipeline
follows. The test-planner applies all of them when it decides what to
test. The test-writer applies them when it turns the plan into code.

Where these rules and the repo's own conventions disagree on *style*
(file layout, naming, fixture style, assertion library), follow the
repo. Where they disagree on *substance* (what gets mocked, what gets
asserted, what gets covered), these rules win.

## Contents

1. [The stance: tests enforce correct behavior, not the code](#1-the-stance-tests-enforce-correct-behavior-not-the-code)
2. [Unit tests](#2-unit-tests)
3. [Mocking and mock verification](#3-mocking-and-mock-verification)
4. [What to cover, in priority order](#4-what-to-cover-in-priority-order)
5. [No repetition](#5-no-repetition)
6. [Rewriting and removing tests](#6-rewriting-and-removing-tests)
7. [Integration tests](#7-integration-tests)
8. [Performance tests](#8-performance-tests)
9. [Assertions](#9-assertions)
10. [Worked example](#10-worked-example)

---

## 1. The stance: tests enforce correct behavior, not the code

Assume the code under test was written by an intern or a badly outdated
model. Expect it to be full of bugs. **Tests enforce correct, expected
behavior. They do not reinforce the code line by line.** A test suite
that only confirms what the code already does is worthless.

- **Write tests from more than the code.** Base them on the code *and*
  on the external pieces it calls: what those pieces can return, and
  what they can throw, which the code may or may not handle. Read the
  docs or source of every collaborator to find out.
- **Derive expected behavior from intent, never from the
  implementation.** Intent comes from function and parameter names,
  docstrings, type signatures, the PR or commit description, callers,
  existing tests, specs, and the documented behavior of the libraries
  it uses. Reading the implementation tells you *what branches exist*.
  It never tells you *what the right answer is*.
- **Never write a test by running the code and pasting its output in as
  the expected value.** That bakes the bug in.
- **A failing test that exposes a real bug is a success.** It stays in
  the suite, failing, and is reported. It forces the author to go back
  and fix the code. It is never weakened, skipped, or deleted to make
  the run green.
- **Hunt for these, because outdated models and juniors write them
  constantly:**
  - Names that don't line up: a parameter spelled one way and used
    another, a variable assigned under one name and read under
    another. These are `NameError`s on paths nobody ran.
  - Hallucinated or outdated APIs: methods that don't exist on that
    type (`str.starts_with`), library functions removed or renamed in
    the version the lockfile pins, wrong argument names or order.
  - Exceptions from collaborators that the code never catches.
  - Resources used after they are closed or deleted (temp files,
    connections, cursors, streams), or never closed.
  - Off-by-one and wrong comparison operators (`<` vs `<=`), wrong
    slice bounds, integer vs float division.
  - Unhandled `None`, empty input, empty collections, zero, negative
    numbers, and very large values.
  - Overly loose checks: a prefix match that accepts too much
    (`startswith("http")` also matches `http_examples/`), case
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
- **Mock everything that doesn't belong to the file.** Mock every
  collaborator the file imports from another module: other local
  modules, and third-party libraries. The test exercises only the logic
  written in the file under test.
  - Standard-library calls that touch the outside world are mocked too:
    the filesystem, network, clock, randomness, and environment. For
    example, mock `tempfile.TemporaryFile` so it opens a file in the
    `resources` folder.
  - Plain value types and pure helpers with no I/O can stay real
    (`Path` construction, dataclasses, `json`, string and collection
    functions).
- **Test files go in a `resources` folder.** Whenever a test needs
  local files (input data, fixtures, fake downloads), put them in a
  `resources` folder under the repo's tests directory
  (`tests/resources/`), creating it if it doesn't exist. Reuse an
  existing resources folder if the repo already has one. Keep each file
  small, and name it for what it represents (`valid_two_rows.csv`,
  `truncated.csv`).
- **Follow the repo's conventions** for where test files live, how
  they are named, and which runner, fixture style, and mocking library
  they use. If the repo has no unit tests, use the ecosystem default
  (pytest for Python, the existing JS runner from `package.json`, the
  standard `testing` package for Go, and so on). Never add a new
  dependency to make that possible.

## 3. Mocking and mock verification

All mocked and external modules **need to be verified**: assert they
were called with the expected parameters.

- **Every test asserts every mock its run calls.** That covers every
  mock in place while the test runs that the run should call, wherever
  the mock was created: the test body, a decorator, a fixture
  (including autouse fixtures and `conftest.py`), `setUp`, or
  `beforeEach`. A mock that is called but never asserted on hides the
  most common bug in glue code: calling a collaborator with the wrong
  arguments or the wrong number of times.
- **Void methods are asserted too, especially void methods.** A method
  that returns nothing (`save`, `close`, `commit`, `send`, `publish`,
  `log`, `delete`, `flush`, `notify`) has no return value whose effect
  would show up in the result. Its call *is* its whole effect, so the
  call is the only thing that can catch a bug in it. Assert it exactly:
  `repo.save.assert_called_once_with(expected_record)`, not
  `assert repo.save.called`.
- **Assert exactly, not loosely.** For each mock the run calls, assert
  the full set of calls: arguments and count together.
  - Exactly one call: `assert_called_once_with(...)`.
  - Several calls: compare the whole list, for example
    `assert mock.call_args_list == [call(a), call(b)]`. Checking only
    the last call or "any call" misses extra and missing calls.
  - Never just `assert_called()`, `.called`, or `toHaveBeenCalled()`
    with no arguments, unless the arguments truly can't be known (for
    example a generated ID). Then match its type (`ANY`,
    `expect.any(String)`), and still assert the count and every
    argument that can be known.
- **Assert "not called" once, where it is the point.** When a branch
  must *not* call a collaborator (the local-file branch must not
  download), assert that it was not called in the test for that
  branch. Don't repeat the same "not called" assertion in every other
  test that takes the same branch (section 5).
- **Verify the order** when it matters (open before write, write before
  commit).
- **Mocks must enforce the real signature.** Use the strict form of
  your mocking library (`create_autospec` / `autospec=True` in Python,
  typed mocks in TypeScript, interface fakes in Go). A plain permissive
  mock accepts calls the real function would reject, so it hides
  hallucinated arguments.
- **Patch where the name is looked up**, not where it is defined (in
  Python, `module_under_test.name`, not `library.name`).
- **Mock return values and exceptions must be realistic.** Model them
  on the collaborator's documented return type and documented
  exceptions, not on whatever the code under test happens to do with
  them.
- Don't mock the code under test. Don't assert only on mocks when the
  function also returns or changes something observable.

## 4. What to cover, in priority order

For the code the change adds or modifies:

1. **Happy path.** The main documented behavior, with realistic input.
2. **Branch coverage.** Every `if`/`else`, `match` arm, loop
   zero/one/many, early return, and short-circuit gets at least one
   test that takes it.
3. **Edge cases.** Boundaries (empty, zero, one, max, off-by-one
   neighbors), `None`/null, unusual but valid input (unicode, spaces,
   upper case, very long), and input that *almost* matches a condition.
4. **Exception handling.**
   - For each collaborator, read its docs (third-party) or its source
     (local module) and list every exception it can throw. Plan one
     test per exception: the mock raises it, and the test asserts the
     code catches and handles it the way intent requires (a clear
     error, a retry, a fallback, cleanup). Also assert what was or
     wasn't called after the failure.
   - Also test every exception the code itself raises or should raise.
   - When the code doesn't handle a documented exception, the test
     still asserts correct handling. That test fails, and the failure
     is the finding.
5. **Testing each method.** Every function and method in the changed
   code gets its own direct tests, private helpers included, even when
   the happy path already reaches it. Testing a helper directly is
   where its edge cases get covered thoroughly.
6. **Bad actor input.** Any public entry point (a public function or
   method, an API endpoint, a CLI, or a message handler) can be called
   with anything. Its callers can't be trusted to pass valid or even
   well-formed arguments. Test input that is neither valid nor of the
   expected shape: the wrong type, `None`, empty, malformed, a value
   that is neither of the accepted kinds (a path that is neither a URL
   nor a local file), oversized, or hostile (path traversal,
   injection strings, control characters). Assert that the code
   rejects it cleanly with a clear error. It must not crash deep in a
   collaborator or silently do the wrong thing.

Concrete suspected bugs from section 1 aren't a separate category. Each
one gets a test in whichever category above it falls under, asserting
the *correct* behavior, and the plan flags it as a suspected bug.

## 5. No repetition

Each fact is asserted in the test whose purpose it is, not in every
test that happens to pass through it.

- **Before adding a test, ask: does another test already check this?**
  If one does, don't add it, or narrow it to what is new.
- **The same goes for assertions within a test.** Example: assert that
  `file_downloader` is never called only in the local-file happy-path
  test. Most other tests also use a local file, and asserting it in
  every one of them adds nothing but noise.
- The one exception is section 3: a test always asserts the calls its
  own run makes to mocks.
- **Before removing a test, ask: does any function lose coverage?** If
  it does, move that coverage into another test first.

## 6. Rewriting and removing tests

**Never rewrite a failing test just to let the PR through.** When the
change makes an existing test fail, answer these questions first:

1. **Was the test reinforcing buggy behavior?** If the old expectation
   was itself wrong, it's a bad test. Fix it, and record that reason.
2. **Which expectations fail, and does the change introduce a bug?**
   If the refactor no longer calls a method the test expected, ask
   whether dropping that call could introduce bugs.
   - No longer calling an input-format checker is a likely bug. The
     test is right, the code is wrong, and the test stays.
   - Swapping the CSV processor from pandas to polars is a legitimate
     refactor. The test's mocks and assertions must change to the new
     collaborator, with the same behavioral expectations.
3. **Was the code fully removed, or moved?** If it was removed, remove
   the tests that only tested it, after checking section 5 for lost
   coverage. If it was moved to a new module, move its tests to that
   module's test file, and update the mocks and patch targets to match.

## 7. Integration tests

Integration tests are slow. They need far more resources, and often
run against real instances of the product. Keep them minimal.

- **Integration tests cover only the bare-minimum happy paths that
  show the service is correctly connected to the services it talks
  to.** One happy path per connection the change adds or alters.
- **Failures belong in unit tests.** All bad-behavior patterns and the
  code's reactions to them (an SSL error connecting to an external
  service, a 404, a timeout) are tested in unit tests with mocked
  collaborators, never in integration tests.
- **Use the repo's integration setup.** If the repo has integration
  tests (a separate directory, marker, or command), follow that setup
  exactly. Never add infrastructure such as docker-compose files, CI
  config, environments, or new dependencies. If the repo has no
  integration setup, and the connection can't be exercised with what
  the repo already provides, list the integration test as not tested,
  with a reason.
- Never run against production data or shared accounts.

## 8. Performance tests

Performance tests may be unit or integration tests, but they take a
different approach, so they have their own rules. Add one only if at
least one of these is true:

1. **The code is performance critical.**
2. **The code is on a hot path that runs millions of times.**
3. **The code is at risk of a timeout.**
4. **The change fixes a bug about timeouts, denial of service, or
   crashes under load.**

For example:

- Code that processes a bank's transactions is on a hot path that runs
  millions of times a day, so it must run fast. Performance test.
- Event processing for a multiplayer server must keep lag low for a
  good user experience. Performance test.
- A Lambda that processes large amounts of data, with a 15-minute
  timeout:
  - Worst-case runs of 2 to 3 minutes are fine. No performance test.
  - Average runs of 10 minutes or more are at risk. Performance test.
- A fix for a timeout, an outage caused by denial of service, or a
  crash under load. Performance test.

How to write one:

- **Test at the bottleneck.** Network-heavy code gets an integration
  test. CPU-heavy or filesystem-heavy code gets a unit test.
- **Write it like any other test, but wrapped in a timer, and assert
  the elapsed time is below a bound.** Use the repo's benchmark harness
  if it has one (pytest-benchmark, `go test -bench`, JMH); otherwise
  use a plain monotonic timer (`time.perf_counter`,
  `performance.now()`).
- **The bound comes from the requirement, and the plan states where it
  came from.** Examples: the timeout, an SLA, a latency budget, or the
  pre-fix measurement for a regression. Use input of realistic or
  worst-case size, since that's what the requirement is about.
- If none of the conditions above holds, plan no performance test.

## 9. Assertions

- Assert on **exact expected values** derived from intent, not on
  "truthy", "not None", or "no exception raised", unless that is the
  whole contract.
- **Every test asserts something.** A test that only calls the code
  checks nothing beyond "it didn't crash".
- One behavior per test. The name says the scenario and the expected
  outcome: `test_read_csv_downloads_url_before_loading`, not
  `test_read_csv_2`.
- For an exception path, assert the exception type *and* the
  meaningful part of the message or error code, and assert what did or
  did not happen to collaborators before the failure.
- Tests are deterministic. Pin time, randomness, and environment. No
  sleeps, no ordering dependencies between tests, and no network in
  unit tests.

## 10. Worked example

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
`local_prcs.load_data`, because they don't belong to this file. In the
URL test, `tempfile.TemporaryFile` is mocked too, to open a file in
`tests/resources/`. Every mock uses autospec, and every test asserts the
calls its run makes to them.

**Before writing a test, read the collaborators.** Read
`file_downloader`'s docs, `csv_processor`'s docs, and
`local_file_processor`'s source, and list what each can throw.

**The tests, in priority order (unit, one file `tests/test_csv_reader.py`):**

1. **Local file, happy path.**
   - Assert `file_downloader` is never called. This is the branch
     assertion, made here and nowhere else.
   - Assert `load_data` is called once with `Path(path)`.
   - Assert `process_csv` is called once with the expected bytes, read
     from a file in `tests/resources/`, and `ignore_cols=False`.
   - The function returns `process_csv`'s result.
2. **URL, happy path.**
   - Mock `tempfile.TemporaryFile` to open a file in
     `tests/resources/`.
   - Assert `file_downloader` is called once with the expected URL and
     that temp file.
   - Assert `load_data` is called once with that file's path.
   - Assert `process_csv` is called once with the expected bytes.
3. **Branch: the ignore-columns flag is True.** Assert `process_csv`
   gets `ignore_cols=True`.
4. **`_is_url`, tested directly.** The happy paths reach it, but a
   direct test is where its edge cases get covered. Cases:
   - A local absolute path starting with `/` is False.
   - A local relative path is False.
   - An `http://` URL is True.
   - An `https://` URL is True.
   - A path to an `http_examples/` folder is False. **This test shows
     the code is buggy**: it's a prefix check, not a scheme check.
5. **Exception handling: `file_downloader` failures** (from its docs):
   - a network failure to connect is caught and handled
   - an SSL error is caught and handled
   - a 404 (site not found) is caught and handled
6. **Exception handling: `local_prcs.load_data` errors** (from its
   source):
   - file not found
   - failure to open the file
7. **Exception handling: `process_csv` errors** (from its docs):
   - bytes in the wrong format
   - unexpected EOF
8. **Bad actor input.** `path` is neither a URL nor a local file path
   (`""`, `None`, `"::not a path::"`, a number). `read_csv` is a public
   API, so callers can't be trusted to pass valid or well-formed
   arguments. Assert that it rejects the input with a clear error.

**Suspected bugs these tests will expose:**

- `import web_driver import file_downloader`, `import .local_file_processor`,
  and the missing `:` after the signature are syntax errors, so every
  test fails at import.
- The parameter is `ingore_colums_names`, but the body reads
  `ignore_columns`; it assigns `loaded_date` but reads `loaded_data`.
  Both are `NameError`s.
- `str.starts_with` doesn't exist (it's `startswith`).
- `TemporaryFile` objects have no `filename` attribute, and the
  downloaded file is read after the `with` block has closed it.
- `_is_url("http_examples/data.csv")` is True.
- No exception from any collaborator is caught (tests 5 to 7), and no
  input is validated (test 8).

All the exception tests will fail and show the code is bad. That is
fine: tests enforce correct, expected behavior. Test 8 will also expose
a problem and force the author to revisit the code.
