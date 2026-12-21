export const meta = {
  name: 'implement-loop',
  description: 'Implement a planned feature in one repo: code, test, and review until nothing blocks (at most 5 rounds)',
  whenToUse: 'Started by the build-feature skill, which prepares its arguments. Not meant to be run by hand.',
  phases: [
    { title: 'Prepare', detail: 'profile the repo and record which checks already fail' },
    { title: 'Implement', detail: 'write or fix source code; the guard reverts test edits' },
    { title: 'Test', detail: 'plan and write tests; the guard reverts source edits' },
    { title: 'Check', detail: 'run the repo\'s own tests, linters, and builds' },
    { title: 'Review', detail: 'only when every undisputed check passes' },
  ],
}

// This script holds only the order of the steps and the rules for moving
// between them. Everything specific to a repo or language comes from the
// profile. The script has no shell, so a command-runner agent runs commands.
//
// args:
//   repo              absolute path of the repo root
//   plan_path         absolute path of the implementation doc
//   base              commit SHA the change is measured from
//   out_dir           absolute path of this run's .coding-loop directory
//   attempt           1 for the first launch, then 2, 3, ... on relaunch
//   tools             output of `loop_support.py resolve`
//   profile_override  optional: the repo's .claude/coding-loop.json
//   On relaunch only: profile, baseline, ledger, is_built, and has_tests from
//   the last result, and rulings: [{ item_id, item_is_wrong, note }]

const MAX_ROUNDS = 5
const BLOCKING_SEVERITIES = ['CRITICAL', 'HIGH', 'MUST-FIX']
const WHOLE_COMMAND = '(command failed)'

// To add a reviewer, add a row. It must accept a patch path and return
// findings that fit REVIEW_SCHEMA.
const REVIEWERS = [
  { key: 'correctness', agentType: 'review-agents:correctness-reviewer' },
]

// Ledger item states. An item is open until it is fixed, or parked.
const OPEN = 'OPEN'
const FIXED = 'FIXED'
const DISPUTED = 'DISPUTED' // waiting for the user
const DISMISSED = 'DISMISSED' // the user ruled the item wrong
const NEEDS_TEST_FIX = 'NEEDS_TEST_FIX' // the user ruled the test wrong
const PARKED = [DISPUTED, DISMISSED, NEEDS_TEST_FIX]

const TEXT = { type: 'string' }
const TEXT_OR_NULL = { type: ['string', 'null'] }
const TEXTS = { type: 'array', items: TEXT }

function objectOf(properties) {
  return { type: 'object', properties, required: Object.keys(properties) }
}

function listOf(properties) {
  return { type: 'array', items: objectOf(properties) }
}

const PROFILE_SCHEMA = objectOf({
  languages: TEXTS,
  checks: listOf({
    name: TEXT,
    kind: { type: 'string', enum: ['test', 'lint', 'typecheck', 'build'] },
    cwd: TEXT,
    command: TEXT,
    evidence: TEXT,
  }),
  test_globs: TEXTS,
  conventions: TEXTS,
  notes: TEXTS,
})

const CODER_SCHEMA = objectOf({
  status: { type: 'string', enum: ['DONE', 'BLOCKED'] },
  summary: TEXT,
  fixed: TEXTS,
  disputes: listOf({ item_id: TEXT, claim: TEXT, evidence: TEXT }),
  blocked_reason: TEXT,
})

const CHECK_SCHEMA = objectOf({
  exit_code: { type: 'integer' },
  outcome: { type: 'string', enum: ['PASSED', 'FAILED', 'NO_TESTS', 'COULD_NOT_RUN'] },
  summary: TEXT,
  failures: listOf({ name: TEXT, file: TEXT_OR_NULL, detail: TEXT }),
  failure_count: { type: 'integer' },
})

const TOOL_SCHEMA = objectOf({
  exit_code: { type: 'integer' },
  status: TEXT,
  errors: TEXTS,
})

const GUARD_SCHEMA = objectOf({
  exit_code: { type: 'integer' },
  status: TEXT,
  head_moved: { type: 'boolean' },
  allowed_changes: TEXTS,
  violations: listOf({ path: TEXT, restored: { type: 'boolean' } }),
  errors: TEXTS,
})

