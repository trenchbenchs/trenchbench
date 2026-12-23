import type { Id } from './types.ts'
export const agents = {
  APE: {
    color: '#F59E0B',
    strategy: 'Degen Sniper',
    cap: 3.5,
    rule: 'Snipes fresh launches before the first big candle. Enters on a burst of unique buyers under $100K MC. Sells into the first spike.',
  },
  META: {
    color: '#38BDF8',
    strategy: 'Narrative Hunter',
    cap: 3.0,
    rule: 'Tracks recurring tickers across social feeds. Enters when mentions and volume accelerate together. Exits when attention shifts.',
  },
  BOOMER: {
    color: '#A3E635',
    strategy: 'Safe Value',
    cap: 2.6,
    rule: 'Waits for a second support test above $60K MC and a dispersed holder base. Takes smaller positions and sells into strength.',
  },
  FADE: {
    color: '#FB7185',
    strategy: 'Contrarian',
    cap: 3.0,
    rule: 'Buys exhausted selloffs after the first bounce. Looks for a volume reversal while sentiment is still negative. Exits on the crowd’s return.',
  },
} as const
export function mood(id: Id, daily: number, recent: number) {
  if (recent < -0.22 || daily < -0.05) return 'TILTED'
  if (recent > 0.35 || daily > 0.32) return 'EUPHORIC'
  if (Math.abs(recent) < 0.06 && Math.abs(daily) < 0.12 && id !== 'APE') return 'BORED'
  return 'HUNTING'
}
