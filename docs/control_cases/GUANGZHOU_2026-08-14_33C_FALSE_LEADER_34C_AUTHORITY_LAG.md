# Гуанчжоу / ZGGG — 2026-08-14 — ложный лидер 33°C и позднее подтверждение 34°C

## Что проверяем

Claim: `Frozen cycle4 могла законно и реалистично купить YES34 дешевле 10¢
после settlement-authorized подтверждения max33 и до вертикальной переоценки.`

Verdict: **CONTRADICTED**, confidence high. Исполнимые книги YES34 дешевле
10¢ существовали, но в тот момент settlement-authorized max оставался31°C.
Max33 был наблюдён settlement-источником в `03:30Z`, однако впервые доставлен
только в `04:40:09Z`. К этому времени YES34 стоил около93.5¢, а `$1` покупал
лишь1.07 shares при minimum5. Законного дешёвого пересечения authority+book не
было.

Отдельный verdict: `YES34 был реально исполним по VWAP ниже5¢ до repricing` —
**PROVEN**. В `04:25:42Z` `$1` полностью исполнялся по4.76283¢ на20.996 shares.

## Доказательства

- Screenshot 1: `2026-08-14T11:08:09Z`, 1450×666, SHA256
  `39ff7102b0eaaab2d2e74f63ab07cbf9aaeb5d2b463545f47a63f0eb25873f8c`.
  Видно `34°C 100.0%`, 35°C и нижние корзины ниже1%, поздний вертикальный
  переход34 после кратких откатов.
- Screenshot 2: `2026-08-14T11:08:29Z`, 1464×820, SHA256
  `64af058af2d94622a2e3d986cfad15c4369eff0bf920cf358078564f72d03eb2`.
  YES33 сначала держится примерно20–35%, затем взлетает почти к95% и падает к0.
- Server ladder archive: 25 timestamped YES34 books `03:00–05:00Z`, включая
  bid/ask, top levels, `$1 VWAP`, depth, minimum5 and generation identity.
- Strategy evaluation archive: causal max progression, probability surfaces,
  candidate routing and rejection reasons.
- Source-authority history: ZGGG `NO_EVIDENCE` во всех captures дешёвого окна;
  intraday max33 observed `03:30Z`, first-seen `04:40:09Z`.
- Strategy lab: одна pre-cycle4 YES33 group с реальными TP; cycle4 YES34
  отсутствует. Official settlement остаётся null.

Evidence grade: `partial/corroborated`. Execution, clocks and paper behavior
are corroborated; official closeout pending.

## Что происходило

Station timezone: `Asia/Shanghai (UTC+8)`.

| UTC / Гуанчжоу | Что было известно тогда | Рынок YES34 | Действие Polymeteo | Класс |
|---|---|---|---|---|
| 03:10 / 11:10 | settlement max31 PROVEN; ранняя P34≈0.91% | `$1 VWAP≈2.95¢`, 33.94 shares | no entry; модель не имела edge | corroborated, high |
| 03:50 / 11:50 | operational max33, settlement max31 stale; P33=75.20%, P34=24.08% | ask27.1¢; `$1=3.69 shares`, min5 fail | strict entry отсутствует | corroborated, high |
| 04:00 / 12:00 | operational max33; authority NO_EVIDENCE | `$1 VWAP14.61¢`, 6.85 shares | candidate refresh не создал34 | corroborated, high |
| 04:05–04:15 / 12:05–12:15 | та же P34=24.08%; max33 operational-only | VWAP8.23→5.60¢; min5 met | `PERSISTENT_VALUE_TOP2` retained candidate missing / retry expired | corroborated, high |
| 04:20–04:25 / 12:20–12:25 | settlement max всё ещё31; max33 receipt age65–75m | VWAP4.76¢; 21 shares; ask depth >$12k | paper YES34 отсутствует; source guard запрещает | corroborated, high |
| 04:30 / 12:30 | later physical confirmation ещё не переносится назад | VWAP40.5¢; 2.47 shares, min fail | value window closed | corroborated, high |
| 04:35 / 12:35 | market уже почти решил34 | bid93.4 / ask93.5¢ | minimum order fail | corroborated, high |
| 04:40 / 12:40 | settlement max33 впервые PROVEN; operational max34 | bid93 / ask93.5¢; 1.07 shares | `STATION_JUMP_LAG` sees34 too late; rejected | corroborated, high |
| 11:08 / 19:08 | post-event screenshots | 34 displayed100%; 33 below1% | forensic only | observed, high |

Невидимый путь между snapshots не интерполируется. Best ask4.1¢ в 04:25 имел
только2.6 shares; честная цена `$1` — VWAP4.76283¢, а не4.1¢.

## Альтернативные объяснения

1. **Рынок быстрее получил или вывел следующий градус** — strongest. Max33
   был settlement-observed в03:30, но Polymeteo receipt опоздал70m09s; рынок
   переоценил34 между04:25 и04:35.
