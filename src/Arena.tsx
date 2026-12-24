import { useState, useMemo } from 'react'
import {
  ArrowUpRight,
  ArrowDownRight,
  ExternalLink,
  Copy,
  Check,
  ChartNoAxesColumnIncreasing,
  Trophy,
  SlidersHorizontal,
  Smile,
  Scan,
  Annoyed,
  Frown,
  ListFilter,
} from 'lucide-react'
import { agents, mood } from './agents.ts'
import { ids, change, profit, type Id, type Snapshot, type Closed, type Position } from './types.ts'
import { money, tone, signed, mc, duration, clock } from './format.ts'
import { accent, Avatar, AgentBadge, Coin } from './Art.tsx'
import { Chart } from './Chart.tsx'
import { copy, translateReason, useLang } from './i18n.ts'
import { DAY } from './series.ts'
import { windowPoints, drawdowns, winRate } from './telemetry.ts'
import { percentChange } from './accounting.ts'
import { Flash } from './Flash.tsx'
import type { Point } from './types.ts'

import { PlayerBar, usePlayer, BetControls, CopyTrade, SellButton } from './Player.tsx'
import { rank, STAKE, type Holding } from './paper.ts'
import { DeployAgentModal, LeaguePanel, useLeague } from './League.tsx'

function Spark({ points, id }: { points: Point[]; id: Id }) {
  const t = copy[useLang()]
  const values = points.map((p) => p.values[id])
  const low = Math.min(...values),
    high = Math.max(...values)
  const y = (v: number) => (high === low ? 21 : 37 - ((v - low) / (high - low)) * 32)
  const start = points[0].time,
    span = points.at(-1)!.time - start || 1
  const line = points
    .map((p, i) => (((p.time - start) / span) * 211).toFixed(2) + ',' + y(values[i]).toFixed(2))
    .join(' ')
  const end = y(values.at(-1)!)
  return (
    <svg
      viewBox="0 0 216 42"
      className="spark"
      preserveAspectRatio="none"
      role="img"
      aria-label={id + ' · ' + t.spark}
    >
      <defs>
        <linearGradient id={'spark-' + id} x2="0" y2="1">
          <stop stopColor="currentColor" stopOpacity=".26" />
          <stop offset="1" stopColor="currentColor" stopOpacity=".01" />
        </linearGradient>
      </defs>
      <polygon points={'0,42 ' + line + ' 211,42'} fill={'url(#spark-' + id + ')'} />
      <path
        d={'M0 ' + y(values[0]) + 'H214'}
        stroke="currentColor"
        strokeDasharray="3 4"
        opacity=".4"
      />
      <polyline
        points={line}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.45"
        vectorEffect="non-scaling-stroke"
        strokeLinejoin="round"
      />
      <circle cx="211" cy={end} r="5" fill="currentColor" className="sparkPulse" />
      <circle cx="211" cy={end} r="2.6" fill="currentColor" />
    </svg>
  )
}
type Props = { s: Snapshot; focus: Id | null; select: (a: Id | null) => void }
function Standings({
  s,
  focus,
  select,
  setSpotlight,
}: Props & { setSpotlight: (id: Id | null) => void }) {
  const { account } = usePlayer()
  const playerRank = rank(account, s)
  const t = copy[useLang()]
  const day = useMemo(() => windowPoints(s.series, s.time - DAY), [s.series, s.time])
  return (
    <section className="standings" aria-label={t.leaderboard}>
      {[...ids]
        .sort((a, b) => s.balance[b] - s.balance[a])
        .map((id, i) => {
          const place = i + 1 + (playerRank <= i + 1 ? 1 : 0)
          const bal = s.balance[id],
            pnl = bal - s.baseline[id],
            daily = percentChange(bal, s.baseline[id]) / 100
          const last = s.history.find((p) => p.agent === id)
          const status = mood(id, daily, last && s.time - last.closed < 10000 ? profit(last) : 0)
          const MoodIcon = { EUPHORIC: Smile, HUNTING: Scan, BORED: Annoyed, TILTED: Frown }[status]
          const Arrow = pnl >= 0 ? ArrowUpRight : ArrowDownRight
          return (
            <button
              key={id}
              style={accent(id)}
              className="standing panel"
              data-leader={place === 1}
              onPointerEnter={(e) => {
                if (e.pointerType !== 'touch') setSpotlight(id)
              }}
              onPointerLeave={() => setSpotlight(null)}
              onFocus={(e) => {
                if (e.currentTarget.matches(':focus-visible')) setSpotlight(id)
              }}
              onBlur={() => setSpotlight(null)}
              aria-pressed={id === focus}
              onClick={() => select(id === focus ? null : id)}
            >
              <div className="identity">
                <Avatar id={id} size={44} />
                <div>
                  <h3>{id}</h3>
                  <span title={t.strategies[id]}>{t.strategies[id]}</span>
                </div>
                <div className="standingPlace">
                  <b className="rank">
                    {place === 1 && <Trophy size={13} />}#{place}
                  </b>
                  {!!s.accounting?.rebuys[id] && (
                    <small className="rekt" title={t.liquidations}>
                      {s.accounting.rebuys[id]}× REKT
                    </small>
                  )}
                </div>
              </div>
              <div className="balance">
                <strong>
                  <Flash value={bal}>{bal.toFixed(2)}</Flash>
                </strong>{' '}
                SOL <span>{money(bal * s.usd)}</span>
              </div>
              <div className={'pnl ' + tone(pnl)}>
                <Arrow size={15} strokeWidth={2.6} />
                <b>
                  <Flash value={daily}>{signed(daily * 100, 2)}%</Flash>
                </b>
                <span>
                  <Flash value={pnl}>{signed(pnl)} SOL</Flash>
                </span>
                <small>{t.periods[2]}</small>
              </div>
              <Spark points={day} id={id} />
              <div className="stats">
                <div>
                  {t.winRate}
                  <b>{winRate(s, id)}</b>
                </div>
                <div>
                  {t.open}
                  <b>{s.positions.filter((p) => p.agent === id).length}</b>
                </div>
                <div title={t.drawdown}>
                  {t.dd}
                  <b>{drawdowns(day, id).max.toFixed(1)}%</b>
                </div>
                <span className="mood" title={t.moods[status]} aria-label={t.moods[status]}>
                  <MoodIcon size={12} />
                  <span>{t.moods[status]}</span>
                </span>
              </div>
            </button>
          )
        })}
    </section>
  )
}
function Token({ p }: { p: Position }) {
  const t = copy[useLang()]
  const [copyState, setCopyState] = useState<{ mint: string; ok: boolean }>()
  const mint = p.mint
  const address = mint && encodeURIComponent(mint)
  const dex = address
    ? 'https://dexscreener.com/solana/' + address
    : 'https://dexscreener.com/search?q=' + encodeURIComponent(p.symbol)
  const copied = copyState?.mint === mint && copyState?.ok
  return (
    <div className="tokenLinks">
      <a className="token" href={dex} target="_blank" rel="noopener noreferrer" title="DexScreener">
        <Coin symbol={p.symbol} />
        <span title={p.symbol}>${p.symbol}</span>
        <ChartNoAxesColumnIncreasing size={12} />
      </a>
      {mint && (
        <>
          <a className="tokenAction" href={'https://pump.fun/coin/' + address}
            target="_blank" rel="noopener noreferrer" aria-label="Pump.fun" title="Pump.fun">
            <ExternalLink size={12} />
          </a>
          <button type="button" className="tokenAction" aria-label={copied ? t.caCopied : t.copyCa}
            title={copyState?.mint === mint && !copyState?.ok ? t.copyCaError : copied ? t.caCopied : mint}
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(mint)
                setCopyState({ mint, ok: true })
              } catch {
                setCopyState({ mint, ok: false })
              }
            }}>
            {copied ? <Check size={12} /> : <Copy size={12} />}
          </button>
        </>
      )}
    </div>
  )
}
function Terminal({
  s,
  focus,
  select,
  tab,
  setTab,
  league,
  openDeploy,
  openEdit,
}: Props & {
  tab: number
  setTab: (i: number) => void
  league: ReturnType<typeof useLeague>
  openDeploy: () => void
  openEdit: () => void
}) {
  const lang = useLang()
  const t = copy[lang]
  const { account } = usePlayer()
  const mine = tab === 3
  const isLeague = tab === 4
  const rows: (Position | Closed | Holding)[] = mine
    ? account.positions
    : (tab === 1 ? s.history : s.positions).filter((p) => !focus || p.agent === focus)
  const open = s.positions.filter((p) => !focus || p.agent === focus).length
  return (
    <section className="terminal panel">
      <div className="tableHead">
        <div className="tabStrip">
          {[0, 3, 1, 2, 4].map((i) => (
            <button key={i} aria-pressed={i === tab} onClick={() => setTab(i)}>
              <span className="longTab">
                {i === 4
                  ? t.league.tabLong
                  : [t.openPositions, t.tradeHistory, t.agentRules, t.myPositions][i]}
              </span>
              <span className="shortTab">
                {i === 4 ? t.league.tabShort : i === 3 ? t.myShort : t.shortTabs[i]}
              </span>
              {i === 0 && <b>{open}</b>}
              {i === 3 && <b>{account.positions.length}</b>}
              {i === 4 && <b>{league.totalAgents}</b>}
            </button>
          ))}
        </div>
        {!mine && !isLeague && (
          <label className="filter">
            <ListFilter size={14} />
            <select
              aria-label={t.filter}
              value={focus ?? ''}
              onChange={(e) => select((e.target.value as Id) || null)}
            >
              <option value="">{t.allAgents}</option>
              {ids.map((id) => (
                <option key={id}>{id}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div className="tableScroll" key={tab}>
        {isLeague ? (
          <LeaguePanel
            entries={league.entries}
            totalAgents={league.totalAgents}
            season={league.season}
            owner={league.owner}
            detail={league.detail}
            loading={league.loading}
            error={league.error}
            onRefresh={league.refresh}
            onOpenDeploy={openDeploy}
            onOpenEdit={openEdit}
          />
        ) : tab === 2 ? (
          <div className="rules">
            {ids
              .filter((id) => !focus || focus === id)
              .map((id) => (
                <article key={id} style={accent(id)}>
                  <Avatar id={id} />
                  <div>
                    <h3>
                      {id} <span>{t.strategies[id]}</span>
                    </h3>
                    <p>{t.rules[id]}</p>
                    <small>
                      <SlidersHorizontal size={13} />
                      {t.riskCap} <b>{agents[id].cap.toFixed(2)} SOL</b> {t.perTrade}
                    </small>
                  </div>
                </article>
              ))}
          </div>
        ) : (
          <table className={mine ? 'personalTable' : tab === 0 ? 'agentTable' : 'historyTable'}>
            <thead>
              <tr>
                {[
                  t.agent,
                  t.token,
                  t.entryMc,
                  tab === 1 ? t.exitMc : t.currentMc,
                  t.sizeSol,
                  tab === 1 ? t.realizedPnl : 'PnL',
                  tab === 1 ? t.exitReason : t.holdTime,
                  ...(mine ? [t.sell] : tab === 0 ? [t.copyLabel, t.bet] : []),
                ].map((label) => (
                  <th key={label} title={label === t.bet ? t.betHint : undefined}>
                    {label}
                    {label === t.bet && (
                      <small>
                        {' '}
                        · {STAKE} {t.points}
                      </small>
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className="newRow">
                  <td>
                    <AgentBadge id={p.agent} />
                  </td>
                  <td>
                    <Token p={p} />
                  </td>
                  <td data-label={t.entryMc}>{mc(p.entry)}</td>
                  <td data-label={tab === 1 ? t.exitMc : t.currentMc}>
                    {mc(p.mc)}
                    {'live' in p && !p.live && (
                      <small className="stale" title={t.lastHint}>
                        {t.lastQuote}
                      </small>
                    )}
                  </td>
                  <td data-label={t.sizeSol}>{p.size.toFixed(2)}</td>
                  <td className={tone(profit(p))}>
                    {signed(profit(p))} SOL <span>({signed(change(p), 1)}%)</span>
                  </td>
                  <td data-label={tab === 1 ? t.exitReason : t.holdTime}>
                    {'reason' in p ? (
                      <span className="exit" title={clock(p.closed) + ' UTC'}>
                        {translateReason(p.reason, lang)}
                      </span>
                    ) : (
                      duration(s.time - p.opened)
                        .replace('h', t.clockUnits[0])
                        .replace('m', t.clockUnits[1])
                        .replace('s', t.clockUnits[2])
                    )}
                  </td>
                  {tab === 0 && (
                    <>
                      <td className="tradeAction">
                        <CopyTrade position={p} />
                      </td>
                      <td className="betAction">
                        <BetControls p={p} />
                      </td>
                    </>
                  )}
                  {'live' in p && (
                    <td className="tradeAction">
                      <SellButton p={p} />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {!rows.length && tab !== 2 && !isLeague && (
          <p className="empty">
            {mine ? (
              <>
                {t.playerEmpty}
                <button className="findTrade" onClick={() => setTab(0)}>
                  {t.openPositions} →
                </button>
              </>
            ) : tab ? (
              t.noClosed
            ) : (
              t.noOpen
            )}
          </p>
        )}
      </div>
    </section>
  )
}
export function Arena({ s, openChart }: { s: Snapshot; openChart: () => void }) {
  const [focus, select] = useState<Id | null>(null)
  const [spotlight, setSpotlight] = useState<Id | null>(null)
  const [tab, setTab] = useState(0)
  const [deployOpen, setDeployOpen] = useState(false)
  const [deployMode, setDeployMode] = useState<'create' | 'edit'>('create')
  const { account } = usePlayer()
  const league = useLeague(tab === 4)
  const openDeploy = () => {
    setDeployMode('create')
    setDeployOpen(true)
  }
  const openEdit = () => {
    setDeployMode(league.owner && league.detail ? 'edit' : 'create')
    setDeployOpen(true)
  }
  const props = { s, focus, select }
  return (
    <main>
      <Standings
        {...props}
        setSpotlight={setSpotlight}
        select={(id) => {
          select(id)
          if (id && matchMedia('(max-width:980px)').matches) openChart()
        }}
      />
      <PlayerBar
        hasAgent={Boolean(league.owner && league.detail)}
        onDeployAgent={() => (league.owner && league.detail ? openEdit() : openDeploy())}
        showPositions={() => {
          setTab(3)
          if (matchMedia('(max-width:760px)').matches)
            requestAnimationFrame(() =>
              document.querySelector('.tableHead')?.scrollIntoView({ block: 'start' }),
            )
        }}
      />
      <Chart
        {...props}
        spotlight={spotlight}
        setSpotlight={setSpotlight}
        playerSeries={account.series}
      />
      <Terminal
        {...props}
        tab={tab}
        setTab={setTab}
        league={league}
        openDeploy={openDeploy}
        openEdit={openEdit}
      />
      <DeployAgentModal
        open={deployOpen}
        mode={deployMode}
        owner={league.owner}
        initial={league.detail?.agent ?? null}
        onClose={() => setDeployOpen(false)}
        onSaved={(nextOwner) => {
          league.setOwner(nextOwner)
          setTab(4)
          setTimeout(() => league.refresh(), 200)
        }}
      />
    </main>
  )
}
