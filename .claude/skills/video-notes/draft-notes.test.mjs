import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const READER = 'video-notes-reader'
const DRAFTER = 'video-notes-drafter'
const RESULT_FIELDS = [
  'draft', 'failed_windows', 'frames', 'partial_windows', 'readings', 'rules_check', 'source_check',
]

const readLocal = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')

const AsyncFunction = (async () => {}).constructor
const script = new AsyncFunction(
  'args', 'agent', 'parallel', 'pipeline', 'phase', 'log',
  readLocal('./draft-notes.workflow.js').replace('export const meta', 'const meta'),
)

// The runtime turns a throwing thunk into null.
const parallel = (thunks) => Promise.all(thunks.map(async (thunk) => {
  try {
    return await thunk()
  } catch {
    return null
  }
}))
const pipeline = () => {
  throw new Error('the script is not expected to call pipeline()')
}

const win = (start, end, overrides = {}) => ({
  start, end, framesReport: `/tmp/${start}.md`, frames: 2, ...overrides,
})
const localArgs = (overrides = {}) => ({
  title: 'A title',
  author: 'An author',
  minutes: 20,
  engine: 'local',
  rulesPath: '/tmp/rules.md',
  logPath: null,
  transcriptReport: '/tmp/transcript.md',
  windows: [win('00:00', '10:00'), win('10:00', '20:00')],
  existingNotes: [],
  ...overrides,
})
const geminiArgs = (overrides = {}) => localArgs({ engine: 'gemini', windows: [], ...overrides })

const reading = (overrides = {}) => ({
  thoughts: [{ time: '00:01', thought: 'a thought', kind: 'claim', whose: 'the speaker' }],
  slides: [],
  quotes: [],
  frames_listed: 2,
  frames_read: 2,
  frames_unread: [],
  gaps: [],
  ...overrides,
})
const DRAFT = {
  video_type: 'a list', main_notes: [], spare_notes: [], main_thought_variants: [], questions: [], gaps: [],
}
const SOURCE_CHECK = { findings: [], not_checked: [], missed_thoughts: [] }
const RULES_CHECK = { findings: [], not_checked: [], misplaced: [] }
const ANSWERS = {
  'read:00:00-10:00': reading(),
  'read:10:00-20:00': reading(),
  draft: DRAFT,
  'check:source': SOURCE_CHECK,
  'check:rules': RULES_CHECK,
}

const run = async (args, answers = {}) => {
  const replies = { ...ANSWERS, ...answers }
  const calls = []
  const agent = async (prompt, options) => {
    calls.push({ prompt, ...options })
    assert.ok(options.label in replies, `unexpected agent ${options.label}`)
    const reply = replies[options.label]
    if (reply instanceof Error) throw reply
    return reply
  }
  const result = await script(args, agent, parallel, pipeline, () => {}, () => {})
  return { result, calls, promptOf: (label) => calls.find((call) => call.label === label)?.prompt }
}

const rejects = async (args, message) => {
  let started = 0
  const agent = async () => {
    started += 1
    return null
  }
  await assert.rejects(script(args, agent, parallel, pipeline, () => {}, () => {}), message)
  assert.equal(started, 0, 'no agent starts on wrong args')
}

test('returns the draft, both checks and every documented field', async () => {
  const { result, calls } = await run(localArgs())

  assert.deepEqual(Object.keys(result).sort(), RESULT_FIELDS)
  assert.equal(result.draft, DRAFT)
  assert.equal(result.source_check, SOURCE_CHECK)
  assert.equal(result.rules_check, RULES_CHECK)
  assert.deepEqual(result.failed_windows, [])
  assert.deepEqual(result.partial_windows, [])
  assert.equal(result.readings.length, 2)
  assert.equal(calls.length, 5)
})

test('accepts args as a JSON string', async () => {
  const { result } = await run(JSON.stringify(localArgs()))

  assert.equal(result.draft, DRAFT)
})

test('a gemini run starts no readers', async () => {
  const { result, calls } = await run(geminiArgs({ minutes: null }))

  assert.deepEqual(calls.map((call) => call.label), ['draft', 'check:source', 'check:rules'])
  assert.deepEqual(Object.keys(result).sort(), RESULT_FIELDS)
  assert.equal(result.draft, DRAFT)
  assert.deepEqual(result.frames, [])
})

const PARTIAL_CASES = [
  ['the report lists no frames', { frames: 0 }, { frames_listed: 0, frames_read: 0 }],
  ['the reader counted another number of frames', {}, { frames_listed: 3, frames_read: 3 }],
  ['the reader viewed fewer frames', {}, { frames_read: 1 }],
  ['the reader names an unread frame', {}, { frames_unread: ['00:05'] }],
  ['the reader returned no thoughts', {}, { thoughts: [], gaps: ['the transcript was not found'] }],
]
for (const [name, windowFields, readingFields] of PARTIAL_CASES) {
  test(`a window is partial when ${name}`, async () => {
    const windows = [win('00:00', '10:00', windowFields), win('10:00', '20:00')]
    const { result, promptOf } = await run(
      localArgs({ windows }),
      { 'read:00:00-10:00': reading(readingFields) },
    )

    assert.deepEqual(result.partial_windows.map((w) => w.start), ['00:00'])
    assert.match(promptOf('draft'), /not read in full/)
  })
}

test('a gap alone does not make a window partial, but reaches the result and the drafter', async () => {
  const { result, promptOf } = await run(
    localArgs(),
    { 'read:00:00-10:00': reading({ gaps: ['one word is unreadable'] }) },
  )

  assert.deepEqual(result.partial_windows, [])
  assert.deepEqual(result.frames[0].gaps, ['one word is unreadable'])
  assert.match(promptOf('draft'), /Copy the gaps of every reading into gaps/)
})

