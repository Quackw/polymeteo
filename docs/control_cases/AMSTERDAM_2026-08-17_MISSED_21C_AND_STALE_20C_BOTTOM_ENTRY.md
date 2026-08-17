# Амстердам / EHAM — 2026-08-17, 21°C не взята, adaptive receiver купил уже умирающую 20°C

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо купила `YES 21°C` дешевле
10¢ до позднего роста этой корзины к 99.9%.

**Вердикт: CONTRADICTED.** В сохранённых causal receipts `YES21` впервые
оценивалась при max19→20 по bid/ask 37/40¢, а не ниже10¢. В этот момент
transition context имел статус `NO_EVIDENCE`, fifth layer `UNCERTAIN`,
фиксированный `$1` не проходил minimum 5 shares, и canonical entry был
отклонён. Когда новый max21 был получен контуром, ask уже составлял99¢.
Фактической paper-позиции `YES21` в проверенных действующих стратегиях нет.

При этом adaptive-minimum receiver в 14:55:36Z открыл не 21°C, а `YES20` по
средней цене0.309598¢, за минуты до появления в settlement-history наблюдения
21°C с timestamp14:55Z. Это не доказанная прибыль: TP25/50/90 остаются
`ACTIVE`, realized paper PnL равен нулю, target20 позже invalidated.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что подтверждает | Класс / уверенность |
|---|---|---|
| Full-market screenshot, SHA256 `78ba3b17…` | 21°C отображается99.9%; перед near-lock лидер долго колебался примерно20–60% | observed / high для UI; не fill и не official |
| Screenshot `YES20`, SHA256 `0368f51d…` | 20°C имела поздний transient подъём примерно к80–85%, затем упала к0 | observed / high для UI; exact cursor-times отсутствуют |
| `server68:outputs/station_max_jump_forward_cohort_v1/state.json` | YES21 bid/ask37/40¢ при max20; later reached21 ask99¢; exact filters | corroborated / high |
| `server68:outputs/station_jump_transition_lifecycle_v1/state.json` | YES21 rejected: minimum, price cap, unproven context, heating not confirmed | corroborated / high |
| `server68:outputs/adaptive_minimum_receiver_paper_v1/state.json` | Actual shadow-paper YES20 entry avg0.003095975; 323 shares; TP lanes active; target invalidated | corroborated / high |
| `server68:outputs/temperature_ladder_books/latest.json` | Late YES21 bid99.9%; YES20 ask0.1%; WU exact EHAM max21 | corroborated / high; provisional weather history |
| Official closeout passport | `NO_EVIDENCE`, closeout not due | corroborated / high |

Снимки созданы `2026-08-17T17:32:37Z` и `17:32:57Z`. Станция EHAM,
timezone `Europe/Amsterdam` (UTC+2). График не содержит cursor timestamp,
поэтому визуальный spike20 нельзя привязать к paper-entry без отдельного
timestamped bid snapshot.

## Что происходило

| UTC / Amsterdam | Что было известно тогда | Рынок / действие | Вывод |
|---|---|---|---|
| 22:33:12Z 16 Aug / 00:33 | max16→17, до peak window | broad paper receipts17,18,19 по очень низким ценам | раннее широкое покрытие, но не выбор будущей21 |
| 09:02:44 / 11:02 | max17→18, `COOLING_STARTED` | YES18 avg4.08¢, YES19 13¢; YES20 ask53¢ | 20/21 не являются bottom entries |
| 10:02:37 / 12:02 | max18→19, `HEATING_LIMITED` | YES19 avg3.03¢; YES20 ask50¢; YES21 ask46¢ и min-order fail | 21 видна, но дорогая и weather transition не подтверждён полностью |
| 11:32:27 / 13:32 | max19→20; transition context `NO_EVIDENCE`, `UNCERTAIN` | YES20 ask54¢; YES21 bid/ask37/40¢; rejected по minimum, price cap, unproven context | Доказанный ранний кандидат21 есть, но это не чистая стратегия «со дна» |
| 14:55:36 / 16:55 | authorized/operational max20, GREEN на доступных данных | adaptive receiver покупает YES20 avg0.309598¢, 323 shares, total `$1.049845` | Дешёвый bottom entry действительно создан, но в корзину20 |
| 14:55:00 / 16:55 | WU exact EHAM observation timestamp впоследствии содержит21°C | новое наблюдение ещё не было доступно receiver в момент его книги | Решение20 было причинным, но попало в arrival-lag перед новым градусом |
| 15:06:12 / 17:06 | operational max20→21 | YES21 уже bid95¢/ask99¢; YES20 target затем invalidated | Для покупки21 уже поздно; 20 превращается в проигрывающую settlement-корзину, если21 подтвердится официально |
| 17:35 / 19:35 | WU retained history max21; latest YES21 bid99.9%, YES20 ask0.1% | screenshots показывают тот же near-lock | official closeout всё ещё pending |

## Альтернативные объяснения

1. **Обычный новый station print21 вызвал финальный переворот.** Наиболее
   вероятно: timestamped WU history и рынок сходятся на21. Точный lag до
   repricing неизвестен.
