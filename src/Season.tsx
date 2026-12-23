import { useRef } from 'react'
import { X } from 'lucide-react'
import { copy, useLang } from './i18n.ts'
import { accent } from './Art.tsx'
import { remainingSeason } from './accounting.ts'
import { signed, tone } from './format.ts'
import { START_SOL } from './telemetry.ts'
import type { Snapshot } from './types.ts'

export function Season({ s }: { s: Snapshot }) {
  const lang = useLang()
  const t = copy[lang]
  const dialog = useRef<HTMLDialogElement>(null)
  const current = s.accounting?.season ?? 1
  const ends = s.accounting?.seasonEndsAt
  const remaining = ends === undefined ? undefined : remainingSeason(ends, s.time)
  const archived = s.archivedSeasons ?? []
  const label = s.simulated ? t.demoSeason : t.season.replace('S1', 'S' + current)
  const date = new Intl.DateTimeFormat(lang, { dateStyle: 'medium', timeZone: 'UTC' })
  return (
    <>
      {s.simulated ? (
        <span className="live"><i className="liveDot" />{label}</span>
      ) : (
        <button type="button" className="live seasonButton" title={t.seasonArchive}
          aria-haspopup="dialog" onClick={() => dialog.current?.showModal()}>
          <i className="liveDot" />{label}
          {remaining && (
            <span className="seasonCountdown" title={t.seasonCountdown}>
              {ends! > s.time
                ? [remaining.days, remaining.hours, remaining.minutes]
                    .map((n, i) => (i === 0 ? n : String(n).padStart(2, '0')) + t.seasonUnits[i])
                    .join(' ')
                : t.seasonPending}
            </span>
          )}
        </button>
      )}
      <dialog ref={dialog} className="seasonArchive" aria-labelledby="archiveHeading">
        <header>
          <h2 id="archiveHeading">{t.seasonArchive}</h2>
          <button type="button" aria-label={t.closeArchive} onClick={() => dialog.current?.close()}>
            <X size={18} />
          </button>
        </header>
        {archived.length ? archived.map((season) => (
          <section key={season.number}>
            <h3>S{season.number} <small>{date.format(season.closedAt)} UTC</small></h3>
            <ol>
              {season.standings.map(({ agent, netSol, wins, exits, rebuys }) => (
                <li key={agent} style={accent(agent)}>
                  <b>{agent}</b>
                  <span className={tone(netSol - START_SOL)}>{signed(netSol - START_SOL)} SOL</span>
                  <span title={t.winRate}>{exits ? (100 * wins / exits).toFixed(1) + '%' : '—'}</span>
                  <span title={t.liquidations}>{rebuys}× REKT</span>
                </li>
              ))}
            </ol>
          </section>
        )) : <p>{t.noArchivedSeasons}</p>}
      </dialog>
    </>
  )
}
