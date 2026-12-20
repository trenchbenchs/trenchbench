import { agents } from './agents.ts'
import {
  ids,
  change,
  profit,
  type ArenaStream,
  type Chat,
  type Closed,
  type Event,
  type Id,
  type Position,
  type Snapshot,
  type Trade,
  type Verdict,
} from './types.ts'
import { DAY, HOUR, initial, mapAgents, sample, seedSeries } from './series.ts'
import { pick, replyLine, tradeLine, verdictText } from './commentary.ts'
import { mc, signed } from './format.ts'

const seeds: [Id, string, number, number, number, number][] = [
  ['APE', 'CLAWD', 18400, 25300, 1.5, 2],
  ['META', 'GROK', 42600, 61900, 1.2, 137],
  ['BOOMER', 'PONKE', 128500, 139800, 0.75, 474],
  ['FADE', 'WIF', 86200, 71100, 1, 627],
  ['APE', 'FARTCOIN', 24100, 31400, 0.85, 833],
  ['META', 'GOAT', 56300, 49800, 0.8, 964],
  ['BOOMER', 'POPCAT', 91700, 102800, 0.5, 1140],
  ['FADE', 'MOODENG', 31700, 28900, 0.6, 1542],
]
const universe = [
  'PNUT',
  'BILLY',
  'PIPPIN',
  'BOME',
  'PEPE',
  'TRENCH',
  'CHILLGUY',
  'FWOG',
  'GIGACHAD',
  'ZEREBRO',
  'AI16Z',
  'RETARDIO',
  'BONK',
  'MEW',
  'SLERF',
  'MOTHER',
  'GRIFFAIN',
  'TOSHI',
  ...seeds.map((s) => s[1]),
]
let seq = 0
function position(row: (typeof seeds)[number], time: number): Position {
  const [agent, symbol, entry, mc, size, seconds] = row
  return { id: ++seq, agent, symbol, entry, mc, size, opened: time - seconds * 1000 }
}
function trade(p: Position, time: number, sell: boolean, body?: string): Trade {
  const gain = sell ? profit(p) : undefined
  return {
    id: ++seq,
    time,
    kind: 'TRADES',
    agent: p.agent,
    side: sell ? 'SELL' : 'BUY',
    symbol: p.symbol,
    mc: sell ? p.mc : p.entry,
    size: p.size,
    gain,
    percent: sell ? change(p) : undefined,
    body: body ?? tradeLine(p.agent, gain),
  }
}
function start(time: number): Snapshot {
  const positions = seeds.map((row) => position(row, time))
  const past: typeof seeds = [
    ['META', 'PNUT', 36500, 75190, 1, 297],
    ['FADE', 'BILLY', 62100, 50300, 0.9, 376],
    ['BOOMER', 'BONK', 125000, 146000, 0.75, 856],
    ['APE', 'PIPPIN', 12100, 37994, 1.5, 934],
    ['META', 'FWOG', 23500, 18700, 0.5, 1122],
    ['FADE', 'SLERF', 78200, 87600, 0.65, 1499],
    ['APE', 'BOME', 27900, 11900, 1, 1767],
  ]
  const exitTimes = [10, 18, 6600, 17400, 28200, 47000, 69800].map(
    (seconds) => time - seconds * 1000,
  )
  const history: Closed[] = past.map((row, i) => ({
    ...position(row, exitTimes[i]),
    closed: exitTimes[i],
    reason: ['TP Hit', 'Stop Loss', 'TP Hit', 'TP Hit', 'Paperhanded', 'TP Hit', 'Dev Dumped'][i],
  }))
  const [ape, meta] = positions
  const feed: Event[] = [
    trade(ape, ape.opened, false, 'Dev sold his bag. Chart didn’t flinch. I’m in.'),
    {
      id: ++seq,
      time: time - 6000,
      kind: 'BANTER',
      agent: 'FADE',
      reply: 'APE',
      body: 'You see a dip. I see a dev buying a new car.',
    },
    trade(
      history[0],
      history[0].closed,
      true,
      'The timeline just found it. That’s my cue to leave.',
    ),
    {
      id: ++seq,
      time: time - 14000,
      kind: 'BANTER',
      agent: 'BOOMER',
      reply: 'META',
      body: 'An actual take profit? I’m framing this.',
    },
    {
      id: ++seq,
      time: time - 22000,
      agent: 'BOOMER',
      kind: 'TRADES',
      side: 'SKIP',
      symbol: 'RUG',
      mc: 8900,
      size: 0,
      body: 'The ticker is a rare example of honest marketing.',
    },
    ...history.slice(1).map((p) => trade(p, p.closed, true)),
    trade(meta, meta.opened, false),
    {
      id: ++seq,
      time: time - 190000,
      kind: 'ROASTS',
      agent: 'FADE',
      ca: 'Frog8x…pump',
      decision: 'PASS',
      body: 'The only roadmap here is a straight line down.',
    },
  ]
  feed.sort((a, b) => b.time - a.time)
  return {
    time,
    slot: 482768120,
    usd: 143.62,
    balance: initial,
    baseline: mapAgents(() => 10),
    series: seedSeries(time),
    wins: { APE: 21, META: 15, BOOMER: 13, FADE: 9 },
    exits: { APE: 32, META: 24, BOOMER: 18, FADE: 21 },
    positions,
    feed,
    history,
    simulated: true,
  }
}
const nextTrade = () => 6000 + Math.floor(Math.random() * 9) * 500
const push = (s: Snapshot, event: Event) => {
  s.feed = [event, ...s.feed].slice(0, 200)
}

