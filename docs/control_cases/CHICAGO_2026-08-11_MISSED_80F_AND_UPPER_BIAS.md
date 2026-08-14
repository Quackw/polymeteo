# Чикаго / KORD — 2026-08-11, пропущенный 80–81°F и повторный верхний перекос

## Что проверяем

**Claim under test:** Polymeteo мог причинно, по своей тогдашней модели и с
фиксированным `$1` размером войти в будущий победивший `YES 80–81°F` до
финального вертикального движения.

**Вердикт: CONTRADICTED.** Правильная корзина была видна в сохранённых книгах,
но модель не считала её выгодной: в `08:25 America/Chicago` она давала
`P80=20.74%`, ниже `P82=26.05%`, и купила дешёвый `YES 84–85°F` по `5¢`.
В `15:00 local` распределение снова было смещено вверх: `P80=21.09%`,
`P82=27.36%`, `P84=22.70%`, после чего система купила `YES 82–83°F` по
`15¢`. Отдельный кандидат на победителя появился лишь в `16:20 local` при
ask/VWAP `86¢`, нулевой модельной вероятности и `1.16 shares` против
минимума `5`; он был корректно отклонён относительно этих входных данных.

То есть победитель был пропущен прежде всего **из-за слишком горячего
распределения и отсутствия центрального receiver-механизма**, а не из-за
одного слишком строгого фильтра. Ограничение fixed `$1` стало вторым барьером
только поздно, когда цена уже выросла.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `b320e8ca...0ca35` | `80–81°F` закончил на 100%; `76–77°F` поздно кратко поднимался примерно к 30%, затем ушёл в 0 | Screenshot / medium; точный cursor и timezone графика отсутствуют |
| `official_weather_closeouts.json`, `KORD|2026-08-11` | exact KORD Chicago/O'Hare, native F, official max `81°F`, first max `16:51 local`, 39 station observations | Retained official closeout / high |
| тот же passport | WU daily summary сообщил `82°F`, но station observations сообщили `81°F`; для frozen market result выбран точный station series | Conflicting primary evidence preserved / high |
| `weather_reprice_strategy_lab_v1/state.json` | шесть signal entry groups, пять уникальных экономических входов после дедупликации одинакового 82-book/time; позиции только в 76, 82 и 84, ни одной в 80 | Frozen paper state / high |
| сохранённые evaluations | вероятности, книги, комиссии, min order и причины позднего отказа по YES80 | Frozen causal receipts / high |

Скриншот сохранён приложением `2026-08-12T14:49:59+0300`; это время файла,
не время точек графика. Серверные артефакты использованы из frozen-копии,
снятую ранее с точного runtime; текущая доступность runtime этим кейсом не
проверялась.

## Хронология

