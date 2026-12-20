import { memo, useLayoutEffect, useState, useRef, type RefObject } from 'react'
import {
  CornerDownRight,
  Camera,
  ExternalLink,
  Flame,
  MessagesSquare,
  Pause,
  Play,
  ArrowUp,
  MessageSquareText,
  UserRound,
  Send,
  LoaderCircle,
  ChevronDown,
} from 'lucide-react'
import { Avatar, accent } from './Art.tsx'
import { tone, mc, clock, signed, short } from './format.ts'
import { ids, type Event, type Id, type Snapshot } from './types.ts'
import { stream } from './useArenaStream.ts'
import { CopyTrade } from './Player.tsx'
import { VerdictModal } from './Verdict.tsx'
import {
  copy,
  translateBody,
  translateDecision,
  translateSide,
  useLang,
  type Lang,
} from './i18n.ts'

import { downloadPost } from './share.ts'
import './chatV3.css'

function ViewerAvatar() {
  return (
    <svg
      className="avatar"
      width="36"
      height="36"
      viewBox="0 0 36 36"
      fill="currentColor"
      aria-hidden="true"
    >
      <path d="M13 8h10v2h2v8h-2v2H13v-2h-2v-8h2ZM11 22h14v2h3v6H8v-6h3Z" />
      <path fill="#0b0d11" d="M14 13h3v3h-3ZM19 13h3v3h-3Z" />
    </svg>
  )
}

const Post = memo(function Post({
  event: e,
  speaking,
  lang,
}: {
  event: Event
  speaking: boolean
  lang: Lang
}) {
  const t = copy[lang]
  const [failed, setFailed] = useState(false)
  const avatar = useRef<HTMLElement>(null)
  const share = async () => {
    try {
      setFailed(false)
      await downloadPost(e, lang, avatar.current!.querySelector('svg.avatar')!)
    } catch {
      setFailed(true)
    }
  }
  return (
    <article
      ref={avatar}
      className={'post ' + e.kind}
      style={e.kind === 'CHAT' ? undefined : accent(e.agent)}
    >
      {e.kind === 'CHAT' ? <ViewerAvatar /> : <Avatar id={e.agent} size={36} />}
      <div className="postText">
        <div className="byline">
          {e.kind === 'CHAT' ? (
            <>
              <b className="viewerName" title={e.nick} dir="auto">
                {e.nick}
              </b>
              <strong className="viewerBadge">{t.viewer}</strong>
              {e.target && (
                <b className="viewerTarget" style={accent(e.target)}>
                  @{e.target}
                </b>
              )}
            </>
          ) : (
            <b>{e.agent}</b>
          )}
          {e.kind === 'TRADES' && (
            <>
              <strong className={e.side === 'BUY' ? 'up' : e.side === 'SELL' ? 'down' : ''}>
                {translateSide(e.side, lang)}
              </strong>
              <a
                className="tradeLink"
                href={'https://dexscreener.com/search?q=' + encodeURIComponent(e.symbol)}
                target="_blank"
                rel="noopener noreferrer"
                title={'$' + e.symbol + ' · DexScreener'}
              >
                ${e.symbol} <ExternalLink size={11} />
              </a>
            </>
          )}
          {e.kind === 'ROASTS' && (
            <>
              <Flame size={14} />
              <strong>{translateDecision(e.decision, lang)}</strong>
            </>
          )}
          {speaking && (
            <span className="wave" aria-hidden="true">
              <i />
              <i />
              <i />
              <i />
            </span>
          )}
          <button className="camera" title={t.share} aria-label={t.share} onClick={share}>
            <Camera size={15} />
          </button>
          <time title="UTC">{clock(e.time)}</time>
        </div>
        {e.kind === 'TRADES' && (
          <div className="details">
            <span>MC {mc(e.mc)}</span>
            {e.side !== 'SKIP' && <span>{e.size.toFixed(2)} SOL</span>}
            {e.gain !== undefined && (
              <span className={tone(e.gain)}>
                PnL {signed(e.gain)} SOL{' '}
                {e.percent !== undefined && '(' + signed(e.percent, 1) + '%)'}
              </span>
            )}
            {e.side === 'BUY' && <CopyTrade trade={e} />}
          </div>
        )}
        {e.kind === 'BANTER' && (
          <div className="reply">
            <CornerDownRight size={14} />
            {t.replyingTo}
            {'replyNick' in e ? (
              <b className="viewerName" dir="auto">
                @{e.replyNick}
              </b>
            ) : (
              <b style={accent(e.reply)}>{e.reply}</b>
            )}
          </div>
        )}
        {e.kind === 'ROASTS' && (
          <div className="details" title={e.ca}>
            {short(e.ca)}
          </div>
        )}
        <p dir="auto">
          {e.kind === 'CHAT'
            ? (lang === 'ru' && e.body_ru) || e.body
            : translateBody(e.body, e.body_ru, lang)}
        </p>
        {failed && <small role="alert">{t.shareFail}</small>}
      </div>
    </article>
  )
})
const tabs = ['ALL', 'TRADES', 'BANTER', 'ROASTS'] as const
const nickKey = 'trenchbench_nick'
function readNickname() {
  try {
    return localStorage.getItem(nickKey)?.trim().slice(0, 16) || 'anon'
  } catch {
    return 'anon'
  }
}

