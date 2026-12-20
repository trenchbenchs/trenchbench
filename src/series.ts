import { ids, profit, type Closed, type Id, type Point, type Values } from './types.ts'
export const HOUR = 3600000
export const DAY = 24 * HOUR
export const mapAgents = (f: (agent: Id) => number): Values =>
  Object.fromEntries(ids.map((a) => [a, f(a)])) as Values
export const initial: Values = { APE: 14.28, META: 12.64, BOOMER: 10.86, FADE: 8.52 }
const pivots = {
  APE: [
    10, 10.45, 10.19, 10.86, 11.02, 10.64, 11.17, 11.46, 12.42, 12.09, 12.31, 11.57, 11.93, 12.62,
    13.21, 12.97, 13.64, 13.18, 13.43, 12.9, 13.25, 14.01, 13.82, 14.51, 14.28,
  ],
  META: [
    10, 9.87, 10.63, 10.25, 10.77, 10.57, 10.76, 10.33, 10.65, 11.32, 11.15, 11.54, 11.02, 11.45,
    11.28, 11.87, 12.19, 11.76, 11.61, 12.23, 12.01, 12.33, 12.05, 12.47, 12.64,
  ],
  BOOMER: [
    10, 10.04, 9.89, 10.15, 10.03, 10.28, 10.13, 10.48, 10.28, 10.12, 10.34, 10.38, 10.65, 10.43,
    10.6, 10.34, 10.55, 10.38, 10.76, 10.61, 10.96, 10.62, 10.85, 10.73, 10.86,
  ],
  FADE: [
    10, 9.72, 10.15, 9.8, 9.56, 9.99, 9.47, 9.02, 9.19, 9.48, 9.24, 9.54, 9.19, 8.64, 9.04, 9.12,
    8.91, 9.19, 8.67, 8.79, 8.35, 8.59, 8.08, 8.29, 8.52,
  ],
}
// Brownian bridges between hourly anchors, with finer resolution near the live edge.
export function seedSeries(now: number): Point[] {
  let seed = 873
  const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296 - 0.5
  const result: Point[] = []
  let last = mapAgents(() => 10)
  for (let hour = -336; hour < 0; hour++) {
    const target = mapAgents((a) =>
      hour < -25
        ? Math.max(7, Math.min(13, last[a] * 0.94 + 0.6 + random() * 0.8))
        : pivots[a][hour + 25],
    )
    const n = hour < -24 ? 2 : hour === -1 ? 180 : 24
    for (let i = 0; i < n; i++) {
      result.push({ time: now + HOUR * (hour + i / n), values: last })
      last = mapAgents((a) =>
        i === n - 1
          ? target[a]
          : last[a] +
            (target[a] - last[a]) / (n - i) +
            (random() * (a === 'BOOMER' ? 0.55 : a === 'APE' ? 1.56 : 1.04)) / Math.sqrt(n),
      )
    }
  }
  result.push({ time: now, values: initial })
  return result
}
export function lowerBound(points: { time: number }[], time: number) {
  let l = 0,
    r = points.length - 1
  while (l < r) {
    const mid = (l + r) >>> 1
    if (points[mid].time < time) l = mid + 1
    else r = mid
  }
  return l
}
export function sample(series: Point[], time: number): Point {
  const i = lowerBound(series, time),
    b = series[i],
    a = series[i - 1]
  if (!a || b.time === time) return b
  return {
    time,
    values: mapAgents(
      (id) => a.values[id] + ((b.values[id] - a.values[id]) * (time - a.time)) / (b.time - a.time),
    ),
  }
}

export type Reading = { time: number; balance: number }

/** Interpolate only inside the recorded interval. Missing history isn't a zero balance. */
export function balanceAt(points: Reading[], time: number) {
  if (!points.length || time < points[0].time || time > points[points.length - 1].time)
    return undefined
  const i = lowerBound(points, time),
    b = points[i],
    a = points[i - 1]
  if (!a || time === b.time) return b.balance
  return a.balance + ((b.balance - a.balance) * (time - a.time)) / (b.time - a.time)
}

/** Re-bin by elapsed time, not array index: older snapshots have much coarser cadence. */
export function chartAnchors(readings: Reading[], width: number) {
  const count = Math.max(85, Math.min(110, Math.round(width / 9)))
  if (readings.length <= count) return readings
  const first = readings[0],
    last = readings[readings.length - 1]
  const step = (last.time - first.time) / (count - 1)
  return Array.from({ length: count }, (_, i) => {
    if (!i) return first
    if (i === count - 1) return last
    const time = first.time + i * step
    // A small triangular filter limits aliasing without shifting timestamps or the live edge.
    const balance =
      (balanceAt(readings, time - step / 2)! +
        2 * balanceAt(readings, time)! +
        balanceAt(readings, time + step / 2)!) /
      4
    return { time, balance }
  })
}

/** Monotone cubic Hermite interpolation in display coordinates.
 * Adjacent secants of different signs imply zero slope at that knot.
 * The harmonic mean limits both control points to the local vertical range.
 */
export function equityPath(points: Reading[], smooth: boolean) {
  const slopes = smooth
    ? points.slice(1).map((b, i) => {
        const a = points[i]
        return (b.balance - a.balance) / (b.time - a.time)
      })
    : []
  const tangent = (i: number) => {
    if (!i) return slopes[0]
    if (i === slopes.length) return slopes[i - 1]
    const before = slopes[i - 1],
      after = slopes[i]
    return before * after > 0 ? (2 * before * after) / (before + after) : 0
  }
  const pos = (x: number, y: number) => x.toFixed(2) + ',' + y.toFixed(2)
  const controls: [number, number][] = []
  const path = points
    .map(({ time: x, balance: y }, i) => {
      if (!i) return 'M' + pos(x, y)
      if (!smooth) return 'L' + pos(x, y)
      const a = points[i - 1],
        dx = (x - a.time) / 3
      const y1 = a.balance + dx * tangent(i - 1),
        y2 = y - dx * tangent(i)
      controls.push([y1, y2])
      return 'C' + pos(a.time + dx, y1) + ' ' + pos(x - dx, y2) + ' ' + pos(x, y)
    })
    .join('')
  // The Bézier x controls lie at exact thirds, so x(t) is linear.
  // Evaluating the same polynomial keeps markers and crosshairs pinned to the curve.
  const at = (x: number) => {
    const i = lowerBound(points, x),
      b = points[i],
      a = points[i - 1]
    if (!a || x >= b.time) return b.balance
    const t = (x - a.time) / (b.time - a.time),
      q = 1 - t
    if (!smooth) return q * a.balance + t * b.balance
    const [y1, y2] = controls[i - 1]
    return q * q * q * a.balance + 3 * q * q * t * y1 + 3 * q * t * t * y2 + t * t * t * b.balance
  }
  return { path, at }
}

export function visibleExits(eligible: Closed[], focus: Id | null, x: (time: number) => number) {
  if (focus) return eligible.filter((p) => p.agent === focus)
  const chosen: Closed[] = []
  const ranked = [...eligible].sort((a, b) => Math.abs(profit(b)) - Math.abs(profit(a)))
  for (const p of ranked) {
    if (chosen.every((q) => Math.abs(x(q.closed) - x(p.closed)) >= 28)) chosen.push(p)
    if (chosen.length === 10) break
  }
  return chosen
}
