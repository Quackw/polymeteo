# Шэньчжэнь — 2026-08-19 — поздний receipt 35°C был инвалидирован, adverse NO35

## Что проверяем

Claim: `Точная settlement-станция 45035 / Lau Fau Shan зафиксировала 35°C в
13:00 local, но Polymeteo получил эту строку только в 14:35 и оставил весь
receipt в NO_EVIDENCE из-за другой строки без температуры. Поэтому monotonic
station max остался32, YES35 не получил paper-owner, а в14:15 отдельный
research ledger открыл NO35 по14¢.`

Verdict: **PROVEN для receipt/consumer/ownership failure**, confidence high.
**PARTIAL для terminal outcome**: скриншот показывает 35°C по97%, а книги
доходят до bid97/ask98¢, но день и official settlement ещё не закрыты.

Коротко: рынок не «внезапно сошёл с ума». Lau Fau Shan действительно дошла до
35°C, однако наш правильный settlement channel опоздал примерно на95 минут и
затем сам заблокировал валидные 35°C глобальным rejection. Из-за этого вход
YES35 был упущен, а противоположный NO35 получил неверную модельную поддержку.
На production-входы, sizing и риск этот forensic не переносится.

## Доказательства

| Источник | Что видно / доказывает | Класс / уверенность |
|---|---|---|
| `codex-clipboard-da3e2e27-53cb-4501-ac23-ede1089b0d6c.png`, 1456×668, mtime `2026-08-19T08:02:11Z`, SHA256 `c42e11d4475c2dbecf082b15c87cdf336b26ab4c38a61fc6b739b995882bc38d` | UI: `35°C 97%`, `36°C 5.3%`, `≥37°C <1%`, `≤27°C <1%`; поздний stair-step 35 | Observed / high для displayed state; не fill и не official settlement |
| server68 `temperature_ladder_books/books_2026-08-19.jsonl` | YES35: fill1usd≈63.48¢ в05:55,86¢ в06:10,87¢ в06:35,94¢ в06:45; bid/ask97/98¢ в08:00 | Corroborated / high; реальные retained books |
| server68 `wu_intraday_station_observations/journal.jsonl` | exact identity `45035 / Lau Fau Shan`; 35°C observed05:00Z/13:00 local, first journaled06:35:09Z; ещё 35°C в14:00 и15:00 local | Corroborated / high; provisional intraday |
| server68 `wu_intraday_station_observations/state.json` | 14 normalized rows, включая три35°C, но status `NO_EVIDENCE`, rejection `observation_temperature_missing`; promoted max заморожен32 | Corroborated / high |
| server68 `weather_causal_candidates_2026-08-19.json` | NO35 открыт06:15:55Z по14¢; models tmax≈33.0–34.0, exact35 proxy≈4.98%; latest open mark `-$0.907143` | Corroborated / high; open shadow mark, не realized loss |
| server68 `station_jump_transition_lifecycle_v1/latest.json` | активный YES30 открыт по≈4.31¢; last proven executable mark в03:26:04Z `-$0.98171`, position не закрыта | Corroborated / high; отдельная overlapping позиция, mark не текущий к08:02 |
| server68 `operator_paper_portfolio_v1/latest.json` | canonical owner — NO29 по98.5¢; latest quick-exit **open mark** `+$0.0134132`; YES35 latest candidate rejected при99¢ | Corroborated / high; mark не realized TP |
| server68 `paper_exposure_conflict_gate_v1/latest.json` | NO35 replacement отмечен `BLOCKED_EVENT_ALREADY_OWNED_REPLACEMENT_REQUIRES_CANONICAL_LIFECYCLE` | Corroborated / high; ledger candidate всё равно существует как research simulation |

Runtime contract: market station `ZGSZ`, native `C`, timezone `Asia/Shanghai`,
nearest-integer buckets `≤27`, `28`…`36`, `≥37`. Official settlement source —
Weather Underground Daily Observations/history; exact intraday identity —
`45035 / Lau Fau Shan`. ZGSZ airport/fast current остаётся operational context
и не заменяет exact settlement receipt.

## Что произошло по времени

Все local clocks: `Asia/Shanghai (UTC+8)`. Graph timezone/cursor на скриншоте
не показаны и остаются pending.

