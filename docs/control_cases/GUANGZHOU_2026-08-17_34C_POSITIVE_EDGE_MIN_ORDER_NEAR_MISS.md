# Гуанчжоу / ZGGG — 2026-08-17, правильная 34°C с положительным edge, но ниже minimum order

## Что проверяем

**Утверждение:** стандартная `$1` paper-стратегия Polymeteo могла реалистично
купить победившую `YES 34°C` до её движения к 99.9%.

**Вердикт: CONTRADICTED для стандартного `$1` исполнения.** Самая дешёвая
сохранённая $1 книга давала VWAP `20.775623¢` и `4.81333333 shares` при
минимальном ордере `5 shares`. Поэтому текущий execution contract правильно
не засчитал fill.

Одновременно **PROVEN**, что существовал положительный модельно-рыночный edge:
в `00:00:58Z` модель давала P34=`37.3999%`, тогда как $1 VWAP был20.78¢.
Минимальный допустимый ордер в5 shares потребовал бы gross `$1.0392`, а с
комиссией около `$1.0804`. Это чуть выше стандартного paper stake, но не
является фактической сделкой и не разрешает менять размер позиции по одному
случаю.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-de98…png`, SHA256 `9e7612c3…` | 34°C отображается99.9%; до позднего рывка линия держалась примерно15–25% | Observed / high для UI |
| Скрин `codex-clipboard-3ff9…png`, SHA256 `503c794c…` | 35°C достигала примерно46%, затем упала ниже1%; верхняя панель34 показывает100% и +76% | Observed / high для UI |
| server68 `temperature_ladder_books/books_2026-08-17.jsonl`, YES34 token `109308…840627` | 137 snapshots; minimum $1 VWAP20.775623¢, 4.8133 shares, min5; later peak/latest99.9% | Corroborated / high |
| Та же atomic book, `00:00:58Z` | P34=37.3999%, mean33.395°C, AIFS33.419, IFS33.371; operational max32 | Corroborated / high |
| WU intraday settlement-aligned ZGGG | 32°C в04:00Z, 33°C в05:00Z, 34°C в06:00Z, затем охлаждение | Corroborated / high |
| station-jump forward cohort | YES33 paper по8¢; YES34 наблюдался по31¢ при max33 и79¢ после max34, оба ниже5 shares | Corroborated / high |
| Cycle5, Cycle6 transition/rotation/lag states | Нет позиции/возможности YES34 | Corroborated / high |
| official closeout passport `10:52:47Z` | Official max отсутствует, day not due, `NO_EVIDENCE` | Corroborated / high |

Файловые capture-proxy времена: `11:12:33Z` и `11:12:54Z`; локально
`19:12 Asia/Shanghai`. Часовой пояс шкалы Polymarket неизвестен.

## Что происходило

| UTC / Guangzhou | Что было известно тогда | YES34 | Действие | Класс |
|---|---|---|---|---|
| 00:00:58 / 08:00 | operational high-water32; model mean33.395, P34=37.40%; early day, но source context имел rain/unstable flags | bid16¢, ask20¢; $1 VWAP20.7756¢, 4.813 shares | ниже minimum5; позиции нет | causal / confirmed |
| 04:00 / 12:00 | settlement station печатает32 | рынок продолжает оценивать34 около видимой20% зоны | Cycle5/6 не открывают34 | causal / confirmed |
| 05:00–05:19 / 13:00–13:19 | max32→33, heating continues | jump observer видит34 bid/ask29/31¢ | observation-only: $1 меньше5 shares; зато покупает current YES33 по8¢ | causal / confirmed |
| 06:00–06:24 / 14:00–14:24 | settlement station достигает34 | YES34 уже bid/ask69/79¢ | observation-only по minimum; terminal lane `HEATING_LIMITED`/receiver not proven | causal / confirmed |
| после06:24 | температура откатывается33→32 | 34°C растёт к99.9%; 35°C кратко поднимается, затем падает | winner-позиции нет; observer открывает YES36 по4¢ как upper-tail | causal / confirmed |
| 11:12 / 19:12 | рынок почти уверен в34 | UI34 99.9–100%, 35 ниже1% | official settlement ещё pending | observed / UI only |

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Ранг |
|---|---|---|---|---|
| Правильная корзина была найдена, но `$1` stake не проходил exchange minimum | P34>VWAP; 4.813<5; все 103 executable-price observations выше $1 min threshold | основной Cycle не оставил отдельный near-min paper candidate | 1 |
| 34°C была упущена из-за неправильной погодной модели | фактической позиции нет | модель P3437.4% против VWAP20.8%, mean рядом с34 | 4 |
| Ранний стакан был слишком тонким | top ask20¢ только1.08 shares | следующие уровни21–23¢ давали полный5-share fill за gross1.0392 | 3 |
| Поздний рывок вызван только одной сделкой | график вертикальный | 103 сохранённых полных ask observations и поздняя99.9% книга | 2 |

## Три преимущества

| Edge | Наличие | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | **yes, uncalibrated shadow** | P3437.4% против market VWAP20.8%, model mean33.395 | вероятность shadow proxy, official outcome pending |
| Timing | **yes** | сигнал существовал за шесть часов до print34 | основной lane не сохранил near-min candidate |
| Execution | **no для `$1`; yes для exact min5** | `$1`=4.813 shares; min5 gross1.0392 | fixed paper stake, не отсутствие ликвидности |

## Что взяли и упустили

- `YES34`: **seen and correctly filtered** текущим `$1` execution contract;
  отдельно это **near-minimum opportunity not measured**.
- `YES33`: broad jump observer купил `$1 paper` по8¢ до достижения34; это
  соседняя transient корзина, не winner и не складывается с контрфактом34.
- `YES35`: не куплен; график доходил примерно до46% и затем упал ниже1%.
- `YES36`: broad observer открыл paper по4¢ после print34; отдельная upper-tail
  гипотеза, не Cycle6 PnL.
- Фактический realized TP, open mark по winner и official settlement — pending.
- Реальных ордеров, live, risk и Telegram изменений не было.

Минимально допустимый контрфакт без знания будущего:

- 5 shares: `1.08×20¢ + 3.92×21¢ = $1.0392` gross;
- entry fee около `$0.0412`, total около `$1.0804`;
- при позднем bid99.9¢ after-cost exit PnL около `+$3.91`.

Это не actual PnL. Дисциплинированный baseline текущей `$1` системы — no trade,
и он был исполнен правильно.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `guangzhou-2026-08-17-34c-positive-edge-min-order-near-miss`
- `station_icao`: `ZGGG`
- `market_date`: `2026-08-17`
- `claim_under_test`: standard $1 paper could enter YES34 before reprice
- `weather_regime`: humid morning build, steady heating32→33→34, then cooling
- `information_trigger`: early model-market divergence and later exact-next print
- `failure_layer`: execution sizing / diagnostic coverage
- `failure_mode`: positive-edge winner requires slightly more than fixed $1 to meet 5-share minimum
- `opportunity_status`: correctly filtered under current contract; near-min shadow missing
- `weather_edge`: yes, official pending
- `timing_edge`: yes
- `execution_edge`: no at $1, yes at exact minimum size
- `evidence_grade`: confirmed books/process; official pending
- `repair_hypothesis`: `MIN_ORDER_EXACT_TOPUP_DIAGNOSTIC_V1`
- `repair_test_status`: `forward_pending`

Same-station winner-capture cohort Aug12–17: фактическая winner position была
только 13 Aug (`1/6` reviewed ZGGG station-days); 12,14,15,16,17 Aug — без
winner position (`5/6`). Механизмы различаются: selector/value trap, authority
lag, missing $1 proof и сегодняшний near-min sizing. Поэтому это recurrence
результата выбора/исполнения, но не пять доказательств одного causal дефекта.

Ближайшие аналоги:

1. Guangzhou 13 Aug — YES35 ровно по20¢ дал5 shares и был успешно открыт;
   это положительный контроль границы minimum order.
2. Guangzhou 14 Aug — дешёвый YES34 был ликвиден, но settlement authority
   пришла после reprice; там guard был правильным.
3. Karachi 17 Aug — следующая корзина также блокировалась min-size, но не стала
   текущим лидером; Guangzhou показывает winner-side цену ошибки.
4. Beijing 17 Aug — winner был полностью $1-исполним ниже10¢; там дефект
   selector/step-skip, а не sizing.

## Проверка прежнего исправления

- Единый execution contract правильно применил VWAP, fee и min5:
  **supported, не ослаблять**.
- Station/date/unit/token identity и official separation: **supported**.
- Cycle6 exact-next не должен притворяться исполненным при4.813 shares:
  правильный no-entry сохранён.
- Диагностическая система теряет информацию о кандидатах, которым до minimum
  не хватает малого top-up: repair **forward_pending**, не production change.

## Следующий честный тест

Frozen paper-only `MIN_ORDER_EXACT_TOPUP_DIAGNOSTIC_V1`:

1. Основную `$1` линию не менять.
2. Для кандидата с положительным after-cost edge, полным depth и требуемым
   gross до `$1.25` параллельно записывать exact-min-size counterfactual.
3. Сохранять две цены: стандартный `$1 VWAP` и реальный cost ровно5 shares.
4. Не разрешать top-up, если source authority, freshness, generation или
   causal model probability не доказаны.
5. Минимум20 независимых station-days. Сравнить after-cost official PnL,
   вложенный капитал, результат без крупнейшего winner и concentration.
6. Stop, если top-up lane хуже no-trade или результат держится на одном winner.

## Статус

`CONTRADICTED standard-$1 fill / PROVEN positive model-market edge / PROVEN exact-minimum-size counterfactual / actual winner position absent / official pending / forward diagnostic only`.
