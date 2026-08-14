# Нью-Йорк / KLGA — 2026-08-11, ранний победитель 86–87°F и ложный hotter-вход 88–89°F

## Что проверяем

**Claim under test:** Polymeteo действительно мог причинно и исполнимо купить
победивший `YES 86–87°F` до финального движения рынка, а поздний
`YES 88–89°F` был отдельной ошибкой архитектуры, а не тем же входом.

**Вердикт: PROVEN для paper-кейса.** Один и тот же entry group
`d12108...` открыл `YES 86–87°F` в `09:25:30 America/New_York` по средней
ask `20¢`, когда модель давала корзине `27.91%`. Minimum order `5 shares`
был выполнен ровно, комиссия составила `$0.04`. Официальная KLGA history
впервые зафиксировала дневной максимум `87°F` только в `15:36 local`, то есть
через `6ч 10м 30с`. Это был настоящий ранний paper-вход, а не hindsight.

Позднее тот же лабораторный контур открыл отдельный `YES 88–89°F` в
`15:55:31 local` — через 19 минут после официального наблюдения `87°F` —
при model probability `40.31%` и широком spread `8¢ / 17¢`. Эта корзина
проиграла `$1.04143` по official HOLD. Следовательно, система одновременно
показала работающий ранний edge и конкретный дефект overshoot-conditioning.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `ada9f834...e39978` | `86–87°F` завершил рынок на 100%; `88–89°F` долго торговался примерно 25–60% и поздно рухнул в 0 | Screenshot / medium; cursor и timezone графика отсутствуют |
| `official_weather_closeouts.json` | exact station KLGA, official daily max `87°F`, first max `15:36 local`, 26 station observations, source identity/date/unit PROVEN | Official retained closeout / high |
| `weather_reprice_strategy_lab_v1/state.json` | фактический paper entry YES86 по20¢, bid18¢, 5 shares, fee4¢; четыре exit-policy результата и official settlement | Frozen paper accounting / high |
| `weather_reprice_strategy_lab_v1/actions.jsonl` | пять policy lanes созданы из одного entry group, а не пять независимых экспозиций | Append-only paper action journal / high |

Серверные артефакты использованы из сохранённой точной копии текущего runtime;
свежий SSH во время разбора был недоступен. Это не ослабляет frozen entry,
book и official receipts, но runtime после их создания здесь не проверялся.

## Хронология

| UTC / New York local | Что было известно | Рынок | Действие Polymeteo | Оценка |
|---|---|---|---|---|
| 13:25:30 / 09:25:30 | модель оценивает YES86 в `27.91%`; будущий exact87 ещё не наблюдался | bid `18¢`, ask/VWAP `$1` `20¢`, spread `2¢` | `MODEL_REVISION` открыл один `$1` entry group, размноженный только для сравнения exits | Weather + timing + execution PROVEN в этом кейсе |
| 14:51:02 / 10:51:02 | winner ещё не физически подтверждён | executable bid `30¢` | TP25 закрылся `+$0.4075`; split продал половину | Ранний de-risk с малой долей будущего upside |
| 17:05:56 / 13:05:56 | winner ещё не подтверждён exact observation | bid `33¢` | TP50 закрылся `+$0.55473` | Лучше TP25, но всё ещё ранний выход |
| 18:55:51 / 14:55:51 | до официального 87°F остаётся около40 минут | bid `67¢` | TP90 закрылся `+$2.25473`; split продал ещё25% | Большая часть движения уже поймана |
| 19:36:00 / 15:36:00 | KLGA впервые наблюдает official daily max `87°F` | правильная корзина получает физическое подтверждение | HOLD продолжает держать; split оставляет25% | Causal boundary PROVEN |
| 19:55:31 / 15:55:31 | 87°F уже достигнут; для 88–89 требуется ещё один шаг | YES88 bid `8¢`, ask `17¢`, spread `9¢` | `PERSISTENT_VALUE_TOP2` открывает ошибочный hotter entry при P=`40.31%` | Архитектурный промах: unconditional hotter probability после reached winner |
| 20:20:52 / 16:20:52 | hotter ещё кратко исполним | максимум доказанного выхода YES88 лишь `+$0.0220` | можно было почти без прибыли выйти | Не превращать в доказанный profitable signal |
| после закрытия | official max остаётся `87°F` | YES86 →100%, YES88 →0 | HOLD YES86 `+$3.96`; HOLD YES88 `-$1.04143` | Оба результата PROVEN |

## Что принесли варианты выхода на одном и том же входе

Это **не четыре сделки**, а один `YES 86–87°F` entry receipt, проигранный
четырьмя exit-политиками:

| Политика | Исполнимый выход | Paper PnL после fees |
|---|---:|---:|
| TP25 | bid `30¢` в 10:51 local | `+$0.40750` |
| TP50 | bid `33¢` в 13:05 local | `+$0.55473` |
| TP90 | bid `67¢` в 14:55 local | `+$2.25473` |
| HOLD official | payout `$1` на 5 shares | `+$3.96000` |
| SPLIT 50%/25%/25% | половина по30¢, четверть по67¢, четверть official | `+$1.75743` |

