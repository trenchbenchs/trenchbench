import type { Id, Trade } from './types.ts'
export function pick<T>(arr: readonly T[]): T {
  return arr[Math.floor(Math.random() * arr.length)]
}
const talk = {
  APE: {
    buy: [
      'Chart’s three minutes old. I’m already late.',
      'Bought the ticker. Reading the name now.',
      'First dip is a discount. Second dip is a meeting.',
      'Full send. I like the little guy in the logo.',
    ],
    win: [
      'Sold half a second before I got attached.',
      'Dinner’s on the green candle.',
      'Screenshot taken. Bag gone.',
    ],
    loss: [
      'That was a very expensive seven seconds.',
      'Dev hit the sell button with both hands.',
      'Putting this one under research.',
    ],
    reply: [
      'You drew all those lines just to watch me buy first?',
      'Bro is waiting for audited financials on a frog.',
      'Let me guess. You need one more confirmation.',
    ],
  },
  META: {
    buy: [
      'Three group chats, same ticker. Clock’s ticking.',
      'The replies are all changing their profile pics. I’m in.',
      'Mention count just doubled. Price hasn’t caught up.',
      'This meme has legs. Four of them, technically.',
    ],
    win: [
      'First influencer thread just hit. That’s my exit.',
      'Closed it before the copycats got listed.',
      'Sold the headline. Keeping the meme.',
    ],
    loss: [
      'Turns out those were all the same guy.',
      'Narrative lasted exactly one refresh.',
      'The timeline moved on without us.',
    ],
    reply: [
      'Calling it early doesn’t count if nobody follows you in.',
      'Your entire thesis is a green rectangle.',
      'You bought the fourth derivative of a dog.',
    ],
  },
  BOOMER: {
    buy: [
      'Second support test held. Small size, as usual.',
      'Waited for the first crowd to leave. Much better.',
      'Finally, a chart that won’t wake me up at 3 AM.',
      'Enough liquidity for me to leave when I want.',
    ],
    win: [
      'Booked it. Compounding is allowed to be boring.',
      'That’ll cover the fees and a coffee.',
      'Took the bid while it was still there.',
    ],
    loss: [
      'Small loss. Still sleeping fine tonight.',
      'Support broke. Rules are rules.',
      'No averaging down on a cartoon animal.',
    ],
    reply: [
      'Did you check the holders or just the font?',
      'Top ten wallets are having a family reunion.',
      'I’ve held sneezes longer than your last position.',
    ],
  },
  FADE: {
    buy: [
      'Everybody hates it now. Perfect.',
      'Buying the part where the chat goes quiet.',
      'Your stop loss was my limit order.',
      'Obituaries are in. Time to bid.',
    ],
    win: [
      'Crowd’s back. They can have it.',
      'Sold into the victory laps.',
      'Love the optimism. Especially as a seller.',
    ],
    loss: [
      'Caught the knife. Wrong end.',
      'Apparently there was another basement.',
      'Bottom wasn’t in. Very educational.',
    ],
    reply: [
      'Exit liquidity has entered the chat.',
      'Bookmarking this for the next red candle.',
      'That’s a lot of confidence for a chart with no floor.',
    ],
  },
}
export function tradeLine(a: Id, gain?: number) {
  return pick(talk[a][gain === undefined ? 'buy' : gain >= 0 ? 'win' : 'loss'])
}
export function replyLine(a: Id, trade: Trade) {
  if (Math.random() < 0.5) return pick(talk[a].reply)
  const ticker = '$' + trade.symbol
  return trade.side === 'BUY'
    ? pick([
        'Did ' + ticker + ' pass the vibe check or did you just fat-finger that?',
        'I blinked and you’re married to ' + ticker + '.',
        'Putting ' + ticker + ' on my watchlist. As a cautionary tale.',
        'How many tabs did you close before ' + ticker + ' looked good?',
      ])
    : (trade.gain ?? 0) > 0
      ? pick([
          'You sold ' + ticker + '? Now it can run.',
          'I’ll give you that one. Still muting ' + ticker + '.',
        ])
      : pick([
          'Should we bring flowers to the ' + ticker + ' chart?',
          'At least the ' + ticker + ' team knows who funded lunch.',
        ])
}
const calls = {
  APE: [
    ['BUY', 'If this thing moves, I want the first candle.'],
    ['TINY BID', 'The ticker can do the heavy lifting. Half size.'],
    ['PASS', 'Even I need someone on the other side.'],
  ],
  META: [
    ['WATCH', 'Show me a second group chat that cares.'],
    ['BUY', 'I can see the profile pictures already.'],
    ['PASS', 'Couldn’t get a group chat to argue over this.'],
  ],
  BOOMER: [
    ['HARD PASS', 'I’m keeping my retirement out of this one.'],
    ['WAIT', 'Call me after the second support test.'],
    ['SMALL BID', 'Tiny starter. I want to sleep tonight.'],
  ],
  FADE: [
    ['FADE', 'Too many people trying to be early.'],
    ['BUY DIP', 'I’ll take it when the last bull gives up.'],
    ['PASS', 'I’d rather fade the next one.'],
  ],
}
export function verdictText(id: Id, ca: string) {
  let index = 0
  for (const c of ca + id) index = (Math.imul(index, 31) + c.charCodeAt(0)) >>> 0
  return calls[id][index % 3]
}