2. **Adaptive YES20 могла дать исполнимый transient TP до обнуления.** График
   показывает spike20, но без привязанного после-entry bid/depth это остаётся
   `execution unproven`. State не зафиксировал ни одного realized TP.
3. **21°C можно было купить раньше по40–46¢ через adaptive minimum.** Технически
   5 shares потребовали бы около `$2.00–2.30` плюс fee, но погодный context был
   uncertain/heating not confirmed. Это не честный ниже10¢ edge и не actual
   paper trade.

## Три преимущества

| Edge | Статус | Доказательство | Разрыв |
|---|---|---|---|
| Weather | **NO/PARTIAL для21** | система наблюдала путь17→20, но при ранней оценке21 context был `UNCERTAIN` | подтверждение21 пришло в систему, когда рынок уже99¢ |
| Timing | **NO для дешёвой21; PARTIAL для20 transient** | 21 ниже10¢ причинно не сохранена; YES20 куплена у самого дна | spike20 после entry не привязан к executable bid |
| Execution | **PROVEN для entry20; CONTRADICTED для actual21** | exact book и 323-share fill по20; по21 actual entry отсутствует | TP lifecycle20 не доказал выход |

## Что взяли и упустили

- **21°C:** не взяли. Ранняя доказанная цена была40–46¢, а при reached print —
  уже99¢.
- **20°C:** adaptive receiver действительно вошёл почти с нуля. Но это пока
  открытая/инвалидированная paper-позиция без realized TP. Графический spike
  нельзя записывать в прибыль без bid/depth и exit receipt.
- **17/18/19°C:** broad receipts существовали, но это overlapping exposure
  одного station-day; они не складываются с adaptive20 и не доказывают
  прибыльную стратегию.
- **Official settlement:** pending. Рыночный near-lock21 и WU provisional
  max21 ещё не официальный результат.

## Связь с прошлыми случаями

Ближайший контроль — Амстердам 13 августа: settlement-aligned reached receipt
тоже пришёл слишком поздно, когда правильная корзина уже стоила около99.8¢.
Токио 15 августа содержит сходный source-arrival gap перед правильной корзиной.
В узкой hand-reviewed когорте `Amsterdam13 / Tokyo15 / Amsterdam17` late
settlement-arrival присутствует в `3/3`; это отобранная по механизму когорта,
не оценка общей частоты.

От Лондона17 случай отличается: в Лондоне правильный below10¢ receipt был
сохранён, но заблокирован slot-lock. Здесь правильной21 ниже10¢ в causal
данных нет; зато bottom receiver купил старую reached20 непосредственно перед
новым station print. Значит, одного lifecycle upgrade недостаточно — нужен
arrival-lag guard для дешёвой reached-корзины.

## Проверка прежнего исправления

Adaptive minimum исправил старое ограничение `$1`: он действительно сформировал
exchange-valid paper fill. Но этот кейс показывает границу ремонта: возможность
исполнить minimum order не доказывает качество выбранной корзины. Статус
adaptive-minimum repair — `supported for execution`, а прибыльность и защита от
arrival-lag trap — `forward_pending`.

## Следующий честный тест

Не менять формулу задним числом. В отдельной frozen shadow-линии проверить
`REACHED_BOTTOM_ARRIVAL_LAG_GUARD_V1`:

1. перед дешёвым reached entry требовать свежесть settlement observation и
   отсутствие ожидаемого/необработанного следующего station report;
2. сопоставлять collapsed reached price с вероятностью следующего градуса и
   market rotation: цена0.3¢ может быть предупреждением, а не подарком;
3. после entry хранить timestamped full-position bid VWAP и реально проводить
   TP25/50/90 lifecycle;
4. при новом settlement-authorized градусе закрывать/upgrade старую корзину
   без overlapping exposure;
5. не использовать operational-only max как settlement truth.

Success metric: положительный realized paper TP/official result после fees на
независимых arrival-lag cases, включая результат без крупнейшего winner. Stop:
любой entry на старый bucket при уже доступном, но ещё не обработанном exact
settlement observation либо TP, посчитанный только по chart/mid.

## Learning fingerprint

- `case_id`: `amsterdam-2026-08-17-missed-21c-stale-20c-bottom-entry`
- `station_icao`: `EHAM`
- `market_date`: `2026-08-17`
- `weather_regime`: slow heating 17→20 / late one-degree print21
- `information_trigger`: settlement observation20 followed by arrival-lag21
- `failure_layer`: timing + lifecycle/exit
- `failure_mode`: correct21 arrives after repricing; bottom receiver enters stale reached20 immediately before next-degree print
- `opportunity_status`: 21 missed; 20 captured and executable but TP unproven
- `weather_edge`: no/partial
- `timing_edge`: no for21; unknown for20 transient
- `execution_edge`: yes for entry20; exit unproven
- `evidence_grade`: partial pending official closeout
- `repair_hypothesis`: reached-bottom arrival-lag guard plus unified TP lifecycle
- `repair_test_status`: forward_pending

## Статус

`partial / YES21 not captured / YES20 bottom entry proven / realized TP zero /
official pending / arrival-lag trap requires forward shadow validation`.
