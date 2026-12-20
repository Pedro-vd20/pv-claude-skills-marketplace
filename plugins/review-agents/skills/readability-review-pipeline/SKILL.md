---
name: readability-review-pipeline
description: >
  Run a gated readability review of a code change and produce a
  machine-checkable result for automated workflows. A deterministic
  pre-pass (Python AST checks, ruff, lizard, and comment patterns) measures
  function length, annotations, public docstrings, nesting, parameter
  counts, dead code, and LLM comment habits. If ruff or lizard is missing,
  the reviewer does those checks by hand and raises WARNINGs that are
  surfaced to a human; only a missing git stops the run. Then the readability-reviewer agent confirms or dismisses
  every pre-pass hit and applies the judgment rules (naming, declaration
  placement, comment quality, duplication, over-engineering). A gate checks
  freshness, that every hit was handled, and verdict consistency. Use when
  the user or a coding workflow asks for a "readability review", "is this
  code readable", "review naming/comments/function length", or a
  readability gate before merging. This is the required entry point for the
  readability reviewer.
argument-hint: "[PR number | branch | commit range] [--base <ref>] [--out <dir>]"
---

# Readability Review Pipeline

You are the **orchestrator**. You don't review code yourself. You run the
deterministic scripts, brief the reviewer, and record its result. Don't
add, drop, or re-word findings in your own context.

Pipeline:

1. **Target:** resolve the base and the output directory.
2. **Pre-pass:** `readability_prepass.py` checks the tools, writes the
   patch, and runs the deterministic checks. A missing linter makes the
   run DEGRADED (best effort, with WARNINGs). A missing git stops it.
3. **Review:** one `readability-reviewer` agent.
4. **Record:** the report and `result.json`.
5. **Gate:** `readability_gate.py`.

## Step 1: Resolve the target, base, and output directory

Arguments: `$ARGUMENTS`

- **No target:** review the current branch plus uncommitted changes. Base is
  the merge-base of `HEAD` with the default branch. The pre-pass computes
  it when `--base` is left out.
- **Branch or commit range:** for a range `A..B`, the base is `A`.
- **PR number:** get the base branch with
  `gh pr view <n> --json baseRefName,headRefOid`. The reviewer reads the
  working tree, so `HEAD` must equal `headRefOid`. If it doesn't, stop and
  say the PR must be checked out first (`gh pr checkout <n>`). Don't switch
  branches yourself.
- **`--base <ref>`** overrides the computed base.
- **`--out <dir>`** is where all artifacts go. An automated workflow should
  always pass it. Default: a new temp directory.

## Step 2: Pre-pass

```bash
out="<--out value, or: $(mktemp -d "${TMPDIR:-/tmp}/readability-review.XXXXXX")>"
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/readability_prepass.py" --out "$out" [--base <base>]
```

It writes `$out/prepass.json` and `$out/full.patch`. `$out` may sit inside
the repo; its files are left out of the change.

- **Exit 3 (git missing):** **stop**. Don't spawn the reviewer and don't
  write `result.json`, so the gate fails closed. Tell the user to install
  git.
- **Exit 0 with `status` `DEGRADED`:** ruff or lizard isn't installed.
  Continue. The reviewer checks those rules by hand and raises a WARNING
  per affected file. Note the script's WARNING lines for Step 5.
- **Exit 1 or 2:** **stop** the same way and quote the error. Never fall
  back to a review without the pre-pass.
- **Exit 0:** read `prepass.json`. If `files` is empty, nothing is
  reviewable (only docs, generated, or non-source files changed). Skip the
  reviewer and write a PASS `result.json` with no findings and no
  `prepass` decisions.

## Step 3: Review

Spawn one `review-agents:readability-reviewer` with:

```
Review this change for readability.
- Pre-pass: <$out>/prepass.json (already run; its hits must each get a decision)
- Patch: <$out>/full.patch
- Base: <prepass.json base>
Follow your instructions and output format exactly, ending with the JSON block.
```

Check the reply's final JSON block. It counts only if it parses and
`status` is `"REVIEWED"`. If not, re-run the reviewer **once**. If it fails
again, stop: write no `result.json`, and report the failure.

- **`TOOLS_MISSING`:** the pre-pass report is incomplete. Report it as in
  Step 2.
- **`WRONG_ENTRY`:** your prompt was missing a path. Fix the prompt and
  re-run. This doesn't use up the retry.

## Step 4: Record the result

Write the reviewer's markdown report, unchanged, to `$out/report.md`.

Write `$out/result.json` with exactly this schema. Copy `verdict`,
`findings`, `prepass`, and `warnings` verbatim from the reviewer's JSON
block:

```json
{
  "schema": 1,
  "prepass_digest": "<prepass.json diff_digest, verbatim>",
  "status": "REVIEWED",
  "verdict": "PASS | PASS_WITH_NOTES | CHANGES_REQUESTED",
  "findings": [{"id": "F1", "severity": "MUST_FIX", "rule": "R1", "location": "path:line"}],
  "prepass": [{"id": "P1", "decision": "CONFIRMED", "finding": "F1"}],
  "warnings": [{"id": "W1", "severity": "WARNING", "tool": "ruff", "location": "path", "message": "..."}]
}
```

## Step 5: Run the gate and finish

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/readability_gate.py" --prepass "$out/prepass.json" --result "$out/result.json"
```

The gate checks that:
- the pre-pass ran, and every best-effort file carries a WARNING,
- the result belongs to this pre-pass, and the code hasn't changed since,
- every pre-pass hit has a decision: exact hits confirmed under the same
  rule, and leads confirmed or dismissed with a reason,
- each severity matches its rule, and the verdict matches the findings,
- the verdict isn't CHANGES_REQUESTED.

It exits 0 on pass and non-zero on fail.

**Severities.** MUST-FIX blocks the change, and SHOULD-FIX doesn't. WARNING
doesn't block it either, but it **must reach the user**. A WARNING never
fails the gate. The gate's output lists warnings and sets
`needs_human_review: true`.

**Surface every WARNING to the user.** If the gate output has warnings,
start your reply with them, before the report, even when the gate passed:

```
⚠ WARNING: review these closely before accepting the change:
- <location>: <message>
<install lines, if any warning is about a missing tool>
```

If another agent or workflow invoked this skill, it must pass these lines
on to its user unchanged.

End your reply with the report, then a final line giving the gate's JSON
output verbatim and the artifacts path: `Gate: <json> · artifacts: <$out>`.
Report the gate result as it is. Don't argue with a failing gate.

**For automated workflows:** the calling loop should run the gate itself
against `<out>/prepass.json` and `<out>/result.json`, and act on its exit
code rather than on this reply. When the gate's JSON has
`needs_human_review: true`, the loop must show its `warnings` to a person
(for example in the PR description or a notification), even though the
gate passed. Pass `--block-on-warnings` to fail instead. If code changes
after review, the gate
fails with "code changed since the pre-pass", and the loop must run this
pipeline again.

## Rules

- Read-only end to end. Write only inside `$out`. Don't fix findings,
  commit, push, or comment on a PR unless the user separately asks after
  seeing the report.
- Don't add findings of your own or change the reviewer's decisions. If
  you think one is wrong, say so in one line after the report.
- Report faithfully. A failed pre-pass, a failed review, or a failed gate
  is stated plainly, never smoothed over.