const REVIEW_SCHEMA = objectOf({
  status: { type: 'string', enum: ['REVIEWED', 'NEEDS_INPUT'] },
  findings: listOf({
    prior_id: TEXT_OR_NULL,
    severity: { type: 'string', enum: ['CRITICAL', 'HIGH', 'MUST-FIX', 'MEDIUM', 'LOW'] },
    title: TEXT,
    location: TEXT,
    detail: TEXT,
    fix: TEXT,
  }),
  prior_items: listOf({
    id: TEXT,
    status: { type: 'string', enum: ['FIXED', 'STILL_OPEN'] },
  }),
  needs_human_check: TEXTS,
  files_not_reviewed: TEXTS,
})

// ---------------------------------------------------------------- helpers

/** Ends the run early with a status the build-feature skill can act on. */
class LoopStop extends Error {
  constructor(status, reason) {
    super(reason)
    this.status = status
  }
}

function shellQuote(value) {
  return `'${String(value).replace(/'/g, `'\\''`)}'`
}

/** One line of pure ASCII JSON, so it survives being copied by an agent. */
function toAsciiJson(value) {
  return JSON.stringify(value).replace(
    /[^\x20-\x7e]/g,
    char => '\\u' + char.charCodeAt(0).toString(16).padStart(4, '0'),
  )
}

/** 32-bit FNV-1a of an ASCII string. Must match loop_support.py. */
function fnv1a(ascii) {
  let hash = 0x811c9dc5
  for (let i = 0; i < ascii.length; i++) {
    hash = Math.imul(hash ^ ascii.charCodeAt(i), 0x01000193)
  }
  return (hash >>> 0).toString(16).padStart(8, '0')
}

/** The last fenced json block in a reply, or null if none parses. */
function lastJsonBlock(text) {
  const blocks = [...String(text ?? '').matchAll(/```json\s*\n([\s\S]*?)\n\s*```/g)]
  if (!blocks.length) return null
  try {
    return JSON.parse(blocks[blocks.length - 1][1])
  } catch (error) {
    log(`Could not parse an agent's JSON block: ${error.message}`)
    return null
  }
}

/** Run an agent. Returns null if it failed, was stopped, or hit an error. */
async function callAgent(prompt, options) {
  try {
    return await agent(prompt, options)
  } catch (error) {
    log(`${options.label} failed: ${error.message}`)
    return null
  }
}

/** Run an agent, retry it once, and stop the loop if it fails again. */
async function requireAgent(prompt, options) {
  const result = (await callAgent(prompt, options)) ?? (await callAgent(prompt, options))
  if (result === null) throw new LoopStop('AGENT_FAILED', `${options.label} failed twice`)
  return result
}

function runTool(label, phaseTitle, command, schema) {
  return requireAgent(
    `Run this command exactly as written:

\`\`\`bash
${command}
\`\`\`

It prints one JSON object. Copy that object's fields into your answer
unchanged. Use an empty string, an empty list, or false for a field it
doesn't have. Set exit_code to the command's real exit code.`,
    { label, phase: phaseTitle, agentType: 'coding-workflows:command-runner', schema },
  )
}

// ----------------------------------------------------------------- ledger
// The ledger holds every failure and finding from every round. These
// functions return a new ledger. Only the main loop reassigns it.

function withStatus(ledger, status) {
  return ledger.filter(item => item.status === status)
}

function updateItem(ledger, id, changes) {
  return ledger.map(item => (item.id === id ? { ...item, ...changes } : item))
}

/** Whether a runner's test name refers to a given test function or title. */
function namesMatch(left, right) {
  const [longer, shorter] = left.length >= right.length ? [left, right] : [right, left]
  const start = shorter ? longer.lastIndexOf(shorter) : -1
  if (start < 0) return false
  const isWordChar = char => char !== undefined && /[A-Za-z0-9_]/.test(char)
  return !isWordChar(longer[start - 1]) && !isWordChar(longer[start + shorter.length])
}

function filesMatch(left, right) {
  if (!left || !right) return true // Some runners don't print the file.
  return left === right || left.endsWith(`/${right}`) || right.endsWith(`/${left}`)
}

function isSameFailure(left, right) {
  if (left.check && right.check && left.check !== right.check) return false
  return namesMatch(left.name, right.name) && filesMatch(left.file, right.file)
}

/** Stricter than isSameFailure, so an old failure can't hide a new one. */
function isKnownFailure(known, failure) {
  return known.check === failure.check && known.name === failure.name && known.file === failure.file
}