| UTC / Chicago local | Что было известно | Рынок / модель | Действие | Оценка |
|---|---|---|---|---|
| 10 Aug 19:25:57 / 14:25:57 | будущий station-day ещё далеко от закрытия | YES76 ask/VWAP `9.09¢`, P=`14.09%` | `EARLY_RUN_MATCHED` купил YES76 | Ранняя дешёвая, но неверная корзина |
| 11 Aug 13:25:31 / 08:25:31 | running max `24.44°C/76°F`, `BEFORE_EXPECTED_WINDOW`, `HEATING_LIMITED` | P80 `20.74%`, P82 `26.05%`, P84 `21.63%`; YES84 ask `5¢` | `MODEL_REVISION` купил YES84 | Value selection предпочёл дешёвый верхний хвост центральной корзине |
| 14:41:02 / 09:41:02 | winner ещё неизвестен | YES76 executable bid `15¢` | TP25 закрыл YES76 `+$0.53385` | Удачный reprice-exit, но official HOLD проиграл бы `$1.04545` |
| 19:50:28 / 14:50:28 | дневной max ещё ниже winner | YES84 ask `4¢`, P=`22.70%` | `PERSISTENT_VALUE_TOP2` снова купил YES84 | Повтор upper-tail value trap |
| 20:00:31 / 15:00:31 | running max `25°C/77°F`, `EXPECTED_PEAK_WINDOW`, `HEATING_LIMITED`; forecast mean `82.14°F` | P80 `21.09%`, P82 `27.36%`, P84 `22.70%`; YES82 ask `15¢` | `PERSISTENT_VALUE_TOP2` купил YES82 | Ключевой mis-centering: до winner нужно +3–4°F, до 82–83 нужно +5–6°F |
| 20:25 local, bounded | running max вырос до `78°F` | P80 `21.81%`, P82 `29.45%`, P84 `24.13%`; правильная книга была уже примерно bid `27–32¢` / ask `45¢` | winner не выбран | Даже до lock модель оценивала 80 ниже рынка; это не доказанный value entry |
| 20:55:53 / 15:55:53 | официальный 81°F ещё не наблюдался | YES82 дал краткий executable exit | один вход YES82 мог выйти максимум `+$0.23750` | Reprice был доступен, но официальный HOLD проиграл |
| 21:20:31 / 16:20:31 | до first official81 остаётся `30м29с` | YES80 bid `76¢`, ask/VWAP `86¢`; P=`0`; `$1` даёт `1.16 shares < 5` | `REMAINING_HEAT_BUDGET` observation-only | Поздно; price cap, min order и отрицательный expected edge |
| 21:51 / 16:51 | KORD впервые печатает официальный daily max `81°F` | winner физически подтверждён | paper YES80 отсутствует | Timing edge утрачен |
| 22:35:29 / 17:35:29 | 81°F уже достигнут; для 82–83 нужен ещё шаг | P82 `35.58%`, ask/VWAP `6.93¢` | две семьи создали один и тот же экономический YES82 exposure | Дублирование и post-hit overshoot error |
| после закрытия | station observations max `81°F`; daily summary конфликтует с `82°F` | YES80–81 →100%, остальные выбранные YES →0 | все official HOLD выбранных YES проиграли | Outcome verified по frozen station-series contract |

Точка `20:25 local` является bounded book reconstruction из сохранённого
same-generation контекста, а не точкой, считанной со скриншота. Exact depth
для гипотетического входа по `45¢` не сохранена, поэтому fill там не PROVEN.

## Что система действительно сделала

В state есть шесть signal entry groups, но `PEAK_TRANSITION` и
`PRICE_RECHECK_REACHED` открыли один и тот же token по одному book/time.
После экономической дедупликации остаётся пять входов:

| Семья | Корзина | Вход local | Средняя ask | Official HOLD | Лучший доказанный ранний выход |
|---|---:|---:|---:|---:|---:|
| EARLY_RUN_MATCHED | 76–77°F | Aug10 14:25 | `9.09¢` | `-$1.04545` | `+$0.53385` |
| MODEL_REVISION | 84–85°F | 08:25 | `5¢` | `-$1.04750` | `-$0.28590` |
| PERSISTENT_VALUE_TOP2 | 84–85°F | 14:50 | `4¢` | `-$1.04800` | `-$0.33437` |
| PERSISTENT_VALUE_TOP2 | 82–83°F | 15:00 | `15¢` | `-$1.04250` | `+$0.23750` |
| PEAK/PRICE_RECHECK, dedup | 82–83°F | 17:35 | `6.93¢` | `-$1.04654` | `-$0.84064` |

Итог важен: **ни один причинный paper-вход не выбрал официальный winner**.
Два положительных ранних выхода — это прибыль от временной переоценки
проигрывающих корзин, а не доказательство правильного прогноза maximum.

## Три преимущества

| Edge | Есть? | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **нет** | модель систематически ставила P82/P84 выше P80 при max77–78°F и heating-limited | правильный station outcome известен; summary conflict не был причиной раннего решения |
| Timing | **нет для winner** | первая формальная оценка YES80 пришла лишь за30м до official81, уже по86¢ | более ранняя книга была видна, но не выбрана формулой |
| Execution | **нет для fixed `$1` winner** | поздний `$1` fill давал1.16 shares при min5 | для ранней ask45¢ нужно минимум около `$2.25`, но exact depth не сохранена |

Классификация: **winner missed by logic/calibration; later seen and correctly
filtered under the frozen `$1` execution contract**.

## Почему модель выбрала всё, кроме победителя

Архитектура оптимизировала `probability minus cheap ask`. Поэтому верхние
корзины по `4–15¢` выглядели выгоднее, даже когда физически находились дальше
от уже достигнутого максимума. В `15:00` рынок просил около `45¢` за
80–81°F, а модель давала лишь `21%`; это не фильтр отрезал хорошую сделку —
сама probability surface не распознала центральный receiver.