Один winner поддерживает ценность сравнения TP25/50/90/HOLD, но не доказывает,
что HOLD должен стать общей политикой. Поздний YES88 показывает обратную цену
ошибки: неудачный HOLD теряет всю entry cost.

## Три преимущества

| Edge | Есть? | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **yes, scoped** | модель до hit выбрала exact winning interval, P `27.91%` против ask `20%` | один station-day не доказывает стабильную калибровку |
| Timing | **yes** | вход опередил first official 87°F на6ч10м | точная причина движения каждой точки графика не доказана |
| Execution | **yes** | bid/ask, spread, fee, 5-share minimum и все exits сохранены | масштабирование выше `$1` требует отдельной глубины/VWAP проверки |

## Почему поздний 88–89°F был ошибкой

Проблема не в том, что рынок временно верил в orange bucket: screenshot
показывает реальный длительный consensus около 25–60%. Проблема в том, что
после достигнутых `87°F` модель продолжила использовать большую безусловную
вероятность верхней корзины (`40.31%`) и сочла дешёвые `17¢` value.

После физического достижения 87°F правильный вопрос меняется с «какой будет
дневной максимум?» на «успеет ли KLGA добавить ещё хотя бы 1°F до конца
окна?». Для него нужны remaining-time, peak phase, rate of heating, cloud/wind,
fresh exact-station receipt и эмпирическая conditional overshoot probability.
Именно этого условия в `PERSISTENT_VALUE_TOP2` здесь не хватило.

## Альтернативные объяснения

| Объяснение | За | Против | Ранг |
|---|---|---|---|
| Ранний run-matched/model revision действительно нашёл winner | entry, book, fee, time и official outcome frozen | пока один доказанный KLGA day | 1 |
| YES86 был случайным дешёвым попаданием | ask20¢ оставляет заметную вероятность случайности | P модели выше ask; lead более6ч; min-order и exits реальны | 2 |
| Поздний YES88 был разумным reversals trade | рынок долго давал верхней корзине высокую цену | вход после exact87, spread9¢, official loss и почти нулевой best exit | 3 |
| Подмена станции или °C/°F | могла бы объяснить странный upper bias | exact KLGA, native F, date/unit/station aligned PROVEN | исключено |

## Сравнение с прежним Нью-Йорком

Контрольный кейс KLGA за 3 августа показывал late adjacent transition в
`84–85°F`, но оставался screenshot-only без причинного book/weather replay.
Новый кейс закрывает именно этот пробел: теперь есть exact station, entry book,
fees, официальный outcome и policy exits. Повторяемость прибыльной формулы по
KLGA всё ещё требует независимых дней; повторяемость late adjacent reprice как
рыночного явления поддержана двумя датами.

## Learning fingerprint

- `case_id`: `new-york-2026-08-11-early-86f-winner-false-88f-overshoot`
- `station_icao`: `KLGA`
- `weather_regime`: dry summer heating / native Fahrenheit two-degree range / late upper overshoot question
- `information_trigger`: early `MODEL_REVISION` exact-winner probability above executable ask
- `failure_layer`: post-hit conditional overshoot calibration
- `failure_mode`: later top2 strategy treated unconditional 88–89°F probability as value after 87°F was already reached
- `opportunity_status`: captured profitable winner plus captured adverse hotter re-entry
- `weather_edge`: yes, scoped to this case
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed for entry, books, exits, station identity and official outcome
- `repair_hypothesis`: gate hotter entries on fresh reached-max state and run-matched conditional probability of one-more-degree before end of local heating window
- `repair_test_status`: `instrumentation_supported_formula_repair_pending`

## Следующий честный тест

1. Оставить существующий ранний `MODEL_REVISION` entry неизменным в текущем
   frozen цикле; он здесь сработал.
2. Для любого hotter entry после reached max считать
   `P(next bucket | reached current max, minutes remaining, peak phase,
   recent slope, cloud/wind)` вместо unconditional bucket probability.
3. Требовать fresh exact-station receipt, same-generation time passport,
   station/date/unit identity и текущий book после receipt.
4. Если reached winner уже подтверждён, сначала создавать paper `HOLD_CURRENT`
   и только затем независимый `OVERSHOOT_NEXT` — не заменять одно другим.
5. Дедуплицировать policy lanes по `entry_group_id` во всех сводках.
6. Набрать минимум 20 независимых station-days; отдельно публиковать early
   winner entries и post-hit overshoot entries, after-cost PnL, результат без
   крупнейшего winner и долю HOLD/TP25/TP50/TP90.

До forward-проверки не переносить этот кейс в live, не повышать stake и не
объявлять HOLD победившей общей политикой. Live/orders/risk/Telegram не менялись.
