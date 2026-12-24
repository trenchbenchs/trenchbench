import {
  createContext,
  useContext,
  useLayoutEffect,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import {
  Check,
  ChevronDown,
  Copy,
  RotateCcw,
  Share2,
  Target,
  TrendingUp,
  TrendingDown,
  X,
  Zap,
} from 'lucide-react'
import { copy, useLang } from './i18n.ts'
import { mc, money, signed, tone } from './format.ts'
import { type Position, type Snapshot, type Trade, profit } from './types.ts'
import {
  buySource,
  copyPosition,
  equity,
  placeBet,
  positionKey,
  rank,
  refresh,
  resetPaper,
  restoreAccount,
  sellPosition,
  STAKE,
  PAYOUT,
  COPY_SIZE,
  type Account,
  type PickSide,
  type Result,
  type Holding,
} from './paper.ts'
import { START_SOL } from './telemetry.ts'
import { Flash } from './Flash.tsx'
import { AgentBadge } from './Art.tsx'
import { downloadRank } from './rankImage.ts'

type Notice =
  | Result
  | { type: 'bought' | 'sold' | 'resetDone' | 'shareFail'; detail?: string; negative?: boolean }
type Model = { snapshot: Snapshot; account: Account; notices: Notice[] }
type Actions = {
  buy: (key: string) => void
  sell: (id: number) => void
  bet: (key: string, side: PickSide) => void
  reset: () => void
  shareFailed: () => void
}
const Context = createContext<(Model & Actions) | null>(null)
export function usePlayer() {
  const ctx = useContext(Context)
  if (!ctx) throw new Error('PlayerProvider missing')
  return ctx
}

function initial(s: Snapshot, key: string): Model {
  let raw = null
  try {
    raw = localStorage.getItem(key)
  } catch {}
  const { account, results } = refresh(restoreAccount(raw, s.time), s)
  return { account, notices: results, snapshot: s }
}

export function PlayerProvider({ s, children }: { s: Snapshot; children: ReactNode }) {
  const storageKey = 'trenchbench_player_v3_' + (s.simulated ? 'demo' : 'live')
  const [model, update] = useState(() => initial(s, storageKey))
  const [storageFailed, setStorageFailed] = useState(false)
  const t = copy[useLang()]
  if (model.snapshot !== s) {
    const { account, results } = refresh(model.account, s)
    update({
      account,
      snapshot: s,
      notices: results.length ? [...results, ...model.notices] : model.notices,
    })
  }
  const { account, notices } = model
  const lastWrite = useRef(0)
  const lastAccount = useRef(account)
  // Save actions and settlements synchronously. Coalesce price ticks, and flush on page hide.
  useLayoutEffect(() => {
    function save() {
      try {
        localStorage.setItem(storageKey, JSON.stringify(account))
        lastWrite.current = Date.now()
      } catch {
        setStorageFailed(true)
      }
    }
    const prev = lastAccount.current
    if (
      prev.points !== account.points ||
      prev.bets.length !== account.bets.length ||
      prev.cash !== account.cash ||
      prev.positions.length !== account.positions.length ||
      prev.nextId !== account.nextId ||
      account.series.length === 1 ||
      Date.now() - lastWrite.current >= 4000
    )
      save()
    lastAccount.current = account
    window.addEventListener('pagehide', save)
    return () => window.removeEventListener('pagehide', save)
  }, [storageKey, account])

  const notice = notices[0]
  useEffect(() => {
    if (!notice) return
    const timeout = setTimeout(
      () => update((prev) => ({ ...prev, notices: prev.notices.slice(1) })),
      3100,
    )
    return () => clearTimeout(timeout)
  }, [notice])

  const actions: Actions = {
    buy: (key) =>
      update((prev) => {
        const account = copyPosition(prev.account, prev.snapshot, key)
        if (account === prev.account) return prev
        const p = account.positions[0]
        return {
          ...prev,
          account,
          notices: [
            ...prev.notices.filter((n) => 'outcome' in n),
            { type: 'bought', detail: '$' + p.symbol + ' · 1 SOL @ ' + mc(p.entry) },
          ],
        }
      }),
    sell: (id) =>
      update((prev) => {
        const p = prev.account.positions.find((p) => p.id === id)
        if (!p) return prev
        const account = sellPosition(prev.account, id, prev.snapshot.time)
        return {
          ...prev,
          account,
          notices: [
            ...prev.notices.filter((n) => 'outcome' in n),
            {
              type: 'sold',
              detail: '$' + p.symbol + ' · ' + signed(profit(p), 3) + ' SOL',
              negative: profit(p) < 0,
            },
          ],
        }
      }),
    bet: (key, side) =>
      update((prev) => ({ ...prev, account: placeBet(prev.account, prev.snapshot, key, side) })),
    reset: () =>
      update((prev) => ({
        ...prev,
        account: resetPaper(prev.account, prev.snapshot.time),
        notices: [{ type: 'resetDone' }],
      })),
    shareFailed: () =>
      update((prev) => ({ ...prev, notices: [{ type: 'shareFail', negative: true }] })),
  }
  const text =
    notice &&
    ('outcome' in notice
      ? (notice.won ? '+' + PAYOUT + ' ' + t.points : t.pickLost) +
        ' · ' +
        notice.agent +
        ' $' +
        notice.symbol +
        ' ' +
        (notice.outcome === 'PUMP' ? t.pumped : t.rugged)
      : [t[notice.type], notice.detail].filter(Boolean).join(' · '))
  const negative = notice && ('won' in notice ? !notice.won : notice.negative)
  return (
    <Context.Provider value={{ ...model, ...actions }}>
      {children}
      <div role="status" className="notices">
        {storageFailed && <span className="down">{t.localOnly}</span>}
        {notice && <span className={negative ? 'down' : 'up'}>{text}</span>}
      </div>
    </Context.Provider>
  )
}

export function CopyTrade({
  position,
  trade,
}: { position: Position; trade?: never } | { trade: Trade; position?: never }) {
  const { snapshot, account, buy } = usePlayer()
  const t = copy[useLang()]
  const p = position ?? buySource(snapshot, trade!)
  const quoted = p && p.mc > 0
  const reason = !quoted ? t.noQuote : account.cash < COPY_SIZE ? t.insufficient : ''
  return (
    <button
      type="button"
      className="copyTrade"
      disabled={!!reason}
      title={reason || t.copyAt + ' · ' + mc(p!.mc)}
      onClick={() => p && buy(positionKey(p, snapshot.simulated))}
    >
      <Copy size={12} />
      {quoted ? t.copyTrade : t.noQuote}
    </button>
  )
}

export function BetControls({ p }: { p: Position }) {
  const { account, snapshot, bet } = usePlayer()
  const key = positionKey(p, snapshot.simulated)
  const choice = account.bets.find((b) => b.key === key)
  const t = copy[useLang()]
  return (
    <div className="betControls" aria-label={t.betHint} role="group">
      {!choice && (
        <small className="mobileStake">
          {STAKE} {t.points}
        </small>
      )}
      {choice ? (
        <span
          className={'betLocked ' + (choice.side === 'PUMP' ? 'up' : 'down')}
          title={t.pickPlaced}
        >
          <Check size={13} />
          {choice.side === 'PUMP' ? t.pump : t.rug} · {STAKE}
        </span>
      ) : (
        (['PUMP', 'RUG'] as const).map((side) => {
          const pump = side === 'PUMP'
          const Icon = pump ? TrendingUp : TrendingDown
          return (
            <button
              className={pump ? 'up' : 'down'}
              key={side}
              title={account.points < STAKE ? t.noPoints : t.betHint}
              disabled={account.points < STAKE}
              onClick={() => bet(key, side)}
            >
              <Icon size={13} />
              {pump ? t.pump : t.rug}
            </button>
          )
        })
      )}
    </div>
  )
}

export function SellButton({ p }: { p: Holding }) {
  const { sell } = usePlayer()
  const t = copy[useLang()]
  return (
    <button className="sellTrade" title={p.live ? t.sell : t.lastHint} onClick={() => sell(p.id)}>
      {t.sell}
    </button>
  )
}

export function Points() {
  const { account } = usePlayer()
  const lang = useLang(),
    t = copy[lang]
  const popup = useRef<HTMLDialogElement>(null)
  return (
    <>
      <button className="points" title={t.betHint} onClick={() => popup.current?.showModal()}>
        <Target size={14} />
        <Flash value={account.points}>
          {account.points.toLocaleString(lang === 'ru' ? 'ru-RU' : 'en-US')} {t.points}
        </Flash>
        <ChevronDown size={12} />
      </button>
      <dialog
        className="playerDialog"
        ref={popup}
        aria-labelledby="pointsTitle"
        onClick={(e) => {
          if (e.target === popup.current) popup.current.close()
        }}
      >
        <section>
          <h2 id="pointsTitle">
            <Target size={17} />
            {t.pointsInfo}
            <button aria-label={t.cancel} onClick={() => popup.current?.close()}>
              <X size={18} />
            </button>
          </h2>
          <b>{t.betHint}</b>
          <p>{t.betRules}</p>
          <h3>
            {t.betSlip} · {account.bets.length}
          </h3>
          {account.bets.map((b) => (
            <div className="betRow" key={b.key}>
              <AgentBadge id={b.agent} />
              <span>${b.symbol}</span>
              <strong className={b.side === 'PUMP' ? 'up' : 'down'}>
                {b.side === 'PUMP' ? t.pump : t.rug}
              </strong>
              {STAKE} {t.points}
            </div>
          ))}
          {!account.bets.length && <p>{t.noPick}</p>}
          <small>{t.shillPoints}</small>
        </section>
      </dialog>
    </>
  )
}

export function PlayerBar({
  showPositions,
  onDeployAgent,
  hasAgent,
}: {
  showPositions: () => void
  onDeployAgent?: () => void
  hasAgent?: boolean
}) {
  const { account, snapshot: s, reset, shareFailed } = usePlayer()
  const lang = useLang(),
    t = copy[lang]
  const balance = equity(account)
  const pct = (balance / START_SOL - 1) * 100
  const modal = useRef<HTMLDialogElement>(null)
  const place = rank(account, s)
  return (
    <section className="playerBar" aria-label={t.resultTitle}>
      <strong className="me">
        <svg width="23" height="23" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M8 3H16V5H18V12H16V15H8V12H6V5H8ZM8 16H16V17H20V19H22V22H2V19H4V17H8Z" />
          <path fill="#061613" d="M7 8H17V11H14V10H10V11H7Z" />
        </svg>
        {t.you}
        <b title={t.rank}>
          #{place}
          <small>/5</small>
        </b>
      </strong>
      <div className="myEquity" title={t.playerBalance}>
        <strong>
          <Flash value={balance}>{balance.toFixed(2)}</Flash> SOL
        </strong>
        <span>{money(balance * s.usd)}</span>
        <b className={pct === 0 ? '' : tone(pct)}>{signed(pct)}%</b>
      </div>
      <span className="spendable">
        {t.cash} <b>{account.cash.toFixed(2)} SOL</b>
      </span>
      <button className="myOpen" title={t.openPlayer} onClick={showPositions}>
        {t.open} <b>{account.positions.length}</b>
      </button>
      <div className="playerActions">
        {onDeployAgent && (
          <button className="deployBtn" onClick={onDeployAgent}>
            <Zap size={12} />
            <span>{hasAgent ? t.league.editAgent : t.league.deployBtn}</span>
          </button>
        )}
        <button
          className="shareRank"
          title={t.shareResultHint}
          aria-label={t.shareResult}
          onClick={() => downloadRank(account, s, lang).catch(shareFailed)}
        >
          <Share2 size={13} />
          <span>{t.shareResult}</span>
        </button>
        <button
          className="resetPlayer"
          aria-label={t.reset}
          title={t.reset}
          onClick={() => modal.current?.showModal()}
        >
          <RotateCcw size={14} />
          <span>{t.reset}</span>
        </button>
      </div>
      <dialog
        className="playerDialog"
        ref={modal}
        aria-labelledby="resetTitle"
        onClick={(e) => {
          if (e.target === modal.current) modal.current.close()
        }}
      >
        <section>
          <h2 id="resetTitle">{t.resetTitle}</h2>
          <p>{t.resetBody}</p>
          <div className="dialogActions">
            <button autoFocus onClick={() => modal.current?.close()}>
              {t.cancel}
            </button>
            <button
              className="primary"
              onClick={() => {
                reset()
                modal.current?.close()
              }}
            >
              {t.reset}
            </button>
          </div>
        </section>
      </dialog>
    </section>
  )
}
