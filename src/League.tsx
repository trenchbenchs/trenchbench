import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { ExternalLink, Pencil, RefreshCw, Share2, X, Zap } from 'lucide-react'
import { copy, useLang } from './i18n.ts'
import { mc, signed, tone } from './format.ts'

export type Archetype = 'sniper' | 'narrative' | 'value' | 'fade'

export type LeagueEntry = {
  id: string
  rank: number
  name: string
  handle: string
  archetype: Archetype | string
  netSol: number
  pnlPct: number
  wins: number
  exits: number
  winRate: number
  rebuys: number
  openCount: number
  isCore: boolean
  badge: string
  mcMin?: number
  mcMax?: number
  tpPct?: number
  slPct?: number
  maxOpen?: number
  sizeSol?: number
  persona?: string
  season?: number
}

export type LeaguePosition = {
  id: number
  mint: string
  symbol: string
  entryMc: number
  mc: number
  peakMc: number
  sizeSol: number
  openedAt: number
  pnlPct: number
}

export type LeagueHistory = {
  id: number
  symbol: string
  entryMc: number
  exitMc: number
  sizeSol: number
  pnlSol: number
  reason: string
  closedAt: number
}

export type LeagueAgentDetail = {
  agent: LeagueEntry
  positions: LeaguePosition[]
  history: LeagueHistory[]
  rank: number
  totalAgents: number
  beatingCore: number
}

type StoredOwner = { id: string; token: string }
const OWNER_KEY = 'trenchbench_my_agent_v1'
const API_ORIGIN = import.meta.env.VITE_ARENA_ORIGIN || location.origin

export const PRESETS: Record<
  Archetype,
  { mcMin: number; mcMax: number; tpPct: number; slPct: number; maxOpen: number; sizeSol: number }
> = {
  sniper: { mcMin: 8_000, mcMax: 220_000, tpPct: 45, slPct: 22, maxOpen: 4, sizeSol: 2.0 },
  narrative: { mcMin: 18_000, mcMax: 1_200_000, tpPct: 38, slPct: 18, maxOpen: 4, sizeSol: 2.2 },
  value: { mcMin: 25_000, mcMax: 500_000, tpPct: 28, slPct: 14, maxOpen: 3, sizeSol: 2.5 },
  fade: { mcMin: 12_000, mcMax: 380_000, tpPct: 36, slPct: 18, maxOpen: 4, sizeSol: 2.0 },
}

export function loadOwner(): StoredOwner | null {
  try {
    const raw = localStorage.getItem(OWNER_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as StoredOwner
    if (parsed && typeof parsed.id === 'string' && typeof parsed.token === 'string') return parsed
  } catch {}
  return null
}

function saveOwner(owner: StoredOwner) {
  try {
    localStorage.setItem(OWNER_KEY, JSON.stringify(owner))
  } catch {}
}

export function agentCardUrl(agentId: string): string {
  return new URL(`/api/v1/cards/agent/${encodeURIComponent(agentId)}.png`, API_ORIGIN).toString()
}

export function roastCardUrl(ca: string): string {
  return new URL(`/api/v1/cards/roast/${encodeURIComponent(ca)}.png`, API_ORIGIN).toString()
}

async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(new URL(path, API_ORIGIN), {
    cache: 'no-store',
    signal: AbortSignal.timeout(12_000),
    ...init,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(typeof data?.error === 'string' ? data.error : `HTTP ${res.status}`)
  }
  return data as T
}

export function useLeague(active: boolean) {
  const [owner, setOwnerState] = useState<StoredOwner | null>(() => loadOwner())
  const [entries, setEntries] = useState<LeagueEntry[]>([])
  const [totalAgents, setTotalAgents] = useState<number>(4)
  const [season, setSeason] = useState<number>(1)
  const [detail, setDetail] = useState<LeagueAgentDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const lb = await apiJson<{ season: number; totalAgents: number; entries: LeagueEntry[] }>(
        '/api/v1/league/leaderboard?limit=50',
      )
      setEntries(lb.entries || [])
      setTotalAgents(lb.totalAgents || lb.entries.length || 4)
      setSeason(lb.season || 1)
      if (owner?.id) {
        try {
          const det = await apiJson<LeagueAgentDetail>(
            `/api/v1/league/agents/${encodeURIComponent(owner.id)}`,
          )
          setDetail(det)
        } catch {
          setDetail(null)
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load league')
    } finally {
      setLoading(false)
    }
  }, [owner?.id])

  useEffect(() => {
    refresh()
    if (!active) return
    const id = window.setInterval(refresh, 12_000)
    return () => clearInterval(id)
  }, [active, refresh])

  const setOwner = useCallback((next: StoredOwner) => {
    saveOwner(next)
    setOwnerState(next)
  }, [])

  return { owner, setOwner, entries, totalAgents, season, detail, loading, error, refresh }
}

