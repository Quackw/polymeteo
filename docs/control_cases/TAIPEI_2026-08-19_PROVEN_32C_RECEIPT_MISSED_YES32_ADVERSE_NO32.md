# Тайбэй — 2026-08-19 — PROVEN receipt 32°C, пропущенный YES32 и adverse NO32

## Что проверяем

Claim: `В 02:20:46Z Polymeteo имел в одной generation PROVEN receipt
settlement station RCSS на 32°C и исполнимый minimum-five-share YES32 по35¢,
но не открыл YES32, а в03:40:47Z открыл противоположный NO32 из weather state,
который продолжал использовать lower operational max31.`

Verdict: **PROVEN**, confidence high. Book receipt `02:20:46Z` содержит
`intraday_status=PROVEN`, `station_day_max_native=32`, first seen
`02:20:10Z`, best bid/ask `30/35¢`, top ask `69.83 shares` и exchange minimum
`5 shares`. Позиции YES32 нет. Causal candidate NO32 открыт в `03:40:47Z`
по35¢; его envelope одновременно хранит aviation high-water32, но
`physical_bucket_state=below_bucket` от operational/WU-fast max31.

Коротко: данные и стакан на правильной достигнутой корзине были вовремя, но
consumer/ownership path их не превратил даже в отдельный paper-owner и позже
создал adverse opposite-side thesis. На входы/выходы/прибыль production это
ретроспективно не переносится. Official settlement ещё не due и остаётся
pending.

## Доказательства

| Источник | Что видно / доказывает | Класс / уверенность |
|---|---|---|
| `codex-clipboard-3b477bfa-5074-4727-aa12-340c8ad36356.png`, 1454×648, mtime `2026-08-19T07:46:15Z`, SHA256 `80bfd6f9b681e8345427f39efea7420a2ea178a6a3a521f1e2497ae3e6814e9d` | UI показывает `32°C 99%`, `33°C/34°C/≥36°C <1%`; раньше33 долго лидировал примерно35–50%, затем обнулился | Observed / high для displayed state; не fill и не official settlement |
| `temperature_ladder_books/books_2026-08-19.jsonl`, RCSS YES32 | `02:20:46Z`: bid30/ask35¢, top ask69.83 shares, min5; same receipt содержит PROVEN station max32 first-seen02:20:10Z | Corroborated / high |
| тот же ladder archive | `03:15:46Z`: YES32 снова bid29/ask35¢ и intraday max32 PROVEN; `03:25:46Z` ask уже62¢; `07:50:50Z` bid99.6/ask99.9¢ | Corroborated / high; между snapshots путь не интерполируется |
| `station_jump_transition_lifecycle_v1/state.json` | YES31 был взят раньше по10¢ и закрыт paper TP25 с realized paper PnL `+$0.4878` | Corroborated / high; отдельная позиция, не settlement |
| `weather_causal_candidates_2026-08-19.json` и `STRATEGY_LEDGER.json` | NO32 открыт `03:40:47Z` по35¢; latest open mark `-$1.027071`; candidate models поддерживали NO от lower state | Corroborated / high; open mark, не realized loss |
| `operator_paper_portfolio_v1/latest.json` | Отдельный YES30 открыт `2026-08-18T23:06:38Z` по1.7¢; latest mark `NO_EVIDENCE` | Corroborated / high; overlapping thesis не складывается |
| `paper_exposure_conflict_gate_v1/latest.json` | Событие уже имело owner YES30; поздний NO32 отображён как replacement, требующий canonical lifecycle | Corroborated / high; не доказывает корректный winner owner |

Market contract из runtime roster: station `RCSS Taipei/Songshan`, native unit
`C`, timezone `Asia/Taipei`, nearest-integer exact buckets с tails `≤26`,
`27`…`35`, `≥36`; settlement source — Weather Underground Daily
Observations/history для RCSS. Текст rules текущего market page отдельно не
сохранён, поэтому эта часть corroborated runtime contract, а не новый web
receipt.

## Что происходило

Все local clocks: `Asia/Taipei (UTC+8)`. Graph timezone/cursor clocks на
скриншоте отсутствуют и остаются pending.

