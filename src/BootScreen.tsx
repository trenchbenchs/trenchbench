import { useEffect, useState, type ReactNode } from 'react'
import { Mark } from './Art.tsx'
import { ids } from './types.ts'
import { agents } from './agents.ts'
import { copy, useLang } from './i18n.ts'
import { connectArena } from './useArenaStream.ts'

export function BootScreen({ children }: { children: ReactNode }) {
  const t = copy[useLang()]
  const [phase, setPhase] = useState<'starting' | 'sync' | 'retry' | 'online' | 'reveal' | 'done'>(
    'starting',
  )
  useEffect(() => {
    let active = true
    const sync = window.setTimeout(() => setPhase('sync'), 430)
    const retry = window.setTimeout(() => setPhase('retry'), 4500)
    let reveal: number, finish: number
    const minimum = new Promise<void>((resolve) => setTimeout(resolve, 900))
    Promise.all([connectArena(), minimum]).then(() => {
      if (!active) return
      clearTimeout(retry)
      setPhase('online')
      reveal = window.setTimeout(() => setPhase('reveal'), 220)
      finish = window.setTimeout(() => setPhase('done'), 490)
    })
    return () => {
      active = false
      ;[sync, retry, reveal, finish].forEach(clearTimeout)
    }
  }, [])
  const ready = phase === 'online' || phase === 'reveal' || phase === 'done'
  return (
    <>
      {ready && children}
      {phase !== 'done' && (
        <div className={'boot ' + phase} role="status">
          <div className="horizon" />
          <div className="sight" aria-hidden="true">
            {ids.map((id) => (
              <i key={id} style={{ color: agents[id].color }} />
            ))}
            <div className="emblem">
              {Array.from({ length: 10 }, (_, i) => (
                <span key={i} style={{ transform: 'translateZ(' + i + 'px)' }}>
                  <Mark />
                </span>
              ))}
            </div>
          </div>
          <strong>TRENCHBENCH</strong>
          <div className="bootStatus">
            {phase === 'starting' && import.meta.env.MODE === 'demo'
              ? t.demoBoot
              : t[ready ? 'online' : phase]}
          </div>
          {phase === 'retry' && (
            <button type="button" className="bootRetry" onClick={() => location.reload()}>
              {t.retryNow}
            </button>
          )}
          <div className="progress">
            <i />
          </div>
        </div>
      )}
    </>
  )
}
