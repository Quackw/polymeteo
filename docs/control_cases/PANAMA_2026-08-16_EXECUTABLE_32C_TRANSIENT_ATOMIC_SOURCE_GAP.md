# Панама 16 августа 2026 — исполнимый вход 32°C, transient-всплеск и разрыв atomic source

## 1. Что проверяем

**Claim:** Polymeteo мог причинно купить YES 32°C примерно по 10¢ до показанного на графике всплеска к 60–70% и реализовать заранее заданный TP.

**Вердикт: PARTIAL.** Вход доказан причинным стаканом и был технически исполним. График доказывает последующее ценовое движение, но сохранённого timestamped bid/depth внутри всплеска пока нет, поэтому реальный TP и прибыль не доказаны. Фактической paper-позиции не было.

## 2. Доказательства

- Screenshot full market, SHA256 `eaca39df...`: 31°C завершил на 100%; точные часы движения не видны. `Observed / high`.
- Screenshot YES32, SHA256 `0f8253ca...`: линия после снижения примерно к 7–10% кратко поднялась примерно к 70%, удерживалась около 60% и упала в ноль. Это chart/midpoint evidence, не fill. `Observed / high`.
- Server68 `outputs/station_max_jump_forward_cohort_v1/state.json`: в `2026-08-16T15:06:15Z` YES32 имел bid 9¢ / ask 10¢, средний `$1` ask `10.097301¢`, bid-depth `$15.4042`, ask-depth `$4172.791`, minimum 5 shares выполнен. `Corroborated / high`.
- Тот же state: денежный entry не создан; причины — `atomic_event_source_incomplete`, revalidation/producer proof not proven. `Corroborated / high`.
- Тот же state: переход max30→31 замечен в `16:01:09Z`, но exact station/date/event/token receipt отсутствовал. `Corroborated / high`.
- Server68 `outputs/official_weather_closeouts/latest.json`: settlement-authorized MPMG maximum 31°C, первое и единственное 31°C в 11:00 America/Panama / 16:00Z. `Corroborated / high`.
- Timestamped bid/depth на вершине YES32: `pending`.

## 3. Что происходило

| UTC / local | Что было известно | Рынок / система | Статус |
|---|---|---|---|
| 14:00Z / 09:00 | MPMG max29 | station path продолжал наблюдение | corroborated |
| 15:01–15:06Z / 10:01–10:06 | max29→30; до ожидаемого пика ещё было время | YES31 32/38¢, YES32 9/10¢; обе книги глубокие | corroborated |
| 15:06Z | YES32 можно было купить на `$1`, minimum order выполнен | Система оставила `OBSERVATION_ONLY` из-за неполного atomic source proof | corroborated |
| 16:00–16:06Z / 11:00–11:06 | официальный максимум достиг31 | jump30→31 замечен, но точная atomic event/book identity потеряна | corroborated |
| позднее, точное время pending | 32°C физически не достигнут | YES32 на UI кратко показал около60–70%, затем0 | observed, execution unknown |
| closeout | финальный MPMG max31 | YES31=100%, YES32=No | corroborated |

Будущий финал31 не используется для оправдания входа32 в 15:06Z.

## 4. Альтернативные объяснения

1. **Рынок временно переоценил вероятность следующего градуса после ускорения 29→30→31.** Согласуется с погодной последовательностью и формой графика. Наиболее вероятно.
2. **Тонкий или односторонний рынок нарисовал chart spike без исполнимого bid.** Сохранённого стакана на вершине нет; это нельзя исключить.
3. **Поздняя публикация/ингestion settlement observation вызвала рывок с опозданием.** Возможна, потому что exact atomic bridge на 30→31 отсутствовал. Для разделения нужен источник времени рывка и books в тот же момент.

## 5. Три преимущества

| Edge | Статус | Доказательство | Разрыв |
|---|---|---|---|
| Weather | partial | система причинно видела ускорение max29→30 и upper32 | 32 не достигнут; это не final-bucket edge |
| Timing | partial | entry book32 сохранён до официального max31 | точное время market spike неизвестно |
| Execution | entry yes / exit unknown | `$1` ask полностью исполним по10.0973¢ и min5 выполнен | bid/depth на TP отсутствует |

## 6. Что взяли и упустили

- YES32: `captured but monetary paper entry blocked`; вход исполним, выход execution-unproven.
- YES31: правильный официальный bucket; в 15:06Z ask38¢ требовал около `$1.90` principal для 5 shares, а точный 30→31 receipt позже потерян. Фактической позиции не было.
- Official settlement: 31°C, отдельно от transient32.
- Realized paper TP: отсутствует.
- Open mark: отсутствует.

Chart counterfactual «купить10¢ и продать60–70¢» не записывается как PnL.

## 7. Связь с прошлыми случаями

Fingerprint:

- `case_id`: `panama-2026-08-16-executable-32c-transient-atomic-source-gap`
- `station_icao`: `MPMG`
- `market_date`: `2026-08-16`
- `weather_regime`: tropical rain/reheat; hourly 29→30→31 then cooling
- `information_trigger`: settlement-station max advance
- `failure_layer`: data/timing/execution-lifecycle
- `failure_mode`: executable upper transient observed, but atomic source proof prevented paper entry and no TP bid receipt was retained
- `opportunity_status`: captured but execution proof incomplete
- `weather_edge`: partial
- `timing_edge`: partial
- `execution_edge`: entry yes, exit unknown
- `evidence_grade`: partial
- `repair_hypothesis`: complete atomic event identity at max advance and attach the same paper-only TP lifecycle to observation-grade executable candidates only after source proof succeeds
- `repair_test_status`: forward_pending

Ближайшие механизмы: Amsterdam 13 Aug transient32, Helsinki 13 Aug transient18, Cape Town 14 Aug transient16 и Tokyo 15 Aug transient30. В этих четырёх prior cases проигравшая/соседняя корзина дала доказанные paper TP; Панама — пятый сопоставимый transient-upper случай, но первый из этой пятёрки без доказанного exit bid. Поэтому recurrence: displayed transient move `5/5`, доказанный исполнимый TP `4/5` в этой узкой reviewed cohort.

## 8. Проверка прежнего исправления

- Minimum-order repair здесь не тестируется: `$1` уже давал больше 5 shares.
- Source-authority safeguard сработал правильно: неполное доказательство не превратилось в денежный paper entry.
- Atomic capture repair ослаблен этим кейсом: переход был замечен, но exact source/event identity на ключевом 30→31 не сохранилась.
- TP25/50/90 lifecycle: `ambiguous`, потому что вход не был создан и bid на вершине не сохранён.

## 9. Следующий честный тест

Новая формула не вводится. Для следующих минимум 20 независимых station max advances:

1. требовать same-generation station/date/event/token identity;
2. сохранять исполнимый `$1`/minimum-order ask до движения;
3. после принятого paper entry сохранять bid depth для TP25/50/90;
4. считать HOLD official отдельно от transient TP;
5. успех: не менее 95% complete atomic receipts, ноль authority violations и after-fee TP результат положителен также без крупнейшего winner;
6. stop: любое station/date/unit mismatch или отрицательный TP результат без крупнейшего случая.

## 10. Статус

`partial / official MPMG31 proven / YES32 causal entry executable / actual paper entry absent / exit execution pending / no live change`.
