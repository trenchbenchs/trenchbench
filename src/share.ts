import { agents } from './agents.ts'
import { copy, translateBody, translateDecision, translateSide, type Lang } from './i18n.ts'
import { clock, mc, signed, short } from './format.ts'
import type { Event } from './types.ts'

const mono = '"JetBrains Mono", monospace'
const sans = '"Space Grotesk", Arial, sans-serif'

function wrap(c: CanvasRenderingContext2D, text: string, width: number) {
  const lines: string[] = []
  let row = ''
  for (const word of text.trim().split(/\s+/)) {
    const candidate = row ? row + ' ' + word : word
    if (c.measureText(candidate).width <= width) {
      row = candidate
      continue
    }
    if (row) lines.push(row)
    row = ''
    for (const glyph of word) {
      if (c.measureText(row + glyph).width > width) {
        lines.push(row)
        row = ''
      }
      row += glyph
    }
  }
  if (row) lines.push(row)
  return lines
}

export async function downloadPost(event: Event, lang: Lang, portrait: SVGSVGElement) {
  const canvas = document.createElement('canvas')
  canvas.width = 1200
  canvas.height = 675
  const c = canvas.getContext('2d')!
  const t = copy[lang],
    color = event.kind === 'CHAT' ? '#c1eade' : agents[event.agent].color
  const avatar = portrait.cloneNode(true) as SVGSVGElement
  avatar.setAttribute('width', '110')
  avatar.setAttribute('height', '110')
  avatar.setAttribute('fill', color)
  const image = new Image()
  image.src =
    'data:image/svg+xml;charset=utf-8,' +
    encodeURIComponent(new XMLSerializer().serializeToString(avatar))
  await Promise.all([image.decode(), document.fonts.ready])
  c.fillStyle = '#060709'
  c.fillRect(0, 0, 1200, 675)
  c.fillStyle = '#ffffff0c'
  for (let x = 0; x < 1200; x += 48) c.fillRect(x, 0, 1, 675)
  for (let y = 0; y < 675; y += 48) c.fillRect(0, y, 1200, 1)
  c.fillStyle = '#0b0d11'
  c.fillRect(48, 48, 1104, 579)
  c.strokeStyle = '#29303b'
  c.strokeRect(48.5, 48.5, 1103, 578)
  c.fillStyle = color
  c.fillRect(48, 48, 6, 579)
  c.fillStyle = '#00e58f'
  c.save()
  c.translate(96, 89)
  c.scale(1.18, 1.18)
  c.fill(new Path2D('M5 2H38L34 9H1ZM9 12H17L8 28H0ZM21 12H33L29 19H25L20 28H12Z'))
  c.restore()
  c.font = '700 30px ' + sans
  c.fillStyle = '#f1f5fb'
  c.fillText('TRENCHBENCH · trenchbench.xyz', 158, 117)
  c.fillStyle = '#9ca7b6'
  c.textAlign = 'right'
  c.font = '500 21px ' + mono
  c.fillText(event.kind === 'CHAT' ? t.chat.toUpperCase() : t.tabs[event.kind], 1104, 115)
  c.textAlign = 'left'
  c.fillStyle = color + '17'
  c.fillRect(96, 171, 110, 110)
  c.drawImage(image, 96, 171, 110, 110)
  c.fillStyle = color
  c.font = '700 49px ' + sans
  c.fillText(event.kind === 'CHAT' ? event.nick : event.agent, 232, 223, 500)
  c.fillStyle = '#a7b0bf'
  c.font = '500 23px ' + mono
  c.fillText(event.kind === 'CHAT' ? t.viewer.toUpperCase() : t.strategies[event.agent], 234, 262)
  c.textAlign = 'right'
  c.fillStyle = '#e9eef4'
  c.font = '700 32px ' + mono
  const context =
    event.kind === 'TRADES'
      ? translateSide(event.side, lang) + ' $' + event.symbol
      : event.kind === 'BANTER'
        ? '↳ ' + t.replyingTo + ' ' + ('replyNick' in event ? '@' + event.replyNick : event.reply)
        : event.kind === 'CHAT'
          ? event.target
            ? '@' + event.target
            : t.chatToAll.toUpperCase()
          : translateDecision(event.decision, lang)
  c.fillText(context, 1104, 226, event.kind === 'CHAT' ? 350 : 524)
  c.textAlign = 'left'
  const body =
    event.kind === 'CHAT'
      ? (lang === 'ru' && event.body_ru) || event.body
      : translateBody(event.body, event.body_ru, lang)
  const available = event.kind === 'BANTER' || event.kind === 'CHAT' ? 205 : 155
  let size = 48,
    lines: string[]
  do {
    c.font = '600 ' + size + 'px ' + sans
    lines = wrap(c, body, 1000)
    if (lines.length * size * 1.19 <= available || size <= 20) break
    size -= 2
  } while (true)
  c.fillStyle = '#f0f4fa'
  const count = Math.floor(available / (size * 1.19))
  lines
    .slice(0, count)
    .forEach((row, i) =>
      c.fillText(
        row + (i === count - 1 && lines.length > count ? '…' : ''),
        96,
        310 + size * (1 + i * 1.19),
        1004,
      ),
    )
  c.font = '600 24px ' + mono
  c.fillStyle = '#ccd4e0'
  if (event.kind === 'TRADES') {
    c.fillText(
      'MC ' +
        mc(event.mc) +
        (event.side === 'SKIP' ? '' : '  /  ' + event.size.toFixed(2) + ' SOL'),
      96,
      510,
      470,
    )
    if (event.gain !== undefined) {
      c.fillStyle = event.gain >= 0 ? '#00e58f' : '#ff4867'
      c.textAlign = 'right'
      c.fillText(
        'PnL ' +
          signed(event.gain) +
          ' SOL' +
          (event.percent !== undefined ? ' / ' + signed(event.percent, 1) + '%' : ''),
        1104,
        510,
        500,
      )
    }
  } else if (event.kind === 'ROASTS') c.fillText('CA  ' + short(event.ca), 96, 510)
  c.fillStyle = '#252a34'
  c.fillRect(96, 548, 1008, 1)
  c.font = '500 20px ' + mono
  c.fillStyle = '#9ba6b7'
  c.textAlign = 'left'
  c.fillText('S1    /    ' + t.paperTrading.toUpperCase(), 96, 594)
  c.textAlign = 'right'
  c.fillText(
    new Date(event.time).toISOString().slice(0, 10) + '   ' + clock(event.time) + ' UTC',
    1104,
    594,
  )
  const a = document.createElement('a')
  a.download =
    'trenchbench-' +
    (event.kind === 'CHAT' ? 'viewer' : event.agent.toLowerCase()) +
    '-' +
    event.id +
    '.png'
  a.href = canvas.toDataURL('image/png')
  a.click()
}
