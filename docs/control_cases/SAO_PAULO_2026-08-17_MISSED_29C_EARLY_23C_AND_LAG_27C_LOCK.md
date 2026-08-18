# Сан-Паулу / SBGR — 2026-08-17, 29°C не взята, ранняя 23°C и lag-27°C заняли жизненный цикл

## Что проверяем

**Утверждение:** Polymeteo до поздней переоценки создал причинную и исполнимую
paper-позицию `YES 29°C`.

**Вердикт: CONTRADICTED.** В paper/runtime-артефактах есть `YES23`, `YES27` и
исследовательский `NO30`, но позиции `YES29` нет. Скрин показывает `29°C
99.3%`, однако официальный settlement ещё pending, а точное раннее дешёвое
окно `YES29` не подтверждено timestamped книгой. Live/orders/risk/Telegram не
менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-ada9887e-b450-45f1-ba74-d4d9687a5c5c.png`, SHA-256 `4e93fc…fd700` | 29°C поздно поднялась примерно из зоны20–30% к99.3%; 31°C упала ниже1% | Observed / high; график не доказывает fill и точное время |
| server68 `wu_intraday_station_observations/latest.json` | SBGR: 19→22→25→27→29°C в14:00–18:00Z | Corroborated / high; данные provisional |
| server68 `station_jump_transition_lifecycle_v1/{latest,state,actions}` | Paper YES23 по0.5¢; градус достигнут, но позиция не получила исполнимый TP | Corroborated / high |
| server68 `pre_rotation_market_lag_receiver_v1/journal_2026-08-17.jsonl` | Paper YES27: $10 VWAP13.103¢, поздний mark −$8.0928 | Corroborated / high |
| atomic passport `25335a0c…json.gz` | В17:15Z YES29 имела27/55¢; $1 давал1.82 shares `< min5` | Corroborated / high |
| `weather_causal_candidates_2026-08-17.json` | Отдельный NO30 закрыл paper TP +$0.763157 | Corroborated / high; не складывается с YES-линиями |
| latest book20:30Z | YES29 bid99.5%; остальные соседние ступени обнулились | Corroborated / high; это поздний mark, не вход |

Filesystem mtime скрина: `2026-08-17T22:27:23Z`. Временная шкала рынка на
скрине не имеет cursor clocks, поэтому изгибы нельзя привязать к минуте.

## Что происходило

| UTC / Сан-Паулу | Что было известно | Рынок / действие |
|---|---|---|
| 14:00 / 11:00 | settlement station показывает19°C, нагрев продолжается | будущая29 ещё не причинно доказана |
| 14:43 / 11:43 | триггерный max21, `HEATING_CONTINUES` | jump-lifecycle покупает YES23 по0.5¢, $1.04975 за200 shares |
| 15:00–16:00 / 12:00–13:00 | SBGR проходит22→25°C | YES23 достигнута, но full-position exit отсутствует; слот остаётся ACTIVE |
| 17:00 / 14:00 | settlement station достигает27°C | появляется причинная ступень27 |
| 17:15–17:16 / 14:15–14:16 | authorized max27; YES27 bid/ask4.1/12.3¢; YES29 27/55¢ | pre-rotation покупает YES27 на$10 по VWAP13.103¢; YES29 не проходит fixed-$1 min5 и не создаётся |
| 17:17 / 14:17 | рынок уже не поддерживает27 | исполнимый mark YES27: −$8.0928 |
| 18:00 / 15:00 | settlement station печатает29°C | правильная новая ступень стала известна, отдельного paper upgrade на29 нет |
| 20:30 / 17:30 | день остывает; intraday max29, open daily summary конфликтно показывает30 | YES29 bid99.5%; официальный исход всё ещё не доказан |

## Альтернативные объяснения

1. **Поздняя переоценка была реакцией на print29.** Наиболее вероятно:
   settlement-station действительно перешла27→29 между17:00 и18:00Z.
2. **Рывок вызван тонкой книгой.** Возможен как часть движения, но поздняя
   двусторонняя книга подтверждает устойчивый bid99.5%, а не один midpoint.
3. **Официально должна выиграть30°C.** Open daily summary показывает30, тогда
   как intraday station series и рынок показывают29. До finalized closeout это
   реальный source conflict, а не основание объявлять winner.

## Три преимущества

| Edge | Статус | Доказательство | Где сломалось |
|---|---|---|---|
| Weather | partial | модели ожидали около28.4°C; станция причинно дошла до27 и затем29 | exact29 не была выбранной paper-ступенью |
| Timing | partial | 27°C увидена до финальной99% переоценки29 | pre-rotation зафиксировал старую reached27 вместо upgrade29 |
| Execution | no для доказанного раннего29 | в17:15 YES29 стоила55¢ и $1 не проходил min5 | ранняя цена20–30% видна лишь на графике без causal book |

## Что взяли и упустили

- `YES23`: реальный paper-entry, но не победитель; TP не реализован.
- `YES27`: реальный $10 paper-entry, ранний mark `−$8.0928`.
- `YES29`: не взята. Теоретическое движение видно, исполнимый ранний вход
  ниже30¢ — **UNPROVEN**.
- `NO30`: отдельная research-линия реализовала `+$0.763157`; это не прибыль
  YES-стратегии и не может компенсировать её позиции в агрегате.
- Official settlement: pending из-за 29/30 source conflict. Open marks и
  realized paper TP не смешиваются.

## Связь с прошлыми случаями

Fingerprint:

- `case_id`: `sao-paulo-2026-08-17-missed-29c-early-23c-and-lag-27c-lock`
- `station_icao`: `SBGR`
- `market_date`: `2026-08-17`
- `weather_regime`: strong afternoon heating / multi-degree step / late cooling
- `information_trigger`: settlement station 22→25→27→29
- `failure_layer`: lifecycle / selection / execution
- `failure_mode`: early wrong-bucket slot plus stale reached lag target; no winner upgrade
- `opportunity_status`: winner missed; earlier wrong steps captured
- `weather_edge`: partial
- `timing_edge`: partial
- `execution_edge`: unknown for cheap29; no at17:15 fixed-$1
- `evidence_grade`: partial
- `repair_hypothesis`: immutable receipts plus one canonical upgradeable lifecycle
- `repair_test_status`: `forward_pending`

Ближайшие механизмы: Mexico16, San Francisco16, Tel Aviv17, Milan17 и
London17. В узкой документированной когорте wrong-token slot lock повторился
минимум в `6/6` этих comparable station-days вместе с São Paulo17. Это не
оценка прибыльности; это архитектурная повторяемость выбора/сопровождения.

## Проверка прежнего исправления

- Pre-rotation lag receiver существовал до сигнала и действительно открыл
  позицию, но выбрал reached27, который быстро потерял цену: гипотеза
  **weakened**, не failed по одному кейсу.
- Unified lifecycle v2 был только что развёрнут с новой activation boundary и
  не может честно получить кредит за старые receipts этого дня: `not_tested`.
- Settlement-authority guard правильно не объявил29 или30 официальным
  winner при конфликте источников: safeguard `supported` и должен остаться.

## Следующий честный тест

Frozen forward cohort, без изменения текущего дня:

1. При каждом новом settlement-authorized max сохранять immutable receipt
   reached/current/+1/+2 с bid/ask, min size, $1 и exact-minimum VWAP.
2. Unified lifecycle выбирает одну каноническую позицию, но может заменить
   старую ступень только по заранее заданному causal upgrade rule.
3. Success: минимум20 независимых station-days, official result, realized TP,
   open mark, capital и результат без крупнейшего winner.
4. Failure/rollback: upgrade увеличивает ложные верхние хвосты или обходит
   station/date/unit/source-conflict guards.

## Статус

`PARTIAL learning case / YES29 capture contradicted / official pending`.
