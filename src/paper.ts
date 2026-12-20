import { ids, profit, type Id, type Position, type Snapshot, type Trade } from './types.ts'
import type { Reading } from './series.ts'
import { START_SOL } from './telemetry.ts'

export const STAKE = 100
export const PAYOUT = 180
export const COPY_SIZE = 1
export type PickSide = 'PUMP' | 'RUG'
export type Bet = { key: string; agent: Id; symbol: string; side: PickSide }
export type Result = Bet & { won: boolean; outcome: PickSide }
export type Holding = Position & { source: string; live: boolean; quotedAt: number }
export type Account = {
  cash: number
  positions: Holding[]
  nextId: number
  series: Reading[]
  points: number
  bets: Bet[]
}

export function startAccount(time: number): Account {
  return {
    cash: START_SOL,
    positions: [],
    nextId: 1,
    series: [{ time, balance: START_SOL }],
    points: 1000,
    bets: [],
  }
}

// Stable across resyncs. Demo seed positions are regenerated at each page load.
export function positionKey(p: Position, simulated: boolean) {
  return JSON.stringify([p.agent, p.id, p.mint ?? p.symbol, simulated ? null : p.opened])
}

export function buySource(s: Snapshot, e: Trade) {
  if (e.side !== 'BUY') return
  const matches = s.positions.filter((p) => p.agent === e.agent && p.symbol === e.symbol)
  const exact = matches.filter((p) => p.opened === e.time)
  if (exact.length === 1) return exact[0]
  // A second agent may still supply a quote for a closed BUY. Match by mint, never a lookalike.
  const prior = s.history.find(
    (p) => p.agent === e.agent && p.symbol === e.symbol && p.opened === e.time,
  )
  if (prior?.mint) return s.positions.find((p) => p.mint === prior.mint)
  // Older feeds may timestamp a BUY slightly later than its position.
  if (!prior && matches.length === 1 && matches[0].opened <= e.time) return matches[0]
}

const sol = (n: number) => Math.round(n * 1e9) / 1e9
export const equity = (a: Account) =>
  sol(a.positions.reduce((total, p) => total + (p.size * p.mc) / p.entry, a.cash))
export function rank(a: Account, s: Snapshot) {
  const balance = equity(a)
  return 1 + ids.filter((id) => s.balance[id] >= balance).length
}

function record(a: Account, time: number): Account {
  const balance = equity(a)
  const previous = a.series.at(-1)!
  if (previous.time > time) return a
  if (previous.time === time && previous.balance === balance) return a
  const replace =
    previous.time === time || (a.series.length >= 2 && time - a.series.at(-2)!.time < 15000)
  let series = a.series.slice(0, replace ? -1 : undefined)
  // Progressively thin old data; keep session start and recent observations.
  if (series.length >= 2048) series = series.filter((_, i) => i >= 1024 || i % 2 === 0)
  series.push({ time, balance })
  return { ...a, series }
}

function mark(p: Holding, s: Snapshot): Holding {
  const source = (q: Position) => positionKey(q, s.simulated) === p.source
  const sameMint = (q: Position) => !!p.mint && q.mint === p.mint
  const anonymous = !p.mint ? s.positions.filter((q) => !q.mint && q.symbol === p.symbol) : []
  const live =
    s.positions.find(source) ??
    s.positions.find(sameMint) ??
    (anonymous.length === 1 ? anonymous[0] : undefined)
  if (live && live.mc >= 0 && Number.isFinite(live.mc))
    return { ...p, mc: live.mc, live: true, quotedAt: s.time }
  // A close can be the last quote even if the viewer was away for several frames.
  const closed = s.history.find((q) => q.closed >= p.quotedAt && (source(q) || sameMint(q)))
  if (closed) return { ...p, mc: closed.mc, live: false, quotedAt: closed.closed }
  return p.live ? { ...p, live: false } : p
}

export function refresh(a: Account, s: Snapshot) {
  let payout = 0
  const results: Result[] = []
  const bets = a.bets.filter((bet) => {
    const closed = s.history.find((p) => positionKey(p, s.simulated) === bet.key)
    if (!closed) return true
    const outcome = profit(closed) > 0 ? 'PUMP' : 'RUG'
    const won = outcome === bet.side
    results.push({ ...bet, outcome, won })
    if (won) payout += PAYOUT
    return false
  })
  const positions = a.positions.map((p) => mark(p, s))
  return { account: record({ ...a, positions, bets, points: a.points + payout }, s.time), results }
}

export function copyPosition(a: Account, s: Snapshot, source: string) {
  const p = s.positions.find((p) => positionKey(p, s.simulated) === source)
  if (!p || !(p.mc > 0) || !Number.isFinite(p.mc) || a.cash < COPY_SIZE) return a
  const holding: Holding = {
    ...p,
    source,
    id: a.nextId,
    opened: s.time,
    size: COPY_SIZE,
    entry: p.mc,
    live: true,
    quotedAt: s.time,
  }
  return record(
    {
      ...a,
      cash: sol(a.cash - COPY_SIZE),
      nextId: a.nextId + 1,
      positions: [holding, ...a.positions],
    },
    s.time,
  )
}

export function sellPosition(a: Account, id: number, time: number) {
  const holding = a.positions.find((p) => p.id === id)
  if (!holding) return a
  const cash = sol(a.cash + (holding.size * holding.mc) / holding.entry)
  return record({ ...a, cash, positions: a.positions.filter((p) => p.id !== id) }, time)
}

export function placeBet(a: Account, s: Snapshot, key: string, side: PickSide): Account {
  const p = s.positions.find((p) => positionKey(p, s.simulated) === key)
  if (!p || a.points < STAKE || a.bets.some((b) => b.key === key)) return a
  const bet = { key, agent: p.agent, symbol: p.symbol, side }
  return { ...a, points: a.points - STAKE, bets: [...a.bets, bet] }
}

export function resetPaper(a: Account, time: number): Account {
  return { ...startAccount(time), bets: a.bets, points: a.points }
}

export function restoreAccount(raw: string | null, time: number): Account {
  try {
    if (raw) {
      const a = JSON.parse(raw) as Account
      const positive = (n: number) => Number.isFinite(n) && n >= 0
      if (
        positive(a.cash) &&
        Number.isSafeInteger(a.nextId) &&
        a.nextId > 0 &&
        Number.isSafeInteger(a.points) &&
        a.points >= 0 &&
        Array.isArray(a.positions) &&
        a.positions.every(
          (p) =>
            ids.includes(p.agent) &&
            typeof p.symbol === 'string' &&
            typeof p.source === 'string' &&
            positive(p.mc) &&
            positive(p.entry) &&
            p.entry > 0 &&
            positive(p.size) &&
            positive(p.opened) &&
            positive(p.quotedAt) &&
            Number.isSafeInteger(p.id) &&
            p.id < a.nextId,
        ) &&
        Array.isArray(a.bets) &&
        new Set(a.bets.map((b) => b.key)).size === a.bets.length &&
        a.bets.every(
          (b) =>
            ids.includes(b.agent) &&
            typeof b.symbol === 'string' &&
            typeof b.key === 'string' &&
            ['PUMP', 'RUG'].includes(b.side),
        ) &&
        Array.isArray(a.series) &&
        a.series.length &&
        a.series.every(
          (p, i) =>
            positive(p.balance) && positive(p.time) && (!i || p.time > a.series[i - 1].time),
        )
      )
        return a
    }
  } catch {
    /* Corrupt or incompatible browser state. */
  }
  return startAccount(time)
}
