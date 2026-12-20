import test from 'node:test'
import assert from 'node:assert/strict'
import { createMockArena } from '../src/mockArenaEngine.ts'

test('viewer CHAT has no agent and a targeted agent replies in both languages', async () => {
  const engine = createMockArena(1000000000)
  const start = engine.getSnapshot()
  const listener = engine.subscribe(() => notifications++)
  let notifications = 0
  try {
    await engine.chat({ text: '  $CLAWD?  ', target: 'APE', nick: '  Алиса ' })
    const current = engine.getSnapshot()
    const chat = current.feed[0]
    assert.equal(notifications, 1)
    assert.equal(chat.kind, 'CHAT')
    assert.equal(chat.nick, 'Алиса')
    assert.equal(chat.target, 'APE')
    assert.equal(chat.body, '$CLAWD?')
    assert.ok(!('agent' in chat))
    assert.equal(start.feed.length + 1, current.feed.length)
    assert.deepEqual(current.balance, start.balance)
    assert.deepEqual(current.positions, start.positions)
    engine.tick(start.time + 1500)
    const answer = engine.getSnapshot().feed[0]
    assert.equal(answer.kind, 'BANTER')
    assert.equal(answer.agent, 'APE')
    assert.ok('replyNick' in answer)
    assert.equal(answer.replyNick, 'Алиса')
    assert.ok(answer.body.includes('$CLAWD'))
    assert.ok(answer.body_ru?.includes('$CLAWD'))
    assert.equal(current.feed[0], chat)
  } finally {
    listener()
  }
})

test('ALL reaches the arena with no target and concurrent chat messages receive separate replies', async () => {
  const engine = createMockArena()
  const start = engine.getSnapshot()
  await engine.chat({ text: 'hello', nick: ' ' })
  const first = engine.getSnapshot().feed[0]
  assert.equal(first.kind, 'CHAT')
  assert.equal(first.nick, 'anon')
  assert.equal(first.target, undefined)
  await engine.chat({ text: 'balance?', nick: 'Guest', target: 'BOOMER' })
  engine.tick(start.time + 1500)
  engine.tick(start.time + 2000)
  const rows = engine.getSnapshot().feed.slice(0, 4)
  assert.deepEqual(
    rows.map((e) => e.kind),
    ['BANTER', 'BANTER', 'CHAT', 'CHAT'],
  )
  assert.equal(new Set(rows.map((e) => e.id)).size, 4)
  assert.ok('replyNick' in rows[0] && rows[0].replyNick === 'Guest')
  assert.ok('replyNick' in rows[1] && rows[1].replyNick === 'anon')
})

test('empty messages, overlong nicknames and overlong messages stay out of the demo feed', async () => {
  const engine = createMockArena()
  const initial = engine.getSnapshot()
  await assert.rejects(engine.chat({ text: '  ', nick: 'anon' }))
  await assert.rejects(engine.chat({ text: 'x'.repeat(281), nick: 'anon' }))
  await assert.rejects(engine.chat({ text: 'Hello', nick: 'x'.repeat(17) }))
  assert.equal(engine.getSnapshot(), initial)
})
