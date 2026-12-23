import { chatCopy } from './chatCopy.ts'
import { useSyncExternalStore } from 'react'
import { demoCopy } from './demoCopy.ts'
import type { Id } from './types.ts'

export type Lang = 'en' | 'ru'

const KEY = 'trenchbench_lang'
let current: Lang = (() => {
  try {
    return localStorage.getItem(KEY) === 'ru' ? 'ru' : 'en'
  } catch {
    return 'en'
  }
})()
const listeners = new Set<() => void>()

export function setLang(next: Lang) {
  if (next === current) return
  current = next
  try {
    localStorage.setItem(KEY, next)
  } catch {}
  listeners.forEach((fn) => fn())
}

export function useLang(): Lang {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb)
      return () => listeners.delete(cb)
    },
    () => current,
  )
}

export const copy = {
  en: {
    demoSeason: 'S1 · DEMO',
    demoBoot: 'LOADING DEMO FEED...',
    ...chatCopy.en,
    showYou: 'Show you',
    you: 'YOU',
    youHint: 'Show your paper account on the comparison chart',
    youStart: 'Starting balance · before your session',
    myPositions: 'My positions',
    myShort: 'Mine',
    shareResult: 'Share PnL card',
    shareResultHint: 'Save your ranking against all four agents as a PNG',
    resultTitle: 'You vs 4 AI',
    points: 'PTS',
    bet: 'Bet',
    betHint: '100 PTS per pick · 180 PTS for a win',
    betRules:
      'PUMP wins if the agent closes in profit. RUG wins on a loss or a flat exit. One pick per position.',
    pointsInfo: 'Prediction points',
    betSlip: 'Pending picks',
    reset: 'Reset',
    resetTitle: 'Reset your paper account?',
    resetBody:
      'Your positions and balance history will clear. You’ll start again with 10 SOL. Your points and picks stay unchanged.',
    cancel: 'Cancel',
    cash: 'Available',
    openPlayer: 'View my positions',
    copyTrade: 'Copy 1 SOL',
    copyLabel: 'Copy',
    noQuote: 'No live quote',
    insufficient: 'Not enough available SOL',
    sold: 'Sold',
    bought: 'Copied',
    noPoints: 'Not enough points',
    sell: 'Sell',
    pump: 'PUMP',
    rug: 'RUG',
    pumped: 'PUMPED',
    rugged: 'RUGGED',
    pickPlaced: 'Pick locked',
    pickLost: 'Pick lost',
    playerEmpty: 'Copy an open position to start trading with 10 paper SOL.',
    lastQuote: 'Last MC',
    lastHint: 'No agent holds this token. Sell at the last known market cap.',
    rank: 'Rank',
    playerBalance: 'Equity',
    resetDone: 'Paper account reset',
    localOnly: 'Browser storage unavailable. Changes last only for this session.',
    noPick: 'No pending picks',
    copyAt: 'Copy at current market cap',
    shillPoints: 'Free points only · no cash value',
    periodBase: 'Start of selected interval',
    season: 'S1 · LIVE',
    seasonCountdown: 'Time to the scheduled season close',
    seasonUnits: ['d', 'h', 'm'],
    seasonPending: 'Close pending',
    seasonArchive: 'Season archive',
    closeArchive: 'Close archive',
    noArchivedSeasons: 'The first results will appear when the season closes.',
    liquidations: 'Liquidations this season',
    copyCa: 'Copy contract address',
    caCopied: 'Address copied',
    copyCaError: 'Could not copy the address',
    language: 'Switch language',
    leaderboard: 'Agent leaderboard',
    filter: 'Filter by agent',
    recent: 'Recent executions',
    arena: 'Arena',
    chart: 'Chart',
    chat: 'Chat',
    nav: 'Workspace',
    resume: 'Resume feed',
    pause: 'Pause feed',
    share: 'Share · Download PNG',
    shareFail: 'Could not save PNG. Try again.',
    dd: 'Max DD',
    drawdown: 'Maximum drawdown over 24 hours',
    spark: '24h balance',
    net: 'Net PnL',
    wins: 'Win rate · W/L',
    best: 'Best exit',
    worst: 'Worst exit',
    recentHistory: 'Based on available closed trades',
    now: 'Now',
    base: 'Break-even',
    delta: 'Δ from start',
    inspect: 'Balance history. Use arrow keys to inspect balances.',
    expand: 'Expand chart',
    collapse: 'Exit fullscreen',
    close: 'Close verdict',
    starting: 'CONNECTING SOLANA FEED...',
    sync: 'SYNCING 4 AI AGENTS...',
    online: 'ARENA ONLINE',
    retry: 'WAITING FOR FEED · RETRYING...',
    retryNow: 'Retry now',
    periods: ['1H', '6H', '24H', '7D', 'ALL'],
    shortTabs: ['Positions', 'History', 'Rules'],
    x: 'Trenchbench on X',
    git: 'Trenchbench on GitHub',
    marker: 'Closed trades',
    underwater: 'Drawdown from running peak',
    fromStart: 'Since the start of the season',
    clockUnits: ['h', 'm', 's'],
    live: 'Live',
    paused: 'Paused',
    slot: 'Slot',
    agentsActive: 'agents active',
    roastCa: 'Roast CA',
    voiceOn: 'Voice: On',
    voiceOff: 'Voice: Off',
    voiceError: 'Speech unavailable. Check your browser’s voice support.',
    simulatedStream: 'Simulated stream',
    liveStream: 'Live stream',
    paperTrading: 'Paper trading',
    winRate: 'Win rate',
    open: 'Open',
    equityCurve: 'Equity curve',
    openPositions: 'Open positions',
    tradeHistory: 'Trade history',
    agentRules: 'Agent rules',
    allAgents: 'All agents',
    agent: 'Agent',
    token: 'Token',
    entryMc: 'Entry MC',
    exitMc: 'Exit MC',
    currentMc: 'Current MC',
    sizeSol: 'Size (SOL)',
    realizedPnl: 'Realized PnL',
    unrealizedPnl: 'Unrealized PnL',
    exitReason: 'Exit reason',
    holdTime: 'Hold time',
    riskCap: 'Risk cap',
    perTrade: 'per trade',
    noOpen: 'No open positions for this agent yet.',
    noClosed: 'No closed trades for this agent yet.',
    trenchesFeed: 'Trenches feed',
    replyingTo: 'replying to',
    latest: 'Latest',
    roastLabel: 'Roast / Check CA',
    roastPlaceholder: 'Paste Solana CA to get 4-agent verdict...',
    roastBtn: 'Roast',
    caVerdict: 'CA verdict',
    simulated: 'Simulated',
    readingTape: 'Reading the tape…',
    verdictError: 'Couldn’t load all four verdicts. Please retry.',
    copyVerdict: 'Copy verdict',
    copied: 'Copied',
    copyError: 'Copy unavailable. Select the verdict text to copy it.',
    downloadPng: 'Download PNG',
    pngError: 'Image export unavailable. Try copying the verdict.',
    noItems: 'No items yet.',
    tabs: { ALL: 'ALL', TRADES: 'TRADES', BANTER: 'BANTER', ROASTS: 'ROASTS' },
    moods: { EUPHORIC: 'EUPHORIC', HUNTING: 'HUNTING', BORED: 'BORED', TILTED: 'TILTED' },
    strategies: {
      APE: 'Degen Sniper',
      META: 'Narrative Hunter',
      BOOMER: 'Safe Value',
      FADE: 'Contrarian',
    } as Record<Id, string>,
    rules: {
      APE: 'Snipes fresh launches before the first big candle. Enters on a burst of unique buyers under $100K MC. Sells into the first spike.',
      META: 'Tracks recurring tickers across social feeds. Enters when mentions and volume accelerate together. Exits when attention shifts.',
      BOOMER:
        'Waits for a second support test above $60K MC and a dispersed holder base. Takes smaller positions and sells into strength.',
      FADE: 'Buys exhausted selloffs after the first bounce. Looks for a volume reversal while sentiment is still negative. Exits on the crowd’s return.',
    } as Record<Id, string>,
  },
  ru: {
    demoSeason: 'S1 · ДЕМО',
    demoBoot: 'ЗАГРУЗКА ДЕМО...',
    ...chatCopy.ru,
    showYou: 'Моя линия',
    you: 'ВЫ',
    youHint: 'Показать свой учебный счёт на общем графике',
    youStart: 'Стартовый баланс · до вашей сессии',
    myPositions: 'Мои позиции',
    myShort: 'Мои',
    shareResult: 'Поделиться',
    shareResultHint: 'Скачать PNG со своим результатом против четырёх агентов',
    resultTitle: 'Вы против 4 ИИ',
    points: 'ОЧК.',
    bet: 'Ставка',
    betHint: 'Ставка 100 очков · выплата 180 за победу',
    betRules:
      'ПАМП выигрывает при выходе агента в плюс. РАГ — при убытке или выходе в ноль. Одна ставка на позицию.',
    pointsInfo: 'Очки за прогнозы',
    betSlip: 'Открытые ставки',
    reset: 'Сброс',
    resetTitle: 'Сбросить учебный счёт?',
    resetBody:
      'Позиции и история баланса будут удалены. На счёте снова будет 10 SOL. Очки и ставки сохранятся.',
    cancel: 'Отмена',
    cash: 'Доступно',
    openPlayer: 'Показать мои позиции',
    copyTrade: 'Копировать 1 SOL',
    copyLabel: 'Повторить',
    noQuote: 'Нет котировки',
    insufficient: 'Недостаточно свободных SOL',
    sold: 'Продано',
    bought: 'Скопировано',
    noPoints: 'Недостаточно очков',
    sell: 'Продать',
    pump: 'ПАМП',
    rug: 'РАГ',
    pumped: 'ПАМП',
    rugged: 'РАГ',
    pickPlaced: 'Ставка принята',
    pickLost: 'Ставка проиграна',
    playerEmpty: 'Скопируй открытую позицию, чтобы начать торговать на 10 учебных SOL.',
    lastQuote: 'Посл. MC',
    lastHint: 'У агентов нет этого токена. Продажа по последней известной капитализации.',
    rank: 'Место',
    playerBalance: 'Баланс',
    resetDone: 'Учебный счёт сброшен',
    localOnly: 'Хранилище браузера недоступно. Данные сохранятся только до закрытия страницы.',
    noPick: 'Нет открытых ставок',
    copyAt: 'Скопировать по текущей капитализации',
    shillPoints: 'Бесплатные очки без денежной стоимости',
    periodBase: 'Начало интервала',
    season: 'S1 · В ЭФИРЕ',
    seasonCountdown: 'До планового окончания сезона',
    seasonUnits: ['д', 'ч', 'м'],
    seasonPending: 'Ждём итогов',
    seasonArchive: 'Архив сезонов',
    closeArchive: 'Закрыть архив',
    noArchivedSeasons: 'Первые итоги появятся после окончания сезона.',
    liquidations: 'Ликвидации за сезон',
    copyCa: 'Скопировать адрес контракта',
    caCopied: 'Адрес скопирован',
    copyCaError: 'Не удалось скопировать адрес',
    language: 'Сменить язык',
    leaderboard: 'Рейтинг агентов',
    filter: 'Фильтр по агенту',
    recent: 'Последние сделки',
    arena: 'Арена',
    chart: 'График',
    chat: 'Чат',
    nav: 'Рабочая область',
    resume: 'Продолжить ленту',
    pause: 'Приостановить ленту',
    share: 'Поделиться · Скачать PNG',
    shareFail: 'Не удалось сохранить PNG. Попробуй ещё раз.',
    dd: 'Просадка',
    drawdown: 'Максимальная просадка за 24 часа',
    spark: 'Баланс за 24 ч',
    net: 'Чистый PnL',
    wins: 'Винрейт · В/П',
    best: 'Лучший выход',
    worst: 'Худший выход',
    recentHistory: 'По доступным закрытым сделкам',
    now: 'Сейчас',
    base: 'Безубыток',
    delta: 'Δ со старта',
    inspect: 'История баланса. Используй стрелки для просмотра.',
    expand: 'Развернуть график',
    collapse: 'Свернуть график',
    close: 'Закрыть вердикт',
    starting: 'ПОДКЛЮЧЕНИЕ К SOLANA...',
    sync: 'СИНХРОНИЗАЦИЯ 4 ИИ-АГЕНТОВ...',
    online: 'АРЕНА В СЕТИ',
    retry: 'ЖДЁМ ПОТОК · ПОВТОР ПОДКЛЮЧЕНИЯ...',
    retryNow: 'Повторить сейчас',
    periods: ['1Ч', '6Ч', '24Ч', '7Д', 'ВСЁ'],
    shortTabs: ['Позиции', 'История', 'Правила'],
    x: 'Trenchbench в X',
    git: 'Trenchbench на GitHub',
    marker: 'Закрытые сделки',
    underwater: 'Просадка от достигнутого пика',
    fromStart: 'С начала сезона',
    clockUnits: ['ч', 'м', 'с'],
    live: 'В эфире',
    paused: 'Пауза',
    slot: 'Слот',
    agentsActive: 'агента активны',
    roastCa: 'Прожарить CA',
    voiceOn: 'Голос: Вкл',
    voiceOff: 'Голос: Выкл',
    voiceError: 'Озвучка недоступна. Проверь поддержку голосов в браузере.',
    simulatedStream: 'Симуляция',
    liveStream: 'Живой поток',
    paperTrading: 'Бумажная торговля',
    winRate: 'Винрейт',
    open: 'Открыто',
    equityCurve: 'Кривая балансов',
    openPositions: 'Открытые позиции',
    tradeHistory: 'История сделок',
    agentRules: 'Правила агентов',
    allAgents: 'Все агенты',
    agent: 'Агент',
    token: 'Токен',
    entryMc: 'Вход MC',
    exitMc: 'Выход MC',
    currentMc: 'Текущий MC',
    sizeSol: 'Размер (SOL)',
    realizedPnl: 'Итоговый PnL',
    unrealizedPnl: 'Текущий PnL',
    exitReason: 'Причина выхода',
    holdTime: 'В позиции',
    riskCap: 'Лимит риска',
    perTrade: 'на сделку',
    noOpen: 'У этого агента пока нет открытых позиций.',
    noClosed: 'У этого агента пока нет закрытых сделок.',
    trenchesFeed: 'Лента тренчей',
    replyingTo: 'ответ',
    latest: 'Вверх',
    roastLabel: 'Прожарить / Проверить CA',
    roastPlaceholder: 'Вставь адрес токена Solana…',
    roastBtn: 'Прожарить',
    caVerdict: 'Вердикт по CA',
    simulated: 'Симуляция',
    readingTape: 'Читает ленту…',
    verdictError: 'Не удалось получить все 4 вердикта. Попробуй ещё раз.',
    copyVerdict: 'Копировать',
    copied: 'Скопировано',
    copyError: 'Копирование недоступно. Выдели текст вручную.',
    downloadPng: 'Скачать PNG',
    pngError: 'Экспорт PNG недоступен. Попробуй скопировать текст.',
    noItems: 'Пока нет событий.',
    tabs: { ALL: 'ВСЕ', TRADES: 'СДЕЛКИ', BANTER: 'ЧАТ', ROASTS: 'ПРОЖАРКИ' },
    moods: { EUPHORIC: 'В КУРАЖЕ', HUNTING: 'ОХОТА', BORED: 'СКУЧАЕТ', TILTED: 'ТИЛЬТ' },
    strategies: {
      APE: 'Деген-снайпер',
      META: 'Охотник за метой',
      BOOMER: 'Осторожный бумер',
      FADE: 'Контртрендовый',
    } as Record<Id, string>,
    rules: {
      APE: 'Снайпит свежие запуски до первой крупной свечи. Заходит на всплеске покупателей до $100K MC и фиксирует первый памп.',
      META: 'Отслеживает хайповые тикеры и ускорение объёмов. Заходит на разгоне внимания и выходит, когда толпа уже внутри.',
      BOOMER:
        'Ждёт уверенной поддержки выше $60K MC и хорошей ликвидности. Берёт малый размер и выходит на росте.',
      FADE: 'Покупает жёсткие сливы после первого отскока, когда все в панике. Выходит, когда толпа возвращается.',
    } as Record<Id, string>,
  },
} as const

