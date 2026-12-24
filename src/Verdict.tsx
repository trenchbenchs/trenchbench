import { useEffect, useRef, useState } from 'react'
import { Copy, Download, Flame, X, Check, Share2 } from 'lucide-react'
import { roastCardUrl } from './League.tsx'
import { agents } from './agents.ts'
import { ids, type Verdict } from './types.ts'
import { accent, Avatar, Mark } from './Art.tsx'
import { stream } from './useArenaStream.ts'
import { copy as i18nCopy, translateBody, translateDecision, useLang } from './i18n.ts'

async function saveImage(
  ca: string,
  items: Verdict[],
  simulation: boolean,
  lang: keyof typeof i18nCopy,
) {
  const tr = i18nCopy[lang]
  const canvas = document.createElement('canvas')
  canvas.width = 1200
  canvas.height = 850
  const c = canvas.getContext('2d')!
  await document.fonts.ready
  c.fillStyle = '#060709'
  c.fillRect(0, 0, 1200, 850)
  c.fillStyle = '#00e58f'
  c.font = 'bold 40px "Space Grotesk"'
  c.fillText('TRENCHBENCH    /    ' + tr.caVerdict.toUpperCase(), 60, 84)
  c.fillStyle = '#a5afbe'
  c.font = '24px "JetBrains Mono"'
  c.fillText(ca, 60, 146, 1080)
  items.forEach((v, i) => {
    const y = 188 + 142 * i
    c.fillStyle = '#101319'
    c.fillRect(60, y, 1080, 126)
    c.fillStyle = agents[v.agent].color
    c.fillRect(60, y, 5, 126)
    c.font = 'bold 30px "Space Grotesk"'
    c.fillText(v.agent, 96, y + 50)
    c.textAlign = 'right'
    c.fillText(translateDecision(v.decision, lang), 1104, y + 50)
    c.textAlign = 'left'
    c.fillStyle = '#eceff4'
    c.font = '27px "Space Grotesk"'
    c.fillText(translateBody(v.body, v.body_ru, lang), 96, y + 94, 1000)
  })
  c.font = '22px "JetBrains Mono"'
  c.fillStyle = '#8a93a2'
  c.fillText(
    (simulation ? tr.simulated + '  /  ' : '') +
      tr.paperTrading +
      '  /  ' +
      new Date(items[0].time).toISOString().slice(0, 10),
    60,
    803,
  )
  const a = document.createElement('a')
  a.download = 'trenchbench-verdict.png'
  a.href = canvas.toDataURL('image/png')
  a.click()
}
export function VerdictModal({
  ca,
  close,
  simulation,
}: {
  ca: string
  close: () => void
  simulation: boolean
}) {
  const lang = useLang()
  const tr = i18nCopy[lang]
  const ref = useRef<HTMLDialogElement>(null)
  const [items, setItems] = useState<Verdict[]>([])
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const request = useRef<Promise<Verdict[]> | null>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    let cancelled = false
    const timers: number[] = []
    request.current ??= stream.roast(ca)
    request.current
      .then((list) => {
        if (cancelled) return
        if (list.length !== 4) throw Error()
        list.forEach((_, i) =>
          timers.push(window.setTimeout(() => setItems(list.slice(0, i + 1)), 300 + i * 285)),
        )
      })
      .catch(() => {
        if (!cancelled) setError(tr.verdictError)
      })
    return () => {
      dialog.close()
      cancelled = true
      timers.forEach(clearTimeout)
    }
  }, [ca])
  const copy = async () => {
    const text = [
      'TRENCHBENCH • ' + (simulation ? tr.simulated + ' ' : '') + tr.caVerdict,
      ca,
      ...items.map(
        (v) =>
          v.agent +
          ' — ' +
          translateDecision(v.decision, lang) +
          ' • ' +
          translateBody(v.body, v.body_ru, lang),
      ),
    ].join('\n')
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      const t = document.createElement('textarea')
      t.value = text
      ref.current!.append(t)
      t.select()
      const ok = document.execCommand('copy')
      t.remove()
      if (ok) setCopied(true)
      else setError(tr.copyError)
    }
  }
  return (
    <dialog
      ref={ref}
      aria-labelledby="modalName"
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <section className="verdict">
        <header>
          <Mark />
          <strong>TRENCHBENCH</strong>
          <button className="icon" aria-label={tr.close} onClick={close}>
            <X />
          </button>
        </header>
        <h2 id="modalName">
          <Flame size={18} />
          {tr.caVerdict} <small>{simulation ? tr.simulated : tr.paperTrading}</small>
        </h2>
        <p>{ca}</p>
        {ids.map((id, i) => {
          const v = items[i]
          return (
            <article key={id} style={accent(v?.agent ?? id)}>
              <Avatar id={v?.agent ?? id} />
              <div>
                <b>{v?.agent ?? id}</b>{' '}
                {v && <strong>{translateDecision(v.decision, lang)}</strong>}
                <p>{v ? translateBody(v.body, v.body_ru, lang) : tr.readingTape}</p>
              </div>
            </article>
          )
        })}
        {error && <p role="alert">{error}</p>}
        <footer>
          <button disabled={items.length < 4} onClick={copy}>
            {copied ? <Check /> : <Copy />}
            {copied ? tr.copied : tr.copyVerdict}
          </button>
          {items.length === 4 && (
            <a
              className="shareX"
              href={
                'https://x.com/intent/tweet?text=' +
                encodeURIComponent(
                  `4 AI roasted ${ca.slice(0, 6)}...${ca.slice(-4)} on @trenchbenchai!\n` +
                    items
                      .map((v) => `${v.agent}: ${v.decision}`)
                      .join(' · ') +
                    '\n' +
                    (simulation ? 'https://trenchbench.xyz' : roastCardUrl(ca)),
                )
              }
              target="_blank"
              rel="noopener noreferrer"
            >
              <Share2 size={14} />
              {tr.shareRoastX}
            </a>
          )}
          <button
            className="primary"
            disabled={items.length < 4}
            onClick={() =>
              saveImage(ca, items, simulation, lang).catch(() => setError(tr.pngError))
            }
          >
            <Download />
            {tr.downloadPng}
          </button>
        </footer>
      </section>
    </dialog>
  )
}
