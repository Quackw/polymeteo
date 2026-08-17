# Мехико / MMMX — 2026-08-16, winner 27°C заблокирован minimum order и ранним слотом 23°C

## Что проверяем

**Claim:** Polymeteo мог причинно и исполнимо купить официально выигравшую 27°C
до финального рыночного скачка.

**Вердикт: PARTIAL.** Система причинно видела 27°C при max 25→26→27°C и
сохранила реальные книги, но фиксированный `$1` не проходил minimum 5 shares.
Полноценной paper-позиции не было. Canonical lifecycle ещё раньше занял
единственный station/date slot проигравшей 23°C.

## Доказательства

- Full-market screenshot, captured `2026-08-17T14:38:59Z`, SHA-256
  `bba5ab08f056223082262e87ae4da11a1801164aa79b9aa85073a351439ae298`:
  ended market, 27°C 100%; график 27°C проходит через поздний провал примерно к
  10% и затем вертикально переоценивается к 100%.
- YES26 screenshot, captured `2026-08-17T14:39:12Z`, SHA-256
  `58b963fa3abfa419f32a0807809287f258d955331fee02adf3734f2b0d4732f3`:
  26°C временно росла примерно до 85%, затем закрылась в 0%.
- `server68:outputs/official_weather_closeouts/latest.json`: `PROVEN`, MMMX,
  finalized official max 27°C, C, station/date aligned, collected
  `2026-08-17T06:07:56Z`.
- `station_max_jump_forward_cohort_v1/state.json`:
  - max25, YES27 ask 51¢, bid 28¢, `OBSERVATION_ONLY`;
  - max26, YES27 ask 51¢, bid 29¢, `OBSERVATION_ONLY`;
  - reached max27, YES27 ask 62¢, bid 59¢, `OBSERVATION_ONLY`;
  - во всех трёх случаях причина `order_minimum_not_met`, при этом книги и
    depth присутствуют.
- `station_jump_transition_lifecycle_v1/state.json`: canonical YES23 entry
  0.635728¢, total cost `$1.04968`, 157.3 shares; official payout 0,
  official PnL `-$1.04968`. Более поздние 25/26/27/28 отвергались ранним one-slot
  lock либо execution/price gates.

## Что происходило

| UTC / Mexico City | Что было известно тогда | Действие |
|---|---|---|
| ранее | Ранний дешёвый candidate 23°C | Canonical lifecycle занял один слот YES23 |
| 18:56 / 12:56 | Max достиг 25°C, heating-limited, before expected window | YES27 виден по 51¢, но `$1` даёт <5 shares; no entry |
| 19:06–19:17 / 13:06–13:17 | Max достиг 26°C, 27°C — ровно следующий градус | YES27 bid/ask 29/51¢, полная глубина, но minimum-order block |
| 20:16–20:20 / 14:16–14:20 | Max достиг 27°C | YES27 bid/ask 59/62¢; снова minimum-order block |
| позднее | 26°C временно лидировала до ~85%, затем обнулилась | Направление видно на скрине; реальный exit bid для контрфакта не доказан |
| следующий день | Official MMMX max finalized 27°C | YES27 winner; canonical YES23 official loser |

## Альтернативные объяснения

1. **Рынок недооценил продолжение 26→27°C — возможно и лучше всего согласуется
   с финалом**, но вход по 51¢ уже не является дешёвым low-entry.
2. **Рынок корректно учитывал существенный риск остановки на 26°C.** Временный
   рост 26°C до ~85% подтверждает, что исход не был очевиден заранее.
3. **Тонкая книга — не поддержано для входа:** ask depth около `$926`, но
   minimum-size требовал капитала больше `$1`.
4. **Station/unit mismatch — исключено:** exact MMMX, native C, official 27°C.

## Три преимущества

- **Weather edge: PARTIAL.** Next-degree и reached27 были видны, но сохранённая
  probability/price edge для 51¢ не доказана как положительная.
- **Timing edge: PARTIAL.** Книги 27°C сохранены до финальной 100% переоценки,
  однако точное первое market rotation time отсутствует.