2. **Max-advance candidate не обновился** — supported but not independently
   causal. При P34=24.08% и VWAP4.76–14.61¢ архив показывает candidate missing,
   changed and retry expired. Но authority всё равно запрещала вход, поэтому
   нельзя утверждать, что только selector потерял законную сделку.
3. **Thin-book spike 33 и затем34** — частично объясняет whipsaw, но не весь
   случай: повторные books, deep ask depth and min-order fills доказывают
   реальную исполнимость34 до движения.
4. **Screenshot/UI staleness** — не датирует flip, но серверные clocks закрывают
   этот пробел.

## Три преимущества

- Weather edge: **partial/unknown under authority**. Frozen surface правильно
  оставляла24.08% на next34, но вычислялась от operational-only max33.
- Timing edge: **no**. Settlement max33 пришёл после роста34 с4.76 до93.5¢.
- Execution edge: **yes before authority / no after authority**. В12:25 `$1`
  давал20.996 shares; в12:40 только1.07, ниже minimum5.

## Что взяли и упустили

- Pre-cycle4 YES33: entry `2026-08-13T19:35:47Z`, VWAP15.238%, 6.5625 shares,
  P33=27.45%, settlement authority GREEN max29. Это **captured and executable**.
- Его alternative realized paper exits: TP25 `+$0.281305`, TP50 `+$0.793185`,
  TP90 `+$1.179845`. Они не складываются. HOLD имел transient max proven mark
  `+$5.176405`, но не реализовал его и поздний current mark стал NO_EVIDENCE
  после collapse33.
- Cycle4 YES34: **direction and execution visible, protected entry correctly
  blocked**. Позиции нет; counterfactual profit не считается realized.
- Experimental paper NO30: отдельная pre-boundary thesis; open/official pending,
  не является capture34 и не смешивается со strategy-lab линиями.
- Official settlement: `pending`; displayed100% не является official PnL.

Этот кейс полезен для выхода: TP25/50/90 действительно сохранили часть большого
временного движения33, тогда как HOLD пережил пик около95% и вернулся почти к0.
Но это одна позиция и три альтернативные политики, не три прибыли.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `guangzhou-2026-08-14-33c-false-leader-34c-authority-lag`
- `station_icao`: `ZGGG`
- `market_date`: `2026-08-14`
- `weather_regime`: `rapid humid heating / intraday max advance`
- `information_trigger`: `operational max31→33→34; delayed settlement max33 receipt`
- `failure_layer`: `timing + source authority + candidate refresh`
- `failure_mode`: `cheap next bucket repriced before authorized max receipt`
- `opportunity_status`: `execution proven; legally blocked; cycle4 missed final leader`
- `weather_edge`: `partial`; `timing_edge`: `no`; `execution_edge`: `yes-before/no-after`
- `evidence_grade`: `partial/corroborated`
- `repair_hypothesis`: `same-generation authorized max-advance receiver with fresh candidate refresh`
- `repair_test_status`: `forward_pending`

Closest cases: Taipei Aug14 36→37 executable authority gap, Singapore Aug14
32→33 late authority, Amsterdam Aug13 late receipt and Guangzhou Aug12–13.

Same-station recurrence: in three detailed ZGGG days Aug12–14, a useful
settlement receipt reached Polymeteo after the value window in `3/3`: Aug12
max39 lag≈74m, Aug13 max35 lag≈125m, Aug14 max33 lag≈70m. In the narrow Aug14
cohort with a proven cheap minimum-order final-next-bucket book and no authority
overlap, Taipei and Guangzhou match `2/2`. Это механизм timing, не статистика
прибыльности.

## Проверка прежнего исправления

- Source-authority guard: **supported**, оставляем. Он не позволил operational33
  молча стать settlement truth.
- Minimum-order/VWAP proof: **supported**. Кейс отличает best ask4.1¢ от честного
  `$1 VWAP4.76283¢` и доказывает, что окно всё равно было исполнимо.
- Reached-vs-next / candidate refresh: **ambiguous, forward_pending**. Архив
  показывает пропущенный refresh34, но легального authority overlap не было.
- TP retention: **supported for transient paper move only**. Official result и
  independent post-boundary profitability ещё не доказаны.

## Следующий честный тест

- Новая frozen shadow-линия только после отдельной activation boundary.
- На каждом authorized max advance одной generation сохранять receipt age,
  P(reached/next), exact YES books, `$1 VWAP`, min5, fees and candidate reason.
- Сравнивать baseline, reached and next отдельно; дедуплицировать station/date/token.
- Метрики: official after-cost PnL, final-bucket capture, TP25/50/90 retention,
  result without largest winner and source-conflict entry count.
- Success: authorized receiver успевает до repricing на независимых closure без
  единого operational-only entry.
- Stop: guard допускает stale/conflicting source либо result без крупнейшего
  winner становится отрицательнее baseline.

## Статус

`partial/corroborated`; official pending. Formula, live trading, orders, risk
and Telegram unchanged.