export function LeaguePanel({
  entries,
  totalAgents,
  season,
  owner,
  detail,
  loading,
  error,
  onRefresh,
  onOpenDeploy,
  onOpenEdit,
}: {
  entries: LeagueEntry[]
  totalAgents: number
  season: number
  owner: StoredOwner | null
  detail: LeagueAgentDetail | null
  loading: boolean
  error: string
  onRefresh: () => void
  onOpenDeploy: () => void
  onOpenEdit: () => void
}) {
  const t = copy[useLang()].league
  const [onlyMine, setOnlyMine] = useState(false)
  const visible = onlyMine && owner ? entries.filter((e) => e.id === owner.id) : entries

  const shareText = detail
    ? `My AI agent ${detail.agent.name} is #${detail.rank}/${detail.totalAgents} on @trenchbenchai (${signed(detail.agent.netSol - 10)} SOL net, beating ${detail.beatingCore}/4 core AI)! Deploy yours: https://trenchbench.xyz`
    : ''
  const shareUrl = detail
    ? `https://x.com/intent/tweet?text=${encodeURIComponent(shareText)}`
    : ''

  return (
    <div className="leagueWrap">
      <div className="leagueTopBar">
        <div className="leagueFilters">
          <button aria-pressed={!onlyMine} onClick={() => setOnlyMine(false)}>
            {t.filterAll} ({totalAgents})
          </button>
          <button
            aria-pressed={onlyMine}
            disabled={!owner}
            onClick={() => setOnlyMine(true)}
          >
            {t.filterMine}
          </button>
          <button onClick={onRefresh} title={t.refresh}>
            <RefreshCw size={12} />
          </button>
        </div>
        <div className="leagueFilters">
          <span className="leagueStatus">
            S{season} · {loading ? t.syncing : `${totalAgents} ${t.agentsLabel}`}
          </span>
          <button className="deployBtn" onClick={owner && detail ? onOpenEdit : onOpenDeploy}>
            {owner && detail ? <Pencil size={12} /> : <Zap size={12} />}
            <span>{owner && detail ? t.editAgent : t.deployBtn}</span>
          </button>
        </div>
      </div>

      {error && <p className="leagueError">{error}</p>}

      {detail && (
        <section className="myAgentCard">
          <div className="myAgentHead">
            <div>
              <h4>
                {detail.agent.name}
                <span className="leagueTag mine">{t.youBadge}</span>
                <span className="leagueBadge" data-badge={detail.agent.badge}>
                  {detail.agent.badge}
                </span>
              </h4>
              <small>
                {detail.agent.handle ? `@${detail.agent.handle} · ` : ''}
                {String(detail.agent.archetype).toUpperCase()} · {t.beatingCore}{' '}
                {detail.beatingCore}/4 Core AI
              </small>
            </div>
            <div className="myAgentActions">
              <a
                href={agentCardUrl(detail.agent.id)}
                target="_blank"
                rel="noopener noreferrer"
              >
                <ExternalLink size={12} />
                {t.viewCard}
              </a>
              <a
                className="shareXBtn"
                href={shareUrl}
                target="_blank"
                rel="noopener noreferrer"
              >
                <Share2 size={12} />
                {t.shareOnX}
              </a>
              <button onClick={onOpenEdit}>
                <Pencil size={12} />
                {t.editAgent}
              </button>
            </div>
          </div>

          <div className="myAgentStats">
            <div>
              <span>{t.rank}</span>
              <b>
                #{detail.rank} / {detail.totalAgents}
              </b>
            </div>
            <div>
              <span>{t.netPnl}</span>
              <b className={tone(detail.agent.netSol - 10)}>
                {signed(detail.agent.netSol - 10)} SOL ({signed(detail.agent.pnlPct, 1)}%)
              </b>
            </div>
            <div>
              <span>{t.winRate}</span>
              <b>
                {detail.agent.exits > 0 ? `${detail.agent.winRate.toFixed(0)}%` : '—'} (
                {detail.agent.exits})
              </b>
            </div>
            <div>
              <span>{t.tpSl}</span>
              <b>
                +{Math.round(detail.agent.tpPct ?? 0)}% / -{Math.round(detail.agent.slPct ?? 0)}%
              </b>
            </div>
          </div>

          <div className="myAgentSub">
            <div className="myAgentBox">
              <h5>
                {t.openPositions} ({detail.positions.length})
              </h5>
              {detail.positions.length === 0 ? (
                <small className="leagueStatus">{t.noOpen}</small>
              ) : (
                <div className="myAgentList">
                  {detail.positions.slice(0, 6).map((p) => (
                    <div className="myAgentListRow" key={p.id}>
                      <span>
                        ${p.symbol} · {mc(p.entryMc)} → {mc(p.mc)}
                      </span>
                      <b className={tone(p.pnlPct)}>{signed(p.pnlPct, 1)}%</b>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="myAgentBox">
              <h5>
                {t.recentTrades} ({detail.history.length})
              </h5>
              {detail.history.length === 0 ? (
                <small className="leagueStatus">{t.noHistory}</small>
              ) : (
                <div className="myAgentList">
                  {detail.history.slice(0, 6).map((h) => (
                    <div className="myAgentListRow" key={h.id}>
                      <span>
                        ${h.symbol} · {h.reason}
                      </span>
                      <b className={tone(h.pnlSol)}>{signed(h.pnlSol, 3)} SOL</b>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      <table className="leagueTable">
        <thead>
          <tr>
            <th>#</th>
            <th>{t.colAgent}</th>
            <th>{t.colStyle}</th>
            <th>{t.colNet}</th>
            <th>{t.winRate}</th>
            <th>{t.colTrades}</th>
            <th>{t.colBadge}</th>
          </tr>
        </thead>
        <tbody>
          {visible.map((row) => {
            const isMine = owner?.id === row.id
            const netDelta = row.netSol - 10
            return (
              <tr
                key={row.id}
                className={`${isMine ? 'isMine' : ''} ${row.isCore ? 'isCore' : ''}`}
              >
                <td>#{row.rank}</td>
                <td>
                  <strong>{row.name}</strong>
                  {row.isCore && <span className="leagueTag core">CORE AI</span>}
                  {isMine && <span className="leagueTag mine">{t.youBadge}</span>}
                  {!row.isCore && row.handle && (
                    <small style={{ color: 'var(--muted)', marginLeft: 6 }}>@{row.handle}</small>
                  )}
                </td>
                <td>{String(row.archetype).toUpperCase()}</td>
                <td className={tone(netDelta)}>
                  {signed(netDelta)} SOL <span>({signed(row.pnlPct, 1)}%)</span>
                </td>
                <td>{row.exits > 0 ? `${row.winRate.toFixed(0)}%` : '—'}</td>
                <td>
                  {row.exits}
                  {row.openCount > 0 ? ` (${row.openCount} open)` : ''}
                </td>
                <td>
                  <span className="leagueBadge" data-badge={row.badge}>
                    {row.badge}
                  </span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export function DeployAgentModal({
  open,
  mode,
  owner,
  initial,
  onClose,
  onSaved,
}: {
  open: boolean
  mode: 'create' | 'edit'
  owner: StoredOwner | null
  initial: LeagueEntry | null
  onClose: () => void
  onSaved: (owner: StoredOwner) => void
}) {
  const t = copy[useLang()].league
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [name, setName] = useState('')
  const [handle, setHandle] = useState('')
  const [archetype, setArchetype] = useState<Archetype>('sniper')
  const [mcMin, setMcMin] = useState(PRESETS.sniper.mcMin)
  const [mcMax, setMcMax] = useState(PRESETS.sniper.mcMax)
  const [tpPct, setTpPct] = useState(PRESETS.sniper.tpPct)
  const [slPct, setSlPct] = useState(PRESETS.sniper.slPct)
  const [maxOpen, setMaxOpen] = useState(PRESETS.sniper.maxOpen)
  const [sizeSol, setSizeSol] = useState(PRESETS.sniper.sizeSol)
  const [persona, setPersona] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [newToken, setNewToken] = useState('')

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open) {
      setError('')
      setNewToken('')
      if (mode === 'edit' && initial) {
        const arch = (['sniper', 'narrative', 'value', 'fade'].includes(String(initial.archetype))
          ? initial.archetype
          : 'sniper') as Archetype
        setName(initial.name || '')
        setHandle(initial.handle || '')
        setArchetype(arch)
        setMcMin(initial.mcMin ?? PRESETS[arch].mcMin)
        setMcMax(initial.mcMax ?? PRESETS[arch].mcMax)
        setTpPct(initial.tpPct ?? PRESETS[arch].tpPct)
        setSlPct(initial.slPct ?? PRESETS[arch].slPct)
        setMaxOpen(initial.maxOpen ?? PRESETS[arch].maxOpen)
        setSizeSol(initial.sizeSol ?? PRESETS[arch].sizeSol)
        setPersona(initial.persona || '')
      } else {
        setName('')
        setHandle('')
        setArchetype('sniper')
        setMcMin(PRESETS.sniper.mcMin)
        setMcMax(PRESETS.sniper.mcMax)
        setTpPct(PRESETS.sniper.tpPct)
        setSlPct(PRESETS.sniper.slPct)
        setMaxOpen(PRESETS.sniper.maxOpen)
        setSizeSol(PRESETS.sniper.sizeSol)
        setPersona('')
      }
      if (!dlg.open) dlg.showModal()
    } else if (dlg.open) {
      dlg.close()
    }
  }, [open, mode, initial])

  const applyPreset = (next: Archetype) => {
    setArchetype(next)
    const p = PRESETS[next]
    setMcMin(p.mcMin)
    setMcMax(p.mcMax)
    setTpPct(p.tpPct)
    setSlPct(p.slPct)
    setMaxOpen(p.maxOpen)
    setSizeSol(p.sizeSol)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const payload = {
        name: name.trim(),
        handle: handle.trim().replace(/^@/, ''),
        archetype,
        mcMin,
        mcMax,
        tpPct,
        slPct,
        maxOpen,
        sizeSol,
        persona: persona.trim(),
      }
      if (mode === 'edit' && owner) {
        await apiJson(`/api/v1/league/agents/${encodeURIComponent(owner.id)}`, {
          method: 'PATCH',
          headers: {
            'Content-Type': 'application/json',
            'X-Agent-Token': owner.token,
          },
          body: JSON.stringify(payload),
        })
        onSaved(owner)
        onClose()
      } else {
        const res = await apiJson<{ agent: LeagueEntry; ownerToken: string }>(
          '/api/v1/league/agents',
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          },
        )
        setNewToken(res.ownerToken)
        onSaved({ id: res.agent.id, token: res.ownerToken })
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed')
    } finally {
      setSaving(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="leagueDialog"
      onCancel={onClose}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
    >
      <form className="leagueForm" onSubmit={submit}>
        <div className="leagueFormHead">
          <h2>
            <Zap size={16} />
            {mode === 'edit' ? t.editModalTitle : t.modalTitle}
          </h2>
          <button type="button" aria-label={t.close} onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="leagueFieldRow">
          <label className="leagueField">
            {t.fieldName}
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="SolSniper99"
              minLength={2}
              maxLength={16}
              required
            />
          </label>
          <label className="leagueField">
            {t.fieldHandle}
            <input
              value={handle}
              onChange={(e) => setHandle(e.target.value)}
              placeholder="@yourhandle"
              maxLength={17}
            />
          </label>
        </div>

        <div className="leagueField">
          <span>{t.fieldStyle}</span>
          <div className="archetypeGrid">
            {(['sniper', 'narrative', 'value', 'fade'] as Archetype[]).map((key) => (
              <button
                type="button"
                key={key}
                className="archetypeBtn"
                aria-pressed={archetype === key}
                onClick={() => applyPreset(key)}
              >
                {t.styles[key]}
              </button>
            ))}
          </div>
        </div>

        <div className="leagueFieldRow">
          <label className="leagueField">
            <span className="sliderRow">
              <span>{t.fieldMcMin}</span>
              <b>{mc(mcMin)}</b>
            </span>
            <input
              type="range"
              min={3_000}
              max={200_000}
              step={1_000}
              value={mcMin}
              onChange={(e) => {
                const v = Number(e.target.value)
                setMcMin(v)
                if (mcMax < v * 1.2) setMcMax(Math.round(v * 1.5))
              }}
            />
          </label>
          <label className="leagueField">
            <span className="sliderRow">
              <span>{t.fieldMcMax}</span>
              <b>{mc(mcMax)}</b>
            </span>
            <input
              type="range"
              min={20_000}
              max={2_000_000}
              step={10_000}
              value={mcMax}
              onChange={(e) => setMcMax(Math.max(Number(e.target.value), Math.round(mcMin * 1.2)))}
            />
          </label>
        </div>

        <div className="leagueFieldRow">
          <label className="leagueField">
            <span className="sliderRow">
              <span>{t.fieldTp}</span>
              <b>+{tpPct}%</b>
            </span>
            <input
              type="range"
              min={10}
              max={200}
              step={2}
              value={tpPct}
              onChange={(e) => setTpPct(Number(e.target.value))}
            />
          </label>
          <label className="leagueField">
            <span className="sliderRow">
              <span>{t.fieldSl}</span>
              <b>-{slPct}%</b>
            </span>
            <input
              type="range"
              min={5}
              max={50}
              step={1}
              value={slPct}
              onChange={(e) => setSlPct(Number(e.target.value))}
            />
          </label>
        </div>

        <div className="leagueFieldRow">
          <label className="leagueField">
            <span className="sliderRow">
              <span>{t.fieldMaxOpen}</span>
              <b>{maxOpen}</b>
            </span>
            <input
              type="range"
              min={1}
              max={6}
              step={1}
              value={maxOpen}
              onChange={(e) => setMaxOpen(Number(e.target.value))}
            />
          </label>
          <label className="leagueField">
            <span className="sliderRow">
              <span>{t.fieldSize}</span>
              <b>{sizeSol.toFixed(1)} SOL</b>
            </span>
            <input
              type="range"
              min={0.5}
              max={5.0}
              step={0.1}
              value={sizeSol}
              onChange={(e) => setSizeSol(Number(e.target.value))}
            />
          </label>
        </div>

        <label className="leagueField">
          {t.fieldPersona}
          <input
            value={persona}
            onChange={(e) => setPersona(e.target.value)}
            placeholder={t.personaHint}
            maxLength={80}
          />
        </label>

        {error && <p className="leagueError">{error}</p>}

        {newToken && (
          <div className="leagueRecovery">
            {t.recoveryHint}: <b>{newToken}</b>
          </div>
        )}

        <div className="leagueSubmitRow">
          <button type="button" onClick={onClose}>
            {newToken ? t.done : t.cancel}
          </button>
          {!newToken && (
            <button type="submit" className="primary" disabled={saving}>
              {saving ? t.saving : mode === 'edit' ? t.saveBtn : t.launchBtn}
            </button>
          )}
        </div>
      </form>
    </dialog>
  )
}
