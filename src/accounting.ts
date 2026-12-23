import { START_SOL } from './telemetry.ts'
import { ids, type Id, type Snapshot, type Values } from './types.ts'

const valuesOf = (value: (id: Id) => number) =>
  Object.fromEntries(ids.map((id) => [id, value(id)])) as Values

// The stream and SQLite keep funded equity. Only presentation deducts external rebuys.
export function netArena(s: Snapshot): Snapshot {
  const accounting = s.accounting
  if (!accounting || ids.every((id) => !accounting.rebuys[id])) return s

  const times = Object.fromEntries(ids.map((id) => [id, [] as number[]])) as Record<Id, number[]>
  for (const { agent, time } of accounting.rebuyLog) times[agent].push(time)
  for (const id of ids) times[id].sort((a, b) => a - b)
  const legacy = valuesOf((id) => Math.max(0, accounting.rebuys[id] - times[id].length))
  const net = (raw: number, rebuys: number) => Number((raw - START_SOL * rebuys).toFixed(4))
  const previous = valuesOf((id) => times[id].filter((time) => time <= accounting.baselineTime).length)
  const index = valuesOf(() => 0)

  return {
    ...s,
    balance: valuesOf((id) => net(s.balance[id], accounting.rebuys[id])),
    baseline: valuesOf((id) => net(s.baseline[id], legacy[id] + previous[id])),
    series: s.series.map(({ time, values }) => ({
      time,
      values: valuesOf((id) => {
        while (index[id] < times[id].length && times[id][index[id]] <= time) index[id]++
        const count = time === s.time ? accounting.rebuys[id] : legacy[id] + index[id]
        return net(values[id], count)
      }),
    })),
  }
}

// A loss must still move the percentage down once net equity has crossed zero.
export function percentChange(value: number, base: number) {
  return ((value - base) / (Math.abs(base) || START_SOL)) * 100
}

export function remainingSeason(end: number, now: number) {
  const minutes = Math.max(0, Math.ceil((end - now) / 60_000))
  return { days: Math.floor(minutes / 1440), hours: Math.floor(minutes / 60) % 24, minutes: minutes % 60 }
}
