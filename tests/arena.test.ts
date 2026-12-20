import test from 'node:test'
import assert from 'node:assert/strict'
import { createMockArena } from '../src/mockArenaEngine.ts'
import { ids, profit } from '../src/types.ts'
import { DAY, mapAgents, sample } from '../src/series.ts'
import { agents } from '../src/agents.ts'

test('all agents start at 10 SOL and chart history ends at live equity', () => {
  const s = createMockArena().getSnapshot()
  assert.deepEqual(
    s.series[0].values,
    mapAgents(() => 10),
  )
  assert.deepEqual(sample(s.series, s.time - DAY).values, s.baseline)
  assert.deepEqual(s.series.at(-1)?.values, s.balance)
})

test('paper trades preserve equity and update the feed and ledger together', () => {
  const start = Date.now()
  const engine = createMockArena(start)
  const initial = engine.getSnapshot()
  const cash = mapAgents(
    (a) =>
      initial.balance[a] -
      initial.positions.reduce((sum, p) => sum + (p.agent === a ? profit(p) : 0), 0),
  )
  let last = start,
    trades = 0
  for (let i = 1; i <= 3600; i++) {
    const before = engine.getSnapshot()
    engine.tick(start + i * 500)
    const s = engine.getSnapshot()
    const e = s.feed[0]
    if (before.feed[0].id !== e.id && e.kind === 'TRADES' && e.side !== 'SKIP') {
      assert.ok(s.time - last >= 6000 && s.time - last <= 10000)
      last = s.time
      trades++
      if (e.side === 'SELL') {
        assert.equal(s.history[0].symbol, e.symbol)
        assert.equal(profit(s.history[0]), e.gain)
        cash[e.agent] += e.gain!
      } else {
        assert.equal(s.positions[0].symbol, e.symbol)
        assert.ok(e.size <= agents[e.agent].cap)
      }
    }
    for (const a of ids) {
      const open = s.positions.filter((p) => p.agent === a)
      const unrealized = open.reduce((z, p) => z + profit(p), 0)
      assert.ok(Math.abs(s.balance[a] - cash[a] - unrealized) < 1e-8)
      assert.ok(open.reduce((z, p) => z + p.size, 0) <= cash[a] + 1e-8)
    }
    assert.equal(s.series.at(-1)?.time, s.time)
    assert.deepEqual(s.series.at(-1)?.values, s.balance)
  }
  assert.ok(trades >= 180)
  assert.equal(initial.history.length, 7)
  assert.ok(engine.getSnapshot().feed.length <= 200)
})

test('a roast returns exactly one consistent verdict per agent without trading', async () => {
  const engine = createMockArena()
  const before = engine.getSnapshot()
  const list = await engine.roast('test-ca')
  const after = engine.getSnapshot()
  assert.deepEqual(
    list.map((v) => v.agent),
    ids,
  )
  assert.deepEqual(after.feed.slice(0, 4), list)
  assert.deepEqual(after.balance, before.balance)
  assert.deepEqual(
    (await engine.roast('test-ca')).map((v) => v.decision),
    list.map((v) => v.decision),
  )
})
