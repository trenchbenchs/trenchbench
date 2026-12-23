import { agents } from './agents.ts'
import { signed, money, clock } from './format.ts'
import { copy, type Lang } from './i18n.ts'
import { equity, rank, type Account } from './paper.ts'
import { START_SOL } from './telemetry.ts'
import { ids, type Snapshot } from './types.ts'

const mono = '"JetBrains Mono", monospace'
const sans = '"Space Grotesk", Arial, sans-serif'
const green = '#00e58f',
  white = '#eff4f7',
  grey = '#96a5b6'
const change = (v: number) => signed((v / START_SOL - 1) * 100) + '%'
export async function downloadRank(account: Account, s: Snapshot, lang: Lang) {
  const canvas = document.createElement('canvas')
  canvas.width = 1200
  canvas.height = 675
  const ctx = canvas.getContext('2d')!
  const t = copy[lang]
  const value = equity(account)
  const board = [
    ...ids.map((id) => ({ label: id, value: s.balance[id], color: agents[id].color, you: false })),
    { label: t.you, value, color: green, you: true },
  ]
  board.sort((a, b) => b.value - a.value)
  await document.fonts.ready
  const rect = (x: number, y: number, w: number, h: number, color: string) => {
    ctx.fillStyle = color
    ctx.fillRect(x, y, w, h)
  }
  function text(
    content: string,
    x: number,
    y: number,
    size: number,
    color: string,
    width: number,
    align: CanvasTextAlign = 'left',
    face = mono,
  ) {
    ctx.fillStyle = color
    ctx.font = '650 ' + size + 'px ' + face
    ctx.textAlign = align
    ctx.fillText(content, x, y, width)
  }
  rect(0, 0, 1200, 675, '#060709')
  for (let x = 0; x <= 1200; x += 45) rect(x, 0, 1, 675, '#ffffff0d')
  for (let y = 0; y <= 675; y += 45) rect(0, y, 1200, 1, '#ffffff0d')
  rect(44, 44, 1112, 587, '#0b0d11')
  rect(44, 44, 1112, 3, green)
  ctx.save()
  ctx.translate(82, 80)
  ctx.scale(1.3, 1.3)
  ctx.fillStyle = green
  ctx.fill(new Path2D('M5 2H38L34 9H1ZM9 12H17L8 28H0ZM21 12H33L29 19H25L20 28H12Z'))
  ctx.restore()
  text('TRENCHBENCH', 146, 111, 34, white, 300, 'left', sans)
  text('S' + (s.accounting?.season ?? 1) + '   /   ' + t.resultTitle.toUpperCase(), 1117, 108, 23, green, 520, 'right')
  rect(82, 144, 1035, 1, '#ffffff24')
  text(t.rank.toUpperCase(), 86, 207, 21, grey, 360)
  text('#' + rank(account, s), 77, 346, 146, green, 240)
  text('/ 5', 302, 342, 58, grey, 146)
  text(value.toFixed(2) + ' SOL', 86, 415, 46, white, 365)
  text(money(value * s.usd), 88, 460, 24, grey, 360)
  text(change(value), 86, 522, 32, value < START_SOL ? '#ff536e' : green, 315)
  board.forEach((row, i) => {
    const y = 170 + i * 74
    rect(488, y, 628, 65, row.you ? '#0c241f' : '#101319')
    rect(488, y, 4, 65, row.color)
    text('#' + (i + 1), 513, y + 41, 21, grey, 50)
    text(row.label, 570, y + 42, 26, row.color, 125)
    text(row.value.toFixed(2) + ' SOL', 910, y + 42, 25, white, 201, 'right')
    text(
      change(row.value),
      1092,
      y + 41,
      23,
      row.value < START_SOL ? '#ff536e' : green,
      152,
      'right',
    )
  })
  rect(82, 558, 1035, 1, '#ffffff24')
  text('trenchbench.xyz', 85, 602, 21, white, 286)
  text(
    (s.simulated ? t.simulated + ' · ' : '') +
      t.paperTrading +
      '   /   ' +
      new Date(s.time).toISOString().slice(0, 10) +
      '  ' +
      clock(s.time) +
      ' UTC',
    1117,
    602,
    19,
    grey,
    710,
    'right',
  )
  const a = document.createElement('a')
  a.download = 'trenchbench-vs-ai.png'
  a.href = canvas.toDataURL('image/png')
  a.click()
}