| UTC / Shenzhen | Weather evidence | Рынок YES35 | Polymeteo | Класс |
|---|---|---|---|---|
| 00:01 / 08:01 | operational high-water31; Lau Fau Shan retained max28; день BUILDING | bid31 / ask35¢; `$1` fill proven, но min5 требует≥$1.75 | входа YES35 нет; terminal35 ещё не доказан | Corroborated / high |
| 02:45–03:10 / 10:45–11:10 | exact receipt достигает32 и временами PROVEN; operational max33 | YES35 падает примерно30→11–19¢ | верхний tail отменяется; уверенного35 edge нет | Corroborated / high |
| 03:40 / 11:40 | API начинает отдавать хотя бы одну строку без `temp`; валидные строки сохраняются, но весь receipt становится NO_EVIDENCE | YES35 около29¢ | promoted exact max остаётся32 | Corroborated / high |
| 05:55 / 13:55 | collector впервые сохраняет valid 34°C from13:00 local, но с тем же global rejection; operational max34 | ask62¢; `$1` fill≈63.48¢ | reached-next YES35 paper-owner не создаётся | Corroborated / high |
| 06:10–06:15 / 14:10–14:15 | operational source всё ещё34; exact promoted max всё ещё32; models дают tmax33–34 | YES35 ask86→89¢ | research ledger открывает **NO35** по14¢ | Corroborated / high |
| 06:35 / 14:35 | collector впервые видит сохранённый print35 from13:00, exact identity совпадает, но receipt остаётся NO_EVIDENCE | bid78 / ask87¢;14 shares на best ask, min5 исполним | YES35 не создаётся; station max в consumer остаётся32 | Corroborated / high |
| 06:45–07:00 / 14:45–15:00 | valid 35 повторяется, но rejection не снят | ask94→98¢; bid93→95¢ | только forensic/open marks | Corroborated / high |
| 08:00–08:02 / 16:00–16:02 | local day ещё открыт; official history final отсутствует | book bid97/ask98¢; UI35=97% | official settlement и realized TP отсутствуют | Observed + corroborated / high |

Цена начала двигаться до нашего first-seen35: рынок, вероятно, получил новый
weather signal быстрее нашего collector или оценил переход34→35 заранее. Это
инференс. Прямо доказано другое: к06:35 наш собственный журнал уже содержал
exact35, но consumer не мог его использовать из-за глобального rejection.

## Почему это произошло

1. **Row-level parse defect стал global receipt failure — strongest.**
   `normalize_payload()` добавляет `observation_temperature_missing` за любую
   malformed строку и потом помечает весь station-day NO_EVIDENCE, даже когда
   `normalized_observations` содержит валидные строки точной станции. В
   текущем state есть14 валидных строк и три35°C, но promoted max остаётся32.
2. **Settlement-source lag.** Print13:00 local впервые попал в наш журнал лишь
   в14:35:09 — около95 минут source-to-system lag. К тому моменту YES35 уже
   стоил примерно87¢.
3. **Model/operational source won arbitration.** В14:15 candidate видел
   operational34, phase `past_peak`, модели tmax33.0–34.0 и uncalibrated
   exact35 probability≈4.98%. Exact station35 ещё не был first-seen, поэтому
   система открыла NO35. Это causal explanation, но не оправдание архитектуры:
   source degradation должен был вести к no-trade/quarantine, а не к новой
   противоположной гипотезе.
4. **Ownership fragmentation.** Event уже имел canonical NO29 owner и active
   lifecycle YES30. Conflict gate заблокировал NO35 replacement, однако
   strategy ledger продолжил считать его отдельной open simulation. Единого
   station-day/token owner не получилось.
5. **Thin book усиливал вертикальность, но не создавал её.** В06:35 на87¢ было
   14 shares, общий ask depth≈$675; затем существовала серия retained books.
   Это не одиночный UI tick.

## Три преимущества

| Edge | Статус | Доказательство | Ограничение |
|---|---|---|---|
| Weather | **partial before print; yes after retained print** | exact Lau Fau Shan35 существует в journal | first-seen запоздал на95m и receipt ошибочно NO_EVIDENCE; official final pending |
| Timing | **weak before print; yes after06:35** | после first-seen35 ещё были ask87→94 и bid позже97 | большая часть move35→87 уже прошла; terminal stop на35 всё ещё не official |
| Execution | **yes** | в06:35 ask87 имел14 shares; exchange min5 исполним за `$4.35` до fee | `$1` даёт только1.149 shares и не удовлетворяет min5; нужен adaptive minimum |

Итог: ранний дешёвый YES35 был только вероятностным next-degree тезисом;
после06:35 reached35 стал causally visible и executable, но edge уже был
маленьким. Главный доказанный ущерб — не «не купили по11¢», а то, что broken
receipt разрешил adverse NO35 и не создал reached-bucket owner.

## Входы, выходы и прибыль

- **YES35:** actual position отсутствует. Ни realized TP, ни open mark нет.
- **NO35 research ledger:** actual shadow entry14¢ в06:15; latest executable
  open mark `-$0.907143`. Позиция не закрыта — это не realized loss.
- **YES30 lifecycle:** active; entry≈4.31¢, last proven executable open mark
  в03:26:04Z `-$0.98171`; это не current mark к скриншоту и `paper_exit=null`.
- **NO29 operator owner:** open; entry98.5¢, latest quick-exit open mark
  `+$0.0134132`; hypothetical partial/stake-recovery paths не считаются
  realized, потому что `paper_exit=null`.
- **Official settlement:** pending. UI97% и open marks не являются settlement.

Ничего из этих overlapping ZGSZ19 стратегий не складывать. Особенно нельзя
компенсировать NO35 loss open mark положительным NO29 mark и выдавать сумму за
PnL события.

## Ограниченные counterfactuals

