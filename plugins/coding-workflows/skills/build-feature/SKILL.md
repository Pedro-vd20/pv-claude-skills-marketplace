---
name: build-feature
description: >
  Build a feature end to end from a description or spec, in any language:
  write an implementation doc for approval, then run a loop where a coder
  implements, test agents write tests, and a reviewer checks the result,
  until nothing blocks or 5 rounds pass. Brings disputes to the user, and
  commits once at the end. Works across several repos.
argument-hint: "<feature description | path to spec> [--repo <dir>]... [--context <path>]"
disable-model-invocation: true
---

# Build Feature

You run the steps around the `implement-loop` workflow: planning before it,
decisions between runs, and the commit after it. The workflow does the
coding, testing, and reviewing. **You don't write code or tests, and you
don't rule on disputes.**

Request: `$ARGUMENTS`

## Step 1: Check the setup

1. Find the repos: every `--repo`, or the current one. If the feature
   clearly needs a repo you weren't given, ask.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_support.py" resolve`.
   If the status is not `OK`, stop and tell the user which plugin to install.
   Keep `tools` for Step 4.
3. In each repo, run `git status --short`. **The tree must be clean**,
   because the loop measures its change from `HEAD`. If it isn't, show the
   files and ask the user to commit or stash them. Don't do it yourself.
4. If a repo is on its default branch, tell the user you'll create
   `feature/<slug>` there once they approve the plan.

`<slug>` is a short name for the feature, in lowercase letters, digits, and
hyphens.

## Step 2: Write the implementation doc

For each repo, spawn `coding-workflows:spec-to-techdoc` with the request (or
spec path), any `--context`, and the absolute repo path. With several repos,
start with the one that defines the shared contract (usually the API or
schema) and give its doc to the others as context.

- **`NEEDS_INPUT`:** ask the user its questions, with its options and
  recommendation. Then run it again with the answers.
- **`READY`:** create the run directory and save the doc there as `plan.md`,
  word for word:

  ```bash
  python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_support.py" init --repo <repo> --name <slug>
  ```

  Keep the `repo` and `out_dir` it prints. If the name is taken, add `-2`.

## Step 3: Get approval

Show the user a short summary per repo: the approach, the decisions worth
checking, the assumptions, and the path to the doc. Say which branch you'll
use, and that the loop runs many agents and commits once if it succeeds.

**Wait for approval.** If they want changes, run `spec-to-techdoc` again with
the doc and their feedback. Then create or confirm the branch.

## Step 4: Run the loop

Start the workflow by name with the Workflow tool, one repo at a time, in the
order from Step 2. Pass `args` as a JSON object, not a string:

```
name: "coding-workflows:implement-loop"
args: {
  "repo": "<repo>",
  "plan_path": "<out_dir>/plan.md",
  "base": "<full SHA of HEAD>",
  "out_dir": "<out_dir>",
  "attempt": 1,
  "tools": <the tools object from Step 1>,
  "profile_override": <contents of <repo>/.claude/coding-loop.json, if it exists>
}
```

It runs in the background. Tell the user they can follow it in `/workflows`,
then wait for it to finish. **Don't touch the repo while it runs.** The guard
would treat your edits as an agent's.

## Step 5: Act on the result

Save the result to `<out_dir>/result-<attempt>.json`, then act on `status`:

| Status | What to do |
|---|---|
| `DONE` | Go to Step 6 |
| `NEEDS_USER` | Settle the disputes, then relaunch |
| `ROUND_LIMIT` | Show the open items and settle any disputes. Ask whether to run 5 more rounds, change the plan, or stop |
| `CODER_BLOCKED` | Ask the user the question in `reason`. Add the answer to `plan.md`, then relaunch |
| `PROFILE_INCOMPLETE`, `ENVIRONMENT_BROKEN` | Show the reason. The user fixes the environment, or gives the right command for `.claude/coding-loop.json`. Relaunch with the new `profile_override`, leaving out `profile` and `baseline` |
| `GUARD_FAILED` | Stop. An agent committed, or a change couldn't be reverted. Show `reason` and `git status`, and let the user decide |
| Anything else | Show the reason. Ask whether to relaunch |

**Settling a dispute.** Show each one on its own, with both sides:

- the test or finding, and what it asks for
- who disputes it, their claim, and their evidence
- what the plan says about it, quoted

You may say which side the evidence supports, but **the user decides**:

- **The item is wrong.** The test gets corrected, or the finding is
  dismissed.
- **The item is right.** The code must change, and it can't be disputed
  again.

If their answer changes a requirement, update `plan.md` too.

**Relaunching.** Use the same `args`, with `attempt` one higher, plus these
fields copied unchanged from the last result: `profile`, `baseline`,
`ledger`, `is_built`, `has_tests`. Add one ruling for each settled dispute:

```
"rulings": [{ "item_id": "<id>", "item_is_wrong": true, "note": "<the user's decision, in their words>" }]
```

## Step 6: Confirm and commit

1. **Check it yourself.** Run every command in `baseline.checks`, each in its
   `cwd`. The workflow only had an agent's word for the results. If anything
   fails that isn't in `baseline.failures`, say so and don't commit.
2. **With several repos,** finish all of them first. Then compare what each
   one sends with what the others expect: paths, fields, types, error codes.
   If something doesn't match, report it and don't commit.
3. **Commit** in each repo on the feature branch. Add files by name from
   `git status`, leaving out caches and build output. Follow the repo's
   commit style. Never commit to the default branch, and don't push or open a
   PR unless asked.
4. **Report:**

```markdown
## <Feature>: <done | needs you | stopped>

<What was built, in 2-3 sentences.>

**Checks:** <each command and its result, from your own run>
**Rounds:** <n> · **Commit:** <branch and SHA>

### Fixed along the way
<one line per fixed item in the ledger>

### Your decisions
<each dispute and its ruling>

### Worth a look
<notes and warnings, most important first>
```

Leave out empty sections. Always list `warnings`, such as a check that was
dropped or a file nobody reviewed. Only correctness was reviewed, so point
the user to the security and readability review pipelines if the change needs
them.
