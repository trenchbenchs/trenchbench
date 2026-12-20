import { lowerBound, sample } from './series.ts'
import { profit, type Closed, type Id, type Point, type Snapshot } from './types.ts'

export const START_SOL = 10

// Interpolate only the window boundary. Preserve peaks, exits and the moving endpoint.
export function windowPoints(series: Point[], from: number) {
  if (from <= series[0].time) return series
  const i = lowerBound(series, from)
  return series[i].time === from ? series.slice(i) : [sample(series, from), ...series.slice(i)]
}

export function drawdowns(points: Point[], id: Id) {
  let peak = points[0].values[id],
    max = 0
  const peaks = points.map((p) => {
    const value = p.values[id]
    peak = Math.max(peak, value)
    if (peak > 0) max = Math.max(max, 1 - value / peak)
    return peak
  })
  return { peaks, max: max * 100 }
}

export const winRate = (s: Snapshot, id: Id) =>
  s.exits[id] ? ((s.wins[id] / s.exits[id]) * 100).toFixed(1) + '%' : '—'

export function extremes(history: Closed[], id: Id) {
  const sorted = history.filter((row) => row.agent === id).sort((a, b) => profit(b) - profit(a))
  return [sorted[0], sorted.at(-1)]
}

export function domain(values: number[], intervals: number) {
  const low = Math.min(...values),
    high = Math.max(...values)
  const padding = Math.max((high - low) * 0.075, 0.0001, high === low ? 0.01 : 0)
  const raw = (high - low + padding * 2) / intervals
  const factor = 10 ** Math.floor(Math.log10(raw))
  const step = factor * ([1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((n) => n >= raw / factor) ?? 10)
  const min = low - padding,
    max = high + padding
  const ticks: number[] = []
  for (let i = Math.ceil(min / step); i <= Math.floor(max / step); i++) ticks.push(i * step)
  return { min, max, ticks, step }
}
