import { useSyncExternalStore } from 'react'
import { ids, type ArenaStream, type Snapshot, type Verdict } from './types.ts'

type Checkpoint = { seq: number; snapshot: Snapshot }
type Update = Omit<Snapshot, 'simulated' | 'series' | 'history' | 'feed' | 'archivedSeasons'> & {
  type: 'update'
  seq: number
  historyAdded: Snapshot['history']
  feedAdded: Snapshot['feed']
}
type Frame = Update | { type: 'resync' }
const root = new URL('/api/v1/arena/', import.meta.env.VITE_ARENA_ORIGIN || location.origin)
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export class ArenaRequestError extends Error {
  readonly status: number
  constructor(path: string, status: number) {
    super('Arena ' + path + ' HTTP ' + status)
    this.status = status
  }
}

async function request(path: string, init?: RequestInit) {
  const response = await fetch(new URL(path, root), {
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
    ...init,
  })
  if (!response.ok) throw new ArenaRequestError(path, response.status)
  return response
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)).json()
}

function ready(s: Snapshot) {
  return (
    s.simulated === false &&
    s.feed.length > 0 &&
    s.series.length >= 2 &&
    s.series.at(-1)?.time === s.time &&
    ids.every(
      (a) =>
        s.exits[a] >= 0 &&
        s.baseline[a] > 0 &&
        s.balance[a] > 0 &&
        s.series.at(-1)?.values[a] === s.balance[a],
    )
  )
}
async function checkpoint(): Promise<Checkpoint> {
  const data = await json<Checkpoint>('snapshot')
  if (!Number.isSafeInteger(data.seq) || !ready(data.snapshot))
    throw Error('Arena snapshot not ready')
  return data
}

function prepend<T extends { id: number }>(added: T[], existing: T[], max: number) {
  if (!added.length) return existing
  const seen = new Set<number>()
  return [...added, ...existing]
    .filter((row) => {
      if (seen.has(row.id)) return false
      seen.add(row.id)
      return true
    })
    .slice(0, max)
}
function apply(s: Snapshot, frame: Update): Snapshot {
  const { type, seq, historyAdded, feedAdded, ...current } = frame
  const prior = s.series.at(-2)!
  const replace = s.series.length > 2 && frame.time - prior.time < 15000
  let series = s.series.slice(0, replace ? -1 : undefined)
  series.push({ time: frame.time, values: frame.balance })
  if (series.length > 8000) {
    let last = -Infinity
    series = series.filter((p) => {
      const age = frame.time - p.time
      const interval =
        age < 3600000 ? 0 : age < 86400000 ? 60000 : age < 604800000 ? 600000 : 3600000
      if (p.time - last < interval) return false
      last = p.time
      return true
    })
  }
  return {
    ...current,
    simulated: false,
    archivedSeasons: s.archivedSeasons,
    series,
    history: prepend(historyAdded, s.history, 300),
    feed: prepend(feedAdded, s.feed, 200),
  }
}

function live(initial: Checkpoint): ArenaStream {
  let { seq, snapshot } = initial
  const listeners = new Set<() => void>()
  const publish = (next: Checkpoint) => {
    seq = next.seq
    snapshot = next.snapshot
    listeners.forEach((fn) => fn())
  }
  let generation = 0
  let stop = () => {}
  let delay = 500

  function start() {
    const run = ++generation
    const url = new URL('stream', root)
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    url.searchParams.set('after', String(seq))
    const socket = new WebSocket(url)
    let timeout = window.setTimeout(() => socket.close(), 15000)
    stop = () => {
      clearTimeout(timeout)
      socket.close()
    }
    socket.onmessage = ({ data }) => {
      if (run !== generation || socket.readyState !== WebSocket.OPEN) return
      try {
        const f: Frame = JSON.parse(data)
        if (f.type !== 'update' || !Number.isSafeInteger(f.seq)) return socket.close()
        if (f.seq <= seq) return
        if (f.seq !== seq + 1 || f.time <= snapshot.time) return socket.close()
        const next = apply(snapshot, f)
        if (!ready(next)) return socket.close()
        clearTimeout(timeout)
        timeout = window.setTimeout(() => socket.close(), 15000)
        delay = 500
        publish({ seq: f.seq, snapshot: next })
      } catch {
        socket.close()
      }
    }
    socket.onclose = async () => {
      clearTimeout(timeout)
      while (run === generation) {
        await wait(delay)
        if (run !== generation) return
        delay = Math.min(15000, delay * 2)
        try {
          const fresh = await checkpoint()
          if (run !== generation) return
          if (fresh.seq < seq) continue
          publish(fresh)
          if (run === generation) start()
          return
        } catch (error) {
          console.warn('Arena reconnect failed', error)
        }
      }
    }
  }

  return {
    getSnapshot: () => snapshot,
    subscribe(listener) {
      listeners.add(listener)
      if (listeners.size === 1) start()
      return () => {
        listeners.delete(listener)
        if (!listeners.size) {
          generation++
          stop()
        }
      }
    },
    async chat({ text, nick, target }) {
      // The socket delivers the authoritative CHAT once, even if it beats the HTTP response.
      await request('chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, target: target ?? null, nick }),
      })
    },
    async roast(ca) {
      const list = await json<Verdict[]>('roast', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ca }),
      })
      if (
        !Array.isArray(list) ||
        list.length !== 4 ||
        list.some((v, i) => v.kind !== 'ROASTS' || v.agent !== ids[i] || v.ca !== ca)
      )
        throw Error('Expected four ordered verdicts for the requested address')
      return list
    },
  }
}

async function bootstrap() {
  let delay = 500
  for (;;) {
    try {
      return await checkpoint()
    } catch (error) {
      console.warn('Waiting for an arena snapshot', error)
      await wait(delay)
      delay = Math.min(15000, delay * 2)
    }
  }
}

// Mounted consumers keep the synchronous ArenaStream interface.
export let stream: ArenaStream
let connecting: Promise<void> | undefined
export function connectArena() {
  return (connecting ??= bootstrap().then((initial) => {
    stream = live(initial)
  }))
}
export const useArenaStream = () => useSyncExternalStore(stream.subscribe, stream.getSnapshot)
