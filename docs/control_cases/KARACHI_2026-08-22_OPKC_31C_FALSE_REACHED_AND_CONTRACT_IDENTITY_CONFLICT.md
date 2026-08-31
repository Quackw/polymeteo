# Карачи / OPKC — 2026-08-22, полезный 29→30 и недоказанный fast 31°C

## Простой итог

Рынок завершил день с отображаемым лидером `30°C 99.9%`; YES31 после роста
примерно к 60% обнулился. Polymeteo заранее увидел последовательность 29→30 и
обе Transition V2 оценки считали достижение30 очень вероятным. Но причинный
стакан не дошёл до edge-модуля, поэтому исполнимый вход и прибыль не доказаны.

Затем быстрый поток сообщил31°C. Строгая почасовая история OPKC сохранила
максимум30°C и не подтвердила31. Дополнительно сам рыночный контракт
противоречив: в тексте названа Masroor Airbase (`OPMR`), а resolution URL ведёт
на `OPKC / Jinnah`. Поэтому ни fast31, ни видимый30 нельзя автоматически считать
официальным settlement-доказательством.

## Главный проверяемый тезис

> Система причинно доказала максимум31°C расчётной станции рынка и могла честно
> оценивать следующий переход31→32.

**Вердикт: ОПРОВЕРГНУТО.** Fast31 был анонимным operational observation без
`observation_id/name`; strict OPKC history остановилась на30, а точная
settlement identity самого рынка противоречива.

Вторичный тезис:

> При reached29 система вовремя распознала сильный переход29→30.

**Вердикт: ДОКАЗАНО ЧАСТИЧНО.** Weather/model signal сохранён и atomic capture
начался через8 секунд, но exact executable book не был передан downstream.
Поэтому timing edge наблюдается, execution edge и прибыль не доказаны.

## Источники

| Источник | Что доказывает | Класс |
|---|---|---|
| Два скриншота, SHA256 `92e81011…`, `01844335…` | 30°C отображается99.9%; YES31 после роста обнулился | наблюдение UI, не settlement/fill |
| `wu_fast_current_snapshots_2026-08-22.jsonl` | fast29 в09:57 local, fast30 в11:37, fast31 в12:07; identity-поля пусты | подтверждено, high |
| `wu_source_reconciliation_v1/latest.json` | strict OPKC max30; operational poll max31; final/official null | подтверждено, high |
| `station_max_jump_atomic_v1` | три atomic capture, старт через8/24/55с, по22 книги без capture errors | подтверждено, high |
| Transition V2 shadow + calibration edge | оценки29→30,30→31,31→32; все shadow-only; downstream book missing | подтверждено, high |
| `OPKC_UPSTREAM_SETTLEMENT_CONTRACT_CONTRADICTION_V1_2026-08-22.md` | rules name OPMR/Masroor, resolution URL OPKC/Jinnah | подтверждено, high |
| official closeout | official max и winning bucket отсутствуют | НЕТ ДОКАЗАТЕЛЬСТВА |

## Временная линия

Карачи: Asia/Karachi, UTC+5, Celsius.

| UTC / local | Событие | Что знала система |
|---|---|---|
| 04:57:46 / 09:57:46 | fast reached29 | previous28; identity fast endpoint не доказана |
| 05:00:07 / 10:00:07 | atomic/model29→30 | FULL95.12%, SIMPLIFIED96.04%; capture start8с |
| 06:37:42 / 11:37:42 | fast reached30 | atomic capture к06:39:48, latency126с от observation |
| 06:39:48 / 11:39:48 | model30→31 | FULL72.20%, SIMPLIFIED82.52%; book link missing downstream |
| 07:07:40 / 12:07:40 | fast reached31 | анонимный fast event; strict OPKC позднее не подтверждает |
| 07:11:24 / 12:11:24 | model31→32 | FULL58.42%, SIMPLIFIED67.97%; причинная основа invalid |
| strict intraday | max30, 47 observations | operational31 расходится со strict history |
| screenshot | 30°C99.9%, YES31≈0 | UI outcome; official settlement pending |