function applyRulings(ledger, rulings) {
  return rulings.reduce((current, ruling) => {
    const item = current.find(entry => entry.id === ruling.item_id)
    if (!item) throw new LoopStop('BAD_INPUT', `Ruling for unknown item ${ruling.item_id}`)
    const wrongItemStatus = item.kind === 'test' ? NEEDS_TEST_FIX : DISMISSED
    return updateItem(current, item.id, {
      status: ruling.item_is_wrong ? wrongItemStatus : OPEN,
      ruling: ruling.note || (ruling.item_is_wrong ? 'The item is wrong.' : 'The item is right. Fix the code.'),
    })
  }, ledger)
}

/** Park the open items the coder disputes with evidence. */
function recordDisputes(ledger, disputes) {
  return disputes.reduce((current, dispute) => {
    const item = current.find(entry => entry.id === dispute.item_id)
    const isValid = item?.status === OPEN && !item.ruling && dispute.evidence.trim() !== ''
    if (!isValid) {
      log(`Rejected a dispute of ${dispute.item_id}: not open, already ruled on, or no evidence`)
      return current
    }
    return updateItem(current, item.id, {
      status: DISPUTED,
      disputed_by: 'implementer',
      claim: dispute.claim,
      evidence: dispute.evidence,
    })
  }, ledger)
}

/** Mark open check failures that are gone as fixed, and add the new ones. */
function recordFailures(ledger, failures, round) {
  const updated = ledger.map(item => {
    const wasFailing = item.kind !== 'review' && (item.status === OPEN || item.status === FIXED)
    if (!wasFailing) return item
    const match = failures.find(failure => isSameFailure(failure, item))
    return match ? { ...item, status: OPEN, detail: match.detail } : { ...item, status: FIXED }
  })
  const added = failures
    .filter(failure => !updated.some(item => item.kind !== 'review' && isSameFailure(failure, item)))
    .map((failure, index) => ({
      ...failure,
      id: `C${round}-${updated.length + index + 1}`,
      source: failure.check,
      status: OPEN,
      round,
    }))
  return [...updated, ...added]
}

function recordReview(ledger, reviewer, review, round) {
  // An open finding the reviewer doesn't mention stays open.
  const fixedIds = new Set(
    review.prior_items.filter(prior => prior.status === 'FIXED').map(prior => prior.id),
  )
  const reportedIds = new Set(review.findings.map(finding => finding.prior_id).filter(Boolean))
  const updated = ledger.map(item => {
    if (item.source !== reviewer.key || PARKED.includes(item.status)) return item
    if (reportedIds.has(item.id)) return { ...item, status: OPEN }
    return fixedIds.has(item.id) ? { ...item, status: FIXED } : item
  })
  const added = review.findings
    .filter(finding => BLOCKING_SEVERITIES.includes(finding.severity))
    .filter(finding => !updated.some(item => item.id === finding.prior_id))
    .map((finding, index) => ({
      id: `R${round}-${updated.length + index + 1}`,
      kind: 'review',
      source: reviewer.key,
      name: finding.title,
      file: finding.location,
      detail: `[${finding.severity}] ${finding.detail}\nSuggested fix: ${finding.fix}`,
      status: OPEN,
      round,
    }))
  return [...updated, ...added]
}

function describeItem(item) {
  const lines = [
    `- id: ${item.id} | ${item.status} | from ${item.source}, round ${item.round}`,
    `  ${item.name}${item.file ? ` (${item.file})` : ''}`,
    `  ${item.detail.replace(/\n/g, '\n  ')}`,
  ]
  if (item.claim) lines.push(`  Disputed by ${item.disputed_by}: ${item.claim} Evidence: ${item.evidence}`)
  if (item.ruling) lines.push(`  USER RULING (final): ${item.ruling}`)
  return lines.join('\n')
}

function describeItems(items) {
  return items.length ? items.map(describeItem).join('\n') : '(none)'
}

// ----------------------------------------------------------------- prompts

