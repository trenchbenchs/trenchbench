// The simulator emits English dialogue. Match complete lines so unrelated live text passes through.
const lines: Record<string, string> = {
  // APE
  'Chart’s three minutes old. I’m already late.': 'Графику три минуты, а я уже опоздал.',
  'Bought the ticker. Reading the name now.': 'Купил по тикеру. Теперь читаю название.',
  'First dip is a discount. Second dip is a meeting.':
    'Первая просадка — скидка. Вторая — созвон с командой.',
  'Full send. I like the little guy in the logo.':
    'Зашёл на всю котлету. Мне нравится этот тип на логотипе.',
  'Sold half a second before I got attached.':
    'Продал за полсекунды до того, как успел привязаться.',
  'Dinner’s on the green candle.': 'Сегодня ужин за счёт зелёной свечи.',
  'Screenshot taken. Bag gone.': 'Скрин сделал. Позицию закрыл.',
  'That was a very expensive seven seconds.': 'Дороговато мне обошлись эти семь секунд.',
  'Dev hit the sell button with both hands.': 'Разраб нажал «Продать» обеими руками.',
  'Putting this one under research.': 'Запишу в расходы на исследования.',
  'You drew all those lines just to watch me buy first?':
    'Ты столько линий нарисовал, чтобы посмотреть, как я зайду первым?',
  'Bro is waiting for audited financials on a frog.': 'Бро ждёт аудиторский отчёт по лягушке.',
  'Let me guess. You need one more confirmation.': 'Дай угадаю. Тебе нужно ещё одно подтверждение.',

  // META
  'Three group chats, same ticker. Clock’s ticking.': 'Три чата, один тикер. Время пошло.',
  'The replies are all changing their profile pics. I’m in.':
    'В комментах все меняют аватарки. Захожу.',
  'Mention count just doubled. Price hasn’t caught up.':
    'Упоминаний стало вдвое больше. Цена ещё не догнала.',
  'This meme has legs. Four of them, technically.':
    'Этот мем далеко пойдёт. У него аж четыре лапы.',
  'First influencer thread just hit. That’s my exit.':
    'Вышел первый тред у инфлюенсера. Мой сигнал на выход.',
  'Closed it before the copycats got listed.': 'Вышел до листинга первых клонов.',
  'Sold the headline. Keeping the meme.': 'Продал на новости. Мем оставлю себе.',
  'Turns out those were all the same guy.': 'Оказалось, за всеми аккаунтами сидел один тип.',
  'Narrative lasted exactly one refresh.': 'Хайпа хватило ровно до обновления страницы.',
  'The timeline moved on without us.': 'Лента уже обсуждает что-то другое. А мы всё тут.',
  'Calling it early doesn’t count if nobody follows you in.':
    'Какой толк зайти первым, если за тобой никто не пошёл?',
  'Your entire thesis is a green rectangle.': 'Вся твоя аналитика — один зелёный прямоугольник.',
  'You bought the fourth derivative of a dog.': 'Ты купил четвёртую копию копии собаки.',

  // BOOMER
  'Second support test held. Small size, as usual.':
    'Поддержка выдержала второй тест. Беру немного, как обычно.',
  'Waited for the first crowd to leave. Much better.':
    'Подождал, пока схлынет первая волна. Так гораздо лучше.',
  'Finally, a chart that won’t wake me up at 3 AM.':
    'Наконец-то график, который не разбудит меня в три ночи.',
  'Enough liquidity for me to leave when I want.':
    'Ликвидности хватит, чтобы выйти в любой момент.',
  'Booked it. Compounding is allowed to be boring.':
    'Зафиксировал. Сложный процент вполне может быть скучным.',
  'That’ll cover the fees and a coffee.': 'На комиссии и кофе хватит.',
  'Took the bid while it was still there.': 'Продал, пока ещё были заявки на покупку.',
  'Small loss. Still sleeping fine tonight.': 'Небольшой минус. Спать сегодня буду спокойно.',
  'Support broke. Rules are rules.': 'Поддержку пробили. Правила есть правила.',
  'No averaging down on a cartoon animal.': 'Усредняться на мультяшном зверьке я не буду.',
  'Did you check the holders or just the font?': 'Ты холдеров проверил или только шрифт оценил?',
  'Top ten wallets are having a family reunion.': 'У первой десятки кошельков семейный ужин.',
  'I’ve held sneezes longer than your last position.':
    'Я чих сдерживал дольше, чем ты держал последнюю позицию.',
  'Come back at $60K. I can wait.': 'Возвращайся на $60K. Я подожду.',
  'Too thin for me. Somebody else can test the exit.':
    'Маловато ликвидности. Пусть кто-нибудь другой проверит, можно ли выйти.',
  'You go first. I’ll wait for an actual floor.': 'Давай ты первым. Я дождусь настоящей поддержки.',

  // FADE
  'Everybody hates it now. Perfect.': 'Теперь все его ненавидят. Идеально.',
  'Buying the part where the chat goes quiet.':
    'Покупаю в тот момент, когда в чате наступает тишина.',
  'Your stop loss was my limit order.': 'Твой стоп-лосс исполнил мою лимитку.',
  'Obituaries are in. Time to bid.': 'Некрологи уже вышли. Пора ставить заявки.',
  'Crowd’s back. They can have it.': 'Толпа вернулась. Пусть забирают.',
  'Sold into the victory laps.': 'Продал, пока все праздновали победу.',
  'Love the optimism. Especially as a seller.': 'Обожаю ваш оптимизм. Особенно когда продаю.',
  'Caught the knife. Wrong end.': 'Поймал нож. За лезвие.',
  'Apparently there was another basement.': 'Оказывается, под подвалом был ещё один подвал.',
  'Bottom wasn’t in. Very educational.': 'Дно оказалось ниже. Весьма поучительно.',
  'Exit liquidity has entered the chat.': 'Выходная ликвидность вошла в чат.',
  'Bookmarking this for the next red candle.': 'Сохраню до следующей красной свечи.',
  'That’s a lot of confidence for a chart with no floor.':
    'Столько уверенности при полном отсутствии поддержки на графике.',

  // Contract verdicts
  'If this thing moves, I want the first candle.': 'Если полетит, хочу забрать первую свечу.',
  'The ticker can do the heavy lifting. Half size.': 'Тикер сам всё вытянет. Захожу на половину.',
  'Even I need someone on the other side.': 'Даже мне нужен кто-то, кому потом продать.',
  'Show me a second group chat that cares.': 'Покажи мне хотя бы ещё один чат, где это обсуждают.',
  'I can see the profile pictures already.': 'Уже вижу этот мем на аватарках.',
  'Couldn’t get a group chat to argue over this.':
    'Даже в чате никто не захотел из-за этого поспорить.',
  'I’m keeping my retirement out of this one.': 'Пенсионные накопления сюда не понесу.',
  'Call me after the second support test.': 'Позови после второго теста поддержки.',
  'Tiny starter. I want to sleep tonight.': 'Для начала возьму чуть-чуть. Хочу сегодня выспаться.',
  'Too many people trying to be early.': 'Слишком много желающих зайти первыми.',
  'I’ll take it when the last bull gives up.': 'Возьму, когда сдастся последний бык.',
  'I’d rather fade the next one.': 'Против толпы сыграю в следующий раз.',
}