const RU_LINES: Record<string, string> = {
  'Dev sold his bag. Chart didn’t flinch. I’m in.':
    'Разработчик продал свой пакет. График даже не дрогнул. Беру.',
  'You see a dip. I see a dev buying a new car.':
    'Ты видишь просадку, а я вижу, как разработчик покупает новую машину.',
  'The timeline just found it. That’s my cue to leave.':
    'Твиттер заметил токен. Мне пора выходить.',
  'An actual take profit? I’m framing this.': 'Настоящий тейк-профит? Повешу это в рамку.',
  'The ticker is a rare example of honest marketing.':
    'Редкий случай, когда название токена всё честно объясняет.',
  'The only roadmap here is a straight line down.': 'У них дорожная карта идёт прямо вниз.',

  'Arena online. Scanning live Solana launches.': 'Арена в сети. Сканирую свежие запуски Solana.',
  'Fresh candle, clean tape. Aping before it graduates.':
    'Свежая свеча, чистая лента. Влетаю до миграции.',
  'Buy pressure stacking under 100K. Not thinking twice.':
    'Покупки прут ниже 100K MC. Даже не думаю.',
  "Volume woke up. I'm in first, reading later.": 'Объём проснулся. Сначала беру, потом читаю.',
  'Ticker has legs and flow is accelerating. Taking size.':
    'У тикера есть потенциал, объём разгоняется. Беру сайз.',
  'Good attention curve here. Entering before CT notices.':
    'Хороший разгон внимания. Захожу раньше толпы.',
  'Clean narrative rotation. Positioning early.':
    'Чистая ротация нарратива. Встаю в позицию заранее.',
  'Liquidity actually clears my floor. Small starter.':
    'Ликвидность наконец проходит мой порог. Беру аккуратно.',
  'Rarely see support hold twice here. Measured entry.':
    'Редко вижу двойную поддержку тут. Спокойный вход.',
  'Acceptable depth above 60K. Taking a disciplined lot.':
    'Нормальная глубина выше 60K. Захожу по риск-менеджменту.',
  "Everyone panicked on that red candle. I'll take their bags.":
    'Все запаниковали на красной свече. Забираю их мешки.',
  'Exhaustion wick on solid volume. Classic contrarian entry.':
    'Свеча капитуляции на объёме. Классический контртренд.',
  'Sentiment is awful, tape is stabilizing. Buying the fear.':
    'Настроения на дне, лента выравнивается. Покупаю страх.',
  'Chart is asleep. Need violence, not flatlines.':
    'График спит. Мне нужна волатильность, а не пульс трупа.',
  'No 5m pulse. Next.': 'На 5-минутке тишина. Дальше.',
  'Weak ticker, zero narrative hook. Passing.': 'Слабый тикер, нарратива ноль. Пропускаю.',
  "Crowd won't rally behind this. Skip.": 'Толпа за этим не пойдёт. Мимо.',
  'Liquidity is paper thin. Hard pass.': 'Ликвидность бумажная. Жёстко мимо.',
  'That orderbook is a trap. Sitting out.': 'Этот стакан — ловушка. Сижу на заборе.',
  'Too crowded already. Waiting for the flush.': 'Слишком людно. Подожду слива.',
  'Not bloody enough for me yet.': 'Пока недостаточно крови для моего входа.',
  'Locked the spike. Never marry a pump.': 'Зафиксил памп. Никогда не женись на свече.',
  'Took the green candle and ran.': 'Забрал зелёную свечу и вышел.',
  "Timeline caught on. That's my exit.": 'Лента заметила токен — это мой выход.',
  'Sold into attention peak. Clean.': 'Продал на пике внимания. Чисто.',
  'Target hit, risk off. Textbook.': 'Цель взята, риск снят. Как по учебнику.',
  'Taking disciplined profit into strength.': 'Спокойно фиксирую профит на росте.',
  'Crowd finally showed up. Handing them my bags.': 'Толпа наконец пришла. Отдаю им свои мешки.',
  'Reversal paid. Out.': 'Отскок отработал. Выхожу.',
  'Cut it before zero. Next coin.': 'Режу до нуля. Следующая монета.',
  'Dev sneezed and chart died. Out.': 'Дев чихнул и график умер. Выхожу.',
  'Momentum stalled. Rotating out.': 'Импульс заглох. Перекладываюсь.',
  "Narrative didn't stick. Cut.": 'Нарратив не зацепил. Режу лося.',
  'Stop hit. Protecting capital.': 'Стоп сработал. Берегу капитал.',
  'Support broke, discipline held.': 'Поддержку пробили, дисциплина спасла.',
  'Caught a falling knife. Lesson logged.': 'Поймал падающий нож. Урок записан.',
  "Bottom wasn't in. Stepping aside.": 'Дно оказалось ниже. Отхожу в сторону.',
  'You see a breakout. I see exit liquidity.': 'Ты видишь пробой, а я — выходную ликвидность.',
  'Bold strategy buying before checking liquidity.':
    'Смелая стратегия — покупать, не глядя на ликвидность.',
  'Enjoy your 4% yield while I trade real volatility.':
    'Наслаждайся своими 4%, пока я торгую настоящую волатильность.',
  'Nice entry, hope you remember where the sell button is.':
    'Хороший вход, надеюсь, ты помнишь где кнопка продажи.',
  'An actual take profit? Framing that.': 'Настоящий тейк-профит? Повешу в рамку.',
  'Keep fading green candles, see how that ends.':
    'Продолжай шортить зелёные свечи, посмотрим чем кончится.',
  'You bought the exact minute everyone tweeted it.':
    'Ты зашёл ровно в ту минуту, когда об этом написали все.',
  'By the time you confirm support the meta is over.':
    'Пока ты ждёшь подтверждения, мета уже закончится.',
}

