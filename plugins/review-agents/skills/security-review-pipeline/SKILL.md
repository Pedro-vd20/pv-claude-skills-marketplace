---
name: security-review-pipeline
description: >
  Run a full, verified security review of a code change, of any size, and
  produce a machine-checkable result for automated workflows. A
  deterministic planner splits large diffs into review areas (infra/supply
  chain separate, app code grouped by module). Then come a scanner pre-pass
  (dependency audit, secrets, static analysis), one security-reviewer agent
  per area applying only the relevant checks, a cross-area review when areas
  interact, and an independent security-finding-verifier per candidate
  finding. Ends with a coverage and verdict gate. Use when the user or a
  coding workflow asks for a "security review", "security audit of this
  PR/branch", "is this change safe to merge", or a security gate before
  merging. This is the required entry point for automated loops and for
  large diffs.
argument-hint: "[PR number | branch | commit range] [--base <ref>] [--out <dir>]"
---

# Security Review Pipeline

You are the **orchestrator**. You don't review code yourself. You run the
deterministic scripts, brief the agents, and merge their results. Don't
re-investigate or second-guess findings in your own context. That is the
verifiers' job, and doing it here would bring back the bias the pipeline
exists to remove.

**Never decide on your own whether a diff is "too big". The plan decides.**
Spawn exactly one reviewer per area in `plan.json`, however few or many that
is.

Pipeline:

1. **Preflight:** every required tool and the `cve-mcp` server must be
   present, or the run fails.
2. **Plan:** `security_plan.py` writes `plan.json`.
3. **Scan:** `security-scan.sh`.
4. **Review:** one reviewer per area.
5. **Cross-area review:** only if needed.
6. **Verify:** one verifier per candidate.
7. **Merge:** the final report and `result.json`.
8. **Gate:** `security_gate.py`.

## Step 1: Resolve the target, base, and output directory

Arguments: `$ARGUMENTS`

- **No target:** review the current branch plus uncommitted changes. Base is
  the merge-base of `HEAD` with the default branch (`origin/HEAD`, else
  `main`, else `master`).
- **Branch or commit range:** use it. For a range `A..B`, the base is `A`.
- **PR number:** get the base branch with
  `gh pr view <n> --json baseRefName,headRefName,headRefOid`. The reviewers
  read the working tree, so the PR must already be checked out: `HEAD` must
  equal `headRefOid`. If it isn't, stop and report that it must be checked
  out (for example `gh pr checkout <n>`). Don't switch branches yourself.
- **`--base <ref>`** overrides the computed base.
- **`--out <dir>`** is where all artifacts go. An automated workflow should
  always pass it, so it knows where to find `result.json`. Default: a new
  temp directory.

Resolve the base to a commit SHA and use the same SHA everywhere below.

## Step 2: Preflight. Required tools, or fail

Every run must use the same analysis tools, so a missing tool fails the
review instead of reducing its coverage.

1. Run `bash "${CLAUDE_PLUGIN_ROOT}/scripts/security-scan.sh" --check-tools`.
   It checks for git, jq, python3, osv-scanner, gitleaks, and semgrep.
2. Check that the CVE MCP server works: call
   `mcp__plugin_review-agents_cve-mcp__check_kev_status` with
   `CVE-2021-44228`. If the tool doesn't exist, the server isn't installed.
   If the call errors, it is installed but broken.

If either check fails, **stop**:
- Don't plan, scan, or spawn any agent.
- Write `$out/preflight.json` as
  `{"status": "TOOLS_MISSING", "missing": [...], "install": [...]}`.
- Write no `result.json`, so the gate fails closed.
- Tell the user exactly what to install: the script's install lines
  verbatim, and for `cve-mcp` the setup in the review-agents plugin README.

## Step 3: Plan and scan

```bash
out="<--out value, or: $(mktemp -d "${TMPDIR:-/tmp}/security-review.XXXXXX")>"
mkdir -p "$out"
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/security_plan.py" --base <base-sha> --out "$out/plan.json" --patch-dir "$out/patches" --summary
bash "${CLAUDE_PLUGIN_ROOT}/scripts/security-scan.sh" --base <base-sha> --out "$out/scan" --ignore "$out" > "$out/scan-summary.md"
```