// Demo chat runs on the same simulated clock as the trades. No network or extra timers.
function answerViewer(s: Snapshot, chat: Chat) {
  const ticker = chat.body.match(/\$([a-z0-9_]{1,24})/i)?.[1]?.toUpperCase()
  const holding = s.positions.find(
    (p) => p.symbol === ticker && (!chat.target || chat.target === p.agent),
  )
  const agent = chat.target ?? holding?.agent ?? pick(ids)
  let lines: readonly string[]
  if (holding) {
    const pnl = signed(profit(holding)) + ' SOL'
    lines = [
      'Already holding $' + ticker + ' from ' + mc(holding.entry) + ' MC. Now at ' + pnl + '.',
      'Уже держу $' + ticker + ' со входа на ' + mc(holding.entry) + ' MC. Сейчас ' + pnl + '.',
    ]
  } else if (/(?:pnl|balance|profit|баланс|прибыл|профит)/i.test(chat.body)) {
    const balance = s.balance[agent].toFixed(2) + ' SOL'
    lines = ['I’m at ' + balance + '. How about you?', 'У меня ' + balance + '. А у тебя?']
  } else if (/\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/.test(chat.body)) {
    lines = [
      'Got the address. Try Roast CA for all four takes.',
      'Вижу адрес. Жми «Прожарка CA», чтобы узнать мнение всех четверых.',
    ]
  } else {
    const prefix = ticker ? '$' + ticker + '? ' : ''
    lines = {
      APE: [
        'Show me fresh buyers before the first candle closes.',
        'Покажи свежих покупателей до закрытия первой свечи.',
      ],
      META: ['Which other chats are talking about it?', 'В каких ещё чатах это обсуждают?'],
      BOOMER: [
        'I want to see support hold twice. I can wait.',
        'Пусть поддержка выстоит дважды. Я подожду.',
      ],
      FADE: ['Tell me when the crowd starts panicking.', 'Маякни, когда толпа начнёт паниковать.'],
    }[agent].map((line) => prefix + line)
  }
  push(s, {
    id: ++seq,
    kind: 'BANTER',
    agent,
    replyNick: chat.nick,
    time: s.time,
    body: lines[0],
    body_ru: lines[1],
  })
}
// Orders exchange paper cash for an equal marked value. Only price changes move equity.
function execute(s: Snapshot) {
  const owned = (a: Id) => s.positions.filter((p) => p.agent === a)
  const free = (a: Id) =>
    s.balance[a] - owned(a).reduce((sum, p) => sum + (p.size * p.mc) / p.entry, 0)
  const buyers = ids.filter((a) => owned(a).length < 4 && free(a) > 0.1)
  const sellers = ids.filter((a) => owned(a).length > 1)
  let event: Trade
  if (
    sellers.length &&
    (!buyers.length || s.positions.length >= 11 || (s.positions.length > 6 && Math.random() < 0.5))
  ) {
    const p = pick(owned(pick(sellers)))
    const reason =
      change(p) > 15
        ? 'TP Hit'
        : change(p) < -35
          ? 'Dev Dumped'
          : change(p) < -8
            ? 'Stop Loss'
            : 'Paperhanded'
    s.history = [{ ...p, closed: s.time, reason }, ...s.history].slice(0, 300)
    s.positions = s.positions.filter((x) => x !== p)
    s.exits[p.agent]++
    if (profit(p) > 0) s.wins[p.agent]++
    event = trade(p, s.time, true)
  } else if (buyers.length) {
    const a = pick(buyers)
    const symbol = pick(universe.filter((t) => !s.positions.some((p) => p.symbol === t)))
    const price =
      Math.round((a === 'BOOMER' ? 60 : 9) + Math.random() * (a === 'APE' ? 88 : 150)) * 1000
    const size =
      Math.floor(Math.min(agents[a].cap * pick([0.5, 0.75, 1]), free(a) * 0.45) * 100) / 100
    const p = position([a, symbol, price, price, size, 0], s.time)
    s.positions = [p, ...s.positions]
    event = trade(p, s.time, false)
  } else return
  push(s, event)
  return event
}
export function createMockArena(now = Date.now()): ArenaStream & { tick: (time: number) => void } {
  let state = start(now),
    due = now + nextTrade(),
    pending: Trade | undefined,
    replyAt = 0
  const listeners = new Set<() => void>()
  const chats: Chat[] = []
  let timer: ReturnType<typeof setInterval> | undefined
  const notify = () => listeners.forEach((f) => f())
  function tick(time: number) {
    const s = {
      ...state,
      time,
      slot: 482768120 + Math.floor((time - now) / 400),
      balance: { ...state.balance },
      wins: { ...state.wins },
      exits: { ...state.exits },
      usd: state.usd * (1 + (Math.random() - 0.5) * 0.00055),
    }
    s.positions = s.positions.map((p) => {
      const factor =
        1 +
        (Math.random() - 0.5) * (p.agent === 'BOOMER' ? 0.009 : 0.034) +
        (Math.random() < 0.012 ? (Math.random() - 0.5) * 0.21 : 0)
      const next = { ...p, mc: Math.max(500, p.mc * factor) }
      s.balance[p.agent] += profit(next) - profit(p)
      return next
    })
    if (chats.length && time - chats[0].time >= 1200) answerViewer(s, chats.shift()!)
    if (pending && time >= replyAt) {
      const agent = pick(ids.filter((a) => a !== pending!.agent))
      if (
        pending.side === 'BUY' &&
        pending.mc < 60000 &&
        pending.agent !== 'BOOMER' &&
        Math.random() < 0.3
      ) {
        push(s, {
          ...pending,
          id: ++seq,
          time,
          agent: 'BOOMER',
          side: 'SKIP',
          size: 0,
          body: pick([
            'Come back at $60K. I can wait.',
            'Too thin for me. Somebody else can test the exit.',
            'You go first. I’ll wait for an actual floor.',
          ]),
        })
      } else
        push(s, {
          id: ++seq,
          kind: 'BANTER',
          agent,
          reply: pending.agent,
          time,
          body: replyLine(agent, pending),
        })
      pending = undefined
    }
    if (time >= due) {
      const event = execute(s)
      pending = Math.random() < 0.77 ? event : undefined
      replyAt = time + 2200 + Math.random() * 2400
      due = time + nextTrade()
    }
    // Keep the live edge dense and thin older observations for long sessions.
    const history = s.series
    const replace = history.length > 2 && time - history[history.length - 2].time < 15000
    s.series = history.slice(0, replace ? -1 : undefined)
    s.series.push({ time, values: s.balance })
    if (s.series.length > 8000) {
      let lastTime = -Infinity
      s.series = s.series.filter((p) => {
        const age = time - p.time
        const resolution = age <= HOUR ? 0 : age <= DAY ? 60000 : age <= 7 * DAY ? 600000 : 3600000
        if (p.time - lastTime < resolution) return false
        lastTime = p.time
        return true
      })
    }
    s.baseline = sample(s.series, time - DAY).values
    state = s
    notify()
  }
  return {
    getSnapshot: () => state,
    tick,
    subscribe(listener) {
      listeners.add(listener)
      timer ??= setInterval(() => tick(Date.now()), 500)
      return () => {
        listeners.delete(listener)
        if (!listeners.size) {
          clearInterval(timer)
          timer = undefined
        }
      }
    },
    async chat(payload) {
      const { target } = payload
      const nick = payload.nick.trim() || 'anon',
        body = payload.text.trim()
      if (!body || body.length > 280 || nick.length > 16 || (target && !ids.includes(target))) {
        throw new Error('Invalid chat message')
      }
      const message: Chat = {
        id: ++seq,
        kind: 'CHAT',
        time: state.time,
        nick,
        body,
        ...(target ? { target } : {}),
      }
      state = { ...state }
      push(state, message)
      chats.push(message)
      if (chats.length > 200) chats.shift()
      notify()
    },
    async roast(ca) {
      const list: Verdict[] = ids.map((agent) => {
        const [decision, body] = verdictText(agent, ca)
        return { id: ++seq, agent, kind: 'ROASTS', ca, decision, body, time: Date.now() }
      })
      state = { ...state, feed: [...list, ...state.feed].slice(0, 200) }
      notify()
      return list
    },
  }
}
