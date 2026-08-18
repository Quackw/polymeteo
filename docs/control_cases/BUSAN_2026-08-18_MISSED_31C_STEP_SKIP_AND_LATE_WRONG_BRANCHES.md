# Пусан / RKPK — 2026-08-18, пропущенный YES31 после скачка 29→31°C

## Что проверяем

**Утверждение:** Polymeteo причинно захватил исполнимый paper-вход в YES31 до
финальной переоценки рынка.

**Вердикт: CONTRADICTED.** В server68 нет RKPK18 позиции в основных Cycle 6,
rotation, lag v1/v2 или в unified station-jump lifecycle. Broad jump observer
зафиксировал causal стакан только после settlement-station скачка 29→31°C и
создал paper receipt **NO31** по 20¢, а также YES32 по 19¢ и YES33 примерно по
3.90¢. Правильного YES31 paper entry нет. Пользовательский скрин позднее
показывает 31°C по 98.4%, но не доказывает раннюю исполнимую цену.

## Доказательства

| Источник | Что доказано | Класс / уверенность |
| --- | --- | --- |
| Full-market screenshots, SHA-256 `1203e728…` и `ce5f1fc0…` | 18 Aug: 31°C 98.4–99.9%; поздний вертикальный переход в31°C | Observed / high для направления; cursor clocks и fills отсутствуют |
| Individual YES30 screenshot, SHA-256 `2adaae75…` | линия держалась примерно20–45%, поздно дёрнулась около50% и упала к0% | Observed / high для displayed path; execution unproven |
| Individual YES28 screenshot, SHA-256 `813ab7c1…` | линия выросла примерно от10–15% до около50%, затем упала к0% | Observed / high для displayed path; exit execution unproven |
| server68 `wu_intraday_station_observations/latest.json` | RKPK max29 в 14:03 local, затем 31°C в 14:33 local | Corroborated / high; provisional intraday, не official final |
| server68 `station_max_jump_forward_cohort_v1/state.json` | YES28 paper receipt avg9.52381¢; YES29/30 observation-only due minimum; trigger29→31; NO31/YES32/YES33 paper receipts after print | Corroborated / high |
| server68 Cycle6/rotation/lag states | RKPK18 opportunity отсутствует; lag v2 boundary 06:13:15Z позже скачка и финальной переоценки | Corroborated / high |
| server68 `station_jump_transition_lifecycle_v1/latest.json` | RKPK18 отсутствует среди active/closed managed positions | Corroborated / high |

Скрин записан файловой системой `2026-08-18T06:43:22Z`. Часовой пояс
графика Polymarket и cursor timestamps неизвестны.

Дополнительные скрины записаны `2026-08-18T11:08:40Z–11:09:18Z`; их SHA-256:

- full market: `ce5f1fc0626312a4d70745ae5fd569dac2a2b015542f1e1bd2f5bd17066259c8`;
- YES30: `2adaae751aa52481b24dfd68f37803bcb779935d31c932a737470ef7e933204a`;
- YES28: `813ab7c18b90453e799351cea0d1bb2121d8ad2ecc36e950e06f12efacb26aa3`.

## Что происходило

Пусан: `Asia/Seoul`, UTC+9.

| UTC / local | Что было известно | Рынок / система |
| --- | --- | --- |
| 03:00–04:00 / 12:00–13:00 | RKPK достиг 28°C | на скрине будущий YES31 ещё не финальный лидер; причинного book window для ранней покупки нет |
| 01:03 / 10:03 | settlement jump27→28 уже обработан | broad observer открыл YES28: avg ask9.52381¢, 10.5 shares, total cost$1.04524; это paper receipt, не managed Cycle6 position |
| 05:00–05:03 / 14:00–14:03 | settlement-station достиг 29°C | main Cycle6/rotation/lag позицию не создали |
| 05:24 / 14:24 | max29; timing уже говорил `COOLING_STARTED` | YES30 виден bid39¢/ask53¢, но `$1` не проходит min5; observation-only |
| 05:33 / 14:33 | RKPK напечатал сразу 31°C | правильная корзина уже физически достигнута; промежуточный 30°C print отсутствует |
| 05:41–05:47 / 14:41–14:47 | broad observer обработал jump 29→31 | вместо YES31 записаны NO31 ask20¢, YES32 ask19¢ и YES33 avg3.897¢; YES31 entry отсутствует |
| 06:13 / 15:13 | активирован lag receiver v2 | событие уже прошло; no-backfill корректно не приписал его v2 |
| 06:43 / 15:43 | пользовательский скрин | 31°C 98.4%, 32°C 1.7%; official settlement ещё pending |

## Альтернативные объяснения

1. **Рынок отреагировал на settlement-station print 31°C.** Сильнейшая версия:
   station print предшествует causal quote и поздней вертикали.
2. **Более быстрый погодный источник или участники увидели 31°C раньше WU
   ingestion.** Возможно, но без одинаковых часов и ранних books не измеряется.
