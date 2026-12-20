import test from 'node:test'
import assert from 'node:assert/strict'
import { balanceAt, chartAnchors, equityPath, visibleExits } from '../src/series.ts'
import type { Closed, Id } from '../src/types.ts'

test('long chart windows retain both endpoints and use a bounded, width-dependent anchor count', () => {
  const readings = Array.from({ length: 4000 }, (_, i) => ({
    time: i < 3500 ? i * 400 : 1400000 + (i - 3500) * 10,
    balance: 10 + Math.sin(i / 50),
  }))
  for (const [width, n] of [
    [320, 85],
    [900, 100],
    [1800, 110],
  ]) {
    const anchors = chartAnchors(readings, width)
    assert.equal(anchors.length, n)
    assert.equal(anchors[0], readings[0])
    assert.equal(anchors.at(-1), readings.at(-1))
    assert.ok(
      anchors.every(
        (p, i) => p.balance >= 9 && p.balance <= 11 && (!i || p.time > anchors[i - 1].time),
      ),
    )
    assert.equal(equityPath(anchors, true).path.split('C').length, n)
  }
  const sparse = readings.slice(0, 8)
  assert.equal(chartAnchors(sparse, 900), sparse)
})

test('monotone path passes through anchors and never overshoots, including flats and abrupt reversals', () => {
  const readings = [10, 20, 20, 5, 4, 13, 35, 34, 10].map((balance, i) => ({
    time: i ** 3,
    balance,
  }))
  const curve = equityPath(readings, true)
  assert.doesNotMatch(curve.path, /NaN|Infinity/)
  for (const [i, p] of readings.entries()) {
    assert.equal(curve.at(p.time), p.balance)
    const b = readings[i + 1]
    if (!b) break
    let previous = p.balance
    for (let n = 1; n <= 100; n++) {
      const v = curve.at(p.time + ((b.time - p.time) * n) / 100)
      assert.ok(
        v >= Math.min(p.balance, b.balance) - 1e-10 && v <= Math.max(p.balance, b.balance) + 1e-10,
      )
      assert.ok((v - previous) * Math.sign(b.balance - p.balance) >= -1e-10)
      previous = v
    }
  }
})

test('viewer balances do not extrapolate into unseen history', () => {
  const samples = [
    { time: 100, balance: 10 },
    { time: 200, balance: 12 },
  ]
  assert.equal(balanceAt([], 100), undefined)
  assert.equal(balanceAt(samples, 50), undefined)
  assert.equal(balanceAt(samples, 150), 11)
  assert.equal(balanceAt(samples, 300), undefined)
  assert.equal(balanceAt(samples.slice(1), 200), 12)
})

function exit(id: number, closed: number, mc: number, agent: Id = 'APE'): Closed {
  return { id, symbol: 'TEST', agent, entry: 100, mc, size: 1, opened: 0, closed, reason: 'test' }
}
test('all-agent exits prioritize absolute PnL and enforce 28 CSS pixels, with a ten-marker ceiling', () => {
  const trades = [exit(1, 1, 120), exit(2, 2, 20, 'META'), exit(3, 29, 170), exit(4, 30, 160)]
  const x = (time: number) => time
  assert.deepEqual(
    visibleExits(trades, null, x).map((t) => t.id),
    [2, 4],
  )
  assert.deepEqual(
    visibleExits(trades, 'APE', x).map((t) => t.id),
    [1, 3, 4],
  )
  const more = Array.from({ length: 40 }, (_, i) => exit(i, 100 + i * 14, 100 + i))
  const all = visibleExits(more, null, x)
  assert.equal(all.length, 10)
  assert.equal(all[0].id, 39)
  for (const a of all)
    for (const b of all) if (a !== b) assert.ok(Math.abs(a.closed - b.closed) >= 28)
  assert.equal(visibleExits(more, 'APE', x).length, 40)
})