for (const [name, reply] of [['returns null', null], ['throws', new Error('API error')]]) {
  test(`when a reader ${name}, its window fails and the drafter reads its transcript`, async () => {
    const { result, promptOf } = await run(localArgs(), { 'read:00:00-10:00': reply })

    assert.deepEqual(result.failed_windows.map((w) => w.start), ['00:00'])
    assert.deepEqual(result.readings.map((r) => r.start), ['10:00'])
    assert.equal(result.draft, DRAFT)
    assert.match(promptOf('draft'), /Read the transcript of each of them in full.*\["00:00-10:00"\]/s)
  })
}

test('drafts nothing when no window was read', async () => {
  const { result, calls } = await run(
    localArgs(),
    { 'read:00:00-10:00': null, 'read:10:00-20:00': null },
  )

  assert.equal(result.draft, null)
  assert.equal(result.failed_windows.length, 2)
  assert.deepEqual(calls.map((call) => call.label), ['read:00:00-10:00', 'read:10:00-20:00'])
})

test('keeps the readings when the drafter returns null', async () => {
  const { result, calls } = await run(localArgs(), { draft: null })

  assert.equal(result.draft, null)
  assert.equal(result.readings.length, 2)
  assert.equal(calls.length, 3)
})

test('a failed check is null, not an empty list of findings', async () => {
  const { result } = await run(localArgs(), { 'check:source': new Error('API error') })

  assert.equal(result.source_check, null)
  assert.equal(result.rules_check, RULES_CHECK)
})

for (const label of ['read:00:00-10:00', 'draft', 'check:source', 'check:rules']) {
  test(`stops when the agent of ${label} is not loaded`, async () => {
    const missing = new Error("agent type 'video-notes-x' not found")

    await assert.rejects(run(localArgs(), { [label]: missing }), /not found.*start a new one/s)
  })
}

test('starts every agent with a type that cannot write', async () => {
  const { calls } = await run(localArgs())

  assert.deepEqual(
    Object.fromEntries(calls.map((call) => [call.label, call.agentType])),
    {
      'read:00:00-10:00': READER,
      'read:10:00-20:00': READER,
      draft: DRAFTER,
      'check:source': READER,
      'check:rules': DRAFTER,
    },
  )
})

for (const name of [READER, DRAFTER]) {
  test(`${name} has only reading tools`, () => {
    const tools = readLocal(`../../agents/${name}.md`).match(/^tools: (.+)$/m)?.[1].split(/,\s*/) ?? []

    assert.ok(tools.length > 0, 'an agent without the tools field inherits every tool')
    const writing = tools.filter(
      (tool) => !/^(Read|Grep|Glob|ToolSearch|mcp__tracker__(list|get|search)_[a-z_]+)$/.test(tool),
    )
    assert.deepEqual(writing, [])
  })
}

const COVERING_WINDOWS = [
  ['overlapping windows', 20, [win('00:00', '10:00'), win('09:30', '20:00')]],
  ['an end within the rounding of the minutes', 21, [win('00:00', '10:00'), win('10:00', '20:00')]],
  ['times with hours', 70, [win('00:00', '35:00'), win('35:00', '1:10:00')]],
]
for (const [name, minutes, windows] of COVERING_WINDOWS) {
  test(`accepts ${name}`, async () => {
    const answers = Object.fromEntries(windows.map((w) => [`read:${w.start}-${w.end}`, reading()]))
    const { result } = await run(localArgs({ minutes, windows }), answers)

    assert.equal(result.draft, DRAFT)
  })
}

const REJECTED = [
  ['no args', undefined, /args must be an object/],
  ['broken JSON', '{', /JSON string/],
  ['an empty title', localArgs({ title: ' ' }), /args\.title/],
  ['an unknown engine', localArgs({ engine: 'other' }), /args\.engine/],
  ['a path with a line break', localArgs({ rulesPath: '/tmp/a\nb' }), /must be paths/],
  ['a wrong logPath', localArgs({ logPath: 1 }), /args\.logPath/],
  ['a gemini run with windows', localArgs({ engine: 'gemini' }), /takes no windows/],
  ['a local run without windows', localArgs({ windows: [] }), /at least one window/],
  ['too many windows', localArgs({ windows: Array(7).fill(win('00:00', '20:00')) }), /6 at most/],
  ['a window without the count of frames', localArgs({ windows: [win('00:00', '20:00', { frames: undefined })] }), /windows\[0\]/],
  ['seconds above 59', localArgs({ windows: [win('00:00', '19:75')] }), /windows\[0\]/],
  ['minutes above 59 after hours', localArgs({ windows: [win('00:00', '1:75:00')] }), /windows\[0\]/],
  ['no existingNotes', localArgs({ existingNotes: undefined }), /args\.existingNotes/],
  ['existingNotes that is not an array', localArgs({ existingNotes: {} }), /args\.existingNotes/],
  ['a local run without minutes', localArgs({ minutes: null }), /args\.minutes/],
  ['zero minutes', localArgs({ minutes: 0 }), /args\.minutes/],
  ['a window that ends before its start', localArgs({ windows: [win('00:00', '10:00'), win('10:00', '05:00')] }), /ends before it starts/],
  ['windows that skip the beginning', localArgs({ windows: [win('01:00', '20:00')] }), /00:00-01:00 is not covered/],
  ['a hole between the windows', localArgs({ windows: [win('00:00', '08:00'), win('10:00', '20:00')] }), /08:00-10:00 is not covered/],
  ['windows that skip the end', localArgs({ windows: [win('00:00', '10:00')] }), /10:00 to the end is not covered/],
]
for (const [name, args, message] of REJECTED) {
  test(`rejects ${name}`, () => rejects(args, message))
}