function coderPrompt({ input, profile, ledger, notices }) {
  const open = withStatus(ledger, OPEN)
  const task = open.length
    ? 'This is a later round. Work through every open item: fix it or dispute it.'
    : 'This is the first round. Implement the whole document.'
  return `${task}
- Repository root: ${input.repo} (work only inside it)
- Implementation doc: ${input.plan_path}
- Changes so far: run \`git status\` and \`git diff ${input.base}\` in the repository root. All work is uncommitted. Read new files directly, because git diff leaves them out.
- Repo profile: ${JSON.stringify(profile)}

## Open items
${describeItems(open)}

## History (for reference, don't act on these)
${describeItems(ledger.filter(item => item.status !== OPEN))}

## Notices
${notices.length ? notices.map(notice => `- ${notice}`).join('\n') : '(none)'}`
}

function testContext({ input, profile, ledger, hasTests }) {
  const wrongTests = withStatus(ledger, NEEDS_TEST_FIX)
  const parts = [
    `Repository root: ${input.repo}. All paths in the snapshot are relative to it.`,
    `Intent: read ${input.plan_path}. Its Requirements and Acceptance criteria say what the code must do.`,
    `Repo profile, with the commands that run the tests: ${JSON.stringify(profile)}`,
  ]
  if (hasTests) {
    parts.push(
      'Earlier rounds already wrote tests, and the snapshot shows them as changed test files. Plan only what is missing or out of date. Never weaken or remove a test because the code fails it. List a source file whose tests are already complete under not_tested, naming the test file that covers it. If nothing is missing, return NOTHING_TO_TEST.',
    )
  }
  if (wrongTests.length) {
    parts.push(`The user ruled that these existing tests are wrong. Plan a "modify" or "remove" for every one, following the ruling:\n${describeItems(wrongTests)}`)
  }
  const disputed = withStatus(ledger, DISPUTED)
  if (disputed.length) {
    parts.push(`These items are waiting for a decision by the user. Leave the tests they name alone:\n${describeItems(disputed)}`)
  }
  return parts.join('\n')
}

function reviewPrompt({ input, reviewer, ledger, patch }) {
  const own = ledger.filter(item => item.source === reviewer.key)
  const others = ledger.filter(item => item.source !== reviewer.key)
  return `Review this change.
- Repository root: ${input.repo}
- Patch: ${patch}
- PR description: ${input.plan_path} (the implementation doc for this change)
- Base: ${input.base}

Also treat it as a HIGH finding if the change makes checks pass by weakening them: skipped or excluded tests, loosened lint or type rules, or code that special-cases a test's inputs.

## Your earlier findings
${describeItems(own)}

Read these before you review, and stay consistent with them.
- In prior_items, give a status for every OPEN item above, after checking the current code.
- If you report an earlier finding again, set prior_id to its id. Otherwise prior_id is null.
- Don't report DISPUTED or DISMISSED items again, even in other words. The user decides those.
- Don't ask for a change that would undo an earlier fix, unless that fix is itself a bug. If so, say that in detail.

## Failures and findings from other sources (for reference)
${describeItems(others)}

Return the structured result, not the markdown report. Give each finding's claim and failure scenario in detail, with path:line locations.`
}

// ------------------------------------------------------------------ steps

async function profileRepo(input) {
  const override = input.profile_override ?? {}
  const found = input.profile ?? (await requireAgent(
    `Profile this repository for the planned work.
- Repository root: ${input.repo}
- Implementation doc: ${input.plan_path}`,
    { label: 'profile repo', phase: 'Prepare', agentType: 'coding-workflows:repo-profiler', schema: PROFILE_SCHEMA },
  ))
  const profile = { source_globs: [], ...found, ...override }
  if (!profile.checks.some(check => check.kind === 'test')) {
    throw new LoopStop(
      'PROFILE_INCOMPLETE',
      `No test command found. Add one to .claude/coding-loop.json. Notes: ${profile.notes.join(' ')}`,
    )
  }
  return profile
}

