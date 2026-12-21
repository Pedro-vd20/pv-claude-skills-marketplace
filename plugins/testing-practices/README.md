# testing-practices

Testing rules plus an **adversarial test-writing pipeline**. It assumes the
change under test was written by an intern or an outdated model and is full
of bugs, and writes the tests that expose them.

| Component | What it is |
|---|---|
| `skills/write-tests` | Entry point. Runs snapshot → plan → validate → write → guard → confirm run → report |
| `agents/test-planner` | Opus 5.5. Learns how the repo tests code (runner, unit and integration layout, mocking style), reads the change adversarially, and returns a JSON plan: every test, its mocks and how each is verified, and its exact assertions. Pipeline-only, read-only (no shell) |
| `agents/test-writer` | Sonnet 5.5. Writes the planned tests in the repo's style, runs them, and reports each as PASS / FAILS_SUSPECTED_BUG / DISPUTED / BLOCKED / BROKEN. May edit only the planned test files |
| `scripts/test_guard.py` | The deterministic guard. `snapshot` backs up the working tree; `validate-plan` rejects plans that touch non-test paths or leave a changed source file uncovered; `check --restore` reverts every change outside the plan |
| `references/testing-rules.md` | The rules both agents follow: unit tests are the bulk and are organized by file, every mock the run calls is asserted exactly (void methods too), happy path → branches → edge cases → exception handling → each method → bad actor input, test files in `tests/resources/`, no repeated assertions, never rewrite a failing test to pass a PR, minimal happy-path integration tests, timed performance tests only where warranted |

## Usage

```
/write-tests                     # current branch + uncommitted changes vs the default branch
/write-tests 123                 # a checked-out PR
/write-tests --base HEAD~3 --context "adds retry to the uploader"
```

Requires `git` and `python3`. The repo's own test runner must already be
installed: the pipeline never installs dependencies.

## Guarantees

- **Source is never modified.** The writer's prompt forbids it. Beyond
  that, `test_guard.py` snapshots the tree before any agent runs, and
  afterwards reverts every changed file that isn't a planned test file,
  including uncommitted source, which is restored from its backup. A
  moved `HEAD` is reported, not silently fixed.
- **Failing tests stay failing.** A test that fails because the code is
  wrong is the output, not a problem. It is never weakened, skipped, or
  deleted.
- **Why a skill, not one agent:** Claude Code subagents can't spawn
  subagents. So the Opus planner returns its plan to the skill, and the
  skill dispatches the Sonnet writer with it.

- **The reverse check:** `test_guard.py check-source` reverts test files
  that a source-writing agent changed. The `coding-workflows` loop uses it
  for its implementer. Repos with an unusual layout can pass `--test-glob`
  and `--source-glob` when taking the snapshot.

Files ignored by git (for example `.env`) are invisible to the guard. Test
caches (`__pycache__`, `.pytest_cache`, `.coverage`, ...) are allowed to
change.
