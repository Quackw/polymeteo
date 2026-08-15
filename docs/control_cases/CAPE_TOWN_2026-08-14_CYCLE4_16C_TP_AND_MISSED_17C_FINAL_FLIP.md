# Кейптаун / FACT — 2026-08-14: TP на 16°C и пропущенный финальный переворот в 17°C

## Что проверяем

**Утверждение:** Cycle 4 причинно и исполнимо открыл `YES 17°C` до финальной
вертикальной переоценки рынка.

**Вердикт: CONTRADICTED.** Позиции Cycle 4 на 17°C не было. Быстрый FACT-контур
увидел максимум 17°C в `12:49:05Z`, но атомарный snapshot в `12:57:12Z`
давал для `$1` только примерно 2.44 shares по 41¢ при minimum order 5. Через
восемь минут, в `13:05:35Z`, YES17 уже был полностью исполним: bid/ask 7/11¢,
`$1 VWAP=11.000169¢`, 9.09077 shares. Однако settlement-safe receipt тогда
имел `new_money_authorized=false`; чистый GREEN max17 появился только в
`15:15:57Z`, после перехода рынка к bid/ask 96/98¢.

При этом Cycle 4 не был полностью слепым: он заранее купил YES16 по 13¢ и
реализовал положительный paper TP по каждой альтернативной политике. Но он
также держал отдельные проигрывающие YES14 и YES18, а финальный displayed
leader YES17 не захватил. Официальный settlement остаётся pending.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Полный screenshot, SHA256 `27ddc911170d057625908380a5caec1dc716cba71578dddbfce2c3206d21d76b` | 17°C отображается 99.9%, остальные видимые корзины ниже1% | Observed / high для UI, не official settlement |
| Screenshot YES16, SHA256 `d73d847f55e98a4fcace994349b66a6ac5e2a9c9aee923433431aeec224e9213` | 16°C поднимался примерно к95%, затем упал к0 | Observed / high; graph сам не доказывает fill |
| `outputs/temperature_ladder_books/books_2026-08-14.jsonl` на VPS | Пятиминутные YES17 bid/ask, `$1` VWAP, shares, minimum order, source status | Corroborated primary journal / high |
| `outputs/station_max_jump_forward_cohort_v1/state.json` на VPS | FACT 15→16→17, causal trigger clocks; current YES17 сначала min-fail | Corroborated frozen shadow / high |
| `outputs/weather_reprice_strategy_lab_v1/state.json` на VPS | Фактические Cycle 4 entry groups, TP receipts, marks и поздний GREEN max17 | Corroborated paper state / high |
| `outputs/pre_reached_next_degree_flip_shadow_v1/state.json` | Activation `14:01:14Z`; FACT opportunity отсутствует | Corroborated / high |
| `outputs/terminal_reached_receiver_shadow_v1/state.json` | Activation `13:26:42Z`; authority-safe receiver не открыл FACT | Corroborated / high |
| Screenshot mtimes | `19:44:19Z` и `19:44:41Z`, или 21:44 Africa/Johannesburg | Observed artifact metadata / high |

Контракт: FACT, Africa/Johannesburg (UTC+2), native °C, `nearest_integer`,
корзины `≤13, 14, 15, 16, 17, 18, 19, 20, 21, 22, ≥23`.

## Что происходило