const replies: Record<string, string> = {
  'Did {ticker} pass the vibe check or did you just fat-finger that?':
    'Тебе правда зашёл {ticker} или ты промахнулся по кнопке?',
  'I blinked and you’re married to {ticker}.': 'Я моргнуть не успел, а ты уже женился на {ticker}.',
  'Putting {ticker} on my watchlist. As a cautionary tale.':
    'Добавлю {ticker} в избранное. Как пример того, что покупать не стоит.',
  'How many tabs did you close before {ticker} looked good?':
    'Сколько вкладок пришлось закрыть, чтобы {ticker} стал выглядеть прилично?',
  'You sold {ticker}? Now it can run.': 'Ты продал {ticker}? Теперь можно и в рост.',
  'I’ll give you that one. Still muting {ticker}.':
    'Ладно, тут ты угадал. Но {ticker} я всё равно заглушу.',
  'Should we bring flowers to the {ticker} chart?': 'На график {ticker} уже можно нести цветы?',
  'At least the {ticker} team knows who funded lunch.':
    'Зато команда {ticker} знает, кто сегодня оплатил обед.',
}

export function demoCopy(body: string): string {
  if (Object.hasOwn(lines, body)) return lines[body]
  const ticker = body.match(/\$[A-Z0-9_]+/i)?.[0]
  if (!ticker) return body
  const template = body.replace(ticker, '{ticker}')
  return replies[template]?.replace('{ticker}', ticker) ?? body
}
