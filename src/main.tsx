import './styles.css'
import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Flame,
  Github,
  Signal,
  Clock3,
  MessagesSquare,
  LayoutGrid,
  ChartSpline,
} from 'lucide-react'
import { useArenaStream } from './useArenaStream.ts'
import type { Snapshot, Trade } from './types.ts'
import { signed, clock, tone, mc } from './format.ts'
import { Mark, accent } from './Art.tsx'
import { Arena } from './Arena.tsx'
import { Feed } from './Feed.tsx'
import { copy, setLang, translateSide, useLang } from './i18n.ts'
import { BootScreen } from './BootScreen.tsx'
import { PlayerProvider, Points } from './Player.tsx'
import './player.css'
import './league.css'
import { netArena } from './accounting.ts'
import { Season } from './Season.tsx'

function Broadcast({ s, roast }: { s: Snapshot; roast: () => void }) {
  const lang = useLang()
  const t = copy[lang]
  return (
    <header className="broadcast">
      <h1>
        <Mark />
        TRENCHBENCH
      </h1>
      <Season s={s} />
      <div className="slot">
        {t.slot} <span>{s.slot.toLocaleString('en-US')}</span>
      </div>
      <div className="active">
        <i />
        <span>4</span> {t.agentsActive}
      </div>
      <nav>
        <button
          className="language"
          aria-label={t.language}
          title={t.language}
          onClick={() => setLang(lang === 'en' ? 'ru' : 'en')}
        >
          <span className={lang === 'en' ? 'current' : ''}>EN</span>·
          <span className={lang === 'ru' ? 'current' : ''}>RU</span>
        </button>
        <button className="quick" onClick={roast}>
          <Flame size={15} />
          {t.roastCa}
        </button>
        <div className="social">
          <a
            aria-label={t.x}
            href={import.meta.env.VITE_X_URL || 'https://x.com/search?q=Trenchbench'}
            target="_blank"
            rel="noopener noreferrer"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
              <path d="M2 2H8L13.1 9L19.2 2H22L14.4 10.7L22.5 22H16L10.6 14.5L4 22H1.2L9.4 12.8ZM5.4 3.8L17 20.2H19L7 3.8Z" />
            </svg>
          </a>
          <a
            aria-label={t.git}
            href={
              import.meta.env.VITE_GITHUB_URL ||
              'https://github.com/search?q=trenchbench&type=repositories'
            }
            target="_blank"
            rel="noopener noreferrer"
          >
            <Github size={18} />
          </a>
        </div>
      </nav>
    </header>
  )
}
function Tape({ s }: { s: Snapshot }) {
  const lang = useLang()
  const events = s.feed.filter((e): e is Trade => e.kind === 'TRADES').slice(0, 8)
  const ticker = useRef<HTMLDivElement>(null)
  const displayed = useRef(events[0]?.id)
  useLayoutEffect(() => {
    const row = ticker.current
    const first = row?.firstElementChild?.firstElementChild
    if (!row || !first || displayed.current === events[0]?.id) return
    displayed.current = events[0]?.id
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches)
      row.animate([{ translate: '-' + first.clientWidth + 'px 0' }, { translate: '0px 0' }], {
        duration: 900,
        easing: 'ease-out',
      })
  }, [events])
  return (
    <div className="tape" aria-label={copy[lang].recent}>
      <div ref={ticker} className="ticker">
        {[0, 1].map((n) => (
          <div key={n} aria-hidden={n === 1}>
            {events.map((e) => (
              <span key={e.id} style={accent(e.agent)}>
                <b>{e.agent}</b>
                <strong className={e.side === 'BUY' ? 'up' : e.side === 'SELL' ? 'down' : ''}>
                  {translateSide(e.side, lang)}
                </strong>{' '}
                ${e.symbol}
                {e.side === 'SKIP' ? (
                  <small>@ {mc(e.mc)} MC</small>
                ) : e.gain === undefined ? (
                  <small>
                    @ {mc(e.mc)} MC ({+e.size.toFixed(2)} SOL)
                  </small>
                ) : (
                  <small className={tone(e.gain)}>
                    {e.percent !== undefined && signed(e.percent, 1) + '%'} ({signed(e.gain)} SOL)
                  </small>
                )}
              </span>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
function TerminalApp() {
  const [page, setPage] = useState(0)
  const pages = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    pages.current?.scrollTo(0, 0)
  }, [page])
  const [roastRequest, requestRoast] = useState(0)
  const raw = useArenaStream()
  const s = useMemo(() => netArena(raw), [raw])
  const lang = useLang()
  const t = copy[lang]
  const input = useRef<HTMLInputElement>(null)
  return (
    <PlayerProvider s={s}>
      <Broadcast
        s={s}
        roast={() => {
          if (matchMedia('(max-width:980px)').matches) setPage(2)
          requestRoast((n) => n + 1)
        }}
      />
      <Tape s={s} />
      <div ref={pages} className="layout" data-page={page}>
        <Arena s={s} openChart={() => setPage(1)} />
        <Feed roastRequest={roastRequest} s={s} input={input} voice={false} />
      </div>
      <footer className="statusBar">
        <span>
          <Signal size={14} className="up" />
          {s.simulated ? t.simulatedStream : t.liveStream}
        </span>
        <span>{t.paperTrading}</span>
        <Points />
        <span className="sol">
          <svg width="13" height="12" viewBox="0 0 16 14" fill="currentColor">
            <path d="M3 0H16L13 3H0ZM0 5H13L16 8H3ZM3 10H16L13 13H0Z" />
          </svg>
          SOL <b>${s.usd.toFixed(2)}</b>
        </span>
        <span>
          <Clock3 size={12} />
          <time>{clock(s.time)} UTC</time>
        </span>
      </footer>
      <nav className="bottomNav" aria-label={t.nav}>
        {[LayoutGrid, ChartSpline, MessagesSquare].map((Icon, i) => (
          <button key={i} onClick={() => setPage(i)} aria-pressed={page === i}>
            <Icon size={19} />
            {[t.arena, t.chart, t.chat][i]}
          </button>
        ))}
      </nav>
    </PlayerProvider>
  )
}
function App() {
  const lang = useLang()
  useLayoutEffect(() => {
    document.documentElement.lang = lang
  }, [lang])
  return (
    <BootScreen>
      <TerminalApp />
    </BootScreen>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