| UTC / Кейптаун | Что было известно тогда | Рынок / действие системы |
|---|---|---|
| Aug13 22:25:35 / Aug14 00:25:35 | Settlement authority GREEN max14 | Cycle 4 открыл YES16 по13¢ и YES14 по1.416431¢; это разные token exposures одного station-day |
| 07:00:58 / 09:00:58 | YES16 переоценился вверх | TP25 закрыл альтернативную политику с `+$0.35884846` after costs |
| 07:10:57 / 09:10:57 | Движение продолжилось | TP50: `+$0.65761077` |
| 09:30:58 / 11:30:58 | YES16 bid ещё выше | TP90: `+$1.08172615` |
| 10:10:46 / 12:10:46 | Authority всё ещё GREEN max14; модель P18≈19.56% | Cycle 4 открыл отдельный YES18 по `$1 VWAP=10.47619¢`; поздний mark отрицательный |
| 10:49:10 / 12:49:10 | Fast FACT max15 | Next YES16 наблюдался, но `$1` не выполнял minimum5 |
| 12:09:06 / 14:09:06 | Fast FACT max16, `HEATING_LIMITED` | Next YES17 snapshot по44¢, minimum order не выполнен |
| **12:49:05 / 14:49:05** | Fast FACT max17 | Current YES17 snapshot `12:57:12Z` по41¢, примерно2.44 shares: observation only, неисполняем для minimum5 |
| **13:05:35 / 15:05:35** | Operational max17; intraday row causal/fresh, но `new_money_authorized=false` | **YES17 bid/ask7/11¢; `$1 VWAP=11.000169¢`, 9.09077 shares, minimum5 выполнен. Cycle 4 не открыл позицию** |
| 13:26:42 / 15:26:42 | Активирован новый terminal reached receiver | У FACT нет чистого authority-safe entry; нельзя считать линию сработавшей или сломанной |
| 14:01:14 / 16:01:14 | Активирован PRE_REACHED_NEXT_DEGREE_FLIP | Событие 16→17 уже произошло; residual books 17 ещё дешёвые, но source contract в pending/conflict |
| 14:05–14:40 / 16:05–16:40 | Operational max17 сохраняется; settlement authority не разрешает новые деньги | YES17 несколько раз полностью исполним, включая `$1 VWAP≈4.84¢` в14:05 и `≈9.25¢` в14:40 |
| **15:00:33 / 17:00:33** | Рынок догоняет движение | YES17 bid/ask96/98¢; `$1` даёт около1.02 shares, minimum5 уже не выполнен; YES16 падает к1/2¢ |
| 15:15:57 / 17:15:57 | Settlement receipt наконец GREEN max17 | Causal invalidation YES16 сработал, но дешёвый вход17 уже исчез |
| 19:44 / 21:44 | Снимки пользователя | 17°C displayed99.9%, 16°C below1%; official result всё ещё не доказан скрином |

## Альтернативные объяснения

1. **Реальный переход физического максимума 16→17 и запоздалая реакция рынка.**
   Сильнее всего поддерживается causal fast observation, длинным дешёвым
   двухсторонним окном и поздним 96/98¢.
2. **Settlement-authority lag/conflict.** Доказан как непосредственная причина,
   почему authority-safe paper не мог открыть17 в исполнимом окне. Поздний
   GREEN receipt подтверждает, что identity/date были правильными, но не может
   быть перенесён назад во времени.
3. **Тонкий стакан или единичная сделка.** Может объяснять отдельные зубцы
   графика, но не серию сохранённых fully-filled `$1` snapshots с minimum5.
4. **Графический/часовой артефакт.** Точные часы графика неизвестны, поэтому
   timeline строится по server journals; это не меняет факт отсутствия позиции.

## Три преимущества

| Edge | Статус | Доказательство | Разрыв |
|---|---|---|---|
| Weather | **partial** | Fast FACT увидел правильный final displayed bucket17 до reprice | settlement authority не разрешала new money во время дешёвого окна; official pending |
| Timing | **yes operational / no authority-safe** | max17 увиден в12:49Z, reprice около15:00Z | чистый GREEN только15:15Z |
| Execution | **yes after 13:05** | 11.000169¢, 9.09077 shares, min5; повторные executable books до14:40 | исходный atomic trigger по41¢ был min-fail; полный exit depth для контрфактуальной позиции отдельно не доказан |

## Что взяли и упустили

- **YES16:** captured and executable. Одна entry group, TP25/50/90 — три
  альтернативных full-exit политики и не складываются. HOLD поздно имел
  last-proven mark `-$0.97038692`, хотя максимальный доказанный выход ранее был
  `+$6.32634538`; это показывает цену удержания через финальный переворот.
- **YES17:** operationally seen; в момент causal trigger minimum order не
  выполнен, затем fully executable, но settlement-safe entry запрещён. Статус:
  `seen operationally; correctly quarantined by authority; missed final leader`.
- **YES18:** отдельная Cycle 4 upper exposure, entry cost `$1.04476`, поздний
  last-proven mark `-$1.03569455`.
- **YES14:** отдельная reached/value exposure, entry cost `$1.04929`, последний
  сохранённый mark `-$0.24394`; timestamp не синхронен с остальными marks.
- **YES19:** station-jump shadow после max17 открыл дешёвый `higher_step_2_yes`
  по≈0.8958¢. Это не Cycle 4 и не доказательство прибыли; official pending.
- Реальных ордеров не было. Displayed17 не равен official settlement.