`$out` may sit inside the repo. The planner, the scanner, and the gate all
leave its files out of the change, so the pipeline's own artifacts never
count as code under review.

- If the planner fails (non-zero exit), **stop**. Report the failure and
  write no `result.json`. The gate then fails closed. Never fall back to an
  unplanned single review.
- If the scan exits non-zero, **stop** the same way: 3 means tools are
  missing, 4 means a scanner errored and the results are incomplete. Quote
  its status section in your report.
- Read `plan.json` to get:
  - `areas`, each with `id`, `kind`, `label`, and `files`
  - `patches.full` and `patches.areas.<id>`
  - `context_files`
  - `diff_digest`

  The agents have no shell. These patch files are how they see the change.
- **If `areas` is empty**, nothing is reviewable: only docs, tests, or
  generated files changed. Skip to Step 7 with verdict PASS and
  `areas_reviewed: []`.

## Step 4: Review every area

Spawn one `review-agents:security-reviewer` per area, **all in a single
message** so they run concurrently. If there are more than 12 areas, send
them in batches of 12. Prompt for each:

```
Review this area of a change for security vulnerabilities.
- Plan: <$out>/plan.json
- Area: <area id> (<kind>: <label>)
- Patch: <plan.json patches.areas.<area id>>
- Base: <base-sha>
- Scan report: <$out>/scan-summary.md (already run; don't run the scanner again). Raw reports are in <$out>/scan. Use only the hits located in your area's files.
Report findings only for your area's files. List interactions with other areas under Boundary notes.
Follow your instructions and output format exactly, ending with the JSON block.
```

Check each reply's final JSON block. An area counts as **reviewed** only if
the block parses, `status` is `"REVIEWED"`, and `area` equals the area ID
you assigned. If a reply fails this check, re-run that area **once**. If it
fails again, the area is not reviewed. Record it under `failures`, and never
mark it as reviewed.

Two other statuses stop the whole pipeline:
- **`TOOLS_MISSING`:** the environment broke mid-run. Report it as in
  Step 2.
- **`WRONG_ENTRY`:** your prompt was missing the plan or area. Fix the
  prompt and re-run the area. This does not use up its one retry.

## Step 5: Cross-area review (conditional)

Collect the **Boundary notes** from every area report. A cross-area review
is **needed** if any note refers to a file, endpoint, queue, or contract
owned by a *different* area. Check note paths against the other areas'
`files` lists in the plan.

- **Not needed:** set `cross_area_review` to `"not_needed"`.
- **Needed:** spawn one `review-agents:security-reviewer` with:

  ```
  Cross-area security review of interactions between areas of one change.
  - Plan: <$out>/plan.json
  - Patch: <plan.json patches.full>
  - Base: <base-sha>
  - Cross-area: <the relevant boundary notes, verbatim, each prefixed with its area ID>
  Follow your Cross-area mode instructions and output format, ending with the JSON block.
  ```

  Set `cross_area_review` to `"done"` if it returns a valid block with
  `area: "cross-area"`. Otherwise retry once, then set it to `"failed"`.

## Step 6: Verify each candidate in parallel

Gather the findings from all area reports and the cross-area report. Remove
duplicates: two findings with the same check and the same primary location
are one candidate, so keep the higher-confidence one. Number the candidates
C1, C2, ….

If there are none, skip to Step 7. Otherwise spawn one
`review-agents:security-finding-verifier` per candidate, **all in a single
message**, in batches of 12. Give each **only** these fields, never the
reviewer's Issue or Fix text or its reasoning:

```
Verify this candidate security finding. Assume it is false until the code proves otherwise.
- Finding ID: C<n>
- Claim: <Claim line, verbatim>
- Check: <number and name>
- Proposed severity: <severity>; finder confidence: <n>/10
- Locations: <Location line, verbatim>
- Exploit: <Exploit line, verbatim>
- Patch: <plan.json patches.full>
```

Sort each candidate by its verifier's result:

| Verifier result | Goes to |
|---|---|
| CONFIRMED, confidence ≥ 8 | **Findings**, using the verifier's severity and corrected location. Keep the reviewer's Issue, Exploit, and Fix. Set the confidence to the verifier's score. |
| UNCERTAIN, or CONFIRMED below 8, with final severity CRITICAL or HIGH | **Needs human verification**, with the verifier's "what would settle it" reason |
| REFUTED, or UNCERTAIN with final severity MEDIUM or LOW | **Dropped by verification** |
| Verifier failed or returned a malformed block | **Needs human verification**, marked "verifier failed" |

## Step 7: Write the report and `result.json`

**Report** (write it to `$out/report.md`). Use the reviewer's format with
these changes:

1. Number the surviving findings F1… in severity order and rebuild the
   **Findings summary** table.
2. Merge the **Applicable checks** tables. A check is Applied if any area
   applied it. Its status counts the surviving findings, and its "Why"
   column names the areas.
3. Set the verdict:
   - **CHANGES REQUESTED:** any CRITICAL or HIGH finding.
   - **PASS WITH NOTES:** only MEDIUM or LOW findings, or anything under
     Needs human verification.
   - **PASS:** nothing found, or no areas.
4. Change the `**Scope:**` line to `<N> areas (<list of id: label>), <files>
   files reviewed, <M> excluded · pipeline: plan + scan + <N> reviewers +
   <cross-area: yes/no> + <K> verifiers`.
5. After "Needs human verification", add:

   ```markdown
   ### Dropped by verification
   | Candidate | Location | Verdict | Reason |
   |---|---|---|---|
   | <claim title> | `path:line` | REFUTED 2/10 | <verifier's one-line reason, citing the mitigation's `path:line`> |
   ```

   Omit it if nothing was dropped.
6. Merge every area's Dependency scan and Out of scope sections, removing
   duplicates. Add verifier **Side note** lines under Out of scope,
   prefixed "Verifier note:".
7. If anything failed (an area, the cross-area review, or a verifier), add a
   **Pipeline failures** section listing each one. Never present a partial
   review as complete.

**`$out/result.json`.** The gate reads this file. Write exactly this
schema:

```json
{
  "schema": 1,
  "plan_digest": "<plan.json diff_digest, verbatim>",
  "verdict": "PASS | PASS_WITH_NOTES | CHANGES_REQUESTED",
  "areas_reviewed": ["A1", "A2"],
  "cross_area_review": "not_needed | done | failed",
  "findings": [{"id": "F1", "severity": "HIGH", "check": 2, "location": "path:line"}],
  "needs_human_verification": 0,
  "failures": ["A3: reviewer returned no valid JSON block twice"]
}
```

`areas_reviewed` lists only areas that passed the Step 4 check. Never list
an area that failed or wasn't run.

## Step 8: Run the gate and finish

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/security_gate.py" --plan "$out/plan.json" --result "$out/result.json"
```

The gate checks four things:
- The result belongs to this plan, and the code hasn't changed since.
- Every planned area was reviewed, and the cross-area review didn't fail.
- The verdict matches the findings.
- The verdict passes. CHANGES_REQUESTED fails.

It exits 0 on pass and non-zero on fail.

End your reply with the report, then a final line giving the gate's JSON
output verbatim and the artifacts path: `Gate: <json> · artifacts: <$out>`.
Report the gate result as it is. Don't argue with a failing gate or
re-label it.

**For automated workflows:** the calling loop should run the gate command
itself against `<out>/plan.json` and `<out>/result.json`, and act on its
exit code, rather than reading this reply. If code changes after review,
the gate fails with "code changed since the plan was made", and the loop
must run this pipeline again.

## Rules

- Read-only end to end. Write only inside `$out`. Don't fix findings,
  commit, push, or comment on a PR unless the user separately asks after
  seeing the report.
- Don't add findings of your own, and don't overturn a verifier's verdict.
  If you think one is wrong, say so in one line after the report.
- Report faithfully. A failed area, a failed review, or a failed gate is
  stated plainly, never smoothed over.
