# Джидда / OEJN — 2026-08-11, modal price dislocation YES 40°C

## Что проверяем

**Утверждение:** после глобального ремонта Polymeteo поймал причинное и
исполнимое окно покупки `YES 40°C` до позднего роста к 96%.

**Вердикт: CONTRADICTED.** Окно было не только видно задним числом, но и
сохранено в наших книгах: `2026-08-11T11:40:48Z` рынок давал `YES 40°C`
по bid/ask `10/11¢`, $1 полностью покупал `9.0909` акции, на лучшем ask было
`16.81` акции, а последняя причинная run-matched поверхность ставила 40°C
примерно `37.285%`. Но ни одна из пяти действовавших тогда входных линий не
создала триггер на чистое падение цены. Линия `EARLY_RUN_MATCHED` уже была
занята более ранней 38°C-позицией, а три новые линии были активированы только
`15:16:23Z`, после дешёвого окна и без исторического backfill.

Отдельное утверждение — что 40°C официально выиграл — пока **UNPROVEN**:
скрин показывает 96%, но официальный Weather Underground closeout ещё не
наступил. Статус: `missed by signal/lane policy / executable paper
counterfactual / official outcome pending`. Live, orders, risk и Telegram не
менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-ca9897b9-564a-49ed-a300-286764aa7d7f.png` | На момент снимка 40°C отображался около 96%, 41°C около 5%; до финала обе линии долго конкурировали | Observed / high; график не доказывает fill или settlement |
| Метаданные PNG | Снимок создан `2026-08-11T14:56:19Z` (`17:56:19` в Джидде) | Observed / high |
| Server68 `outputs/temperature_ladder_books/books_2026-08-11.jsonl` | В `11:40:48Z` YES40 имел bid10¢ / ask11¢, top ask16.81 акций, min order5, $1 fill9.0909 акций | Corroborated / high |
| Server68 `weather_reprice_strategy_lab_v1/state.json` | До и после окна modal bucket был 40°C; P(40) держалась около 37.285%; PAPER_ENTRY по40 отсутствует | Corroborated / high |
| Server68 `peak_timing_shadow_v2/journal.jsonl` | В `11:43:14Z`: `EXPECTED_PEAK_WINDOW`, max39°C, current38°C, `COOLING_STARTED` | Corroborated / high |
| Server68 temperature ladder | Рынок YES40: ask43¢ в00:00Z, 44¢ в08:00Z, минимум11¢ в11:40Z, 42¢ в13:00Z, 92¢ в14:00Z, 96¢ в14:40Z | Corroborated / high |
| Server68 WU intraday proof | Hourly 40°C относится к `14:00Z` и впервые получен в `14:50:09Z`; к этому времени ask40 уже96¢ | Corroborated / high |
| Server68 official closeout | `OEJN|2026-08-11` = `NO_EVIDENCE`, причина `station_day_registered_closeout_not_due` | Corroborated / high |

Неизвестно: часовой пояс шкалы Polymarket, точный trade-by-trade источник
каждого движения и официальный winner. Эти пробелы не меняют доказанный факт
исполнимого 11¢-окна.

## Что происходило

Станция `OEJN`, часовой пояс `Asia/Riyadh` (UTC+3), рынок в °C, правило
`nearest_integer`.

| UTC / Джидда | Что было известно тогда | YES40 | Действие Polymeteo |
|---|---|---:|---|
| 00:00 / 03:00 | День только начался, operational max33°C | bid42 / ask43¢ | EARLY_RUN_MATCHED уже выбрал более дешёвый YES38 по8.33¢ |
| 07:00 / 10:00 | Operational max36°C, heating continues | bid43 / ask46¢ | STATION_JUMP_LAG купил36; HEATING_MOMENTUM купил37 |
| 08:00–09:00 / 11:00–12:00 | Fast max39°C, exact hourly-history ещё max38°C | ask44→42¢ | Модель давала P40 около37–38%, но after-cost edge был нулевой/отрицательный; поздний вход правильно не сделан |
| 09:16 / 12:16 | Ранние TP: YES38 закрыт +$0.33081, YES39 закрыт +$0.40425 | около40¢ | Это реальные paper TP, но не позиция40 |
| **11:40:48 / 14:40:48** | Fast max39°C; `EXPECTED_PEAK_WINDOW`; current38°C; `COOLING_STARTED`; persistent modal40 | **bid10 / ask11¢** | **Нового trigger нет. Окно пропущено** |
| 12:30–13:00 / 15:30–16:00 | Hourly-history подтверждает только39°C | ask растёт к42¢ | Exact source всё ещё не знает40 |
| 14:00 / 17:00 | Рынок уже перестраивается | bid68 / ask92¢ | Observer фиксирует sustained repricing; вход уже плохой |
| 14:50 / 17:50 | WU history впервые приносит observation40°C за14:00Z | bid95 / ask96¢ | Source proof приходит причинно поздно; min order для $1 не проходит |
| 14:56 / 17:56 | Пользовательский скрин | displayed40=96%, 41=5% | Official closeout pending |

## Альтернативные объяснения

1. **Рынок получил более быстрый источник40 раньше Polymeteo.** Это наиболее
   вероятное объяснение роста после13Z. Точный внешний feed не установлен.
2. **Поздний рост — thin-book/одна сделка.** Ослабляется сохранёнными книгами:
   в14:40 bid95/ask96 и 50+ акций на best ask, то есть это не только один
   нарисованный midpoint.
3. **40°C ещё мог проиграть 41°C.** На момент11:40 это было реально; P41 тоже
   была существенной. Поэтому результат40 нельзя передавать назад как знание.
   Но modal40 по11¢ уже имел положительный причинный after-cost EV.
4. **Cooling должен был запрещать любую верхнюю ступень.** Скрин и поздняя
   hourly-запись показывают контрпример: в Джидде возможен поздний reheating /
   delayed high. Значит `COOLING_STARTED` полезен как риск, но не должен
   уничтожать отдельный modal-price-dislocation paper-тест.

## Три преимущества

| Преимущество | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather edge | provisional yes | persistent modal40, run-matched P40≈37.285%, fast max39 | official winner pending; exact history тогда видел только38 |
| Timing edge | yes in data, no in strategy | цена11¢ сохранена за3ч09м до первого receipt40 | отсутствовал price-only signal trigger |
| Execution edge | yes for $1 paper | bid10/ask11, top ask16.81, 9.09 shares > min5 | реального fill не было; $10 требует отдельной ladder-проверки |

## Что взяли и упустили

- Реальных/live-сделок не было.
- Lab взял YES38 и YES39 и закрыл их TP25 с результатами `+$0.33081` и
  `+$0.40425` после затрат.
- Lab не имел ни одной позиции YES40.
- HOLD38 позже снова ушёл в минус; ранний TP был полезен, но не заменял выбор
  итоговой modal-корзины.
- Классификация YES40: `missed by signal/lane policy`.
- Это не `missed by data`: книга, температура, timing и probability были
  сохранены.

## Ограниченные контрфакты

| Сценарий | Информация | Вход | Выход/итог | Результат | Валидность |
|---|---|---|---|---:|---|
| Фактический lab40 | Тогдашняя система | нет | — | $0 | proven |
| Modal price recheck | Только данные до11:40:48Z | $1 по11¢ + fee4.45¢; 9.0909 shares | bid95¢ в14:40; exit fee≈2.159¢ | **+$7.57027** paper mark | executable counterfactual; not a real fill |
| HOLD official | Те же данные | тот же | если официальный winner40 | **+$8.04641** | outcome pending |
| Купить только самый дешёвый positive-EV tail | Тогдашняя поверхность | вероятно YES41 вместо40 | displayed41=5% | вероятный loss | показывает, почему нужен modal constraint |
| Дисциплинированный no-trade | Недоверие к fast39 / cooling | нет | — | $0 | valid conservative baseline |

Контрфакт не использует будущий receipt40 для входа. Он использует только
fast max39, timing, заранее рассчитанную probability и фактическую ask-лестницу.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `jeddah-2026-08-11-modal-price-dislocation-40c`
- `station_icao`: `OEJN`
- `market_date`: `2026-08-11`
- `weather_regime`: desert late heating / cooling flag / late extra degree
- `information_trigger`: market price dislocation without a new weather trigger
- `failure_layer`: signal + portfolio lane policy
- `failure_mode`: persistent modal bucket repriced below causal probability, but no price-only emitter; earlier lane occupied
- `opportunity_status`: missed by logic/calibration
- `weather_edge`: provisional yes
- `timing_edge`: yes in retained data
- `execution_edge`: yes for $1 paper
- `evidence_grade`: partial
- `repair_hypothesis`: modal price-dislocation recheck with exact source/date/unit, min-order, after-cost and bounded one-entry controls
- `repair_test_status`: forward_pending

Ближайший узкий случай —
[`BUSAN_2026-08-11_PRICE_ONLY_DISLOCATION_31C.md`](BUSAN_2026-08-11_PRICE_ONLY_DISLOCATION_31C.md):
там тоже сохранённая причинная вероятность не была переоценена после падения
цены без нового station jump. Узкая повторяемость: **2/2** просмотренных
`price-only dislocation` случаев (Busan31, Jeddah40). Ankara32 связана, но не
входит в denominator: там новый station jump создал receiver trigger.

Чэнду35 и Шэньчжэнь37 показывают две границы: adaptive min-order нужен, когда
модель уже выбрала правильную ступень; heating-momentum хорошо работает при
новом градусе. Джидда отличается тем, что полезная информация была старой, а
новой была только цена.

## Проверка прежнего исправления

- Run-matched calibration помогла: modal bucket был именно40, а не случайный
  дешёвый tail.
- Book/fee/min-order repair сработал: окно11¢ доказано исполнимым для $1.
- Source integrity сработала честно: fast39 не выдавался за official40.
- Пять исходных signal families не покрывают чистый price-only recheck.
- Три новых families активированы после окна и по контракту не backfill-ят
  историю. `REMAINING_HEAT_BUDGET` всё равно требовал бы
  `HEATING_CONTINUES`, тогда как Джидда уже имела `COOLING_STARTED`.

Следовательно, прежний repair не сломан; он **неполон** для этого механизма.

## Следующий честный тест

Отдельная paper/shadow гипотеза `MODAL_PRICE_DISLOCATION_RECHECK_V1`:

1. Заморозить последнюю причинную run-matched поверхность и modal bucket.
2. При новом same-token book snapshot без погодного триггера повторно считать
   min-order, $1/$10 fill, fee, spread, slippage и after-cost EV.
3. Разрешать только persistent modal bucket, не самый дешёвый tail; отдельно
   журналировать modal+adjacent basket как исследовательский контроль.
4. Не ослаблять exact station/date/unit, source freshness, generation identity,
   official settlement и execution gates.
5. Набрать минимум20 независимых station-days. Метрики: official HOLD PnL,
   TP25/50/90, результат без крупнейшего winner, пропуски и false positives.
6. Stop condition: отрицательный official PnL или преимущество исчезает без
   крупнейшего случая.

До forward-серии не менять production threshold и не включать live.

## Статус

`partial / causal executable price-only opportunity proven / missed by current
signal set / displayed winner only / official outcome pending`.