У трёх уникальных Cycle 4 entry groups (14/16/18) вложено примерно `$3.13755`.
Если к последним сохранённым, но **несинхронным**, marks14/18 прибавить каждую
альтернативную full-exit политику16, получается лишь исследовательская оценка:
TP25 `-$0.92079`, TP50 `-$0.62202`, TP90 `-$0.19791`, HOLD `-$2.25002`.
Это не official PnL и не синхронный closeout; вывод только один — прибыльный
TP на16 не делает station-day прибыльным после соседних exposures.

## Связь с прошлыми случаями

- `CAPE_TOWN_2026-08-12_RECEIVER_23C_FALSE_22C_FLIP`: тот же station создаёт
  быстрый price transfer после нового max. В двух из двух подробно разобранных
  Cape Town station-days достигнутая корзина оставалась дешёвой и исполнимой
  до поздней вертикальной переоценки. Но 12 августа receiver имел пригодную
  authority evidence, а 14 августа GREEN пришёл после окна; поэтому это не
  честный провал прежнего receiver repair.
- `QINGDAO_2026-08-14_CAPTURED_32C_TP_AND_SHADOW_33C_FLIP`: ближайший механизм
  authority lag. В узкой когорте Qingdao+Cape Town `2/2` быстрый источник и
  book показывали исполнимый кандидат раньше authority-safe main line.
- `SINGAPORE_2026-08-14_32C_REPRICE_BEFORE_33C_FINAL_FLIP`: та же экономика
  transient bucket TP → final +1, но ранний Singapore33 не проходил minimum;
  Cape Town17 после 13:05 проходил.

Learning fingerprint:

- `case_id`: `cape-town-2026-08-14-cycle4-16c-tp-missed-17c-final-flip`
- `station_icao`: `FACT`
- `market_date`: `2026-08-14`
- `weather_regime`: continued heating through expected peak, then final plateau
- `information_trigger`: operational FACT max16→17; late settlement GREEN17
- `failure_layer`: authority timing + portfolio selection
- `failure_mode`: executable reached final bucket appears after atomic min-fail but before settlement new-money authorization; main retains adjacent upper exposure
- `opportunity_status`: transient16 captured; final17 operationally seen and executable later but authority-quarantined/missed
- `weather_edge`: partial
- `timing_edge`: yes operational, no authority-safe
- `execution_edge`: yes in later causal window
- `evidence_grade`: confirmed books/paper/source; official pending
- `repair_hypothesis`: preserve authority gate; separately measure lag-aware operational reached receiver as quarantined shadow and retry exact bucket when minimum becomes executable
- `repair_test_status`: `ambiguous_not_fairly_tested` for terminal receiver and pre-reached line; source safeguard supported

## Проверка прежнего исправления

- TP25/50/90 действительно сохранили часть крупного transient-движения16.
- HOLD показал противоположный результат после перехода к17; exit policies
  должны оставаться альтернативами, а не суммой.
- Terminal reached receiver активирован в13:26Z, PRE_REACHED_NEXT_DEGREE_FLIP
  в14:01Z. Оба activation boundaries позже физического события; во время
  остаточного дешёвого окна authority была не clean. Статус — **ambiguous / not
  fairly tested**, не success и не failure.
- Settlement-authority quarantine сработал по контракту и не должен быть
  ослаблен задним числом только потому, что displayed outcome оказался17.
- Повторная проверка book после min-fail нужна в отдельной frozen shadow-линии:
  начальный41¢ snapshot не был исполним, а через8 минут11¢ уже был.

## Следующий честный тест

Без изменения текущей Cycle 4 формулы добавить этот механизм в уже отдельную
forward-only оценку:

1. exact reached bucket retry после первого `order_minimum_not_met` до конца
   заранее заданного окна;
2. settlement-authorized и operational-quarantined линии учитывать отдельно;
3. market и limit execution, fees, spread, `$1` VWAP и minimum order хранить;
4. TP25/50/90/HOLD сравнивать как альтернативы;
5. решение принимать минимум после20 official station-days/3 дат, показывая
   result без крупнейшего winner, winner concentration и unmarkable positions;
6. любой station/date/token/source conflict остаётся stop-condition основной
   authority-safe линии.

## Статус

`confirmed` для Cycle 4 positions, transient16 TP, operational max17,
исполняемого YES17 окна и позднего GREEN receipt; `partial` для final outcome и
PnL, потому что official settlement pending и marks не синхронны.

Live/orders/risk/Telegram не менялись.
