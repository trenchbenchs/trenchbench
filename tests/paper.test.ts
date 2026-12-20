import test from 'node:test'
import assert from 'node:assert/strict'
import { createMockArena } from '../src/mockArenaEngine.ts'
import {
  copyPosition,
  sellPosition,
  equity,
  placeBet,
  positionKey,
  rank,
  refresh,
  resetPaper,
  restoreAccount,
  startAccount,
  buySource,
} from '../src/paper.ts'
import type { Position, Snapshot, Trade } from '../src/types.ts'

function fixture() {
  const s = createMockArena(1800000000000).getSnapshot()
  const first = { ...s.positions[0], entry: 17000, mc: 20000, mint: 'mint-ape' }
  const snapshot = { ...s, simulated: false, positions: [first] }
  return { s: snapshot, p: first, key: positionKey(first, false), a: startAccount(s.time) }
}
function close(s: Snapshot, p: Position, mc: number): Snapshot {
  return {
    ...s,
    time: s.time + 500,
    positions: [],
    history: [{ ...p, mc, closed: s.time + 500, reason: 'TP Hit' }, ...s.history],
  }
}

test('copy uses current MC, keeps cash separate, and sell realizes marked PnL once', () => {
  const { s, p, key, a } = fixture()
  const trade = s.feed[0] as Trade
  assert.equal(buySource(s, trade), p)
  assert.equal(buySource(s, { ...trade, time: p.opened - 100 }), undefined)
  const bought = copyPosition(a, s, key)
  assert.equal(bought.cash, 9)
  assert.equal(bought.positions[0].entry, 20000)
  assert.equal(equity(bought), 10)
  assert.equal(rank(bought, s), 4)
  const { account: marked } = refresh(bought, {
    ...s,
    time: s.time + 500,
    positions: [{ ...p, mc: 120000 }],
  })
  assert.equal(rank(marked, s), 1)
  assert.equal(equity(marked), 15)
  const sold = sellPosition(marked, marked.positions[0].id, s.time + 500)
  assert.equal(sold.cash, 15)
  assert.equal(sold.positions.length, 0)
  assert.equal(sellPosition(sold, 1, s.time + 600), sold)
  assert.equal(sold.series.at(-1)?.balance, 15)
  assert.equal(a.cash, 10)
})

test('only available cash can be spent, and stale or zero quotes are rejected', () => {
  const { s, p, key, a } = fixture()
  assert.equal(copyPosition(a, { ...s, positions: [] }, key), a)
  assert.equal(copyPosition(a, { ...s, positions: [{ ...p, mc: 0 }] }, key), a)
  let held = a
  for (let i = 0; i < 11; i++) held = copyPosition(held, s, key)
  assert.equal(held.positions.length, 10)
  assert.equal(held.cash, 0)
  assert.equal(new Set(held.positions.map((p) => p.id)).size, 10)
  assert.equal(equity(held), 10)
})

test('a closure supplies the last known quote, never a lookalike with another mint', () => {
  const { s, p, key, a } = fixture()
  const bought = copyPosition(a, s, key)
  const closed = close(s, p, 12500)
  const { account } = refresh(bought, {
    ...closed,
    positions: [{ ...p, id: p.id + 1, mint: 'other', mc: 1e7 }],
  })
  assert.equal(equity(account), 9.625)
  assert.equal(account.positions[0].live, false)
  assert.equal(sellPosition(account, account.positions[0].id, closed.time).cash, 9.625)
  const again = refresh(account, {
    ...closed,
    time: closed.time + 1000,
    positions: [{ ...p, id: 42, agent: 'META', mc: 25000 }],
  })
  assert.equal(equity(again.account), 10.25)
  assert.equal(again.account.positions[0].live, true)
})

for (const [mc, side, won] of [
  [25000, 'PUMP', true],
  [10000, 'PUMP', false],
  [10000, 'RUG', true],
  [17000, 'RUG', true],
  [25000, 'RUG', false],
] as const) {
  test(side + ' at ' + mc + ' MC resolves only once after restore', () => {
    const { s, p, key, a } = fixture()
    const placed = placeBet(a, s, key, side)
    assert.equal(placed.points, 900)
    assert.equal(placeBet(placed, s, key, 'RUG'), placed)
    const restored = restoreAccount(JSON.stringify(placed), s.time)
    assert.deepEqual(restored, placed)
    const closed = close(s, p, mc)
    const { account, results } = refresh(restored, closed)
    assert.equal(account.points, won ? 1080 : 900)
    assert.equal(results.length, 1)
    assert.equal(results[0].won, won)
    assert.equal(account.bets.length, 0)
    assert.equal(placeBet(account, closed, key, side), account)
    const again = refresh(account, closed)
    assert.equal(again.account.points, account.points)
    assert.deepEqual(again.results, [])
  })
}

test('reset does not mint points or cancel picks, bets require 100 points and a matching position', () => {
  const { s, key, a, p } = fixture()
  const low = { ...a, points: 99 }
  assert.equal(placeBet(low, s, key, 'PUMP'), low)
  const placed = placeBet(copyPosition(a, s, key), s, key, 'RUG')
  const reset = resetPaper(placed, s.time)
  assert.equal(reset.cash, 10)
  assert.equal(reset.positions.length, 0)
  assert.equal(reset.points, 900)
  const other = close(s, { ...p, opened: p.opened - 2000 }, 10000)
  assert.equal(refresh(reset, other).account.bets.length, 1)
  assert.equal(restoreAccount('{bad', s.time).points, 1000)
})

test('equity history is bounded, ordered and always includes the current balance', () => {
  const { s, a } = fixture()
  let account = a
  for (let i = 0; i < 3000; i++)
    account = refresh(account, { ...s, time: s.time + i * 15000 }).account
  assert.ok(account.series.length <= 2048)
  assert.equal(account.series[0].time, s.time)
  assert.ok(account.series.every((v, i) => !i || v.time > account.series[i - 1].time))
  assert.equal(account.series.at(-1)?.time, s.time + 2999 * 15000)
})

test('another agent can provide a current quote for the original BUY of the same mint', () => {
  const { s, p } = fixture()
  const trade = s.feed[0] as Trade
  const closed = close(s, p, 28000)
  const alt = { ...p, id: p.id + 1, agent: 'META' as const, mc: 31000 }
  assert.equal(buySource({ ...closed, positions: [alt] }, trade), alt)
  assert.equal(buySource({ ...closed, positions: [{ ...alt, mint: 'other' }] }, trade), undefined)
})

test('when no mints are supplied, only a unique live symbol can mark a copied token', () => {
  const s = createMockArena().getSnapshot()
  const [p] = s.positions
  const held = copyPosition(startAccount(s.time), s, positionKey(p, true))
  const alt = { ...p, id: 999, agent: 'FADE' as const, mc: p.mc * 2 }
  assert.equal(equity(refresh(held, { ...s, positions: [alt] }).account), 11)
  assert.equal(
    refresh(held, { ...s, positions: [alt, { ...alt, id: 888 }] }).account.positions[0].live,
    false,
  )
})