- **Execution edge: CONTRADICTED для фиксированного `$1`; potentially executable
  для adaptive minimum.** Пять shares по 51¢ требуют `$2.55` до fee.

## Что взяли и упустили

- Actual canonical result: YES23, official `-$1.04968`.
- Actual YES27 position: отсутствует.
- Bounded adaptive counterfactual при ask 51¢: 5 shares, cash `$2.55`, fee
  примерно `$0.06248`, total `$2.61248`; official payout `$5`, derived
  `+$2.38752`. Это не фактическая paper-прибыль и не evidence существовавшей
  тогда adaptive cohort.
- Reached entry по 62¢: total около `$3.1589`, official derived `+$1.8411`;
  также counterfactual.
- YES26 transient: направление движения видно, но без timestamped exit bid и
  depth прибыль/TP не доказаны.
- Пересекающиеся 26/27 и разные observer-линии не складываются.

## Связь с прошлыми случаями

- Сан-Франциско 16-Aug: ранняя неправильная корзина заняла canonical slot, а
  later reached winner остался вне lifecycle.
- Джидда 17-Aug: winner receipt существовал, но был потерян при выборе позднего
  receipt. Все три — общее семейство lifecycle candidate history/selection.
- Карачи, Гуанчжоу, Чунцин, Джидда 17-Aug: correct/interesting candidate не
  прошёл fixed `$1` minimum. Мехико добавляет закрытый официальный контроль, но
  его цена 51¢ выше прежней дешёвой 6–20¢ lane.

В объединённом наборе трёх детально разобранных lifecycle-gap cases (`3/3`:
Jeddah, San Francisco, Mexico City) canonical lifecycle не сохранил поздний
сильнейший winner candidate. Причины: receipt supersession либо wrong-token
one-slot lock. Это достаточно для общего архитектурного дизайна, но не для
подгонки торговых thresholds.

## Проверка прежнего исправления

- Adaptive minimum receiver активирован 17-Aug, после этого рынка; case не может
  считаться его forward-проверкой.
- `earliest accepted receipt preservation` не решит wrong-token lock само по
  себе.
- Объединённый lifecycle repair должен хранить immutable candidate history,
  защищать accepted receipt от rejected supersession и отдельно разрешать
  reached-bucket upgrade только по frozen authority/execution rule.
- Price/value decision для 51–62¢ должна оставаться отдельным model gate; нельзя
  молча снять её вместе с техническим ремонтом lifecycle.

## Следующий честный тест

Один общий lifecycle v2, но с раздельными причинами переходов:

1. `preserve accepted same-token receipt` — техническая целостность;
2. `upgrade to settlement-authorized reached token` — frozen paper policy;
3. `adaptive minimum execution` — отдельный capital/execution policy;
4. probability/value gate не меняется без собственной forward cohort.

Replay Джидды, Сан-Франциско и Мехико используется только как acceptance tests.
Доказательство — новая activation boundary, official closes, PnL без крупнейшего
winner, капитал и отсутствие duplicated station/date risk.

## Learning fingerprint

- `case_id`: `mexico-city-2026-08-16-winner-27c-min-order-wrong-23c-slot-lock`
- `station_icao`: `MMMX`
- `market_date`: `2026-08-16`
- `weather_regime`: late heating / next-degree then reached winner
- `information_trigger`: settlement-authorized max25→26→27
- `failure_layer`: execution plus lifecycle selection
- `failure_mode`: fixed-$1 minimum and early wrong-token one-slot lock
- `opportunity_status`: captured observation; no executable fixed-$1 position
- `weather_edge`: partial
- `timing_edge`: partial
- `execution_edge`: no at `$1`, possible adaptive
- `evidence_grade`: official confirmed, causal books confirmed
- `repair_hypothesis`: unified immutable candidate lifecycle with bounded reached upgrade
- `repair_test_status`: not_tested; adaptive minimum pre-boundary

## Статус

**PROVEN official winner / PARTIAL missed opportunity / canonical official LOSS /
adaptive result counterfactual only.**

Live trading, orders, risk и Telegram не менялись.
