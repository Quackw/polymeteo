# Нью-Йорк 17 августа 2026 — официальная 80–81°F была видна, но `$1` пропустил ложную 82–83°F

## Что проверяем

**Claim:** Polymeteo причинно выбрал будущую официальную корзину `YES 80–81°F`
до финальной переоценки, но старый фиксированный бюджет `$1` не набрал
minimum order в пять shares. Одновременно более дешёвая верхняя корзина
`YES 82–83°F` прошла тот же порог и получила observer `PAPER_ENTRY`, хотя
официально проиграла.

**Вердикт: PROVEN для выбора правильной корзины и асимметричного архитектурного
пропуска; PARTIAL для точного five-share исполнения.** При authorised max
`78°F` сохранены `HEATING_CONTINUES`, exact-next `YES80`, bid/ask `48/52¢` и
большая aggregate ask-depth. Но полный ladder для пяти shares в историческом
receipt не сохранён, поэтому точный five-share VWAP является обоснованным
counterfactual, а не доказанным fill.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин, SHA256 `f24c6abb…` | ended UI: `80–81°F 100%`; нижние 76–79°F временно поднимались и обнулились | Observed / high для UI |
| `station_max_jump_forward_cohort_v1/observations_2026-08-17.jsonl` | причинная KLGA progression `69→…→79°F`, candidates и книги до движения | Corroborated / high |
| receipt `19:33:06Z` | при max78 `YES80` exact-next, bid48/ask52¢, `HEATING_CONTINUES`, expected peak window | Corroborated / high |
| тот же receipt | aggregate bid-depth `$139.7934`, ask-depth `$707.6162`; отказ только `order_minimum_not_met` | Corroborated / high |
| receipts `19:33:06Z`, `20:03:34Z` | дешёвая `YES82` прошла min5 по16¢ и19¢ и получила observer entries | Corroborated / high |
| official reached closeout | official daily max `26.6667°C = 80°F`, winner `80–81°F`, authority GREEN | Official / high |
| frozen fee arithmetic | при плоском ask52¢ min5: principal `$2.60`, fee `$0.0624`, total `$2.6624`, official HOLD `+$2.3376` | Derived / medium-high; exact ladder missing |

Скрин сохранён `2026-08-18T17:59:21Z`. Нью-Йорк в дату события UTC−4.
Cursor timestamps графика отсутствуют, поэтому график не используется как
доказательство времени входа.

## Что происходило

| UTC / New York local | Что было известно | Рынок | Действие Polymeteo |
|---|---|---|---|
| 18:09 / 14:09 | authorised max76, cooling started, expected peak window | `YES80` +2 bid41/ask45¢ | правильный широкий upper candidate замечен, но `$1` не набрал min5 |
| 18:39 / 14:39 | max77, limited heating | `YES80` +2 bid43/ask48¢ | повторное observation-only из-за minimum |
| 19:29–19:33 / 15:29–15:33 | max78, `HEATING_CONTINUES`, до p50 peak около23 минут | **exact-next YES80** bid48/ask52¢ | правильная корзина сохранена; position не создана |
| тот же trigger | система ещё допускает +2 | `YES82` bid15/ask16¢ | дешёвая ложная upper корзина получила observer `PAPER_ENTRY` |
| 19:59–20:03 / 15:59–16:03 | max79, heating continues | exact-next YES80 bid62/ask63¢ | снова observation-only; ещё одна YES82 observer entry по19¢ |
| 20:28 onward | authorised max79, затем official closeout80°F | winner80–81°F | official settlement подтверждает правильный exact-next |

## Альтернативные объяснения

1. **Реальное продолжающееся прогревание KLGA.** Лучше всего подтверждается
   progression, `HEATING_CONTINUES` и достижением80°F.
2. **Финальная вертикаль — market/settlement rotation.** Вероятна для последней
   части графика, но не отменяет causal книги80°F до official closeout.
3. **Пяти shares по52¢ могло не быть на одном уровне.** Полностью исключить
   нельзя: сохранены best ask, `$1` average и aggregate depth, но не полный
   `asks_top`. Поэтому execution edge только PARTIAL.
4. **Ошибка станции, единицы или дня.** Не поддерживается: KLGA, Fahrenheit,
   local date и settlement authority согласованы; passport GREEN.

## Три преимущества

