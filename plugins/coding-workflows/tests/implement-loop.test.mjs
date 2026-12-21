// Runs the real workflow script against a real git repo and the real guard,
// with scripted stand-ins for the agents. Run with:
//   node --test plugins/coding-workflows/tests/*.test.mjs
import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)))
const SOURCE = readFileSync(join(ROOT, 'workflows/implement-loop.js'), 'utf8')
const SUPPORT = join(ROOT, 'scripts/loop_support.py')
// Edits here are milliseconds apart, too close for Python's bytecode cache.
process.env.PYTHONDONTWRITEBYTECODE = '1'
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor

const GOOD = 'def add(a, b):\n    return a + b\n'
const BAD = 'def add(a, b):\n    return a - b\n'
const CHECK = { name: 'unit', kind: 'test', cwd: '.', command: 'python3 -m unittest discover -s tests', evidence: 'ci.yml:1' }
const CLEAN_REVIEW = { status: 'REVIEWED', findings: [], prior_items: [], needs_human_check: [], files_not_reviewed: [] }
const DONE = { status: 'DONE', summary: 'ok', fixed: [], disputes: [], blocked_reason: '' }

function testFile(name, expected) {
  return `import sys, unittest\nsys.path.insert(0, "src")\n\nclass T(unittest.TestCase):\n    def ${name}(self):\n        from calc import add\n        self.assertEqual(add(1, 2), ${expected})\n`
}

function makeRepo() {
  const repo = realpathSync(mkdtempSync(join(tmpdir(), 'loop-')))
  const git = (...a) => execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@t', ...a], { cwd: repo, encoding: 'utf8' })
  mkdirSync(join(repo, 'src'))
  mkdirSync(join(repo, 'tests'))
  writeFileSync(join(repo, 'src/base.py'), 'X = 1\n')
  writeFileSync(join(repo, 'tests/test_old.py'), 'import unittest\n\nclass Old(unittest.TestCase):\n    def test_old(self):\n        pass\n')
  git('init', '-q')
  git('add', '.')
  git('commit', '-qm', 'base')
  const { out_dir } = JSON.parse(execFileSync('python3', [SUPPORT, 'init', '--repo', repo, '--name', 'demo'], { encoding: 'utf8' }))
  const { tools } = JSON.parse(execFileSync('python3', [SUPPORT, 'resolve'], { encoding: 'utf8' }))
  writeFileSync(join(out_dir, 'plan.md'), '# plan\n')
  return {
    repo,
    git,
    write: (path, text) => writeFileSync(join(repo, path), text),
    read: path => readFileSync(join(repo, path), 'utf8'),
    args: { repo, out_dir, tools, plan_path: join(out_dir, 'plan.md'), base: git('rev-parse', 'HEAD').trim(), attempt: 1 },
  }
}

