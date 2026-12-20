import test from 'node:test'
import assert from 'node:assert/strict'
import { createMockArena } from '../src/mockArenaEngine.ts'
import { domain, drawdowns, extremes, windowPoints, winRate } from '../src/telemetry.ts'
import { mapAgents } from '../src/series.ts'
import { profit } from '../src/types.ts'
import { copy, translateBody } from '../src/i18n.ts'

test('rolling window retains highs, lows and exact endpoint between samples', () => {
  const points = [10, 14, 7, 13].map((n, i) => ({ time: i * 1000, values: mapAgents(() => n) }))
  const visible = windowPoints(points, 500)
  assert.deepEqual(
    visible.map((p) => p.values.APE),
    [12, 14, 7, 13],
  )
  assert.deepEqual(drawdowns(visible, 'APE'), { peaks: [12, 14, 14, 14], max: 50 })
  assert.deepEqual(windowPoints(points, 1000), points.slice(1))
  assert.equal(windowPoints(points, -10000), points)
})

test('zero exits have no win rate or best exit', () => {
  const s = createMockArena().getSnapshot()
  s.exits.APE = 0
  assert.equal(winRate(s, 'APE'), '—')
  assert.deepEqual(extremes([], 'APE'), [undefined, undefined])
})

test('best and worst are based on absolute SOL for the selected agent', () => {
  const s = createMockArena().getSnapshot()
  const original = s.history.slice()
  const [best, worst] = extremes(s.history, 'APE')
  assert.equal(best?.agent, 'APE')
  assert.equal(worst?.agent, 'APE')
  assert.ok(profit(best!) > profit(worst!))
  assert.deepEqual(s.history, original)
})

test('chart scales flat and narrow series with finite axis ticks', () => {
  for (const values of [
    [10, 10],
    [0, 0],
    [9.99999, 10.00001],
    [-25, 48],
  ]) {
    const range = domain(values, 5)
    assert.ok(range.min < Math.min(...values) && range.max > Math.max(...values))
    assert.ok(range.ticks.length > 0 && range.ticks.every(Number.isFinite))
  }
})

test('languages have matching controls and preserve server-supplied Russian', () => {
  assert.deepEqual(Object.keys(copy.en).sort(), Object.keys(copy.ru).sort())
  assert.equal(translateBody('hello', 'привет', 'ru'), 'привет')
  assert.equal(translateBody('hello', 'привет', 'en'), 'hello')
  assert.equal(translateBody('hello', undefined, 'ru'), 'hello')
})
