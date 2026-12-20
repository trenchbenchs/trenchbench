import './styles.css'
import { useLayoutEffect, useRef, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  AudioLines,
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
import { copy, setLang, translateBody, translateSide, useLang } from './i18n.ts'
import { BootScreen } from './BootScreen.tsx'
import { PlayerProvider, Points } from './Player.tsx'
import './player.css'
type VoiceProps = { voice: boolean; setVoice: (value: boolean) => void }

function Speech({ s, voice, setVoice }: { s: Snapshot } & VoiceProps) {
  const lang = useLang()
  const t = copy[lang]

  const [error, setError] = useState(false)
  const latest = s.feed[0]
  const last = useRef(latest.id)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  const stopAll = () => {
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.src = ''
      audioRef.current = null
    }
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
  }

  const sayBrowser = (text: string) => {
    if (!('speechSynthesis' in window)) {
      setError(true)
      setVoice(false)
      return
    }
    window.speechSynthesis.cancel()
    const msg = new SpeechSynthesisUtterance(text)
    msg.lang = lang === 'ru' ? 'ru-RU' : 'en-US'
    msg.rate = 1.08
    msg.onerror = (e) => {
      if (!['interrupted', 'canceled'].includes(e.error)) {
        setError(true)
        setVoice(false)
      }
    }
    window.speechSynthesis.speak(msg)
  }

  const speakEvent = (ev: Snapshot['feed'][number]) => {
    stopAll()
    const spoken = ev.kind === 'CHAT' ? ev.body : translateBody(ev.body, ev.body_ru, lang)
    const fallbackText =
      (ev.kind === 'CHAT' ? ev.nick : ev.agent.toLowerCase()) +
      '. ' +
      (ev.kind === 'TRADES' ? translateSide(ev.side, lang) + ' ' + ev.symbol + '. ' : '') +
      spoken
    if (s.simulated) {
      sayBrowser(fallbackText)
      return
    }
    const base = import.meta.env.VITE_ARENA_ORIGIN || location.origin
    const url = new URL('/api/v1/arena/tts', base)
    url.searchParams.set('id', String(ev.id))
    url.searchParams.set('lang', lang)
    const audio = new Audio(url.toString())
    audio.volume = 0.95
    audioRef.current = audio
    audio.onerror = () => {
      if (audioRef.current === audio) sayBrowser(fallbackText)
    }
    audio.play().catch(() => {
      if (audioRef.current === audio) sayBrowser(fallbackText)
    })
  }

  useEffect(() => {
    if (voice && last.current !== latest.id) {
      speakEvent(latest)
    }
    last.current = latest.id
  }, [voice, latest, lang])

  useEffect(() => () => stopAll(), [])
  useEffect(() => {
    if (error) {
      const id = setTimeout(() => setError(false), 4000)
      return () => clearTimeout(id)
    }
  }, [error])
  return (
    <>
      <button
        className="voice"
        aria-pressed={voice}
        aria-label={voice ? t.voiceOn : t.voiceOff}
        title={voice ? t.voiceOn : t.voiceOff}
        onClick={() => {
          if (voice) {
            setVoice(false)
            stopAll()
          } else {
            setVoice(true)
            last.current = latest.id
            speakEvent(latest)
          }
        }}
      >
        <AudioLines size={16} />
        <span>{voice ? t.voiceOn : t.voiceOff}</span>
      </button>
      {error && (
        <div role="alert" className="speechError">
          {t.voiceError}
        </div>
      )}
    </>
  )
}
function Broadcast({ s, roast, ...voice }: { s: Snapshot; roast: () => void } & VoiceProps) {
  const lang = useLang()
  const t = copy[lang]
  return (
    <header className="broadcast">
      <h1>
        <Mark />
        TRENCHBENCH
      </h1>
      <span className="live">
        <i className="liveDot" />
        {s.simulated ? t.demoSeason : t.season}
      </span>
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
        <Speech s={s} {...voice} />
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
  const [voice, setVoice] = useState(false)
  const [page, setPage] = useState(0)
  const pages = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    pages.current?.scrollTo(0, 0)
  }, [page])
  const [roastRequest, requestRoast] = useState(0)
  const s = useArenaStream()
  const lang = useLang()
  const t = copy[lang]
  const input = useRef<HTMLInputElement>(null)
  return (
    <PlayerProvider s={s}>
      <Broadcast
        s={s}
        voice={voice}
        setVoice={setVoice}
        roast={() => {
          if (matchMedia('(max-width:980px)').matches) setPage(2)
          requestRoast((n) => n + 1)
        }}
      />
      <Tape s={s} />
      <div ref={pages} className="layout" data-page={page}>
        <Arena s={s} openChart={() => setPage(1)} />
        <Feed roastRequest={roastRequest} s={s} input={input} voice={voice} />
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
