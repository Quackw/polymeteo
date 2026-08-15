# Mature Asia cohort — 2026-08-14 — zero displayed-leader capture

## Что проверяем

Claim: `В четвёртом paper-цикле Polymeteo причинно открыла YES на текущую
лидирующую корзину хотя бы в одном из 14 дополнительно просмотренных зрелых
рынков до их поздней переоценки.`

Verdict: **CONTRADICTED** для факта paper-позиций и текущих displayed leaders,
confidence high. В 14 рынках было 14 уникальных cycle4 entry-групп на 10
станциях, но `0` YES-групп совпали с текущей лидирующей корзиной; одна группа
была противоположной ставкой `NO34` в Лакхнау. Это не verdict по официальным
победителям: все settlement остаются pending.

## Доказательства

- Browser review `2026-08-14 10:18–10:30Z`: полноэкранные графики 14 рынков,
  exact cursor clocks и screenshot hashes пока pending.
- Server `city_station_day_health/latest.json`, capture `10:18:45Z`: все 14
  station-days после ожидаемого peak window; точные station/date identities.
- Server `weather_reprice_strategy_lab_v1/latest.json`, generated near
  `10:37Z`: entry groups, causal entry books, fees, alternative TP exits and
  cycle identity.
- Server read-only `evaluation_archive.sqlite3`: latest causal probability
  surfaces, winner books and rejection reasons.
- Server `weather_source_authority_audit_v1/latest.json`, generated near
  `10:41Z`: GREEN only for LLBG, OPKC, VILK and ZGSZ; remaining reviewed rows
  were NO_EVIDENCE at that capture.
- Server `reached_vs_next_calibration_shadow_v1/latest.json`, `10:41:09Z`:
  6 resolved independent station-days of required 20; calibration did not yet
  improve both Brier and log loss.

Evidence grade: corroborated position identity and paper execution for actual
entries; screenshot-only graph path; missed-winner execution pending.

## Почему система так часто брала соседнюю корзину

Свежий cross-cycle audit frozen state и SQLite evaluation archive на
`2026-08-14T12:53:35Z` отделил ранний прогноз от поздней верхней погони.

- В Cycle 4 было 45 уникальных `HOLD_OFFICIAL` entry groups: 10 входов в
  settlement-authorized reached bucket и 35 входов выше достигнутого максимума.
- `PERSISTENT_VALUE_TOP2` создал 34 группы. Из них только одна была reached,
  а 33 были выше reached. Это probation-линия, но именно она формирует 76%
  всех независимых входов Cycle 4.
- Механизм детерминирован кодом: при каждом изменении book fingerprint линия
  сначала оставляет две корзины с максимальной calibrated probability
  (`probability >= 15%`), затем разрешает полностью исполнимую корзину с ask
  до 20 cents и положительным expected edge. Она не требует, чтобы корзина
  уже была достигнута, и не запрещена после expected peak/cooling.
- Settlement safeguard запрещает верхнюю YES при явном source conflict. При
  `GREEN` authority он подтверждает идентичность источника, но не превращает
  текущий running maximum в потолок будущей температуры. Поэтому дешёвая
  unreached top-2 корзина остаётся допустимой даже после слабого/ошибочного
  terminal verdict.

Same-snapshot audit 33 верхних `PERSISTENT_VALUE_TOP2` входов показал, почему
reached-корзина не была куплена вместо них в тот же момент:

| Причина для reached-корзины | Групп |
|---|---:|
| Ask уже выше 20 cents | 12 |
| Reached bucket отсутствовал в доступной ladder | 11 |
| Не было двухстороннего стакана | 5 |
| Не было даже raw probability edge | 2 |
| Receiver блокировал `HEATING_CONTINUES` | 1 |
| Выглядел потенциально допустимым, нужен exact entry audit | 2 |

Следовательно, в большинстве случаев модель не выбирала соседнюю дешёвую
корзину вместо одновременно дешёвой reached-корзины. Она пропускала более
раннее временное окно reached-корзины, а после её переоценки покупала дешёвый
верхний residual по всё ещё тёплой probability surface.

Самое сильное доказательство модельного дефекта — четыре top-2 входа после
expected peak: `NZWN YES14`, `WMKK YES34`, `RKSI YES31`, `LLBG YES33`.
Первые три вошли выше settlement-authorized maximum по 1.58c, 0.78c и 0.26c;
для NZWN и RKSI timing уже говорил `COOLING_STARTED`, а достигнутые корзины
стоили около 99c или не имели ask. Это исполнимые дешёвые lottery-входы, но не
доказанная weather edge и не замена пропущенному раннему winner entry.

## Что происходило

| Station | Displayed leader | Cycle4 paper exposure | Что доказано |
|---|---:|---|---|
| RCSS | 37 | YES35 reached | winner absent; late37 authority missing |
| RKPK | 32 | none | legacy29/30 only; 32 absent |
| WMKK | 33 | YES34 | upper bucket selected; 33 absent |
| ZBAA | 32 | YES31 reached | 32 absent; late surface still preferred33 |
| ZGGG | 34 | none | legacy33 transient TP; late34 quarantined |
| ZGSZ | 30 | YES29/31/32 | reached30 absent; late surface preferred31 |
| ZHHH | 30 | YES29 reached | reached30 absent; late surface preferred31 |
| ZSPD | 28 | YES29 | adjacent29 had transient TP; exact28 absent |
| ZSQD | 33 | none in Cycle4/main; separate station-jump shadow YES33 | legacy32 TP; causal $1 YES33 shadow fill at20¢; main line quarantined18¢ on settlement evidence conflict |
| ZUCK | 36 | none | legacy37 only; exact36 absent |
| ZUUU | 37 | YES36/38 | 36 transient TP, 38 adverse; exact37 absent |
| LLBG | 33 (61%) | YES32 | executable32 TP; market remained unresolved |
| OPKC | 32 | YES31/33 | 31 transient TP, 33 adverse; exact32 absent |
| VILK | 34 (83%) | NO34 | opposite-side entry; later max advance hurt it |

