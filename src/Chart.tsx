import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { ChartNoAxesCombined, Maximize2, Minimize2 } from 'lucide-react'
import { agents } from './agents.ts'
import { ids, profit, change, type Snapshot, type Id, type Closed } from './types.ts'
import {
  DAY,
  HOUR,
  sample,
  equityPath,
  chartAnchors,
  visibleExits,
  balanceAt,
  type Reading,
} from './series.ts'
import { clock, signed, tone, mc, money } from './format.ts'
import { accent } from './Art.tsx'
import { copy, useLang } from './i18n.ts'
import { START_SOL, domain, extremes, winRate, windowPoints } from './telemetry.ts'
import { Flash } from './Flash.tsx'

import './chartV3.css'
import { percentChange } from './accounting.ts'
const frames = [HOUR, 6 * HOUR, DAY, 7 * DAY, Infinity]
type Props = {
  s: Snapshot
  focus: Id | null
  select: (id: Id | null) => void
  spotlight: Id | null
  setSpotlight: (id: Id | null) => void
  playerSeries: Reading[]
}
type SeriesId = Id | 'YOU'
const playerColor = '#d6fff1'
const lineColor = (id: SeriesId) => (id === 'YOU' ? playerColor : agents[id].color)
const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n))
function KPIs({ s, id }: { s: Snapshot; id: Id }) {
  const t = copy[useLang()]
  const net = s.balance[id] - START_SOL
  return (
    <div className="kpis" style={accent(id)} key={id}>
      <div title={t.fromStart}>
        {t.net}
        <b className={tone(net)}>
          <Flash value={net}>{signed(net)} SOL</Flash>
          <small>
            {net < 0 ? '−' : '+'}
            {money(Math.abs(net) * s.usd)}
          </small>
        </b>
      </div>
      <div>
        {t.wins}
        <b>
          {winRate(s, id)}
          <small>
            {s.wins[id]} / {s.exits[id] - s.wins[id]}
          </small>
        </b>
      </div>
      {extremes(s.history, id).map((trade, i) => (
        <div key={i} title={t.recentHistory}>
          {i ? t.worst : t.best}
          {trade ? (
            <b className={tone(profit(trade))}>
              {signed(profit(trade))} SOL <small>${trade.symbol}</small>
            </b>
          ) : (
            <b>—</b>
          )}
        </div>
      ))}
    </div>
  )
}

// Collapse simultaneous viewer trades into one mark, retaining the final balance.
function playerWindow(points: Reading[], start: number, end: number) {
  const window: Reading[] = []
  const first = balanceAt(points, start)
  if (first !== undefined) window.push({ time: start, balance: first })
  for (const p of points) {
    if (p.time < start || p.time > end) continue
    if (p.time === window.at(-1)?.time) window.pop()
    window.push(p)
  }
  return window
}

// A browser may have been closed for hours. Don't join distinct sessions as if
// a missing observation were a horizontal price or an interpolated fill.
function splitSessions(points: Reading[], x: (time: number) => number) {
  const sessions: Reading[][] = []
  points.forEach((p, i) => {
    const prev = points[i - 1]
    if (!prev || (p.time - prev.time > 90000 && x(p.time) - x(prev.time) > 2)) sessions.push([])
    sessions.at(-1)!.push(p)
  })
  return sessions
}