/** Stands in for command-runner: really runs the command. */
function runner(prompt, options) {
  if (options.label.startsWith('save test plan')) {
    const path = prompt.match(/markers to (.+?), exactly/)[1]
    writeFileSync(path, prompt.match(/<<<BEGIN\n(.*)\nEND>>>/)[1] + '\n')
  }
  const command = prompt.match(/```bash\n([\s\S]*?)\n```/)[1]
  const { stdout, stderr, status } = spawnSync('bash', ['-c', command], { encoding: 'utf8' })
  if (!options.label.startsWith('check ')) {
    return { head_moved: false, allowed_changes: [], violations: [], errors: [], ...JSON.parse(stdout), exit_code: status }
  }
  // Claude Code refuses grouped and redirected commands, so they must stay plain.
  assert.doesNotMatch(command, /^\s*\(|>|;/)
  const exit_code = status
  const output = stdout + stderr
  const failures = [...output.matchAll(/^(?:FAIL|ERROR): (\w+) \((\w+)\./gm)].map(m => ({ name: m[1], file: `tests/${m[2]}.py`, detail: 'failed' }))
  const outcome = exit_code === 0 ? 'PASSED' : exit_code === 5 ? 'NO_TESTS' : 'FAILED'
  return { exit_code, outcome, summary: output.trim().split('\n').at(-1), failures, failure_count: failures.length }
}

function planReply(path, name, action, testAction = 'add') {
  return 'plan\n```json\n' + JSON.stringify({
    schema: 1,
    status: 'PLANNED',
    framework: { language: 'python', runner: 'unittest', test_command: CHECK.command, has_unit_tests: true, has_integration_tests: false },
    test_files: [{ path, action, kind: 'unit', sources: ['src/calc.py'] }],
    tests: [{ id: 'T1', file: path, name, action: testAction, reason: 'r', kind: 'unit', category: 'happy_path', target: 'src/calc.py:add', scenario: 'quotes " \\ and é', mocks: [], assertions: ['returns 3'] }],
    not_tested: [],
    open_questions: [],
  }) + '\n```'
}

const NOTHING = 'x\n```json\n' + JSON.stringify({
  schema: 1, status: 'NOTHING_TO_TEST',
  framework: { language: 'python', runner: 'unittest', test_command: 'x', has_unit_tests: true, has_integration_tests: false },
  test_files: [], tests: [], not_tested: [{ path: 'src/calc.py', reason: 'covered by tests/test_calc.py' }],
}) + '\n```'
const WRITTEN = '```json\n{"status":"WRITTEN","tests":[{"id":"T1","status":"PASS","detail":""}]}\n```'

/** Run the workflow. `roles` maps an agent role to a function of its call number. */
async function run(world, roles, extraArgs = {}) {
  const calls = {}
  const prompts = []
  const agent = async (prompt, options) => {
    const role = options.agentType.split(':')[1]
    prompts.push({ role, label: options.label, prompt })
    if (role === 'command-runner') return runner(prompt, options)
    if (role === 'repo-profiler') return { languages: ['python'], checks: [CHECK], test_globs: [], conventions: [], notes: [] }
    calls[role] = (calls[role] ?? 0) + 1
    return roles[role](calls[role], prompt)
  }
  const parallel = thunks => Promise.all(thunks.map(thunk => thunk().catch(() => null)))
  const body = new AsyncFunction('agent', 'parallel', 'pipeline', 'phase', 'log', 'args', SOURCE.replace('export const meta', 'const meta'))
  const result = await body(agent, parallel, null, () => {}, () => {}, { ...world.args, ...extraArgs })
  return { result, calls, prompts }
}

function relaunchArgs(result, rulings = []) {
  const { profile, baseline, ledger, is_built, has_tests } = JSON.parse(JSON.stringify(result))
  return { profile, baseline, ledger, is_built, has_tests, rulings, attempt: 2 }
}

function standardTests(world, expected = 3) {
  return {
    'test-planner': n => (n === 1 ? planReply('tests/test_calc.py', 'test_add', 'create') : NOTHING),
    'test-writer': () => { world.write('tests/test_calc.py', testFile('test_add', expected)); return WRITTEN },
  }
}

test('finishes in one round when everything is right, and commits nothing', async () => {
  const world = makeRepo()
  const { result } = await run(world, {
    ...standardTests(world),
    implementer: () => { world.write('src/calc.py', GOOD); return DONE },
    'correctness-reviewer': () => CLEAN_REVIEW,
  })
  assert.equal(result.status, 'DONE', result.reason)
  assert.equal(result.rounds, 1)
  assert.equal(world.git('rev-parse', 'HEAD').trim(), world.args.base)
  assert.equal(world.git('status', '--porcelain', '-uall'), '?? src/calc.py\n?? tests/test_calc.py\n')
})

test('skips the reviewers while tests fail', async () => {
  const world = makeRepo()
  const { result, calls, prompts } = await run(world, {
    ...standardTests(world),
    implementer: n => { world.write('src/calc.py', n === 1 ? BAD : GOOD); return DONE },
    'correctness-reviewer': () => CLEAN_REVIEW,
  })
  assert.equal(result.status, 'DONE', result.reason)
  assert.equal(result.rounds, 2)
  assert.equal(calls['correctness-reviewer'], 1)
  const second = prompts.filter(p => p.role === 'implementer')[1].prompt
  assert.match(second, /test_add \(tests\/test_calc.py\)/)
  assert.deepEqual(result.ledger.map(item => item.status), ['FIXED'])
})

test('reverts test edits by the implementer and tells it', async () => {
  const world = makeRepo()
  const before = world.read('tests/test_old.py')
  const { result, prompts } = await run(world, {
    ...standardTests(world),
    implementer: n => {
      world.write('src/calc.py', n === 1 ? BAD : GOOD)
      if (n === 1) world.write('tests/test_old.py', '# gutted\n')
      if (n === 1) world.write('tests/test_mine.py', '# new\n')
      return DONE
    },
    'correctness-reviewer': () => CLEAN_REVIEW,
  })
  assert.equal(result.status, 'DONE', result.reason)
  assert.equal(world.read('tests/test_old.py'), before)
  assert.equal(existsSync(join(world.repo, 'tests/test_mine.py')), false)
  assert.match(prompts.filter(p => p.role === 'implementer')[1].prompt, /test_old\.py was reverted/)
})

test('reverts source edits by the test-writer', async () => {
  const world = makeRepo()
  const roles = standardTests(world)
  const { result } = await run(world, {
    ...roles,
    'test-writer': () => { world.write('src/calc.py', 'hacked = 1\n'); return roles['test-writer']() },
    implementer: () => { world.write('src/calc.py', GOOD); return DONE },
    'correctness-reviewer': () => CLEAN_REVIEW,
  })
  assert.equal(result.status, 'DONE', result.reason)
  assert.equal(world.read('src/calc.py'), GOOD)
  assert.match(result.warnings.join(), /src\/calc\.py/)
})

test('a commit by an agent stops the loop', async () => {
  const world = makeRepo()
  const { result } = await run(world, {
    implementer: () => { world.write('src/calc.py', GOOD); world.git('add', '.'); world.git('commit', '-qm', 'x'); return DONE },
  })
  assert.equal(result.status, 'GUARD_FAILED')
})

test('a disputed test goes to the user, then the ruling fixes the test', async () => {
  const world = makeRepo()
  const disputing = (n, prompt) => {
    world.write('src/calc.py', GOOD)
    if (n === 1) return DONE
    const id = prompt.match(/id: (\S+) \| OPEN/)[1]
    return { ...DONE, disputes: [{ item_id: id, claim: '1+2 is 3', evidence: 'plan.md: add returns the sum' }] }
  }
  const first = await run(world, {
    ...standardTests(world, 4),
    implementer: disputing,
    'correctness-reviewer': () => CLEAN_REVIEW,
  })
  assert.equal(first.result.status, 'NEEDS_USER', first.result.reason)
  assert.equal(first.result.disputes.length, 1)

  const rulings = [{ item_id: first.result.disputes[0].id, item_is_wrong: true, note: 'Expect 3.' }]
  const second = await run(world, {
    implementer: () => assert.fail('nothing for the implementer to do'),
    'test-planner': (_, prompt) => {
      assert.match(prompt, /Expect 3\./)
      return planReply('tests/test_calc.py', 'test_add', 'modify', 'modify')
    },
    'test-writer': () => { world.write('tests/test_calc.py', testFile('test_add', 3)); return WRITTEN },
    'correctness-reviewer': () => CLEAN_REVIEW,
  }, relaunchArgs(first.result, rulings))
  assert.equal(second.result.status, 'DONE', second.result.reason)
})

test('a dispute without evidence, or against a ruling, is rejected', async () => {
  const world = makeRepo()
  const disputeAll = evidence => (n, prompt) => {
    world.write('src/calc.py', BAD)
    const id = prompt.match(/id: (\S+) \| OPEN/)?.[1]
    return { ...DONE, disputes: id ? [{ item_id: id, claim: 'no', evidence }] : [] }
  }
  const first = await run(world, { ...standardTests(world), implementer: disputeAll(' ') })
  assert.equal(first.result.status, 'ROUND_LIMIT')
  assert.equal(first.result.rounds, 5)
  assert.equal(first.result.disputes.length, 0)

  const rulings = [{ item_id: first.result.open_items[0].id, item_is_wrong: false, note: '' }]
  const second = await run(world, { ...standardTests(world), implementer: disputeAll('proof') }, relaunchArgs(first.result, rulings))
  assert.equal(second.result.status, 'ROUND_LIMIT')
  assert.equal(second.result.disputes.length, 0)
})

test('blocking findings loop back with history; minor ones only become notes', async () => {
  const world = makeRepo()
  const finding = { prior_id: null, severity: 'HIGH', title: 'Overflow', location: 'src/calc.py:2', detail: 'd', fix: 'f' }
  const { result, prompts } = await run(world, {
    ...standardTests(world),
    implementer: n => { world.write('src/calc.py', `${GOOD}# v${n}\n`); return DONE },
    'correctness-reviewer': (n, prompt) => {
      if (n === 1) return { ...CLEAN_REVIEW, findings: [finding, { ...finding, severity: 'LOW', title: 'Nit' }] }
      const id = prompt.match(/id: (R\S+) \| OPEN/)[1]
      return { ...CLEAN_REVIEW, prior_items: [{ id, status: 'FIXED' }] }
    },
  })
  assert.equal(result.status, 'DONE', result.reason)
  assert.equal(result.rounds, 2)
  assert.deepEqual(result.ledger.map(item => item.name), ['Overflow'])
  assert.match(prompts.filter(p => p.role === 'implementer')[1].prompt, /Overflow/)
})

test('an open finding the reviewer forgets stays open', async () => {
  const world = makeRepo()
  const finding = { prior_id: null, severity: 'HIGH', title: 'Overflow', location: 'src/calc.py:2', detail: 'd', fix: 'f' }
  const { result } = await run(world, {
    ...standardTests(world),
    implementer: n => { world.write('src/calc.py', `${GOOD}# v${n}\n`); return DONE },
    'correctness-reviewer': n => (n === 1 ? { ...CLEAN_REVIEW, findings: [finding] } : CLEAN_REVIEW),
  })
  assert.equal(result.status, 'ROUND_LIMIT')
})

test('a missing review never counts as a pass', async () => {
  const world = makeRepo()
  const { result } = await run(world, {
    ...standardTests(world),
    implementer: () => { world.write('src/calc.py', GOOD); return DONE },
    'correctness-reviewer': () => null,
  })
  assert.equal(result.status, 'REVIEW_FAILED')
})

test('failures from before the change are not blamed on it', async () => {
  const world = makeRepo()
  world.write('tests/test_old.py', 'import unittest\n\nclass Old(unittest.TestCase):\n    def test_old(self):\n        self.fail()\n')
  world.git('commit', '-qam', 'broken')
  world.args.base = world.git('rev-parse', 'HEAD').trim()
  const { result } = await run(world, {
    ...standardTests(world),
    implementer: () => { world.write('src/calc.py', GOOD); return DONE },
    'correctness-reviewer': () => CLEAN_REVIEW,
  })
  assert.equal(result.status, 'DONE', result.reason)
})

test('a blocked implementer builds the feature on relaunch', async () => {
  const world = makeRepo()
  const first = await run(world, { implementer: () => ({ ...DONE, status: 'BLOCKED', blocked_reason: 'Which key?' }) })
  assert.equal(first.result.status, 'CODER_BLOCKED')
  assert.equal(first.result.reason, 'Which key?')
  const second = await run(world, {
    ...standardTests(world),
    implementer: () => { world.write('src/calc.py', GOOD); return DONE },
    'correctness-reviewer': () => CLEAN_REVIEW,
  }, relaunchArgs(first.result))
  assert.equal(second.result.status, 'DONE', second.result.reason)
})

test('a repo without a test command stops, and an override fixes it', async () => {
  const world = makeRepo()
  const profile = { languages: [], checks: [], test_globs: [], conventions: [], notes: ['none found'] }
  const roles = {
    ...standardTests(world),
    implementer: () => { world.write('src/calc.py', GOOD); return DONE },
    'correctness-reviewer': () => CLEAN_REVIEW,
  }
  assert.equal((await run(world, roles, { profile })).result.status, 'PROFILE_INCOMPLETE')
  const fixed = await run(world, roles, { profile, profile_override: { checks: [CHECK] } })
  assert.equal(fixed.result.status, 'DONE', fixed.result.reason)
})
