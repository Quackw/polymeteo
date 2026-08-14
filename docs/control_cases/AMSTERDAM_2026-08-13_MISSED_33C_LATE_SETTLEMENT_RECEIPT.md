# Амстердам / EHAM — 2026-08-13, пропущенная 33°C и позднее settlement-подтверждение

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо купил `YES 33°C` до позднего
движения рынка к 99.6%.

**Вердикт: CONTRADICTED.** Фактической paper-позиции `YES33` нет. Лаборатория
заранее открыла соседние `YES30`, `YES31` и `YES32`; три альтернативные линии
`YES32` успели закрыться с положительным paper-PnL. Новый
`REACHED_BUCKET_RECEIVER` распознал settlement-authorized 33°C, но только после
того, как сохранённый ask уже достиг примерно 99.8¢. В этот момент вход не
проходил ни минимальный размер ордера, ни after-cost edge.

Скрин показывает рыночного лидера, но официальный settlement на момент
разбора ещё не наступил. Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-21ca24ac-d6b9-44bc-9343-9f0f8e858776.png`, SHA256 `2da02c7c…` | UI показывает 33°C 99.6%, 34/35 ниже1%; раньше 33 и34 долго торговались существенно выше нуля | Observed / high для UI, не fill и не official result |
| Метаданные PNG | Capture `2026-08-13T16:57:01Z`, около18:57 Europe/Amsterdam | Observed / high |
| server68 `weather_reprice_strategy_lab_v1/state.json` | Actual entries 30/31/32; позиции33 нет; три бумажных выхода32 положительны | Corroborated / high |
| server68 architecture-repair evaluation archive | Receiver сначала видел reached29; authorized33 впервые оценён около15:32Z при ask≈0.998 | Corroborated / high |
| server68 atomic/source-authority artifacts | EHAM/EHAM, Celsius, exact-degree identity; поздно authorized=operational=33, conflict отсутствует | Corroborated / high |
| server68 official closeout | Station day ещё не due | Corroborated / high |

Точное время отдельных точек UI-графика неизвестно: cursor и timezone шкалы
не показаны. Поэтому график не используется как доказательство исторического
стакана или возможного fill.

## Что происходило

Часовой пояс станции: `Europe/Amsterdam` (UTC+2). Settlement station:
`EHAM` (Schiphol), нативная единица Celsius, корзины exact degree.

| UTC / Amsterdam | Что было известно | Рынок / действие | Вывод |
|---|---|---|---|
| 12 Aug 06:05 / 08:05 | EARLY_RUN_MATCHED | Actual `YES30`, avg ask≈1.1128¢, пять exit-policy lanes | Ранний прогноз ушёл на3°C ниже будущего лидера |
| 13 Aug 06:25 / 08:25 | PERSISTENT_VALUE_TOP2 | Actual `YES31`, avg ask≈1.8182¢, пять lanes | Второй соседний градус, не33 |
| 06:50 / 08:50 | PERSISTENT_VALUE_TOP2 | Actual `YES32`, avg ask19¢ | Ближайшая фактическая позиция к будущему лидеру |
| 09:25 / 11:25 | transient move32 | TP25 exit avg bid29.95¢, net `+$0.4806` | Исполнимый paper-profit, но не выигрышная корзина |
| 09:35 / 11:35 | дальнейший move32 | TP50 и TP90 exit avg bid42¢, по `+$1.1059` | Три exit lanes — альтернативы одной позиции, не три независимых прибыли |
| 10:35 / 12:35 | authority видит reached29 | Receiver `YES29`, P≈4.44%, avg ask≈0.186¢, статус PROVEN | Новый receiver уже работал, но текущий reached bucket ещё29 |
| 14:55 / 16:55 | первая сохранённая WU observation 33°C | Публикационное время источника неизвестно | Физический trigger33 уже случился; нельзя считать его известным раньше receipt |
| 15:30 / 17:30 | collector впервые фиксирует station-day max33 | Начинается новая coherent generation | Полезное подтверждение пришло в Polymeteo поздно относительно рынка |
| 15:31–15:32 / 17:31–17:32 | EHAM authorized=operational=33, source GREEN | `YES33` bid≈99¢, ask≈99.8¢; P≈60.97%; fixed `$1` даёт меньше5 shares | Receiver правильно выбрал33, но уже нет положительного исполнимого edge |
| около17:11 / 19:11 | fresh atomic | `YES33` bid≈99.7¢, ask≈99.9¢ | Поздний вход по существу покупает почти settled dollar без достаточной компенсации |
| 16:57 / 18:57 | скрин | 33°C displayed99.6% | Displayed winner не был заранее куплен; official pending |

## Альтернативные объяснения

1. **Поздний settlement receipt / ingestion относительно market repricing —
   основное объяснение.** 33°C становится causally authorized только при уже
   насыщенной цене. Время фактической публикации WU неизвестно, поэтому весь
   интервал 14:55→15:30 нельзя автоматически приписать collector lag.
2. **Upper/neighbor probability ranking — сопутствующая проблема.** До33
   лаборатория последовательно распределила exposure по30/31/32, но не33.
   Это совпадает с London/Helsinki/Wuhan upper-neighbor cases.
3. **Тонкий стакан или единичная сделка — возможны для отдельных скачков UI.**
   Однако сохранённые books подтверждают, что к causal33 ask уже был около99.8¢.
4. **Подмена станции/единицы — отвергнута.** EHAM, Celsius и exact-degree
   identity совпадают; поздний source authority GREEN без конфликта.

## Три преимущества

| Преимущество | Статус | Объяснение |
|---|---|---|
| Weather edge | **PARTIAL** | В конце система правильно видит33, но до repricing причинное преимущество не доказано |
| Timing edge | **NO** | Settlement-authorized33 поступил после того, как market почти полностью переоценился |
| Execution edge | **NO для33** | При ask≈99.8–99.9¢ `$1` меньше minimum5 shares и after-cost edge отрицателен; ранний график fill не доказывает |

## Что взяли и упустили

- `YES33`: **alerted/authorized too late**, фактической позиции нет.
- `YES32`: **captured and paper-executable transient move**; три закрытия дали
  `+$0.4806`, `+$1.1059`, `+$1.1059`, но это три альтернативных exit-policy,
  а не сумма независимых сделок.
- `YES30` и `YES31`: открытые соседние exposures с отрицательными/слабыми
  последними proven marks; официальный результат ещё pending.
- Покупка33 по ранним визуальным 40–60% без timestamped book и без receipt —
  **hindsight-only counterfactual**, не доказанная сделка.

## Связь с прошлыми случаями

Ближайшие механизмы:

1. [`LONDON_2026-08-13_MISSED_34C_TOP2_36C_AND_SOURCE_CONFLICT.md`](LONDON_2026-08-13_MISSED_34C_TOP2_36C_AND_SOURCE_CONFLICT.md): central34 пропущен, upper36 куплен; у Лондона дополнительно был source conflict.
2. [`HELSINKI_2026-08-13_MISSED_19C_UPPER_SURFACE_AND_TRANSIENT_18C_TP.md`](HELSINKI_2026-08-13_MISSED_19C_UPPER_SURFACE_AND_TRANSIENT_18C_TP.md): exact19 пропущен, соседние upper buckets и transient18 получили exposure.
3. [`WUHAN_2026-08-13_REACHED_26C_UPPER_SURFACE_BIAS.md`](WUHAN_2026-08-13_REACHED_26C_UPPER_SURFACE_BIAS.md): reached26 известен, surface продолжает смотреть выше.
4. [`AMSTERDAM_2026-08-03_WU_31C_VS_NON_SETTLEMENT_32C.md`](AMSTERDAM_2026-08-03_WU_31C_VS_NON_SETTLEMENT_32C.md): прежний EHAM-контроль требовал не подменять WU settlement максимум неавторитетным источником.

В узкой когорте `Wuhan13/Helsinki13/London13/Amsterdam13` displayed central
bucket не был фактически куплен в `4/4`. Механизм повторяется, но причины не
полностью одинаковы: в Amsterdam13 decisive failure — поздний causal receipt;
в London/Helsinki/Wuhan сильнее проявляется ranking/portfolio coherence.

Прежний source-identity repair **SUPPORTED**: EHAM не подменён, единицы верны,
а поздний authorized max33 совпал с operational max. Новый reached receiver
технически **SUPPORTED AS DETECTOR**, но его способность давать ранний
исполняемый вход здесь **WEAKENED BY TIMING**.

## Следующий честный тест

Не ослаблять settlement-защиту и не менять probability threshold по одному
скрину. Добавить paper/shadow измерение
`SETTLEMENT_MAX_ADVANCE_IMMEDIATE_CAPTURE_V1`:

1. При каждом новом authorized station-day maximum немедленно делать один
   атомарный snapshot всех корзин города и запускать reached receiver, не ждя
   общего периодического цикла.
2. Сохранять четыре отдельных timestamp: source observation, collector first
   seen, book snapshot, receiver evaluation; publication time отмечать
   `unknown`, если источник его не отдаёт.
3. Метрика: на следующих минимум20 independent max-advance events доля случаев,
   где receiver получает min-size executable after-cost-positive book до
   market saturation, и медианная задержка first-seen→evaluation.
4. Stop/rollback: любое использование наблюдения до receipt, station mismatch,
   unit mismatch или рост false positive entries относительно periodic control.
5. Station-day netting остаётся обязательным: 30/31/32/33 и разные exit policies
   не считаются независимыми прибылями.

## Learning fingerprint

- `case_id`: `amsterdam-2026-08-13-missed-33c-late-settlement-receipt`
- `station_icao`: `EHAM`
- `market_date`: `2026-08-13`
- `weather_regime`: late heating / exact maximum advance
- `information_trigger`: WU settlement-station 33°C receipt
- `failure_layer`: timing plus neighbor-bucket selection
- `failure_mode`: exact33 authorized only after market saturation while30/31/32 held exposure
- `opportunity_status`: correct bucket authorized too late; earlier execution unproven
- `weather_edge`: partial
- `timing_edge`: no
- `execution_edge`: no for causal33; yes for transient32
- `evidence_grade`: partial, official pending
- `repair_hypothesis`: `SETTLEMENT_MAX_ADVANCE_IMMEDIATE_CAPTURE_V1`
- `repair_test_status`: `forward_pending`

## Статус

`partial / exact EHAM identity proven / YES33 not captured / YES32 transient
paper exits positive / causal33 first evaluated around99.8¢ / official pending /
immediate max-advance capture forward_pending`.
