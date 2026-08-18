# Гонконг / HKO — 2026-08-18, ротация 31→32 и старый YES29 lock

## Что проверяем

**Утверждение:** Polymeteo причинно увидел и исполнимо взял YES32 до поздней
ротации рынка 31→32.

**Вердикт: CONTRADICTED для фактического входа32. PROVEN для позднего
исполняемого окна после официального HKO31.5. PARTIAL для дешёвого раннего
окна32.** В paper был только ранний YES29 по средней цене6.667¢. Он был
физически достигнут, затем инвалидирован новым максимумом, но остался `OPEN`.
Ни Cycle5, ни Cycle6, ни lag/fast-heating не создали YES32.

Это не official settlement и не доказанная прибыль: HKO Daily Extract ещё не
опубликован. На скрине32°C отображается99.9%, а официальный provisional HKO
максимум на момент проверки —32.2°C.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Пользовательский скрин, SHA-256 `b36f41297aba0a5f24c93149ff4ff5bbc9c7b0674b83d83d9b7d6c5d06cca9d0` | позднюю ротацию:31 кратко поднимается примерно к90%, затем32 уходит к99.9% | Observed / high; не доказывает fill или settlement |
| `hko_official_temperature_archive/snapshots_2026-08-18.jsonl` | HKO max30.8 в03:00Z,31.5 в05:40Z,31.8 в06:00Z,32.0 в06:50Z,32.2 в07:00Z | Corroborated / high, provisional |
| `temperature_ladder_books/books_2026-08-18.jsonl` | 157 captures; YES32 ask4¢ в05:05Z до официального HKO31 print; после max31.5 первая reviewed книга05:50Z bid56/ask63¢; позже bid99.8¢ | Atomic execution / high |
| `adaptive_minimum_receiver_paper_v1/state.json` | фактический paper YES29:15 shares по6.667¢, total cost `$1.04667`; target invalidated03:03Z, status всё ещё `OPEN` | Paper receipt / high |
| Cycle5/Cycle6/pre-rotation/fast-heating states | HKO Aug18 YES32 opportunity отсутствует | Corroborated / high |

Скрин сохранён в `2026-08-18T09:30:04Z` по файловому времени. Точный cursor
и timezone графика неизвестны.

## Причинная хронология

Гонконг работает по `Asia/Hong_Kong` (UTC+8). Settlement/physical station —
HKO, bucket rule — `one_decimal_floor`. VHHH — только авиационный контекст и
не имеет права устанавливать максимум рынка.

| UTC / local | Тогда доступная HKO-погода | YES32 книга | Что сделала система |
|---|---|---|---|
| 17 Aug20:40 / 18 Aug04:40 | HKO max29.5 | вход был не в32 | adaptive paper купил YES29 по6.667¢ |
| 03:03 / 11:03 | HKO уже max30.1 | YES32 около53–56¢ | YES29 помечен invalidated, но остался `OPEN` |
| 04:45–05:15 / 12:45–13:15 | последний официальный max30.8 | YES32 ask9→4→5¢, `$1` исполним | дешёвое32 окно есть, но это ещё +2°C upper-tail, не подтверждённый exact-next |
| **05:47–05:50 / 13:47–13:50** | **HKO публикует max31.5;32 становится exact-next** | **bid56/ask63¢**, глубина достаточна; minimum5 требует `$3.15` principal | ни новой opportunity, ни paper receipt32 |
| 06:11–06:20 / 14:11–14:20 | max31.8 | YES32 bid15/ask17¢ после резкого отката рынка | второе причинное и исполнимое окно пропущено |
| 06:57–07:00 / 14:57–15:00 | HKO достигает32.0 | YES32 bid97/ask98¢ | рынок совершает финальную ротацию |
| 07:09 / 15:09 | HKO max32.2 | YES32 около99¢ | provisional winner-like state |

## Где именно недоработка