| Сценарий | Допустимая информация | Entry | Exit | Результат | Валидность |
|---|---|---|---|---|---|
| Actual | только causal runtime | NO35@14¢; YES30 и NO29 уже owners | все open | NO35 mark `-$0.907143`; YES30 mark `-$0.98171`; NO29 mark `+$0.0134132` | PROVEN open marks; не суммировать |
| First retained exact35 | journal first-seen06:35:09 + next book | 5 YES35@87¢, principal `$4.35`, fee `$0.028275` | hypothetical bid97¢ at08:00, exit fee `$0.007275` | after-fee `+$0.46445` | Bounded executable counterfactual; не actual/realized/official |
| Pre-hit next-degree | operational max34 and book05:55 | YES35 average for min5≈63.84¢ | later bid97¢ | positive in hindsight | Not a proven decision edge; exclude from headline PnL |
| Disciplined degradation | exact receipt NO_EVIDENCE | no new YES/NO | none | `$0` | Valid safety baseline and preferred comparator |

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `shenzhen-2026-08-19-late-35c-receipt-invalidated-adverse-no35`
- `station_icao`: `ZGSZ`; settlement identity `45035 / Lau Fau Shan`
- `weather_regime`: `morning build → near-peak34 → exact35 plateau`
- `information_trigger`: `Lau Fau Shan35 observed05:00Z, first-seen06:35Z`
- `failure_layer`: `source capture + weather reasoning + ownership`
- `failure_mode`: `one malformed row invalidated valid exact35 rows, froze
  monotonic max32 and permitted model-below NO35`
- `opportunity_status`: `early YES35 uncertain; reached35 missed; adverse NO35 captured`
- `weather_edge`: `partial/late`; `timing_edge`: `partial`; `execution_edge`: `yes`
- `evidence_grade`: `corroborated high; official pending`
- `repair_hypothesis`: `quarantine malformed rows individually; derive
  station-day high-water from valid exact-identity rows; source degradation
  blocks opposite-side new money`
- `repair_test_status`: `forward_pending`

Closest controls:

- Shenzhen12/13: правильный winner либо был взят, либо потерян из-за stale
  source/неверней соседней корзины. Shenzhen19 повторяет source-authority
  проблему, но точнее локализует её внутри collector validation.
- Taipei19: exact reached receipt и book существовали одновременно, но lower
  operational max победил downstream. Shenzhen19 хуже: valid exact receipt
  физически сохранён, но не promoted из-за unrelated malformed row.
- Busan16/18 и Beijing17: ранний owner блокировал позднюю достигнутую корзину;
  здесь YES30/NO29 ownership также не передал контроль winner35.

Это качественные control matches, не base rate и не profitability statistic.

## Проверка прежних ремонтов

- Request ceiling12 / priority coverage: **supported** — ZGSZ был выбран, в
  06:15 coverage PROVEN; проблема не в пропуске target.
- Same-generation receipt/book capture: **supported mechanically** — exact
  rows и книги сохраняются; однако receipt status ломает consumer authority.
- Source identity guard: **supported** — `45035 / Lau Fau Shan` совпадает с
  registry и не подменён airport context.
- Row validation: **local repair proven; runtime pending** — malformed sibling
  теперь получает отдельный row quarantine, а valid exact-identity35
  продвигает monotonic max. Frozen Shenzhen19 regression проходит
  collector→book→candidate; server68 ещё не активирован.
- Canonical conflict gate: **local repair proven; runtime pending** — blocked
  replacement получает `gate_status=BLOCKED_PROPOSAL`, исключён из accounting
  и не получает position PnL внутри gate. Upstream historical ledger не
  переписывается.
- City Passport v2: **не тестируется как decision model**. Он read-only и не
  должен менять bucket, gates, sizing, cohort или PnL.

## Следующий честный тест

- Только новая forward-only shadow boundary после `2026-08-19`; действующую
  cohort, формулы, sizing и risk не менять.
- На уровне collector отделить `row_rejection_reasons` от
  `station_day_rejection_reasons`: malformed row quarantine не должна
  инвалидировать валидные exact-identity/temp/time rows.
- Сохранять три clocks: source observed, collector first-seen и paired book;
  отдельно измерять station-to-market lag.
- Если exact station max уже reached, модельный NO этой корзины получает
  `REACHED_BUCKET_CONFLICT`; если source degraded и нового reached proof нет —
  `SOURCE_DEGRADED_NO_NEW_OPPOSITE_POSITION`.
- Replay этого payload должен promoted max35, но не создавать backfilled entry.
  Forward cohort: минимум20 independent official closes; сравнить baseline,
  row-quarantine shadow и disciplined no-trade. Метрики: valid-row promotion,
  false promotion, source-to-market lag, after-cost official PnL без largest
  winner, opposite-side conflict count.
- Stop: хоть одна wrong-identity/missing-temp строка повышает max, quarantine
  ослабляет fail-closed identity guard или result зависит от одного winner.

## Статус

`PROVEN historical row-level validation/consumer/ownership failure; local
forward repair PROVEN; server activation and independent forward evidence
pending; PARTIAL terminal weather edge; displayed35 leader only; official
pending.` Live trading, orders, risk, Telegram, sizing и bucket selection не
менялись.