Далее сработал второй дефект: после достижения `81°F` unconditional P82
осталась большой, и две семьи одновременно купили одинаковый hotter token.
Это тот же post-hit overshoot вопрос, который уже проявился в Нью-Йорке с
ошибочным поздним YES88 после достигнутого 87°F.

## Альтернативные объяснения

| Объяснение | За | Против | Ранг |
|---|---|---|---|
| Run-matched distribution была смещена вверх | P82/P84 выше P80 в двух ранних причинных срезах; forecast mean около82°F; все выбранные upper baskets проиграли | один KORD day не даёт общей частоты | 1 |
| Дешёвые хвосты были рациональными reprice trades | YES76 и один YES82 действительно дали положительные ранние exits | остальные не дали; winner не выбран; HOLD всех проиграл | 2 |
| WU summary 82°F означает, что система была права | summary действительно конфликтует со station max81 | ранние решения предшествовали summary; frozen contract и market winner используют KORD observations81 | не причина входа |
| Скриншот визуально искажает цену | нет cursor/timezone и часть корзин скрыта | ключевые entry books и probabilities сохранены отдельно | не объясняет архитектуру |

## Повторяемость

Сравнимый, **явно отобранный screenshot cohort** верхнего смещения после
ремонта сейчас содержит четыре station-days:

1. Гуанчжоу 12 Aug: выбран 40°C, displayed winner 39°C.
2. Чэнду 12 Aug: выбран 39°C, displayed winner 38°C.
3. Циндао 12 Aug: выбран 33°C, displayed winner 32°C.
4. Чикаго 11 Aug: выбраны 82–85°F, official winner 80–81°F.

Механизм присутствует в `4/4` **этого отобранного cohort**, но это не base
rate и не оценка прибыльности: пользователь присылал аномалии, а не случайную
выборку. Нью-Йорк является важным контрпримером: ранний MODEL_REVISION там
купил exact winner86, хотя позднее снова ошибся hotter88.

## Learning fingerprint

- `case_id`: `chicago-2026-08-11-missed-80f-upper-bias`
- `station_icao`: `KORD`
- `weather_regime`: dry inland summer heating / native Fahrenheit two-degree ranges / heating-limited peak approach
- `information_trigger`: model revision and persistent cheap upper-basket value
- `failure_layer`: probability calibration + central receiver selection + post-hit overshoot dedup
- `failure_mode`: unconditional surface centered too hot; cheap upper baskets outranked the physically nearer 80–81°F receiver
- `opportunity_status`: missed by logic/calibration; later seen and correctly filtered under fixed `$1`
- `weather_edge`: no
- `timing_edge`: no for winner
- `execution_edge`: no for fixed `$1`; early adaptive-size depth unproven
- `evidence_grade`: confirmed for station/outcome/actual entries; partial for exact early winner fill
- `repair_hypothesis`: compare value candidates with a reachability-conditioned central receiver and gate hotter entries on conditional one-more-step probability
- `repair_test_status`: `recurring_pattern_forward_paper_test_required`

## Следующий честный тест

1. Не менять frozen формулы по одному Чикаго и не пересчитывать прошлый PnL.
2. Добавить отдельную forward-paper линию `CENTRAL_RECEIVER`:
   текущий max + физически достижимая следующая native корзина с учётом
   remaining minutes, recent slope, peak phase, cloud/wind и exact station.
3. Сравнивать её с `CHEAP_UPPER_VALUE`, не заменять одну другой.
4. После reached max считать `P(one more native interval | reached, time left)`
   вместо unconditional upper-bucket probability.
5. Дедуплицировать одинаковые token/book/time между signal families до
   подсчёта exposures и PnL.
6. Отдельно тестировать adaptive minimum order `$2–5`; вход допускается только
   если exact depth, VWAP, fee и after-cost edge доказаны. Fixed `$1` контроль
   оставить неизменным.
7. Набрать минимум 20 независимых station-days и публиковать exact-hit rate,
   after-cost TP/HOLD, результат без крупнейшего winner и долю upper-bias.

Никаких live/orders/risk/Telegram изменений этот PSF-разбор не делает.