| UTC / Taipei | Что было известно тогда | Рынок YES32 | Действие Polymeteo | Класс |
|---|---|---|---|---|
| 00:01 / 08:01 | max30; models давали exact32 shadow probability≈8.22%; authority32 ещё нет | bid21 / ask24¢; top book исполним, но5 shares стоят `$1.20` до fee | YES32 entry отсутствует; ранний YES31 lifecycle уже существовал | Corroborated / high |
| 01:36 / 09:36 | reached31 causally известен | YES32 около30–40¢ в retained series | YES31 закрыт TP25: realized paper `+$0.4878` | Corroborated / high |
| 02:20:10–02:20:46 / 10:20 | RCSS32 observed at02:00, first seen02:20:10; same-generation receipt PROVEN | bid30 / ask35¢;69.83 shares at best ask; min5 costs `$1.75` before fee | YES32 position не создана | Corroborated / high |
| 02:40 / 10:40 | aviation high-water32 и intraday32 оба доступны; receipt PROVEN | bid32 / ask37¢;7.46 shares at ask | YES32 owner всё ещё отсутствует | Corroborated / high |
| 03:15 / 11:15 | high-water32; same receipt again PROVEN | bid29 / ask35¢;11.29 shares at ask | последнее доказанное дешёвое повторное окно | Corroborated / high |
| 03:25–03:40 / 11:25–11:40 | high-water32 retained, но operational WU-fast state остаётся31 | ask62→72¢ | в03:40 causal candidate открывает **NO32** по35¢ | Corroborated / high |
| 07:30–07:50 / 15:30–15:50 | день ещё не закрыт; intraday max32 provisional | bid99.0→99.6¢, ask99.8→99.9¢ | только open marks / forensic; official result отсутствует | Corroborated + observed / high |

Future screenshot state не переносится в решение02:20. В тот момент было
доказано достижение32, но не было известно, остановится ли дневной максимум на
32 или пойдёт выше.

## Альтернативные объяснения

1. **Consumer source-role mismatch — strongest.** NO32 candidate использует
   `market_reference_max_c=31` и `physical_bucket_state=below_bucket`, хотя
   тот же envelope знает aviation high-water32, а retained settlement-station
   journal уже доказал max32. Это объясняет ошибочное lower-state reasoning.
2. **Осознанное ожидание дальнейшего нагрева выше32 — credible but weaker.** В
   10:20 local peak window ещё не был закрыт, поэтому отказ покупать reached32
   мог быть разумным. Но NO32 candidate был поддержан моделями с tmax ниже32,
   а не explicit upper-continuation thesis; эта версия не объясняет сохранённое
   `below_bucket` после фактического32.
3. **Canonical ownership conflict.** Event уже имел YES30 owner, и новый
   winner candidate мог не получить lifecycle. Это объясняет отсутствие
   YES32 ownership, но не оправдывает отдельный adverse NO32 в strategy ledger.
4. **Thin-book repricing / один trade.** Не поддерживается как основная причина:
   повторные books имеют большие ask sizes/depth и много последовательных
   snapshots. Microstructure могла усилить поздний скачок, но окно было
   реально исполнимым.
5. **UI stale или displayed leader ещё изменится.** Возможно для конечного
   исхода: скрин сделан до конца local day. Это не отменяет proof receipt/book
   в02:20, но не позволяет назвать32 официальным winner.

Discriminator для причин1–3: frozen replay consumer должен вывести, какой
именно monotonic max и owner state поступили в candidate selection на каждой
generation, без изменения формулы и без backfill entries.

## Три преимущества

| Edge | Статус | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **partial** | settlement-station RCSS прямо достиг32; exact bucket стал физически reachable/proven | в02:20 ещё неизвестно, остановится ли максимум на32; terminal edge не доказан заранее |
| Timing | **yes** | PROVEN32 receipt и ask35¢ совпали в одной generation за5ч25м до скриншота99% | точный момент UI vertical неизвестен |
| Execution | **yes** | ask35¢ имел69.83 shares; exchange min5 стоил `$1.75` до fee и повторное окно было в03:15 | `$1` давал лишь2.857 shares и сам по себе min5 не выполнял; нужен adaptive minimum |

Итог: `directionally and causally visible; minimum-size execution proven`.
Это не означает, что terminal winner был заранее достоверен.

## Что взяли и упустили

- YES31: **captured and executable**, затем realized paper TP25 `+$0.4878`.
  Это отдельный ранний transition result, не official settlement.
- YES32: **missed by consumer/ownership logic after causal evidence**. Позиции,
  realized TP и open mark нет. Displayed move `35¢ ask → 99.6¢ bid` доказан
  books, но остаётся counterfactual.
- NO32: **captured adverse paper thesis** по35¢ в03:40. Latest executable open
  mark `-$1.027071`; позиция не закрыта, поэтому это не realized paper loss.
- YES30: отдельный experimental owner по1.7¢, latest mark `NO_EVIDENCE`.
- Official settlement: `pending`; screenshot99% не является settlement.