function geometry(
  s: Snapshot,
  focus: Id | null,
  frame: number,
  pct: boolean,
  w: number,
  h: number,
  playerSeries: Reading[],
  showYou: boolean,
) {
  const small = w < 610
  const series = windowPoints(s.series, s.time - frames[frame])
  const start = series[0].time,
    span = s.time - start || 1
  const visible = focus ? [focus] : [...ids]
  const leader = focus ?? visible.reduce((a, b) => (s.balance[b] > s.balance[a] ? b : a))
  const player = showYou && !focus ? playerWindow(playerSeries, start, s.time) : []
  const smooth = frames[frame] >= 7 * DAY
  const tracks: { id: SeriesId; readings: Reading[] }[] = visible.map((id) => ({
    id,
    readings: series.map((p) => ({ time: p.time, balance: p.values[id] })),
  }))
  if (player.length) tracks.push({ id: 'YOU', readings: player })
  const project = (id: SeriesId, v: number) => {
    const base = id === 'YOU' ? player[0].balance : series[0].values[id]
    return pct ? percentChange(v, base) : v
  }
  const { min, max, step, ticks } = domain(
    tracks.flatMap(({ id, readings }) => readings.map((p) => project(id, p.balance))),
    clamp(Math.floor(h / 37), 3, 9),
  )
  const precision = clamp(Math.ceil(-Math.log10(step)) + 1, 2, 5)
  const label = (v: number) => (pct ? signed(v, precision - 1) + '%' : v.toFixed(precision))
  const digits = Math.max(label(min).length, label(max).length)
  const left = Math.max(small ? 36 : 46, digits * 7 + 9),
    right = Math.max(left + 1, w - Math.max(small ? 54 : 72, digits * 7 + 22))
  const top = 13,
    bottom = Math.max(top + 1, h - 29)
  const x = (time: number) => left + ((time - start) / span) * (right - left)
  const y = (v: number) => top + ((max - v) / (max - min)) * (bottom - top)
  const playerSessions = splitSessions(player, x)
  const lines = tracks
    .map(({ id, readings }) => {
      const v = project(id, readings.at(-1)!.balance)
      const sessions = id === 'YOU' ? playerSessions : [readings]
      const segments = sessions.map((rows) => {
        const anchors = smooth ? chartAnchors(rows, right - left) : rows
        const points = anchors.map((p) => ({ time: x(p.time), balance: y(project(id, p.balance)) }))
        return { ...equityPath(points, smooth), points, rows }
      })
      const valueAt = (time: number) => {
        const segment = segments.find((g) => time >= g.rows[0].time && time <= g.rows.at(-1)!.time)
        return segment ? { py: segment.at(x(time)), value: balanceAt(segment.rows, time)! } : null
      }
      const path = segments.map((g) => g.path).join('')
      return { id, v, py: y(v), path, valueAt, points: segments[0].points }
    })
    .sort((a, b) => a.py - b.py)
  const gap = Math.min(22, (bottom - top) / Math.max(1, lines.length - 1))
  lines.forEach((l, i) => {
    if (i) l.py = Math.max(l.py, lines[i - 1].py + gap)
  })
  for (let i = lines.length - 1; i >= 0; i--)
    lines[i].py = Math.min(lines[i].py, lines[i + 1] ? lines[i + 1].py - gap : bottom)
  const primary = lines.find((l) => l.id === leader)!
  let peak = Infinity
  const peaks = focus
    ? primary.points
        .map((p) => {
          peak = Math.min(peak, p.balance)
          return 'L' + p.time.toFixed(2) + ',' + peak.toFixed(2)
        })
        .reverse()
        .join('')
    : null
  const markers = visibleExits(
    s.history.filter((p) => p.closed >= start && p.closed <= s.time),
    focus,
    x,
  ).map((p) => ({
    p,
    px: x(p.closed),
    py: lines.find((l) => l.id === p.agent)!.valueAt(p.closed)!.py,
  }))
  return {
    series,
    start,
    span,
    min,
    max,
    ticks,
    precision,
    label,
    left,
    right,
    top,
    bottom,
    x,
    y,
    lines,
    primary,
    peaks,
    markers,
    small,
    player,
  }
}

function TradeInfo({ p }: { p: Closed }) {
  const t = copy[useLang()]
  return (
    <>
      <div style={accent(p.agent)}>
        <strong>{p.agent}</strong>
        <b>${p.symbol}</b>
      </div>
      <div>
        {t.entryMc} → {t.exitMc}
        <span>
          {mc(p.entry)} → {mc(p.mc)}
        </span>
      </div>
      <div className={tone(profit(p))}>
        PnL{' '}
        <b>
          {signed(profit(p))} SOL / {signed(change(p), 1)}%
        </b>
      </div>
    </>
  )
}

