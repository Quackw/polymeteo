# Чунцин / ZUCK — 2026-08-17, пойманное движение 35°C и недоступная `$1` корзина 36°C

## Что проверяем

**Утверждение:** Polymeteo мог реалистично открыть финальную `YES 36°C`
стандартной `$1` paper-сделкой до её движения к99.9%.

**Вердикт: CONTRADICTED.** Самая дешёвая сохранённая $1 книга YES36 имела
ask/VWAP `25¢`, то есть давала только4 shares при exchange minimum5. Ранний
снимок по29¢ давал3.448 shares. Ни одного $1-minimum-compliant snapshot нет.

При этом система действительно поймала предыдущее движение: broad jump
observer несколько раз открыл `YES35` примерно по `10.89–18.10¢`; сохранённая
рыночная серия дошла до77¢, после чего 35°C обнулилась при переходе к36°C.
Это подтверждает рабочую идею transient ladder, но фактический realized TP
этот observer не доказывает.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-49f2…png`, SHA256 `661e1209…` | 36°C отображается99.9%; 35°C росла примерно до70%, затем упала к0 при вертикальном переходе36 | Observed / high для UI |
| server68 ladder journal, YES35 token `169428…205026` | first $1 ask11.43¢; 131 executable observations; peak ask77¢ | Corroborated / high |
| server68 ladder journal, YES36 token `286856…267909` | 138 observations; minimum $1 VWAP25¢=4 shares; first ask29¢; peak/latest99.9% | Corroborated / high |
| Early YES36 atomic book `00:01Z` | model mean36.0825°C, P36=49.2445% против ask29¢; $1 ниже minimum | Corroborated / high |
| Jump forward cohort | фактические paper YES35 по10.89,14,17,18.10 и10¢; YES36 observation-only по34¢ при max35 и27¢ после operational max36 | Corroborated / high |
| WU intraday settlement ZUCK | 35°C в04:00–07:00Z; первый exact36 только08:00Z, first seen09:45:09Z | Corroborated / high |
| Cycle5/6 transition, rotation, lag | Нет позиции YES36 | Corroborated / high |
| Official closeout passport | Day ещё не закрыт; official maximum pending | Corroborated / high |

Capture proxy скрина: `2026-08-17T11:13:29Z`, то есть `19:13
Asia/Shanghai`. Часовой пояс графика Polymarket неизвестен.

## Что происходило

| UTC / Chongqing | Что было известно тогда | Рынок | Действие системы | Класс |
|---|---|---|---|---|
| 00:01 / 08:01 | operational max30; model mean36.08, P36=49.24%; до дневного peak много времени | YES36 bid/ask25/29¢; $1=3.448 shares | положительный model edge, но min5 не выполнен; позиции нет | causal / confirmed |
| 00:36–03:34 / 08:36–11:34 | max31→34, heating ladder продолжается | YES35 около10.9–18.1¢; YES34 также дешёвая | jump observer открывает несколько overlapping paper mirrors 35 и соседние корзины | causal / confirmed |
| 04:11–04:18 / 12:11–12:18 | operational max34→35 | YES35 avg10¢; YES36 ask34¢ | current YES35 paper открыт; YES36 blocked min-size | causal / confirmed |
| 04:31–04:55 / 12:31–12:55 | fast/operational контур показывает max36; settlement history всё ещё не подтверждает36 | minimum YES36 bid/ask19/25¢, $1=4 shares; P36=48.82% | YES36 observation-only по min-size; основной authority-safe lane не входит | causal / confirmed |
| 05:00–07:00 / 13:00–15:00 | settlement-aligned ZUCK продолжает показывать35 | 35°C сначала растёт, затем становится неустойчивой | дешёвый winner36 нельзя задним числом считать settlement-authorized | causal / confirmed |
| 08:00 observed; 09:45 first seen / 16:00;17:45 | settlement ZUCK наконец содержит exact36 | 36°C уже около99% по поздней серии | authority proof приходит слишком поздно | causal / confirmed |
| 11:13 / 19:13 | market36 99.9%, остальные ниже1 | финальный graph state | official settlement pending | observed / UI only |

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Ранг |
|---|---|---|---|---|
| Финальную36 нельзя было взять из-за `$1` minimum и authority lag | ни один $1 snapshot не даёт5 shares; settlement receipt опоздал | exact-min5 market order был технически возможен дороже | 1 |
| Модель выбрала неправильную корзину | нет actual36 position | P36=49.24% при ask29¢; модель направленно видела36 | 4 |
| 35°C была полезной transient-сделкой | paper entries10–18¢, market peak77¢ | realized TP receipt отсутствует; mirrors overlapping | 2 |
| Вертикальный reprice был тонкой книгой | резкий график | 121 сохранённая полная ask observation по36 | 3 |

## Три преимущества

| Edge | Наличие | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | **yes early / authority partial** | P3649.24% против29¢, mean36.08 | exact settlement36 появился поздно |
| Timing | **yes для forecast, no для settlement proof** | модель знала направление утром | settlement receipt first seen09:45Z |
| Execution | **no для `$1`; yes для min5** | minimum $1 price25¢=4 shares | fixed stake и exchange min5 |

## Что взяли и упустили

- `YES35`: **captured and executable** широким shadow observer; несколько
  записей относятся к одной station-day лестнице и не складываются как
  независимые стратегии.
- Движение YES35 примерно10.9→77¢ было доступно для TP, но фактического
  realized paper TP receipt нет: это потенциальный, не реализованный результат.
- `YES36`: **seen and correctly filtered** для стандартного `$1`; одновременно
  positive-edge exact-min-size counterfactual не измерялся отдельной линией.
- Cycle5/6, rotation и lag winner36 не держали.
- Official settlement, realized paper TP и open mark остаются отдельными.

Контрфакты:

1. Дисциплинированный actual baseline: no YES36, потому что min-size и
   settlement authority не выполнены — корректно.
2. Early exact-min order:5 shares по29¢ требует gross `$1.45` и около `$1.50`
   с fee; при bid99.9¢ bounded exit PnL около `+$3.49`. Это не actual PnL.
3. Minimum-price exact-min order по25¢ требует gross `$1.25`, total около
   `$1.297`; но fast max36 тогда конфликтовал с ещё не подтвердившим36
   settlement history, поэтому причинный authority-safe вход всё равно нельзя
   засчитать.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `chongqing-2026-08-17-captured-35c-transient-36c-min-order-authority-lag`
- `station_icao`: `ZUCK`
- `market_date`: `2026-08-17`
- `claim_under_test`: standard $1 paper could enter final YES36 before reprice
- `weather_regime`: strong basin heating30→36 with late settlement receipt
- `information_trigger`: early forecast edge, operational max jumps, delayed WU intraday proof
- `failure_layer`: execution sizing plus source-authority timing
- `failure_mode`: positive winner probability never meets $1 min-size; settlement exact print arrives after reprice
- `opportunity_status`: transient35 captured; final36 correctly filtered under current contract
- `weather_edge`: yes early
- `timing_edge`: mixed
- `execution_edge`: no at $1
- `evidence_grade`: confirmed books/process; official pending
- `repair_hypothesis`: `MIN_ORDER_EXACT_TOPUP_DIAGNOSTIC_V1` plus existing authority bridge
- `repair_test_status`: `forward_pending`

Closest mechanisms:

1. Guangzhou 17 Aug — winner34 had positive early edge but $1 produced4.813
   shares; Chongqing is the second same-day winner with the same min-order
   mechanism. Same-day comparable cohort: `2/2` reviewed cases, Guangzhou34
   and Chongqing36.
2. Chongqing 11 Aug — operational36 conflicted with official35; этот случай
   доказывает, почему settlement guard нельзя ослаблять из-за fast source.
3. Chongqing 14–16 Aug — exact winner регулярно отсутствовал; Aug17 добавляет
   точную причину sizing+authority, а не generic wrong bucket.
4. Beijing 17 Aug — противоположный контроль: winner33 был полностью
   $1-исполним по2¢, поэтому там selector miss, не min-order.

## Проверка прежнего исправления

- Min-size/VWAP guard: **supported, сохранить**.
- Fast source не подменил settlement authority: **supported, сохранить**.
- Jump observer доказал, что умеет брать ранние ladder moves, включая35:
  directionally supported, но TP accounting отсутствует.
- Предложенный после Guangzhou диагностический top-up до `$1.25` total не
  покрыл бы ранний Chongqing fill; параметр нельзя расширять post-hoc. Сначала
  нужна distribution всех exact-min costs.

## Следующий честный тест

1. Не менять основную `$1` стратегию.
2. Отдельно сохранять exact-min5 gross/fee для всех positive-edge candidates,
   без заранее подобранного cap и без новых paper positions.
3. Отдельный TP observer должен сравнить `TP25/50/90` и hold для уже
   исполнимых transient корзин вроде35, не суммируя overlapping mirrors.
4. После минимум20 station-days заморозить cap **до** следующей forward
   когорты; считать capital, official PnL, result without largest winner и
   winner concentration.
5. Settlement-authority конфликт всегда оставляет entry observation-only.

## Статус

`CONTRADICTED standard-$1 winner fill / PROVEN transient YES35 capture / PROVEN early weather edge / settlement authority late / official pending / no live change`.