## Что произошло с моделями

- При29°C обе модели независимо дали сильную вероятность следующего30°C.
- При30°C обе всё ещё ожидали31°C, особенно SIMPLIFIED.
- После недоказанного fast31 модели были обусловлены как будто31 уже достигнут,
  и оценивали32. Эти строки нельзя использовать для calibration/training.
- Все три оценки имели `paper_entry_allowed=false`, `economic_authority=false`;
  Transition V2 позиций не открывал.
- Во всех трёх edge-карточках причина `CAUSAL_MARKET_EVIDENCE_MISSING`: atomic
  сообщил полную съёмку22 книг, но generation/book link вниз не сохранился.

## Исполнение и денежные линии

### Transition V2

- Реальная или paper-позиция: отсутствует.
- Исполнимая цена29→30 и30→31: **НЕ ДОКАЗАНА**, потому что сохранённый atomic
  book недоступен downstream и архивный fallback запрещён.
- Реализованный TP: `0`.
- Open mark: отсутствует.
- Official settlement/PnL: pending.

### Отдельная экспериментальная paper-линия

`operator_paper_portfolio_v1` содержит отдельный `CONFIRMED_FACT_LAG_YES28`:

- 20 shares по0.1¢;
- principal `$0.02`, fee `$0.001`, total cost `$0.021`;
- открыта `2026-08-21T19:46:51Z` / 00:46:51 local;
- status OPEN, current mark `NO_EVIDENCE_missing_bid`;
- official closure pending.

Эта позиция не относится к Transition V2 и не складывается с его shadow
оценками. Скриншотный рост YES31 не является реализованным TP без bid/depth.

Проверены пять ограниченных producer surfaces: Transition V2, calibration edge,
operator portfolio, single-owner board и project accounting. В них найдена одна
отдельная экспериментальная позиция и ноль Transition V2 positions. Полная
вселенная всех legacy writers не доказана.

## Три разных преимущества

- **Погодное:** частично доказано для29→30; быстрый источник увидел движение
  раньше рыночного финала, но settlement identity конфликтна.
- **Временное:** доказано — atomic/model реакция заняла примерно2м21с от
  observed29 до оценки и2м06с для reached30, то есть быстрее цели5 минут.
- **Исполнимое:** не доказано — causal book был снят, но связь до edge-модуля
  потеряна; нельзя подменять его более поздней ценой.

## Альтернативные объяснения

1. Fast31 мог относиться к Jinnah/OPKC, а market settlement — к Masroor/OPMR.
2. Fast endpoint мог дать краткий/округлённый31 и позднее пересмотреть его.
3. Strict hourly history могла не сохранить короткий пик.

Из-за upstream contract contradiction ни один вариант нельзя выбрать
автоматически. Требуется официальный settlement и исправленная identity chain.

## Минимальный ремонт

1. Развернуть уже подготовленный event-specific contract: хранить одновременно
   `declared_station_code=OPMR` и `resolution_url_station_code=OPKC`; при
   противоречии `automatic_outcome_attribution_allowed=false`.
2. Fast current без точных `observation_id/name` сохранять как diagnostic, но не
   позволять ему поднимать reached/conditioning floor.
3. Протянуть exact atomic causal book по
   `station+local_date+generation+token+book_hash`; отсутствие exact match —
   видимый `CAUSAL_BOOK_MISSING`, без позднего fallback.
4. Исключить OPKC/2026-08-22 из causal training и profit proof; историю не
   переписывать.
5. После отдельной технической boundary проверить два новых OPKC event: raw
   observation сохраняется, conflict блокирует только causal eligibility, а не
   общий observer.

Не менять FULL/SIMPLIFIED, bucket, sizing, TP, owner или действующую cohort.

## Статус

`ОПРОВЕРГНУТО causal reached31 / ДОКАЗАНО ЧАСТИЧНО weather+timing 29→30 / НЕ ДОКАЗАНО execution edge / official pending`.