export function Chart({ s, focus, select, spotlight, setSpotlight, playerSeries }: Props) {
  const lang = useLang(),
    t = copy[lang]
  const [frame, setFrame] = useState(2)
  const [showYou, setShowYou] = useState(false)
  const activeSpot = focus ? null : spotlight
  const [pct, setPct] = useState(false)
  const [full, setFull] = useState(false)
  const [exits, setExits] = useState(true)
  const box = useRef<HTMLDivElement>(null)
  const [size, resize] = useState({ width: 900, height: 260 })
  const [hover, setHover] = useState<{ time: number; py: number; trade?: number } | null>(null)
  useEffect(() => {
    const observer = new ResizeObserver(([e]) => {
      if (e.contentRect.width && e.contentRect.height) resize(e.contentRect)
    })
    observer.observe(box.current!)
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setFull(false)
        setHover(null)
      }
    }
    window.addEventListener('keydown', escape)
    return () => {
      observer.disconnect()
      window.removeEventListener('keydown', escape)
    }
  }, [])
  useEffect(() => setHover(null), [frame, pct, focus, exits, full, showYou])
  const { width: w, height: h } = size
  const g = useMemo(
    () => geometry(s, focus, frame, pct, w, h, playerSeries, showYou),
    [s, focus, frame, pct, w, h, playerSeries, showYou],
  )
  const {
    series,
    start,
    span,
    player,
    min,
    max,
    ticks,
    precision,
    label,
    left,
    right,
    top,
    bottom,
    x,
    y,
    lines,
    primary,
    peaks,
    markers,
    small,
  } = g
  const timeStep = span > DAY ? DAY : span < 600000 ? 1000 : 60000
  const numTicks = clamp(
    Math.floor((right - left) / (span > DAY || span < 600000 ? 110 : 85)),
    1,
    Math.max(1, Math.min(12, Math.floor(span / timeStep))),
  )
  const date = (time: number) =>
    new Date(time).toLocaleDateString(lang === 'ru' ? 'ru-RU' : 'en-GB', {
      month: 'short',
      day: 'numeric',
      timeZone: 'UTC',
    })
  const base = pct ? 0 : START_SOL
  const showBase = base >= min && base <= max
  const inspect = (e: PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect(),
      px = e.clientX - rect.left,
      py = e.clientY - rect.top
    let radius = e.pointerType === 'touch' ? 16 : 9
    let hit: (typeof markers)[number] | undefined
    if (exits)
      for (const marker of markers) {
        const distance = Math.hypot(px - marker.px, py - marker.py)
        if (distance < radius) {
          hit = marker
          radius = distance
        }
      }
    setHover(
      hit
        ? { time: hit.p.closed, py: hit.py, trade: hit.p.id }
        : {
            time: start + span * clamp((px - left) / (right - left), 0, 1),
            py: clamp(py, top, bottom),
          },
    )
  }
  const trade = markers.find((m) => m.p.id === hover?.trade)
  const hovered = hover ? sample(series, clamp(hover.time, start, s.time)) : null
  const cx = hovered ? x(hovered.time) : 0
  const cy = trade?.py ?? hover?.py
  const tipWidth = Math.min(w, trade ? 286 : 258)
  const shade = lines.find((l) => l.id === activeSpot) ?? primary
  const color = lineColor(shade.id)
  const viewerMark = hovered ? lines.find((l) => l.id === 'YOU')?.valueAt(hovered.time) : null
  const ranking: { id: SeriesId; value: number }[] = hovered
    ? ids.map((id) => ({ id, value: hovered.values[id] }))
    : []
  if (viewerMark) ranking.push({ id: 'YOU', value: viewerMark.value })
  ranking.sort((a, b) => b.value - a.value)
  return (
    <section className={'chart panel' + (full ? ' fullscreen' : '')}>
      <div className="chartBar">
        <h2>
          <ChartNoAxesCombined size={17} />
          {t.equityCurve}
        </h2>
        <div className="picks" role="group" aria-label={t.filter}>
          <button aria-pressed={!focus} onClick={() => select(null)}>
            {t.tabs.ALL}
          </button>
          {ids.map((id) => (
            <button
              key={id}
              style={accent(id)}
              aria-pressed={id === focus}
              onPointerEnter={(e) => {
                if (e.pointerType === 'mouse') setSpotlight(id)
              }}
              onPointerLeave={() => setSpotlight(null)}
              onFocus={(e) => {
                if (e.currentTarget.matches(':focus-visible')) setSpotlight(id)
              }}
              onBlur={() => setSpotlight(null)}
              onClick={() => select(id)}
            >
              <i />
              {id}
            </button>
          ))}
        </div>
        <button
          className="showYou"
          title={t.youHint}
          aria-label={t.showYou}
          aria-pressed={showYou && !focus}
          onClick={() => {
            if (focus) select(null)
            setShowYou(focus ? true : !showYou)
          }}
        >
          <i aria-hidden="true" />
          <span>{t.showYou}</span>
          <b>{t.you}</b>
        </button>
        <div className="frames">
          {frames.map((n, i) => (
            <button key={n} aria-pressed={frame === i} onClick={() => setFrame(i)}>
              {t.periods[i]}
            </button>
          ))}
        </div>
        <div className="units">
          {['SOL', '%'].map((u, i) => (
            <button key={u} aria-pressed={pct === !!i} onClick={() => setPct(!!i)}>
              {u}
            </button>
          ))}
        </div>
        <button
          className="icon exitToggle"
          title={t.marker}
          aria-label={t.marker}
          aria-pressed={exits}
          onClick={() => setExits(!exits)}
        >
          <i />
          <i />
        </button>
        <button
          className="icon expand"
          aria-label={full ? t.collapse : t.expand}
          title={full ? t.collapse : t.expand}
          onClick={() => setFull(!full)}
        >
          {full ? <Minimize2 /> : <Maximize2 />}
        </button>
      </div>
      {focus && <KPIs s={s} id={focus} />}
      <div
        ref={box}
        className="plot"
        role="group"
        tabIndex={0}
        aria-label={t.inspect}
        onPointerMove={inspect}
        onPointerDown={inspect}
        onPointerLeave={(e) => {
          if (e.pointerType === 'mouse') setHover(null)
        }}
        onBlur={() => setHover(null)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            e.preventDefault()
            setHover({
              time: clamp(
                (hover?.time ?? s.time) + (span / 100) * (e.key === 'ArrowLeft' ? -1 : 1),
                start,
                s.time,
              ),
              py: (top + bottom) / 2,
            })
          }
        }}
      >
        <svg width="100%" height="100%" className="curve" aria-hidden="true">
          <defs>
            <linearGradient id="equityFill" x2="0" y2="1">
              <stop stopColor={color} stopOpacity={focus ? 0.26 : 0.16} />
              <stop offset="1" stopColor={color} stopOpacity="0" />
            </linearGradient>
          </defs>
          {ticks.map((n) => {
            const py = y(n)
            if (showBase && Math.abs(py - y(base)) < 16) return null
            return (
              <g key={n}>
                <line x1={left} x2={right} y1={py} y2={py} stroke="#ffffff12" />
                <text x={left - 8} y={py + 4} textAnchor="end">
                  {n.toFixed(precision)}
                  {pct ? '%' : ''}
                </text>
              </g>
            )
          })}
          {Array.from({ length: numTicks + 1 }, (_, i) => {
            const time = start + (span * i) / numTicks,
              px = x(time)
            return (
              <g key={i}>
                <path
                  d={'M' + px + ' ' + top + 'V' + bottom}
                  stroke="#ffffff10"
                  strokeDasharray="3 4"
                />
                <text x={px} y={h - 8} textAnchor={i === 0 ? 'start' : 'middle'}>
                  {i === numTicks
                    ? t.now
                    : span > DAY
                      ? date(time)
                      : span < 600000
                        ? clock(time)
                        : clock(time).slice(0, 5)}
                </text>
              </g>
            )
          })}
          <path d={shade.path + 'V' + bottom + 'H' + left + 'Z'} fill="url(#equityFill)" />
          {peaks && (
            <path className="drawdown" d={primary.path + peaks + 'Z'} fill="#ff4966" opacity=".13">
              <title>{t.underwater}</title>
            </path>
          )}
          {showBase && (
            <g>
              <title>{pct ? t.periodBase : t.base + ' · 10.00 SOL'}</title>
              <path
                d={'M' + left + ' ' + y(base) + 'H' + right}
                stroke={player.length && x(player[0].time) > left + 1 ? '#c1cbd730' : '#c1cbd785'}
                strokeDasharray="5 5"
              />
              <text x={left - 8} y={y(base) + 4} textAnchor="end" style={{ fill: '#d2d8e3' }}>
                {pct ? '0%' : '10.00'}
              </text>
            </g>
          )}
          {player.length > 0 && x(player[0].time) > left + 1 && showBase && (
            <path
              className="viewerBaseline"
              d={'M' + left + ' ' + y(base) + 'H' + x(player[0].time)}
              fill="none"
              stroke={playerColor}
              strokeWidth="1.5"
              strokeDasharray="6 5"
              opacity=".82"
            >
              <title>
                {t.you} · {t.youStart}
              </title>
            </path>
          )}
          {lines.map(({ id, v, py, path }) => {
            const c = lineColor(id),
              end = y(v)
            return (
              <g
                key={id}
                className="line"
                data-agent={id}
                opacity={activeSpot && activeSpot !== id ? 0.2 : 1}
              >
                <path
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  stroke={c}
                  strokeWidth={id === activeSpot ? 2.4 : focus ? 2.15 : 1.85}
                  strokeDasharray={id === 'YOU' ? '6 5' : undefined}
                  d={path}
                  fill="none"
                />
                <path
                  stroke={c}
                  opacity=".65"
                  fill="none"
                  d={'M' + right + ' ' + end + 'L' + (right + 11) + ' ' + py}
                />
                <circle cx={right} cy={end} r="6" fill={c} opacity=".20" className="glow" />
                <circle cx={right} cy={end} r="3" fill={c} />
                <g transform={'translate(' + (right + 10) + ' ' + py + ')'}>
                  <rect y="-9" rx="3" width={w - right - 11} height="18" fill={c} />
                  <text
                    x={(w - right - 11) / 2}
                    y="4"
                    textAnchor="middle"
                    style={{ fill: '#080b10', fontWeight: 800 }}
                  >
                    {label(v)}
                  </text>
                </g>
              </g>
            )
          })}
          {exits &&
            markers.map(({ p, px, py }) => (
              <circle
                className="marker"
                opacity={activeSpot && activeSpot !== p.agent ? 0.2 : 1}
                key={p.id}
                cx={px}
                cy={py}
                r={p.id === trade?.p.id ? 5 : 3.5}
                fill={profit(p) >= 0 ? '#00e58f' : '#ff405f'}
                stroke="#080b10"
                strokeWidth="1.35"
              />
            ))}
          {hovered && cy !== undefined && (
            <g pointerEvents="none">
              <path
                stroke="#b8c4d5ab"
                strokeDasharray="3 4"
                d={'M' + cx + ' ' + top + 'V' + bottom + 'M' + left + ' ' + cy + 'H' + right}
              />
              {!trade &&
                lines.map(({ id, valueAt }) => {
                  const mark = valueAt(hovered.time)
                  return (
                    mark && (
                      <circle
                        key={id}
                        cx={cx}
                        cy={mark.py}
                        r="4"
                        fill={lineColor(id)}
                        stroke="#060709"
                      />
                    )
                  )
                })}
            </g>
          )}
        </svg>
        {hovered && (
          <div
            className="tip"
            style={{
              width: tipWidth,
              left: clamp(cx + (cx > w / 2 ? -tipWidth - 14 : 14), 0, w - tipWidth),
              top: small && (cy ?? 0) < h / 2 ? 'auto' : 6,
              bottom: small && (cy ?? 0) < h / 2 ? 18 : 'auto',
            }}
          >
            <time>
              {date(hovered.time)} · {clock(hovered.time)} UTC
            </time>
            {trade ? (
              <TradeInfo p={trade.p} />
            ) : (
              <>
                <div className="tipHeading">
                  <span>{t.agent}</span>
                  <span>SOL</span>
                  <span>{t.delta}</span>
                </div>
                {ranking.map(({ id, value }, i) => {
                  const delta = value - START_SOL
                  return (
                    <div className="tipRow" key={id} style={id === 'YOU' ? undefined : accent(id)}>
                      <strong>
                        {i + 1} {id === 'YOU' ? t.you : id}
                      </strong>
                      <span>{value.toFixed(3)}</span>
                      <b className={tone(delta)}>{signed(delta, 3)}</b>
                    </div>
                  )
                })}
              </>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