async function runCheck(input, check) {
  const directory = check.cwd === '.' ? input.repo : `${input.repo}/${check.cwd}`
  // Keep this a plain command. Claude Code can't check a grouped or
  // redirected one against the user's permission rules, and refuses it.
  const result = await requireAgent(
    `Run this check exactly as written, then report what happened:

\`\`\`bash
cd ${shellQuote(directory)} && ${check.command}
\`\`\`

If the output is cut off, read the rest from the file the tool saved it to.
- exit_code: the command's real exit code. It is 0 if the tool reports no error.
- outcome: PASSED; FAILED if the check ran and found problems; NO_TESTS if a test runner found no tests; COULD_NOT_RUN if the tool is missing, a service or dependency is unavailable, permission to run it was denied, or it never got as far as checking anything. Use exit_code 1 if there was none.
- summary: the output's own summary line, or its main error.
- failures: one entry per failing test, or per error for other checks, at most 40. Copy the name exactly as printed. Set file to its path, or null if none is printed. Put the key lines of the message in detail, including the expected and actual values. If the check failed without naming anything, return an empty list.
- failure_count: the total number of failures, including any you left out.`,
    { label: `check ${check.name}`, phase: 'Check', agentType: 'coding-workflows:command-runner', schema: CHECK_SCHEMA },
  )
  return { ...result, check }
}

/** Run every check in turn. They share a working tree, so not in parallel. */
async function runChecks(input, checks) {
  const results = []
  for (const check of checks) {
    results.push(await runCheck(input, check))
  }
  return results
}

/** Every failure in one check's result, whether or not it is new. */
function failuresOf(result) {
  // The exit code decides. An agent's reading of the output doesn't.
  if (result.exit_code === 0 || result.outcome === 'NO_TESTS') return []
  const kind = result.check.kind === 'test' ? 'test' : 'check'
  const named = result.failures.map(failure => ({ ...failure, kind, check: result.check.name }))
  const isComplete = named.length > 0 && result.failure_count <= named.length
  if (isComplete) return named
  const detail = `${result.summary} (${result.failure_count} failures, ${named.length} listed)`
  return [...named, { kind, check: result.check.name, name: WHOLE_COMMAND, file: null, detail }]
}

/** Record what already fails, so the coder isn't blamed for it. */
async function takeBaseline(input, profile) {
  const isTrusted = Boolean(input.profile_override?.checks)
  const results = await runChecks(input, profile.checks)
  const isUsable = result =>
    isTrusted
    || (result.outcome !== 'COULD_NOT_RUN' && (result.check.kind === 'test' || result.exit_code === 0))
  const dropped = results.filter(result => !isUsable(result))
  const usable = results.filter(isUsable)
  if (!usable.some(result => result.check.kind === 'test')) {
    throw new LoopStop(
      'ENVIRONMENT_BROKEN',
      `The tests can't run, even before any change: ${dropped.map(result => `${result.check.command}: ${result.summary}`).join('; ')}`,
    )
  }
  return {
    checks: usable.map(result => result.check),
    failures: usable
      .filter(result => result.outcome !== 'COULD_NOT_RUN')
      .flatMap(failuresOf)
      .filter(failure => failure.name !== WHOLE_COMMAND),
    had_tests: usable
      .filter(result => result.check.kind === 'test' && result.exit_code === 0 && result.outcome === 'PASSED')
      .map(result => result.check.name),
    warnings: dropped.map(result => `Check "${result.check.name}" was dropped. It already failed before any change: ${result.summary}`),
  }
}

/** New, undisputed failures: the ones that keep the loop going. */
function blockingFailures({ results, baseline, ledger, wroteTests }) {
  const parked = ledger.filter(item => item.kind !== 'review' && PARKED.includes(item.status))
  const failing = results
    .flatMap(failuresOf)
    .filter(failure => !baseline.failures.some(known => isKnownFailure(known, failure)))
    .filter(failure => !parked.some(item => isSameFailure(item, failure)))

  const testResults = results.filter(result => result.check.kind === 'test')
  const isAllEmpty = wroteTests && testResults.every(result => result.outcome === 'NO_TESTS')
  const vanished = testResults
    .filter(result => result.outcome === 'NO_TESTS')
    .filter(result => isAllEmpty || baseline.had_tests.includes(result.check.name))
    .map(result => ({
      kind: 'test',
      check: result.check.name,
      name: WHOLE_COMMAND,
      file: null,
      detail: `The test runner found no tests, but there should be some: ${result.summary}`,
    }))
  return [...failing, ...vanished]
}