1. **Не minimum order.** После HKO31.5 правильный YES32 был исполним минимумом
   5 shares; адаптивный paper budget до `$5.25` это позволял.
2. **Не потеря HKO или стакана.** Официальная дробная температура и книги
   сохранились отдельно и правильно; VHHH не загрязнил решение.
3. **Раннее 4–9¢ окно нельзя честно назвать доказанным exact-next edge.** В тот
   момент официальный HKO максимум был ещё30.8; для32 требовались два шага.
4. **После появления причинного HKO31.5 система не пересобрала station-day.**
   Ранняя YES29 opportunity уже занимала `HKO|2026-08-18`, была инвалидирована,
   но не завершена/не заменена.
5. **Fast Causal Heating v1 это не исправляет:** общий быстрый WU-контур
   намеренно не используется для HKO. Городу нужен его собственный causal
   HKO adapter и replacement lifecycle, сохраняя source authority.

## Что взяли и упустили

- Live/order сделок не было.
- Фактический paper: YES29, 15 shares, entry total `$1.04667`; official HOLD и
  realized TP пока не доказаны. Последний сохранённый executable mark до
  инвалидирования был около `-$1.0182`.
- YES32: фактической позиции нет. Окно ask63¢ после HKO31.5 и окно ask17¢ при
  HKO31.8 были причинными, ликвидными и исполнимыми.
- Графический рост к99.9% не является нашим PnL.
- Все ветки HKO Aug18 — один экономический риск; их нельзя складывать.

## Повторяемость и обучение

- Aug3 HKO: старая позиция25 блокировала поздний правильный переход28.
- Aug14 HKO: reached floor30 проиграл upper-bias31.
- Aug17 HKO: дешёвый причинный YES32 не дошёл в Cycle5/6 из-за HKO evidence
  bridge.
- Aug18 HKO: HKO evidence уже достаточно для adaptive receiver, но ранний
  YES29 lifecycle не освободил station-day для нового exact-next32.

Это **повторяемая HKO-семья**, но не одна простая ошибка. Общая часть —
source-specific HKO transition/replacement lifecycle; settlement-защиту
ослаблять нельзя.

Learning fingerprint:

- `case_id`: `hong-kong-2026-08-18-32c-rotation-wrong-29c-lock`
- `station_icao`: `HKO`
- `market_date`: `2026-08-18`
- `weather_regime`: `continued heating 29.5→30.8→31.5→32.2`
- `information_trigger`: `official HKO max31.5 makes32 exact-next`
- `failure_layer`: `opportunity lifecycle / HKO transition coverage`
- `failure_mode`: `invalidated YES29 remains OPEN and no later YES32 receipt`
- `opportunity_status`: `missed after causal evidence; early cheap window partial`
- `weather_edge`: `yes after05:47Z; partial before`
- `timing_edge`: `yes at17–63¢ windows, strongest at06:20Z17¢`
- `execution_edge`: `yes; timestamped book, depth and minimum size proven`
- `evidence_grade`: `partial pending official settlement`
- `repair_hypothesis`: `HKO-specific same-generation transition adapter plus explicit replace-after-invalidation policy`
- `repair_test_status`: `forward_pending`

## Следующий честный тест

Не менять текущую формулу по этому кейсу. В отдельной frozen HKO paper-линии:

1. после `target_invalidated_by_higher_authorized_max` закрывать старую
   opportunity как lifecycle state, не как прибыль/убыток;
2. разрешать новую exact-next candidate только по свежему официальному HKO
   max и той же station/date/generation identity;
3. сохранять VHHH только как `decision_influence=false`;
4. сравнивать market и limit, adaptive exact-minimum и TP25/50/90 отдельно;
5. решение принимать минимум после20 независимых HKO station-days, official
   settlements и результата без крупнейшего winner.

## Статус

`partial: displayed32 / executable causal windows missed / wrong29 lock / official pending`.