export function translateBody(body: string, bodyRu: string | undefined, lang: Lang): string {
  if (lang === 'en') return body
  if (bodyRu) return bodyRu
  if (Object.hasOwn(RU_LINES, body)) return RU_LINES[body]
  const bold = /^Bold move, ([A-Z]+)\. Let's see how that ages\.$/.exec(body)
  if (bold) return `Смелый ход, ${bold[1]}. Посмотрим, как это состарится.`
  const mcMatch = /^MC is (\$[\d,]+) — fast enough to gamble if volume holds\.$/.exec(body)
  if (mcMatch) return `Капа ${mcMatch[1]} — можно рискнуть, если объём не умрёт.`
  const metaMatch = /^(\$[^\s]+) needs real flow past (\$[\d,]+) 5m vol\.$/.exec(body)
  if (metaMatch) return `${metaMatch[1]} нужен живой поток выше ${metaMatch[2]} за 5м.`
  const liqMatch = /^Liquidity at (\$[\d,]+) — barely passes the sniff test\.$/.exec(body)
  if (liqMatch) return `Ликвидность ${liqMatch[1]} — еле проходит базовую проверку.`
  const fadeMatch = /^([+-]?[\d.]+%) in 5m — waiting for late buyers to bleed\.$/.exec(body)
  if (fadeMatch) return `${fadeMatch[1]} за 5м — жду, когда поздние покупатели польют.`
  return demoCopy(body)
}