async function takeSnapshot(input, profile, name, phaseTitle) {
  const out = `${input.out_dir}/${name}`
  const globs = [
    ...profile.test_globs.map(glob => `--test-glob ${shellQuote(glob)}`),
    ...profile.source_globs.map(glob => `--source-glob ${shellQuote(glob)}`),
  ].join(' ')
  const result = await runTool(
    `snapshot ${name}`,
    phaseTitle,
    `cd ${shellQuote(input.repo)} && python3 ${shellQuote(input.tools.test_guard)} snapshot --base ${shellQuote(input.base)} --out ${shellQuote(out)} ${globs}`,
    TOOL_SCHEMA,
  )
  if (result.exit_code !== 0) throw new LoopStop('GUARD_FAILED', `Snapshot failed: ${result.errors.join('; ')}`)
  return { file: `${out}/snapshot.json`, patch: `${out}/change.patch`, dir: out }
}

/** Run a guard check. Stops the loop if it couldn't undo a violation. */
async function runGuard(input, label, phaseTitle, guardArgs) {
  const result = await runTool(
    label,
    phaseTitle,
    `cd ${shellQuote(input.repo)} && python3 ${shellQuote(input.tools.test_guard)} ${guardArgs} --restore`,
    GUARD_SCHEMA,
  )
  const isUndone = result.violations.every(violation => violation.restored)
  const isExplained = result.exit_code === 0 || result.violations.length > 0
  if (result.head_moved || !isUndone || !isExplained) {
    throw new LoopStop('GUARD_FAILED', `${label}: ${result.errors.join('; ')}`)
  }
  return result
}

async function implement({ input, profile, ledger, notices, name }) {
  const snapshot = await takeSnapshot(input, profile, `${name}-code`, 'Implement')
  const coder = await callAgent(coderPrompt({ input, profile, ledger, notices }), {
    label: `implement ${name}`,
    phase: 'Implement',
    agentType: 'coding-workflows:implementer',
    schema: CODER_SCHEMA,
  })
  // Always check, even if the coder failed: it may have changed files.
  const guard = await runGuard(input, 'guard source', 'Implement', `check-source --snapshot ${shellQuote(snapshot.file)}`)
  if (coder === null) throw new LoopStop('AGENT_FAILED', 'The implementer failed')
  if (coder.status === 'BLOCKED') throw new LoopStop('CODER_BLOCKED', coder.blocked_reason)
  return {
    summary: coder.summary,
    disputes: coder.disputes,
    hasChanges: guard.allowed_changes.length > 0,
    notices: guard.violations.map(violation => `Your change to ${violation.path} was reverted. You may not edit test files. Dispute the test instead.`),
  }
}

/** Write the test plan to disk through an agent, and prove it's identical. */
async function savePlan(input, plan, path) {
  const text = toAsciiJson(plan)
  const verify = `python3 ${shellQuote(input.tools.loop_support)} checksum --path ${shellQuote(path)} --expect ${fnv1a(text)}`
  for (let attempt = 1; attempt <= 2; attempt++) {
    const result = await requireAgent(
      `Write the single line between the markers to ${path}, exactly as it is. Copy every backslash as written, and leave out the markers.

<<<BEGIN
${text}
END>>>

Then run this command and copy the fields of the JSON it prints into your answer. Use an empty list for errors if there are none:

\`\`\`bash
${verify}
\`\`\``,
      { label: `save test plan${attempt > 1 ? ' (retry)' : ''}`, phase: 'Test', agentType: 'coding-workflows:command-runner', schema: TOOL_SCHEMA },
    )
    if (result.exit_code === 0) return
  }
  throw new LoopStop('AGENT_FAILED', 'The test plan could not be saved without errors')
}

async function planTests({ input, snapshot, context }) {
  const planPath = `${snapshot.dir}/test-plan.json`
  let revision = ''
  for (let attempt = 1; attempt <= 2; attempt++) {
    const reply = await requireAgent(
      `Plan tests for this change. Assume it is riddled with bugs.
- Snapshot: ${snapshot.file}
- Patch: ${snapshot.patch}
- Rules: ${input.tools.testing_rules}
- Context: ${context}${revision}
Follow your instructions and output format exactly, ending with the JSON block.`,
      { label: `plan tests${attempt > 1 ? ' (revision)' : ''}`, phase: 'Test', agentType: 'testing-practices:test-planner' },
    )
    const plan = lastJsonBlock(reply)
    if (plan?.status === 'BLOCKED' || plan?.status === 'WRONG_ENTRY') {
      throw new LoopStop('TEST_PLAN_FAILED', plan.reason ?? plan.status)
    }
    if (plan === null) {
      revision = '\n- Revision: your last reply had no valid JSON block.'
      continue
    }
    await savePlan(input, plan, planPath)
    const verdict = await runTool(
      'validate test plan',
      'Test',
      `cd ${shellQuote(input.repo)} && python3 ${shellQuote(input.tools.test_guard)} validate-plan --snapshot ${shellQuote(snapshot.file)} --plan ${shellQuote(planPath)}`,
      TOOL_SCHEMA,
    )
    if (verdict.exit_code === 0) return { plan, planPath }
    revision = `\n- Revision: ${JSON.stringify(verdict.errors)}`
  }
  throw new LoopStop('TEST_PLAN_FAILED', `The test plan is still invalid after a revision.${revision}`)
}

