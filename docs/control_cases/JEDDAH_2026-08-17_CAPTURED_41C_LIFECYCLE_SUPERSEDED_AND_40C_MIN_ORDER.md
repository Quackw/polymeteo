# Джидда / OEJN — 2026-08-17, captured YES41, потерянный lifecycle и transient YES40

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо открыл будущий лидер
`YES 41°C` до переоценки рынка.

**Вердикт: PROVEN.** Broad station-jump observer при max39 и
`HEATING_CONTINUES` открыл paper YES41 по17¢; `$1` давал5.88 shares и проходил
minimum5. Позднее сохранённый bid99¢ имел top size16.65 и полностью исполнял
лот. Official settlement и realized TP pending. Общий lifecycle не сопровождает
этот вход: он выбрал более позднее rejected-наблюдение YES41 по40¢, поэтому
фактическая ранняя paper-ветка не получила TP.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Полный скрин SHA256 `7cc65728…` | UI41 97.4%, 42 2.3%; поздний вертикальный рост41 | Observed / high для UI |
| Скрин YES40 SHA256 `a0d416fc…` | 40°C вырос почти к100%, затем упал к0 | Observed / high для UI |
| station jump receipt08:45:50Z | max38→39, `HEATING_CONTINUES`; YES41 PAPER_ENTRY avg17¢ | Corroborated / high |
| causal book13:00:45Z | YES41 bid99¢, top size16.65, полное исполнение раннего lot | Corroborated / high |
| station jump lifecycle | YES41 REJECTED по более поздней observation40¢; ранняя17¢ ветка отсутствует | Corroborated / high |
| replay YES40 | ask-series достигал99.8%; фактического YES40 entry нет | Corroborated / high |
| official closeout | `NO_EVIDENCE`, station-day not due | Corroborated / high |

Скрины созданы `2026-08-17T13:29:33Z` и `13:29:46Z`. Станция OEJN,
timezone `Asia/Riyadh`, exact Celsius buckets; timezone графика неизвестен.

## Что происходило

| UTC / Jeddah | Knowable then | Market | Polymeteo |
|---|---|---|---|
| 05:52–06:50 / 08:52–09:50 | max34→36, heating продолжается | дешёвые36–38 | broad observer открывает несколько ранних upper branches |
| 08:42–08:45 / 11:42–11:45 | max38→39, `HEATING_CONTINUES`, до median peak182 мин | YES40 ask35¢; YES41 ask17¢ | YES40 observation-only из-за min5; **YES41 PAPER_ENTRY $1** |
| 09:01–09:05 / 12:01–12:05 | max39→40, heating continues | YES40 ask54¢; YES41 ask40¢ | оба min-order blocked; lifecycle позднее выбирает именно rejected YES41 40¢ |
| около12:10 / 15:10 | max40, later cooling/stall | YES40 bid99¢ | transient exit был исполним, но позиции40 нет |
| 13:00 / 16:00 | max40, market anticipates jump | YES41 bid99¢, size16.65 | ранний17¢ lot имеет derived executable mark около+$4.78, но TP receipt отсутствует |
| 13:01–13:07 / 16:01–16:07 | station jump40→41 | YES41 ask98¢ | broad observer открывает adverse NO41 и upper YES42/43 |
| 13:29 / 16:29 | screenshots | UI41 97.4%, YES40 below1% | official pending |

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Ранг |
|---|---|---|---|
| Реальный heating transition39→41 дал ранний edge | causal HEATING_CONTINUES, entry17¢, later bid99¢ | +2 basket broad, не calibrated exact selector | 1 |
| YES41 — случайная дешёвая tail покупка | observer покупал много соседних tails | station path39→40→41 и full exit align | 2 |
| YES40 spike был неисполняем | chart alone | bid99¢ с достаточной depth сохранён | 3, отвергнуто |

## Три преимущества

| Edge | Наличие | Доказательство | Ограничение |
|---|---|---|---|
| Weather | partial/yes for broad path | max39, heating continues, +2 included41 | selector не доказан отдельно от broad basket |
| Timing | yes | entry17¢ до move99¢ и print41 | main Cycle6 отсутствует |
| Execution | yes | entry5.88 shares; exit bid99 size16.65 | realized TP отсутствует из-за lifecycle routing |

## Что взяли и упустили

- YES41: **captured and executable** broad paper; derived open executable mark
  около `+$4.78` after modelled fees, не realized PnL.
- YES40: **seen but blocked by fixed-$1 minimum**; exact5 shares по35¢ стоили
  бы около `$1.81` total и могли выйти с derived `+$3.14`. Это контрфакт, не PnL.
- Lifecycle: **missed by observation selection** — later rejected40¢ receipt
  superseded earlier accepted17¢ receipt for the same token.
- After reached41 observer opened NO41/YES42/43; overlapping adverse branches
  не складываются с winner41.
- Cycle6/rotation/lag фактической OEJN позиции не имели; live/orders disabled.

## Связь с прошлыми случаями

Этот кейс повторяет Helsinki/Busan/Chongqing Aug17: broad observer захватил
исполняемый рост, но TP lifecycle не реализовал его. В узкой сегодняшней
когорте доказанных captured moves это `4/4` без realized TP receipt
(Busan26, Helsinki22, Chongqing35, Jeddah41).

Для min-order это четвёртый сегодняшний winner/major-move near-miss после
Karachi31, Guangzhou34 и Chongqing36: `4/4` рассмотренных exact/major candidates
имели exchange-valid exact-min counterfactual, но adaptive receiver был
активирован только позже и не может backfill этот день.

Learning fingerprint:

- `case_id`: `jeddah-2026-08-17-captured-41c-lifecycle-superseded`
- `station_icao`: `OEJN`
- `weather_regime`: sustained heating, late stall, jump40→41
- `information_trigger`: settlement-aligned max38→39 with HEATING_CONTINUES
- `failure_layer`: lifecycle/exit routing
- `failure_mode`: later rejected observation supersedes earlier executable PAPER_ENTRY for same token
- `opportunity_status`: captured and executable; TP not realized
- `weather_edge`: partial/yes
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed process; official pending
- `repair_hypothesis`: `EARLIEST_ACCEPTED_ENTRY_RECEIPT_PRESERVATION_V1`
- `repair_test_status`: `forward_pending`

## Проверка прежнего исправления

- Atomic identity, source, book/depth and fee capture: **supported**.
- Adaptive-minimum receiver: cannot test; activation occurred after relevant40
  window and no backfill is allowed.
- Station-jump lifecycle bridge: **weakened/contradicted for same-token multiple
  observations**; it imported the rejected later receipt instead of the accepted
  earlier receipt.
- Main Cycle6: not tested by this broad +2 entry.

## Следующий честный тест

P0 technical repair without strategy change: lifecycle must preserve the
earliest valid causal `PAPER_ENTRY` per strategy/station/date/token and never
replace it with a later `OBSERVATION_ONLY/REJECTED` receipt. Later receipts may
update mark/TP only. Canary must prove source position counts and economics
unchanged, then future entries must receive TP25/50/90. Keep station/date/token
dedup and official/TP/open mark separation.

## Статус

`PROVEN captured YES41 / PROVEN executable +$4.78 derived mark / PROVEN lifecycle supersession gap / official and realized TP pending`.
