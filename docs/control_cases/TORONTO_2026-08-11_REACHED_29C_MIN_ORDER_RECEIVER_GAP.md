# Торонто / CYYZ — 2026-08-11, reached 29°C и разрыв minimum-order/receiver

## Что проверяем

**Claim under test:** действовавший `$1` paper-контур мог причинно купить будущий
победивший `YES 29°C` до финальной переоценки.

**Вердикт: CONTRADICTED для фиксированного `$1`; PARTIAL для адаптивного
paper-размера.** Точная станция CYYZ и три синхронных стакана доказывают, что
`YES 29°C` был виден по `40/48/60¢`, но каждый `$1` ордер давал меньше
минимальных `5` акций. Реалистичный paper-вход требовал не `$1`, а минимум
примерно `$2.00/$2.40/$3.00` principal соответственно. Фактического такого fill
receipt нет.

Самое важное: система правильно не притворилась, что `$1` исполним. Ошибка
архитектуры произошла дальше — правильный receiver не получил отдельного
price-recheck/adaptive-size пути, тогда как дешёвые соседние корзины получили
paper-входы и проиграли.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `02332d2b...d63793` | 29°C завершил рынок на 100%; перед lock был широкий диапазон примерно 15–65% | Screenshot / medium; точный cursor и timezone отсутствуют |
| `wu_fast_current_snapshots_2026-08-11.jsonl` | exact CYYZ: 27°C в 15:26:09Z, 28°C в 16:46:07Z, 29°C в 17:36:05Z | Primary retained source / high |
| `station_max_jump_forward_cohort_v1/observations_2026-08-11.jsonl` | same-generation книги YES29 и причины `order_minimum_not_met` | Atomic paper evidence / high |
| `official_weather_closeouts/latest.json` | официальный frozen max CYYZ = 29°C, station/date/unit aligned | Official closeout passport / high |
| `polymarket_day_ladder_replay_2026-08-11.json` | YES29: first ask 29¢, peak/latest 99.9¢, 318 observations, 313 executable observations | Executable series summary / high |
| `station_jump_transition_lifecycle_v1/latest.json` | lifecycle занял ранний YES25 по 0.7¢ и закрыл его official loss `-$1.04965` | Paper lifecycle / high |
| `operator_paper_portfolio_v1/latest.json` | отдельный REHEAT YES26 закрылся loss `-$0.18892` | Paper accounting / high |
| `missed_opportunity_shadow_v1/latest.json` | постфактум пометил YES29 по 48/60¢ как потенциальный miss, но его `$1` accounting не учитывает minimum 5 shares | Research control / high |

Отдельная оговорка по source clocks: WU fast current впервые сообщил 29°C в
13:36 local, а восстановленная почасовая WU history содержит первую сохранённую
29°C строку только в 16:00 local. Это не меняет официальный максимум 29°C, но
точное время физического first hit доказано лишь live-receipt, а не финальной
почасовой историей.

## Что происходило

| UTC / Toronto local | Что было известно тогда | Рынок YES29 | Действие Polymeteo | Оценка |
|---|---|---|---|---|
| 13:28 / 09:28 | CYYZ max24, до ожидаемого peak ещё часы | точная 29 не была выбранным current bucket | lifecycle открыл дешёвый YES25, затем один station-day slot оказался занят | Причинно, но выбор проиграл |
| 15:26 / 11:26 | CYYZ 26→27, прогрев продолжается | bid/ask 33/40¢, depth ask `$7,473.65`, spread 7¢ | JUMP_PLUS_2 наблюдал YES29, `$1` = 2.5 shares < min5 | `$1` отказ правильный; min principal ≈ `$2.00` |
| 16:46 / 12:46 | CYYZ 27→28, `HEATING_CONTINUES`, до p50 peak ≈3.5h | bid/ask 43/48¢, depth ask `$6,229.94`, spread 5¢ | receiver/current+1 снова только OBSERVATION_ONLY | `$1` = 2.083 shares < min5; min principal ≈ `$2.40` |
| 16:51 / 12:51 | причинная модель P29=`42.315%` | `$1` VWAP 48¢ | EARLY_FORECAST_VALUE не выбран: after-cost expected PnL `-$0.1444` | Разумный model/price reject тогда |
| 17:36–17:37 / 13:36–13:37 | WU current CYYZ впервые печатает 29°C; heating still continues | bid/ask 56/60¢, depth ask `$4,601.72`, spread 4¢ | exact current YES29 снова OBSERVATION_ONLY; одновременно paper купил YES30 по13¢ и ≥31 tail | `$1` exact reject правильный; allocation в hotter tails оказался неверным |
| после 17:37 | 29 уже достигнут, но overshoot в30 ещё физически возможен | screenshot показывает поздний глубокий откат и затем lock; exact book времени отката не сохранён в этом разборе | отдельного receiver price-recheck в Aug11 writer нет | Реальный поздний вход остаётся NO_EVIDENCE |
| 12 Aug 04:07Z | официальный WU closeout frozen на29°C | Polymarket завершён 29=100% | YES25/26 и hotter 30/31 paper проиграли; YES29 позиции нет | Official outcome PROVEN |

## Альтернативные объяснения