/** Tests the writer itself says are wrong or broken go to the user. */
function writerDisputes(plan, written, round) {
  const plannedById = new Map(plan.tests.map(test => [test.id, test]))
  return written
    .filter(test => ['DISPUTED', 'BROKEN'].includes(test.status) && plannedById.has(test.id))
    .map(test => {
      const planned = plannedById.get(test.id)
      return {
        id: `W${round}-${test.id}`,
        kind: 'test',
        source: 'test-writer',
        name: planned.name,
        file: planned.file,
        detail: `Expected: ${(planned.assertions ?? []).join('; ')}`,
        status: DISPUTED,
        disputed_by: 'test-writer',
        claim: test.status === 'BROKEN'
          ? 'The test-writer could not get this test working.'
          : 'The test-writer believes the planned expectation is wrong.',
        evidence: test.detail,
        round,
      }
    })
}

async function writeTests({ input, profile, ledger, hasTests, name, round }) {
  const snapshot = await takeSnapshot(input, profile, `${name}-tests`, 'Test')
  const context = testContext({ input, profile, ledger, hasTests })
  const { plan, planPath } = await planTests({ input, snapshot, context })
  if (plan.status !== 'PLANNED') return { wrote: false, disputes: [], warnings: [] }

  const reply = await callAgent(
    `Write and run the tests in this plan.
- Plan: ${planPath}
- Rules: ${input.tools.testing_rules}
- Patch: ${snapshot.patch}
- Repository root: ${input.repo}. Paths in the plan are relative to it. Run test commands from there.
Follow your instructions and output format exactly, ending with the JSON block.`,
    { label: `write tests ${name}`, phase: 'Test', agentType: 'testing-practices:test-writer' },
  )
  const guard = await runGuard(
    input,
    'guard tests',
    'Test',
    `check --snapshot ${shellQuote(snapshot.file)} --plan ${shellQuote(planPath)}`,
  )
  if (reply === null) throw new LoopStop('AGENT_FAILED', 'The test-writer failed')

  const written = lastJsonBlock(reply)?.tests ?? []
  const reported = new Set(written.map(test => test.id))
  const missing = plan.tests.filter(test => !reported.has(test.id)).map(test => test.id)
  return {
    wrote: true,
    disputes: writerDisputes(plan, written, round),
    warnings: [
      ...guard.violations.map(violation => `Reverted the test-writer's change to ${violation.path}.`),
      ...written.filter(test => test.status === 'BLOCKED').map(test => `Test ${test.id} can't run: ${test.detail}`),
      ...(missing.length ? [`Round ${round}: the test-writer did not report on ${missing.join(', ')}.`] : []),
    ],
  }
}

async function runReviews({ input, profile, ledger, name }) {
  const snapshot = await takeSnapshot(input, profile, `${name}-review`, 'Review')
  const reviews = await parallel(REVIEWERS.map(reviewer => () => requireAgent(
    reviewPrompt({ input, reviewer, ledger, patch: snapshot.patch }),
    { label: `${reviewer.key} review`, phase: 'Review', agentType: reviewer.agentType, schema: REVIEW_SCHEMA },
  )))
  // A review that didn't happen must never look like a clean one.
  const failed = REVIEWERS.filter((_, index) => reviews[index]?.status !== 'REVIEWED')
  if (failed.length) {
    throw new LoopStop('REVIEW_FAILED', `No review from: ${failed.map(reviewer => reviewer.key).join(', ')}`)
  }
  return reviews.map((review, index) => ({ reviewer: REVIEWERS[index], review }))
}