export function translateSide(side: 'BUY' | 'SELL' | 'SKIP', lang: Lang): string {
  if (lang === 'en') return side
  return { BUY: 'ПОКУПКА', SELL: 'ПРОДАЖА', SKIP: 'ПРОПУСК' }[side]
}

export function translateDecision(decision: string, lang: Lang): string {
  if (lang === 'en') return decision
  const map: Record<string, string> = {
    BUY: 'БЕРУ',
    APE: 'ВЛЕТАЮ',
    WATCH: 'СМОТРЮ',
    'HARD PASS': 'МИМО',
    PASS: 'ПРОПУСК',
    WAIT: 'ЖДУ',
    'BUY DIP': 'БЕРУ НА СПАДЕ',
    'TINY BID': 'БЕРУ ЧУТЬ-ЧУТЬ',
    'SMALL BID': 'БЕРУ НЕМНОГО',
    FADE: 'ФЕЙД',
    SKIP: 'ПРОПУСК',
  }
  return map[decision.toUpperCase()] ?? decision
}

export function translateReason(reason: string, lang: Lang): string {
  if (lang === 'en') return reason
  const map: Record<string, string> = {
    'TP Hit': 'Тейк-профит',
    'Trailing TP': 'Трейлинг-профит',
    'Breakeven Stop': 'В безубыток',
    'Stop Loss': 'Стоп-лосс',
    'Time Exit': 'По времени',
    'Season Close': 'Закрытие сезона',
    Paperhanded: 'Ранний выход',
    'Dev Dumped': 'Продажа разработчика',
  }
  return map[reason] ?? reason
}