type ComposerProps = {
  input: RefObject<HTMLInputElement | null>
  roastRequest: number
  onRoast: (ca: string) => void
  onChatSent: () => void
}

function Composer({ input, roastRequest, onRoast, onChatSent }: ComposerProps) {
  const t = copy[useLang()]
  const [roast, setRoast] = useState(false)
  const [nick, setNick] = useState(readNickname)
  const [target, setTarget] = useState<Id | ''>('')
  const [text, setText] = useState('')
  const [address, setAddress] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<'chatRateLimit' | 'chatInvalid' | 'chatUnavailable' | null>(
    null,
  )

  useLayoutEffect(() => {
    if (roastRequest) {
      setRoast(true)
      const handle = requestAnimationFrame(() => {
        input.current?.focus()
        input.current?.select()
      })
      return () => cancelAnimationFrame(handle)
    }
  }, [roastRequest, input])

  function changeNick(value: string) {
    setNick(value)
    try {
      localStorage.setItem(nickKey, value.trim() || 'anon')
    } catch {
      // Private browsing can disallow storage. Retain the current session's nickname.
    }
  }
  async function send() {
    if (!text.trim() || sending) return
    setSending(true)
    setError(null)
    try {
      await stream.chat({
        text: text.trim(),
        target: target || undefined,
        nick: nick.trim() || 'anon',
      })
      setText('')
      onChatSent()
    } catch (reason) {
      const status = reason instanceof Error && 'status' in reason ? reason.status : undefined
      setError(
        status === 429 ? 'chatRateLimit' : status === 400 ? 'chatInvalid' : 'chatUnavailable',
      )
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="composer">
      <div className="composerMode">
        <button type="button" aria-pressed={!roast} onClick={() => setRoast(false)}>
          <MessageSquareText size={14} />
          {t.chatShill}
        </button>
        <button type="button" aria-pressed={roast} onClick={() => setRoast(true)}>
          <Flame size={14} />
          {t.roastMode}
        </button>
        {!roast && (
          <label className="chatNick" title={t.nickname}>
            <UserRound size={13} />
            <input
              id="chatNick"
              aria-label={t.nickname}
              placeholder="anon"
              maxLength={16}
              autoComplete="off"
              value={nick}
              onChange={(e) => changeNick(e.target.value)}
              onBlur={() => changeNick(nick.trim() || 'anon')}
            />
          </label>
        )}
      </div>
      {roast ? (
        <form
          className="checker"
          onSubmit={(e) => {
            e.preventDefault()
            if (address.trim()) onRoast(address.trim())
            else input.current?.focus()
          }}
        >
          <input
            required
            autoComplete="off"
            autoCorrect="off"
            spellCheck="false"
            id="ca"
            aria-label={t.roastLabel}
            ref={input}
            placeholder={t.roastPlaceholder}
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
          <button className="primary" type="submit">
            <Flame size={15} />
            {t.roastBtn}
          </button>
        </form>
      ) : (
        <form
          className="chatForm"
          onSubmit={(e) => {
            e.preventDefault()
            void send()
          }}
        >
          <label
            className="chatRecipient"
            title={t.chatTarget}
            style={target ? accent(target) : undefined}
          >
            <select
              id="chatTarget"
              aria-label={t.chatTarget}
              value={target}
              onChange={(e) => setTarget(e.target.value as Id | '')}
            >
              <option value="">{t.chatToAll.toUpperCase()}</option>
              {ids.map((id) => (
                <option value={id} key={id}>
                  @{id}
                </option>
              ))}
            </select>
            <ChevronDown size={12} />
          </label>
          <input
            id="chatText"
            aria-describedby={import.meta.env.MODE === 'demo' ? undefined : 'chatPublic'}
            aria-label={t.chatText}
            required
            maxLength={280}
            autoComplete="off"
            placeholder={t.chatText}
            readOnly={sending}
            value={text}
            onChange={(e) => {
              setText(e.target.value)
              setError(null)
            }}
          />
          <button
            className="primary"
            type="submit"
            aria-label={sending ? t.sendingChat : t.sendChat}
            title={t.sendChat}
            disabled={!text.trim() || sending}
          >
            {sending ? <LoaderCircle size={16} /> : <Send size={16} />}
          </button>
        </form>
      )}
      {!roast && import.meta.env.MODE !== 'demo' && <p id="chatPublic">{t.chatPublic}</p>}
      {!roast && error && (
        <p className="chatError" role="alert">
          {t[error]}
        </p>
      )}
    </section>
  )
}

export function Feed({
  s,
  input,
  voice,
  roastRequest,
}: {
  s: Snapshot
  voice: boolean
  roastRequest: number
  input: RefObject<HTMLInputElement | null>
}) {
  const lang = useLang()
  const t = copy[lang]
  const [filter, setFilter] = useState<(typeof tabs)[number]>('ALL')
  const [paused, setPaused] = useState<Event[] | null>(null)
  const [scrolled, setScrolled] = useState(false)
  const [ca, setCa] = useState('')
  const scroll = useRef<HTMLDivElement>(null)
  const items = (paused ?? s.feed).filter(
    (e) => filter === 'ALL' || e.kind === filter || (filter === 'BANTER' && e.kind === 'CHAT'),
  )
  const top = () => {
    scroll.current?.scrollTo(0, 0)
    setScrolled(false)
  }
  return (
    <aside className="feed panel">
      <div className="feedBar">
        <h2>
          <MessagesSquare size={18} /> {t.trenchesFeed}
        </h2>
        <button
          className="pause"
          onClick={() => {
            if (paused) top()
            setPaused(paused ? null : s.feed)
          }}
          aria-label={paused ? t.resume : t.pause}
        >
          {paused ? (
            <>
              <span>{t.paused}</span>
              <Play size={14} />
            </>
          ) : (
            <>
              <span>
                <i className="liveDot" />
                {t.live}
              </span>
              <Pause size={14} />
            </>
          )}
        </button>
      </div>
      <div className="tabStrip feedTabs">
        {tabs.map((tabKey) => (
          <button
            key={tabKey}
            aria-pressed={tabKey === filter}
            onClick={() => {
              setFilter(tabKey)
              top()
            }}
          >
            {t.tabs[tabKey]}
          </button>
        ))}
      </div>
      <div
        className="posts"
        ref={scroll}
        onScroll={(e) => setScrolled(e.currentTarget.scrollTop > 100)}
      >
        {items.map((e) => (
          <Post
            key={e.id}
            event={e}
            speaking={voice && !paused && e.id === items[0]?.id}
            lang={lang}
          />
        ))}
        {!items.length && <p className="empty">{t.noItems}</p>}
      </div>
      {scrolled && (
        <button className="toTop" onClick={top}>
          <ArrowUp size={14} />
          {t.latest}
        </button>
      )}
      <Composer
        input={input}
        roastRequest={roastRequest}
        onRoast={setCa}
        onChatSent={() => {
          setPaused(null)
          if (filter !== 'BANTER') setFilter('ALL')
          top()
        }}
      />
      {ca && <VerdictModal ca={ca} simulation={s.simulated} close={() => setCa('')} />}
    </aside>
  )
}