| Edge | Статус | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **yes** | exact-next80 выбрана при max78/79 и официально достигнута | один station-day не доказывает стратегию |
| Timing | **yes** | timestamped books сохранены до resolution и до UI100% | точное время UI vertical неизвестно |
| Execution | **partial** | ask52¢ и большая aggregate depth; min5 стоил бы около `$2.6624` | five-share ladder/VWAP не сохранён |

## Что взяли и упустили

- `YES80–81°F`: **captured as causal exact-next observation, missed as canonical
  paper position**. Counterfactual official HOLD от min5 по плоскому52¢ —
  `+$2.3376` после paper fee. Это не realized PnL.
- `YES82–83°F`: observer дважды создал дешёвые `PAPER_ENTRY` в том же
  station-day; official winner80°F делает верхнюю корзину проигравшей.
- Эти entries — один KLGA17 экономический риск. Их нельзя складывать с missed
  YES80 или с другими стратегиями.
- Realized paper TP по winner: отсутствует. Open mark: отсутствует. Official
  settlement: 80°F. Live orders: не отправлялись.

## Связь с прошлыми случаями

- **New York11:** правильная86–87°F была взята, затем появился проигравший
  hotter88–89°F — сходный post-hit upper overshoot.
- **New York13:** правильная86°F пропущена, ложная upper88°F куплена — тот же
  KLGA upper-basket bias.
- **Helsinki18:** правильная финальная20°C заблокирована fixed `$1`, а дешёвые
  observer legs жили отдельно.
- **Munich/Warsaw18:** правильная актуальная корзина существовала в observer,
  но не получила единый canonical lifecycle.

В узком наборе разобранных KLGA11/13/17 верхнее смещение проявилось в `3/3`
кейсов. Это не population rate: denominator ограничен только named review
cases. Специфический fingerprint Нью-Йорка17 — цена-зависимая асимметрия:
дорогой правильный exact-next блокируется `$1`, дешёвый ложный +2 проходит.

## Проверка прежних ремонтов

- Adaptive minimum activation `2026-08-17T11:45:03Z` предшествовала лучшему
  окну, но KLGA17 opportunity отсутствует: **repair weakened по coverage/source
  consumption**, хотя арифметика sizing остаётся корректной.
- Cycle6 был активен, но KLGA17 opportunity отсутствует: кейс не стал его PnL.
- Unified lifecycle v2 получил только старый KLGA bucket76 receipt и отклонил
  его; winner80 не получил ownership.
- Generic reopen/consumption repair активирован только18 августа и исторический
  кейс не тестирует.
- Settlement safeguard **supported**: официальный winner не смешан с UI mark.

## Следующий честный тест

Формулу по одному Нью-Йорку не менять и исторический PnL не backfill. В уже
активной forward cohort требовать:

1. полный immutable authority/identity/book envelope с `asks_top` для min5;
2. adaptive minimum только для выбранной causal current/exact-next корзины;
3. один owner на station/date/token и один station-day capital envelope;
4. дешёвый +2 не получает преимущество только потому, что помещается в `$1`;
5. TP25/50/90/HOLD считаются отдельно от official settlement и open mark;
6. минимум20 независимых close, положительный after-cost result и отчёт без
   крупнейшего winner до модельного решения.

## Learning fingerprint

- `case_id`: `new-york-2026-08-17-official-80f-minimum-false-82f-upper`
- `station_icao`: `KLGA`
- `market_date`: `2026-08-17`
- `weather_regime`: sustained late-afternoon heating into exact-next
- `information_trigger`: authorised max78 plus HEATING_CONTINUES
- `failure_layer`: adaptive sizing coverage / basket ownership
- `failure_mode`: fixed-$1 blocks correct expensive exact-next while cheap losing +2 passes
- `opportunity_status`: causal correct winner observed; canonical position missed
- `weather_edge`: yes
- `timing_edge`: yes
- `execution_edge`: partial
- `evidence_grade`: official outcome and causal selection confirmed; exact min5 VWAP partial
- `repair_hypothesis`: shared adaptive sizing after causal selection plus single-owner lifecycle
- `repair_test_status`: historical adaptive coverage weakened; forward generic test pending

## Статус

`PROVEN official winner / PROVEN causal correct selection / PROVEN asymmetric
process failure / PARTIAL exact min5 execution / NO winner paper position / NO
realized winner PnL / no live order`.