3. **Тонкий рынок или единичная сделка создали вертикаль.** Возможна для формы
   графика, но не меняет факт отсутствия YES31 receipt.
4. **Скрин/UI был запаздывающим.** Не исключено; различить можно только по
   cursor timestamp и архиву bid/ask.

## Три преимущества

| Edge | Статус | Доказательство | Провал |
| --- | --- | --- | --- |
| Weather | partial | settlement station действительно достигла 31°C | система узнала это уже как reached print, а не предсказала финал |
| Timing | no | causal quote появился через ~13 минут после 31°C observation | дешёвое до-print окно не доказано и не захвачено |
| Execution | no для YES31 | есть исполнимые receipts только для NO31/YES32/YES33 | правильного YES31 bid/ask/fill нет |

## Что взяли и упустили

- `missed by logic/coverage`: правильный YES31 не стал paper position.
- `captured and executable entry, exit unproven`: broad paper receipt YES28 по
  avg9.52381¢. График позднее показывал около50%, но timestamped sell bid для
  TP25/50/90 не сопоставлен, поэтому realized TP остаётся нулём.
- `seen and filtered`: YES30 был виден по ask44¢ при max28 и ask53¢ при max29,
  но fixed `$1` не набирал5 shares. Поздний displayed spike около50% не делает
  этот отказ доказанной упущенной прибылью: ask входа уже был сопоставим или
  выше графического пика, а sell bid неизвестен.
- `captured but wrong branch`: NO31 по20¢ после достижения31 — противоположная
  финальному графическому исходу ветвь.
- `captured upper alternatives`: YES32 по19¢ и YES33 по3.897¢; по текущему
  графику обе проигрывают, official pending.
- YES27/YES28 ранние broad receipts, наблюдения29/30 и поздние NO31/YES32/YES33 принадлежат
  одному station-day и не складываются.
- Realized TP по всем reviewed RKPK18 веткам: `$0`; official settlement pending.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `busan-2026-08-18-missed-31c-step-skip-and-late-wrong-branches`
- `station_icao`: `RKPK`
- `market_date`: `2026-08-18`
- `weather_regime`: rapid late heating step-skip 29→31 after normal peak median
- `information_trigger`: settlement-station observation
- `failure_layer`: timing and selector/lifecycle
- `failure_mode`: reached-degree step-skip converted to current-NO and upper-tail receipts instead of exact reached YES
- `opportunity_status`: missed by logic/coverage; early execution indeterminate
- `weather_edge`: partial
- `timing_edge`: no
- `execution_edge`: no for correct token
- `evidence_grade`: partial pending official
- `repair_hypothesis`: separately test an exact reached-bucket receiver on rapid multi-degree prints, but only with a causal pre-reprice book; never backfill after the print
- `repair_test_status`: forward_pending

Closest cases by mechanism:

- `busan-2026-08-17-early-26c-capture-late-settlement-print`: positive
  counterexample — broad +2 basket happened to contain the later leader before
  the print.
- Beijing and Helsinki 17 Aug step-skip cases: strict next-degree coverage can
  miss a +2 reached winner, while broad alternatives create overlapping risk.
- `busan-2026-08-11-price-only-dislocation-31c`: market-led correct bucket was
  not converted into a timely managed position.

For the stored comparable RKPK timing/selector cohort, exact winner was
causally captured early in `1/3` reviewed cases (17 Aug); 11 Aug and 18 Aug
missed the correct managed entry (`2/3`). This small selected denominator does
not prove a strategy.

## Проверка прежнего исправления

- Lag v2 is **not_tested** by this case: activation occurred about 40 minutes
  after the 31°C print and backfill was correctly forbidden.
- Atomic execution evidence is **supported** for the branches it recorded.
- Unified lifecycle bridge is **weakened for coverage**: none of the RKPK18
  broad receipts became one managed position, but accepting the wrong NO31 or
  upper tails would not be a correct repair.
- Settlement authority and activation boundary safeguards worked and must stay.

## Следующий честный тест

Do not change production thresholds from this case. In a separate frozen
paper line, test the next 20 independent rapid `+2°C or more` settlement-station
prints:

1. exact reached YES price immediately before and after the print;
2. observer latency and `$1/$10` full VWAP with minimum order;
3. exact reached YES versus next-degree alternatives, economically deduplicated;
4. TP25/50/90, open mark and official settlement kept separate;
5. performance without the largest winner.

Success requires a pre-reprice causal book and positive deduplicated after-cost
results both overall and without the largest winner. If the signal exists only
after the market is already above the entry band, classify it as correctly
untradeable rather than backfill it.

## Статус

`partial: YES28 early paper entry captured but exit unproven / YES30 correctly
not counted as executable $1 opportunity / correct YES31 missed / post-print
wrong and upper branches captured / early executable YES31 window unknown /
official pending`.