Не складывать YES31 TP, counterfactual YES32, open NO32 mark и YES30: это
overlapping strategies одного RCSS19 station-day.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `taipei-2026-08-19-proven-32c-receipt-missed-yes32-adverse-no32`
- `station_icao`: `RCSS`
- `market_date`: `2026-08-19`
- `weather_regime`: `morning build → rain interruption / plateau → afternoon past-peak`
- `information_trigger`: `settlement-station intraday max31→32; RCSS32 first-seen02:20:10Z`
- `failure_layer`: `weather reasoning + signal selection + ownership`
- `failure_mode`: `monotonic settlement-station32 captured but lower operational31 remained in candidate physical state, producing no YES32 owner and later NO32`
- `opportunity_status`: `YES31 captured; YES32 missed by logic/ownership; adverse NO32 captured`
- `weather_edge`: `partial`; `timing_edge`: `yes`; `execution_edge`: `yes`
- `evidence_grade`: `partial/corroborated; official pending`
- `repair_hypothesis`: `consumer monotonic-source arbitration: a PROVEN settlement-station high-water must replace lower operational max in bucket state and quarantine model-below NO against an already reached exact bucket`
- `repair_test_status`: `forward_pending`

Closest mechanism:

- Taipei14 and Guangzhou14: same-generation authority/book pairing was missing
  during cheap windows. Taipei19 is the important counterexample: pairing
  exists, so the bottleneck moved downstream into consumption/ownership.
- New York17: correct exact-next evidence existed but canonical position was
  lost to sizing/ownership while a cheaper wrong upper basket passed.
- Denver18: an early correct YES coexisted with a later adverse NO on the same
  economic event, exposing opposite-side arbitration.

In the narrow three-case authority/book cohort `Taipei14, Guangzhou14,
Taipei19`, missing authorized overlap occurs in `2/3`; Taipei19 is the sole
authorized-overlap case (`1/3`) and still fails final-bucket ownership. Это не
base rate и не profitability statistic.

## Проверка прежнего исправления

- Same-generation settlement receipt/book capture: **supported**. В02:20:46Z
  receipt age≈0.6m, station identity PROVEN, max32 и exact YES32 book находятся
  в одном immutable capture.
- Source-authority safeguard: **supported, оставить**. Intraday evidence
  остаётся paper-only и не выдано за official final.
- Adaptive minimum: **coverage weakened**. Min5 YES32 был исполним, но
  consumer не создал соответствующую позицию.
- Conflict gate / canonical ownership: **weakened for cross-ledger economics**.
  YES30 owner не предотвратил появление NO32 в strategy ledger и не передал
  ownership causal YES32.
- City Passport v2: **не тестируется как decision model**. Он read-only и не
  должен был менять bucket, gates, sizing, cohort или PnL.

## Ограниченные counterfactuals

| Сценарий | Допустимая информация | Действие | Exit | Результат | Валидность |
|---|---|---|---|---|---|
| Actual | только causal receipts | YES31 TP; YES30 owner; позже NO32; no YES32 | YES31 closed; остальные open/pending | realized paper `+$0.4878`; NO32 open mark `-$1.027071`; YES30 mark NO_EVIDENCE | PROVEN; не суммировать |
| Earliest authority-safe YES32 | PROVEN RCSS32 + book02:20:46 | 5 YES32 @35¢, principal `$1.75`, paper entry fee `$0.056875` | hypothetical full exit at bid99.6¢ in07:50 book, exit fee `$0.000996` | after-fee counterfactual `+$3.172129` | Bounded executable counterfactual; не actual, не realized, не official |
| Disciplined no-trade | receipt32 есть, terminal stop на32 не доказан | не брать YES32 и не открывать model-below NO32 при source conflict | none | `$0` | Valid safety baseline |

Counterfactual не доказывает, что решение купить YES32 было оптимальным в
02:20; он доказывает только физическую исполнимость и последующий retained bid.

## Следующий честный тест

- Новая frozen shadow-линия только за отдельной activation boundary после
  `2026-08-19`; действующие cohort и формулы не менять.
- На каждой generation сохранять три явных max: monotonic settlement-station
  high-water, operational current/high-water и aviation context; consumer
  обязан записать выбранный max и причину.
- Если exact bucket уже causally reached, модельный `below_bucket` от lower
  operational source должен получать `SOURCE_MONOTONIC_CONFLICT`, а opposite
  NO — quarantine до explicit upper-continuation evidence.
- Сравнить baseline, reached-YES observer и disciplined no-trade на минимум20
  независимых official closes. Метрики: official after-cost PnL, capture rate,
  source-conflict count, result without largest winner. TP policies считать
  альтернативами, station-day/token дедуплицировать.
- Success: больше authority-safe winner captures без роста opposite-side
  conflicts и положительный result без largest winner.
- Stop: любой operational source понижает monotonic settlement high-water,
  quarantine блокирует доказанный корректный guard, или after-cost result
  ухудшается относительно baseline.

## Статус

`PROVEN receipt/book/consumer gap; PARTIAL terminal weather edge; execution
PROVEN; displayed32 leader only; official pending.` Live trading, orders, risk,
Telegram, sizing, bucket selection и production strategy не менялись.