| Объяснение | За | Против | Ранг |
|---|---|---|---|
| Minimum order заблокировал правильную `$1` корзину | три receipts с 2.5/2.083/1.667 shares при min5 | можно было вести отдельный bounded adaptive-size paper lane | 1 |
| Ранний one-position-per-station lifecycle занял капитал YES25 | exact closed position и отсутствие поздней lifecycle replacement | forward cohort всё равно видел 29, значит data capture не был потерян | 2 |
| Модель честно опасалась overshoot в30 | `HEATING_CONTINUES`, peak ещё впереди; P29 ниже ask | фактическая архитектура всё равно покупала более горячие tails без transition probability | 3 |
| Подмена станции/единиц | не поддерживается | CYYZ/C/date exact, WU current и official max совпали на29 | 4 |
| График доказывает дешёвый поздний исполнимый вход | виден глубокий price dip | нет cursor/book/depth именно на dip | 5 |

## Три преимущества

| Edge | Есть? | Доказательство | Где сломалось |
|---|---|---|---|
| Weather | **yes** | exact CYYZ live receipt 29°C и официальный max29 | не превращён в отдельный receiver priority |
| Timing | **partial** | 29 наблюдался до финального lock | при 40/48¢ ещё не был достигнут; при60¢ оставался overshoot risk; поздний dip без book timestamp |
| Execution | **no для `$1`; partial для `$2–3`** | глубокий двухсторонний стакан, min5 | фиксированный stake ниже exchange minimum; adaptive fill фактически не выполнялся |

## Что взяли и упустили

- **Фактически взято:** lifecycle YES25, official loss `-$1.04965`; отдельный
  REHEAT YES26, loss `-$0.18892`. Jump cohort также оформил paper entries на
  YES30 и ≥31 после достижения29, но это shadow/research, не live.
- **Правильно заблокировано:** `$1` YES29 при 40/48/60¢ — minimum order нельзя
  обходить или изображать исполнимым.
- **Упущено архитектурно:** bounded adaptive-size receiver и повторная оценка
  правильного token при последующем изменении цены.
- **Теоретический move:** replay first ask29¢ → peak99.9¢ (`+70.9` пунктов), но
  это не доказанный причинный fill.
- **Причинный bounded counterfactual:** 5 shares по 48¢ требуют principal
  `$2.40`; settlement gross `$5`. До комиссии это `+$2.60`. После комиссии
  точный PnL требует реального fee receipt, поэтому не публикуется как прибыль.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `toronto-2026-08-11-reached-29c-min-order-receiver-gap`
- `station_icao`: `CYYZ`
- `weather_regime`: steady multi-degree heating / reached exact receiver / remaining overshoot runway
- `information_trigger`: exact WU fast-current station steps 27→28→29
- `failure_layer`: execution sizing + portfolio/lifecycle allocation
- `failure_mode`: fixed-dollar stake cannot meet min shares; receiver lacks reprice/adaptive-size lane while adjacent tails consume paper exposure
- `opportunity_status`: correctly filtered at `$1`, potentially missed at bounded adaptive paper size
- `weather_edge`: yes
- `timing_edge`: partial
- `execution_edge`: no at `$1`, partial at `$2–3`
- `evidence_grade`: confirmed for source/books/outcome; partial for hypothetical adaptive fill
- `repair_hypothesis`: min-order-aware bounded receiver sizing plus retained-source price recheck and receiver-separated exposure
- `repair_test_status`: `forward_pending`

Узкий comparable cohort: hand-reviewed reached-receiver cases, где первая
правильная корзина была заблокирована minimum order и требовала нового book
снимка: Ankara32, Chongqing35, Toronto29. Паттерн initial min-order block
повторился `3/3`; поздний receiver был реально открыт после price recheck в
`2/3` (Ankara, Chongqing), но не в Toronto. Это ослабляет утверждение, что
price-recheck repair уже покрывает все города; Toronto Aug11 writer в
`weather_reprice_strategy_lab_v1` отсутствует.

Safeguard, который сохраняем: `order_min_size` нельзя ослаблять. Repair должен
изменить только paper sizing/queue, а не объявлять неисполняемый `$1` fill.

## Проверка прежнего исправления

- Jump capture: **supported** — CYYZ 27/28/29 и все книги сохранены.
- Receiver price recheck: **ambiguous/не тестировался этим writer** — Toronto
  отсутствует в Aug11 reprice observations.
- Reached bucket priority над дешёвой tail: **failed в этом случае** — после
  достижения29 были созданы paper entries для30/≥31, а29 остался observation.
- Missed-opportunity truthfulness: **weakened** — board называет `$1` path
  executable, хотя shares меньше minimum5.

## Следующий честный тест

1. `MIN_ORDER_ADAPTIVE_RECEIVER_V1`, только paper: stake =
   `min(base_stake_cap, order_min_size × current VWAP)` с жёстким cap `$3`;
   если стоимость выше cap — `OBSERVATION_ONLY`.
2. Receiver сохраняется в отдельной lane и не блокируется ранней дешёвой tail
   или первой station-day позицией.
3. После exact high-water переоценивать тот же receiver при каждом существенном
   book change, не требуя нового погодного jump.
4. Исправить missed-opportunity scorer: `fill_1usd` не может быть executable,
   если shares < order_min_size.
5. Forward sample: минимум20 независимых station-days. Метрики — official
   after-cost capital-weighted PnL, hit rate, max stake, receiver-vs-tail PnL и
   доля min-order rejects, позже ставших валидными. Stop: отрицательный PnL,
   один winner создаёт >50% результата или adaptive stake ухудшает drawdown.

## Статус

`confirmed` для источника, книг, paper-действий и официального исхода;
`partial` для позднего визуального dip и гипотетического adaptive fill.

Live/orders/risk/Telegram не менялись.
