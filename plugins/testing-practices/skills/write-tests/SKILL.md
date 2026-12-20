---
name: write-tests
description: >
  Write unit and integration tests for a code change, adversarially:
  assume the change was written by an intern or an outdated model and is
  full of bugs, and write the tests that expose them. A test-planner
  agent (Opus) learns how the repo tests code and reads the change,
  then returns a plan listing each test and exactly what it must
  assert. A test-writer agent (Sonnet) writes and runs those tests. A
  deterministic guard reverts any change to a non-test file, so source
  code is never modified. Use when the user or a coding workflow asks
  to "write tests for this change/PR/branch", "add tests for my diff",
  "test this", "cover this with tests", or "find bugs in this with
  tests".
argument-hint: "[PR number | branch | commit range] [--base <ref>] [--out <dir>] [--context <text>]"
---

# Write Tests Pipeline

You are the **orchestrator**. You don't plan or write tests yourself. You
run the deterministic guard, brief the two agents, and report their
results. Don't second-guess the planner's expectations, and don't touch
the tests the writer produced.

**Source code is never modified.** Not by the agents, and not by you.
Not even to fix a bug the tests exposed. Bugs are reported, not fixed.

Pipeline:

1. **Resolve** the target, base, and output directory.
2. **Snapshot:** `test_guard.py snapshot` records the tree and the
   change.
3. **Plan:** the `test-planner` agent learns the repo's testing setup
   and plans the tests. `test_guard.py validate-plan` checks the plan.
4. **Write:** the `test-writer` agent writes and runs the tests.
5. **Guard:** `test_guard.py check --restore` reverts anything outside
   the plan.
6. **Confirm:** re-run the planned test files yourself.
7. **Report.**

## Step 1: Resolve the target, base, and output directory

Arguments: `$ARGUMENTS`

- **No target:** test the current branch plus uncommitted changes. The
  base is the merge-base of `HEAD` with the default branch
  (`origin/HEAD`, else `main`, else `master`). If `HEAD` *is* the
  default branch and there are uncommitted changes, the base is `HEAD`.
- **Branch or commit range:** use it. For a range `A..B`, the base is
  `A`, and `B` must be checked out.
- **PR number:** get the base branch and description with
  `gh pr view <n> --json baseRefName,headRefOid,title,body`. The PR must
  already be checked out: `HEAD` must equal `headRefOid`. If it isn't,
  stop and say it must be checked out (for example
  `gh pr checkout <n>`). Don't switch branches yourself. Use the title
  and body as context.
- **`--base <ref>`** overrides the computed base.
- **`--context <text>`** is what the change is meant to do. With no
  `--context` and no PR, use the commit messages since the base
  (`git log --format=%B <base>..HEAD`), plus anything the user said in
  this conversation about the change's purpose.
- **`--out <dir>`** is where all artifacts go. Default: a new temp
  directory. It may sit inside the repo; the guard leaves it out.

## Step 2: Snapshot

```bash
out="<--out value, or: $(mktemp -d "${TMPDIR:-/tmp}/write-tests.XXXXXX")>"
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/test_guard.py" snapshot --base <base> --out "$out"
```

This writes `$out/snapshot.json`, `$out/change.patch`, and
`$out/backup/`: a copy of every file that differs from `HEAD`, so any
uncommitted source can be restored byte for byte.

- On a non-zero exit, **stop** and report the error.
- If `changed_code_files` and `changed_test_files` are both empty,
  **stop**: there is no code to test. Say so.

## Step 3: Plan

Spawn one `testing-practices:test-planner`:

```
Plan tests for this change. Assume it is riddled with bugs.
- Snapshot: <$out>/snapshot.json
- Patch: <$out>/change.patch
- Rules: ${CLAUDE_PLUGIN_ROOT}/references/testing-rules.md
- Context: <PR title and body, --context, or commit messages, verbatim>
Follow your instructions and output format exactly, ending with the JSON block.
```

Take the **last** fenced `json` block of the reply and write it,
unchanged, to `$out/test-plan.json`. Then act on its `status`:

- **`WRONG_ENTRY`:** your prompt was missing an input. Fix the prompt
  and re-run.
