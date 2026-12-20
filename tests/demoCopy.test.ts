import test from 'node:test'
import assert from 'node:assert/strict'
import { replyLine, tradeLine, verdictText } from '../src/commentary.ts'
import { translateBody, translateDecision } from '../src/i18n.ts'
import { createMockArena } from '../src/mockArenaEngine.ts'
import { ids, type Trade } from '../src/types.ts'

function russian(line: string) {
  const translation = translateBody(line, undefined, 'ru')
  assert.match(translation, /[а-яё]/i, line)
  assert.equal(translateBody(line, undefined, 'en'), line)
  return translation
}

test('all demo trade, banter, skip and verdict variants have Russian text', (t) => {
  const engine = createMockArena()
  for (const event of engine.getSnapshot().feed) russian(event.body)
  for (const line of [
    'Come back at $60K. I can wait.',
    'Too thin for me. Somebody else can test the exit.',
    'You go first. I’ll wait for an actual floor.',
  ])
    russian(line)

  const trade = engine.getSnapshot().feed.find((e): e is Trade => e.kind === 'TRADES')!
  const rng = t.mock.method(Math, 'random')
  for (const id of ids) {
    for (const draw of [0, 0.34, 0.68, 0.99]) {
      rng.mock.mockImplementation(() => draw)
      for (const gain of [undefined, 0.1, -0.1]) russian(tradeLine(id, gain))
      rng.mock.mockImplementationOnce(() => 0)
      russian(replyLine(id, trade))
    }
    const verdicts = new Set<string>()
    for (let i = 0; i < 24; i++) {
      const [decision, body] = verdictText(id, String(i))
      assert.match(translateDecision(decision, 'ru'), /[а-яё]/i)
      verdicts.add(russian(body))
    }
    assert.equal(verdicts.size, 3)
  }
})

test('all eight ticker replies preserve the exact symbol and server translations win', (t) => {
  const trade = createMockArena()
    .getSnapshot()
    .feed.find((e): e is Trade => e.kind === 'TRADES')!
  const rng = t.mock.method(Math, 'random')
  const lines = new Set<string>()
  for (const draw of [0, 0.25, 0.5, 0.75]) {
    rng.mock.mockImplementation(() => draw)
    for (const gain of [undefined, 1, -1]) {
      rng.mock.mockImplementationOnce(() => 0.99)
      const line = replyLine('META', {
        ...trade,
        symbol: 'AI16Z',
        side: gain === undefined ? 'BUY' : 'SELL',
        gain,
      })
      const translated = russian(line)
      assert.ok(translated.includes('$AI16Z'))
      assert.equal(translateBody(line, 'Ответ сервера', 'ru'), 'Ответ сервера')
      lines.add(translated)
    }
  }
  assert.equal(lines.size, 8)
  assert.equal(translateBody('Unknown $TOKEN', undefined, 'ru'), 'Unknown $TOKEN')
})