function reviewNotes({ reviewer, review }) {
  return [
    ...review.findings
      .filter(finding => !BLOCKING_SEVERITIES.includes(finding.severity))
      .map(finding => `${reviewer.key} [${finding.severity}] ${finding.location}: ${finding.title}`),
    ...review.needs_human_check.map(note => `${reviewer.key}, needs a human check: ${note}`),
    ...review.files_not_reviewed.map(file => `${reviewer.key} did not review ${file}`),
  ]
}

// -------------------------------------------------------------- main loop

const input = typeof args === 'string' ? JSON.parse(args) : args

let ledger = []
let profile = null
let baseline = null
let notes = []
let warnings = []
let summaries = []
let rounds = 0
let isBuilt = Boolean(input.is_built)
let hasTests = Boolean(input.has_tests)

function finish(status, reason) {
  return {
    status,
    reason,
    rounds,
    disputes: withStatus(ledger, DISPUTED),
    open_items: ledger.filter(item => item.status === OPEN || item.status === NEEDS_TEST_FIX),
    notes,
    warnings,
    summaries,
    // Pass these back unchanged to relaunch.
    ledger,
    profile,
    baseline,
    is_built: isBuilt,
    has_tests: hasTests,
  }
}

async function runLoop() {
  ledger = applyRulings(input.ledger ?? [], input.rulings ?? [])
  phase('Prepare')
  profile = await profileRepo(input)
  baseline = input.baseline ?? (await takeBaseline(input, profile))
  warnings = [...baseline.warnings]

  let notices = []
  let areTestsCurrent = false
  let isReviewCurrent = false

  for (let round = 1; round <= MAX_ROUNDS; round++) {
    rounds = round
    const name = `a${input.attempt ?? 1}-r${round}`
    const context = { input, profile, name, round }

    if (!isBuilt || withStatus(ledger, OPEN).length) {
      const coder = await implement({ ...context, ledger, notices })
      isBuilt = true
      ledger = recordDisputes(ledger, coder.disputes)
      notices = coder.notices
      summaries = [...summaries, `Round ${round}: ${coder.summary}`]
      if (coder.hasChanges) {
        areTestsCurrent = false
        isReviewCurrent = false
      }
    }

    // Existing tests come first: while they fail, new ones can wait.
    if (hasTests) {
      const results = await runChecks(input, baseline.checks)
      const failures = blockingFailures({ results, baseline, ledger, wroteTests: hasTests })
      ledger = recordFailures(ledger, failures, round)
      if (failures.length) {
        log(`Round ${round}: ${failures.length} failing, back to the implementer`)
        continue
      }
    }

    if (!areTestsCurrent || withStatus(ledger, NEEDS_TEST_FIX).length) {
      const tests = await writeTests({ ...context, ledger, hasTests })
      warnings = [...warnings, ...tests.warnings]
      areTestsCurrent = true
      if (tests.wrote) {
        hasTests = true
        isReviewCurrent = false
        ledger = ledger.map(item => (item.status === NEEDS_TEST_FIX ? { ...item, status: FIXED } : item))
        ledger = [...ledger, ...tests.disputes]
      }

      const results = await runChecks(input, baseline.checks)
      const failures = blockingFailures({ results, baseline, ledger, wroteTests: hasTests })
      ledger = recordFailures(ledger, failures, round)
      if (failures.length) {
        log(`Round ${round}: ${failures.length} failing, skipping the reviewers`)
        continue
      }
    }

    if (!isReviewCurrent) {
      const reviews = await runReviews({ ...context, ledger })
      ledger = reviews.reduce((current, { reviewer, review }) => recordReview(current, reviewer, review, round), ledger)
      notes = reviews.flatMap(reviewNotes)
      isReviewCurrent = true
    }

    const open = withStatus(ledger, OPEN)
    if (open.length) {
      log(`Round ${round}: ${open.length} blocking findings`)
      continue
    }
    if (withStatus(ledger, NEEDS_TEST_FIX).length) continue
    const disputed = withStatus(ledger, DISPUTED)
    if (disputed.length) return finish('NEEDS_USER', `${disputed.length} disputed items need a decision`)
    return finish('DONE', `All checks pass and no reviewer has a blocking finding, after ${round} rounds`)
  }
  return finish('ROUND_LIMIT', `Still not finished after ${MAX_ROUNDS} rounds`)
}

try {
  return await runLoop()
} catch (error) {
  if (error instanceof LoopStop) return finish(error.status, error.message)
  throw error
}
