export const ids = ['APE', 'META', 'BOOMER', 'FADE'] as const
export type Id = (typeof ids)[number]
export type Values = Record<Id, number>
export type Point = { time: number; values: Values }
export type Position = {
  id: number
  agent: Id
  symbol: string
  entry: number
  mc: number
  size: number
  opened: number
  mint?: string
}
export type Closed = Position & { closed: number; reason: string }
type Message = { id: number; time: number; body: string; body_ru?: string }
type AgentMessage = Message & { agent: Id }
export type ChatPayload = { text: string; target?: Id; nick: string }
export type Chat = Message & { kind: 'CHAT'; nick: string; target?: Id | null }
export type Trade = AgentMessage & {
  kind: 'TRADES'
  side: 'BUY' | 'SELL' | 'SKIP'
  symbol: string
  mc: number
  size: number
  gain?: number
  percent?: number
}
export type Event =
  | Trade
  | Chat
  | (AgentMessage & { kind: 'BANTER'; liquidation?: number } & ({ reply: Id } | { replyNick: string }))
  | (AgentMessage & { kind: 'ROASTS'; ca: string; decision: string })
export type Verdict = Extract<Event, { kind: 'ROASTS' }>
export type SeasonResult = {
  number: number
  startedAt: number
  closedAt: number
  standings: { agent: Id; netSol: number; wins: number; exits: number; rebuys: number }[]
}
export type Snapshot = {
  time: number
  slot: number
  usd: number
  balance: Values
  baseline: Values
  accounting?: {
    rebuys: Values
    rebuyLog: { agent: Id; time: number }[]
    baselineTime: number
    seasonEndsAt: number
    season?: number
  }
  archivedSeasons?: SeasonResult[]
  wins: Values
  exits: Values
  series: Point[]
  positions: Position[]
  history: Closed[]
  feed: Event[]
  simulated: boolean
}
export interface ArenaStream {
  subscribe: (listener: () => void) => () => void
  getSnapshot: () => Snapshot
  chat: (payload: ChatPayload) => Promise<void>
  roast: (ca: string) => Promise<Verdict[]>
}
export const profit = (p: Position) => p.size * (p.mc / p.entry - 1)
export const change = (p: Position) => (p.mc / p.entry - 1) * 100