The graph screenshots show late vertical reprices and several adjacent-bucket
crossings. Exact move times are not inferred from the chart. Actual entry and
exit clocks come only from the server journals.

Dedicated ZSQD reconstruction upgrades that row beyond screenshot-only:
operational max32 triggered a frozen station-jump shadow receipt at
`04:10:09Z` with YES33 bid/ask15/20¢, exactly5 shares for `$1`, and13-second
capture latency. This does not change the Cycle4 denominator because the line
is `shadow_only`, `decision_influence=false`. The authority-strict reprice line
also saw an executable18¢ book at `04:20:48Z` but correctly quarantined it
while settlement-authorized max remained missing. Screenshot hashes are
`2699ab77…` (full33) and `c3f851b5…` (YES32).

## Альтернативные объяснения

1. **Recurring upper/adjacent probability bias** — strongest. ZGSZ and ZHHH
   still ranked the next bucket above the reached displayed leader after the
   running maximum was known.
2. **Settlement receipt lag or source conflict** — also strong for RCSS, RKPK,
   ZGGG, ZSQD and ZUUU. A visible cheap later winner is not an authorized trade
   when the settlement source remains lower or stale.
3. **Thin-book or chart-only repricing** — plausible for individual vertical
   jumps. It cannot explain the recorded adjacent paper selections, but it can
   prevent us from claiming a missed executable winner without the earlier
   timestamped book.

## Три преимущества

- Weather edge: **no/partial**. Several final surfaces retained excessive mass
  on the next degree; official outcomes are pending.
- Timing edge: **no for displayed leaders**. The system received some useful
  max advances only when leaders were already near 99%, while earlier winner
  books are not yet causally reconstructed.
- Execution edge: **yes for actual adjacent entries; unknown for missed
  leaders**. Actual entries include stored bid/ask, fill, minimum order and
  fees. A graph line is not fill evidence.

## Что взяли и упустили

Realized paper TP occurred on four adjacent positions:

- LLBG YES32: TP25 `+$0.51292111` or TP50 `+$0.67633778`;
- OPKC YES31: TP25 `+$0.35000445`;
- ZSPD YES29: TP25 `+$0.37825` or TP50/90 `+$1.02276`;
- ZUUU YES36: TP25 `+$0.42270823`, TP50 `+$0.83464647`, or TP90
  `+$1.76735294`.

These are alternative exit policies, not additive profit. None of these four
positions was the current displayed leader at review time. Official settlement
PnL for the Aug14 cohort is `0 closed / 85 pending`; open marks and TP are not
official result.

## Связь с прошлыми случаями

Closest mechanisms:

- `SEOUL_2026-08-14_30C_WINNER_AFTER_FLIPS.md`;
- `HONG_KONG_2026-08-14_30C_FLOOR_VS_31C_UPPER_BIAS.md`;
- `MANILA_2026-08-14_28C_FINAL_JUMP_UPPER_BUCKETS_MISSED.md`;
- `WUHAN_2026-08-13_REACHED_26C_UPPER_SURFACE_BIAS.md`;
- `SHANGHAI_2026-08-13_REACHED_29C_LATE_RECEIVER_UPPER_LOSSES.md`;
- `QINGDAO_2026-08-12_MISSED_32C_STALE_TIMING_CHEAP_33C.md`.

Recurrence within this explicitly defined cohort: `14/14` reviewed additional
markets had no cycle4 YES on the current displayed leader; among the 10
stations where cycle4 opened anything, `10/10` missed the displayed-leader YES.
This is a position-selection recurrence, not an official accuracy statistic.

## Проверка прежнего исправления

Reached-vs-next calibration remains `forward_pending`: 6 resolved independent
station-days versus the required 20, and calibrated scores do not yet improve
both metrics. This cohort supports the existence of the selection problem but
cannot credit a repair that is still shadow-only and unaccepted.

The settlement-authority safeguard worked and must remain. In particular,
ZUUU37 was visible near 7¢ in one late retained book, but operational37 versus
settlement evidence36 left the candidate unauthorized. That is
`directionally visible; weather/execution edge unproven`, not a trade to force.

## Следующий честный тест

- Keep the current cycle frozen through official closure.
- For every displayed leader recover the first authoritative receipt and the
  first same-generation $1 and minimum-five-share winner book.
- Score reached versus next on at least 20 independent official station-days.
- Success: improved official after-cost result with lower adjacent exposure and
  no increase in source-conflict entries.
- Stop/rollback: calibration worsens either Brier/log loss or admits any
  settlement-conflict candidate.

## Статус

`partial/corroborated`: paper position mismatch is proven; official winners and
missed-winner executability remain pending. No live/orders/risk/Telegram or
formula change was made.