- **`BLOCKED`:** stop and report the planner's reason.
- **`NOTHING_TO_TEST`:** validate it (below). If it is valid, report the
  `not_tested` reasons and stop.
- **`PLANNED`:** validate it:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/test_guard.py" validate-plan --snapshot "$out/snapshot.json" --plan "$out/test-plan.json"
```

If it is `INVALID`, re-run the planner **once**, with the same prompt
plus `- Revision: <the errors array, verbatim>`. Overwrite the plan and
validate again. If it is still invalid, **stop**. Report the errors and
spawn no writer. Never fix the plan yourself.

Validation warnings don't block. Carry them into the report.

## Step 4: Write

Spawn one `testing-practices:test-writer`:

```
Write and run the tests in this plan.
- Plan: <$out>/test-plan.json
- Rules: ${CLAUDE_PLUGIN_ROOT}/references/testing-rules.md
- Patch: <$out>/change.patch
Follow your instructions and output format exactly, ending with the JSON block.
```

Write the last `json` block of its reply to `$out/write-result.json`.
If there's no parseable block, write `{"schema": 1, "status": "NO_RESULT"}`
so the guard records the failure. Don't re-run the writer before Step 5:
first, the guard must see what it changed.

## Step 5: Guard

**Always run this, whatever the writer returned:**

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/test_guard.py" check --snapshot "$out/snapshot.json" --plan "$out/test-plan.json" --result "$out/write-result.json" --restore
```

- **`violations`** are files outside the plan that the writer changed.
  `--restore` has already put them back as they were at snapshot time.
  Report each one. If any shows `"restored": false`, say so at the top
  of the report, in bold: that file needs a manual check.
- **`head_moved: true`** means the writer committed, reset, or switched
  branches. That is not reverted automatically. Report it prominently
  with both SHAs, and don't try to fix it yourself.
- **Errors about the writer's result** (missing test ids, a bad status)
  mean the writer's report is incomplete. If the writer's own result
  was missing or malformed, re-run the writer **once**, then run this
  step again. Otherwise report the errors as they are.

## Step 6: Confirm

If there were source violations, the writer's test runs saw modified
source and don't count. In any case, re-run the planned test files
yourself, so the report rests on one run you saw:

```bash
<framework.test_command, scoped to the planned test file paths>
```

Use `framework.single_file_command` per file if the runner can't take
several paths. Run integration files with
`framework.integration_test_command`. Record the exit code and the
summary line. If this run disagrees with what the writer reported (a
"PASS" test fails, or the reverse), report the disagreement as it is;
don't re-label either one.

## Step 7: Report

Write `$out/report.md` and show it to the user:

```markdown
## Test report: <target> (base <short sha>)

**Result:** <N> tests planned, <P> pass, <B> fail on suspected bugs, <D> disputed, <K> blocked, <X> broken · guard: <PASS | FAIL (n violations reverted)>

### Suspected bugs (failing tests)
| Test | Location | What it asserts | What happened |
|---|---|---|---|
| T1 `test_name` | `tests/test_x.py:18` | <the plan's assertion> | <writer's detail> |

### Disputed expectations (needs a human)
<test, the planner's expectation, the writer's evidence>

### Blocked / broken
<test: reason>

### Tests written
| File | Kind | Action | Tests |
|---|---|---|---|

### Not tested
<path: reason, from the plan's not_tested>

### Open questions
<from the plan's open_questions>

### Guard
<violations reverted, head moved, validation warnings, and confirm-run disagreements, or "clean">

Confirm run: `<command>` → exit <code>, <summary line>
```

Leave out empty sections, except **Suspected bugs**: if there are
none, keep it with a single line, "None found."

End with: `Artifacts: <$out>`.

## Rules

- **Never modify source code**, and never edit or "fix" the tests
  yourself. You write only inside `$out`. If the user wants a found bug
  fixed, that is a separate request, made after they see the report.
- **Failing tests stay failing.** Don't mark them skip or xfail, and
  don't delete them. The failing test is the bug report.
- Don't commit, push, or comment on a PR unless the user separately
  asks after seeing the report.
- Report faithfully: an invalid plan, a guard violation, a moved HEAD,
  or a disagreement between runs is stated plainly, never smoothed
  over.
