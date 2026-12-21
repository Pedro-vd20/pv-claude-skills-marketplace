# coding-workflows

Builds a feature from a description: plan it, code it, test it, and review it
in a loop. The planning pieces also work on their own.

| Component | What it is |
|---|---|
| `skills/first-principles` | Decides or audits hard-to-reverse design choices |
| `agents/spec-to-techdoc` | Turns a feature spec into a detailed implementation doc for this repo. Opus 5.5, effort high, read-only (no shell) |
| `skills/build-feature` | Entry point for the whole loop. Plans, asks for approval, runs the workflow, brings you disputes, and commits |
| `workflows/implement-loop.js` | The loop itself, for one repo |
| `agents/repo-profiler` | Works out a repo's test, lint, and build commands. Sonnet 5.5, read-only |
| `agents/implementer` | Writes source code, never tests. Sonnet 5.5 |
| `agents/command-runner` | Runs commands for the workflow, which has no shell. Haiku 5.5 |
| `scripts/loop_support.py` | Finds the other plugins' files, creates the run directory, checks copied files |

Requires the `testing-practices` and `review-agents` plugins, `git`, and
`python3`. Dynamic workflows must be on: on the Pro plan they are off by
default, so turn on **Dynamic workflows** in `/config`.

## build-feature

```
/coding-workflows:build-feature Add CSV export to the orders page
/coding-workflows:build-feature docs/specs/export.md --repo ../api --repo ../web
```

You approve the implementation doc first. Then each round, up to 5:

1. The **implementer** writes or fixes the code. The guard reverts any test
   file it touched.
2. Existing tests run. If one fails, the next round starts.
3. The **test planner and writer** add tests. The guard reverts any source
   file they touched. If a test fails, the reviewers are skipped and the next
   round starts.
4. The **correctness reviewer** checks the change, knowing every earlier
   finding. CRITICAL, HIGH, and MUST-FIX findings start another round. Lesser
   ones go in the final report.

- **Disputes come to you.** The implementer can dispute a test or finding if
  it has evidence. The item is set aside while the rest continues. Your ruling
  is final.
- **No agent commits.** `git status` shows the whole change at any time, and
  there is one commit at the end, on a feature branch.
- **Old failures don't count.** The checks run once before any change, and
  tests that already failed are ignored.
- **A step that didn't run never counts as a pass.** If a review or a guard
  check goes missing, the loop stops and says so.

### Different repos and languages

Nothing in the loop assumes a language. An agent reads each repo's CI config
and docs to find its commands and test layout. If it gets something wrong,
correct it in the repo's `.claude/coding-loop.json`. Every field is optional
and replaces what the agent found:

```json
{
  "checks": [
    {"name": "unit", "kind": "test", "cwd": ".", "command": "make test", "evidence": "manual"}
  ],
  "test_globs": ["qa/**"],
  "source_globs": ["src/testing/**"]
}
```

`source_globs` is for source code that looks like tests, such as a
`src/testing/` library.

### Good to know

- **Permissions:** the agents edit files and run commands. In Manual mode
  you'd approve many prompts, so use auto mode or allow the repo's commands
  first. Write commands in `.claude/coding-loop.json` without parentheses,
  redirects, pipes, or `;`, because Claude Code may refuse those.
- **Cost:** a clean run takes about 15 agents, and a run that uses all 5
  rounds can take over 60. Claude Code may show a large-workflow warning.
- **Tests inside source files**, such as Rust `#[cfg(test)]` modules, can't be
  guarded, because the guard works on whole files.
- **Files git ignores** are invisible to the guard.
- **Only correctness is reviewed so far.** To add a reviewer, add a row to
  `REVIEWERS` in the workflow.

Test the loop with `node --test plugins/coding-workflows/tests/*.test.mjs`.

## spec-to-techdoc

**Give it** the bird's-eye view of the feature: API definitions, tables and
schemas, and the infrastructure it runs on. A ticket, ADRs, and scale targets
help but are optional.

```
Use the spec-to-techdoc agent on docs/specs/bulk-import.md and save the
result to docs/techdocs/
```

**It returns** one of two results, each with a JSON block a workflow can
branch on:

- `READY`: the full doc. The agent can't write files, so the caller saves it.
- `NEEDS_INPUT`: questions, all in one round, each with options and a
  recommendation. It asks only when the answer would change the design.
  Smaller gaps are listed in the doc as assumptions. To continue, run it
  again with the spec and your answers.

**What to do with the doc:**

1. Optionally audit it with `first-principles-reviewer` (`review-agents`) in
   `audit-plan` mode, passing the spec or ticket as the goal. Feed any
   findings back to this agent along with the doc.
2. Write the code, following the work plan in order.
3. Pass the acceptance criteria to `/write-tests` (`testing-practices`) as
   `--context`, so tests check the intent and not the implementation.
