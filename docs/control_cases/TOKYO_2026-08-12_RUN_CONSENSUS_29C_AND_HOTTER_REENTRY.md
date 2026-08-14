# Токио / RJTT — 2026-08-12, ранний YES 29°C и ошибочный поздний YES 30°C

## Что проверяем

**Утверждение:** до вертикальной переоценки рынка Polymeteo причинно увидел и
paper-исполнимо купил `YES 29°C` по `5¢`, а позднее экспериментальная
архитектура ошибочно открыла соседний более горячий `YES 30°C` уже при
зафиксированном максимуме `29°C` и состоянии `COOLING_STARTED`.

**Вердикт: PROVEN для paper-входа/выхода 29°C и adverse paper-входа 30°C;
PARTIAL для окончательного исхода.** Два независимых signal family выбрали один
и тот же token `YES 29°C`: `RUN_CONSENSUS_PERSISTENCE` в `19:25:45Z` и
`PERSISTENT_VALUE_TOP2` в `19:50:44Z` 11 августа. Обе книги давали $1 fill по
средней `5¢`, 20 акций, fee `$0.0475`, total `$1.0475`. В `06:01:01Z` 12
августа сохранённая bid-книга позволяла paper-выход по средней `93¢` с
after-cost PnL `+$17.4874` на каждую сравнительную lane.

Это не шесть независимых прибыльных сделок: TP25/TP50/TP90 — policy mirrors
одной entry-группы, а две signal family держали один и тот же token. Для
портфельной правды exposure нужно дедуплицировать. Скрин показывает `29°C
100%`, станционный high-water равен `29°C`, но официальный WU final и
официальный settlement Polymarket ещё не получены.

После winner-move в `06:05:33Z` laboratory v1 открыла `YES 30°C` двумя
семействами (`PRICE_RECHECK_MODAL_NEXT`, `MODEL_REVISION`) по средней
`4.913715¢`, хотя в причинном контексте уже были max `29°C` и
`COOLING_STARTED`. Последний bid `0.1¢` даёт каждой $1 lane mark
`−$1.0282088`. Это отдельный доказанный архитектурный промах.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-56107ed0-ccd2-4963-ad31-620544e42a77.png`, SHA256 `68d38134…` | В `07:43:20Z` UI показывает `29°C 100%`, 30/31/32 ниже 1%; форма позднего вертикального перехода | Observed / high для UI, не official settlement |
| `weather_reprice_strategy_lab_v1/state.json`, update `07:41:30Z` | Точные entry groups, same-generation books, fees, $1/$10 fills, policy exits и marks | Corroborated / high |
| `peak_timing_shadow_v2/state.json`, `07:38:10Z` | max29, current27, `AFTER_EXPECTED_WINDOW`, `COOLING_STARTED`; sustained 29 repricing | Corroborated / high |
| `station_max_jump_atomic_v1` requests/results | Последовательные RJTT jumps 24→25→26→27→28→29, все `PROVEN` | Corroborated / high |
| Atomic jump `f8505b29-...` | Exact 29°C observed `04:46:07Z`; capture complete at `04:57:27Z`, 22/22 books, errors0 | Corroborated / high |
| `weather_reprice_selector_v2/state.json` | Selector v2 activated only `06:44:03Z`; RJTT evaluation отсутствует | Corroborated / high; не приписывать этот winner второму selector cycle |

Файловое время скрина: `2026-08-12T10:43:20+03:00`, то есть
`07:43:20Z` / `16:43:20 Asia/Tokyo`. Это время снимка, не timezone шкалы
Polymarket. Точный graph timezone и cursor time остаются неизвестными.

## Что происходило

| UTC / Tokyo | Что было известно тогда | Рынок / стакан | Действие Polymeteo | Класс |
|---|---|---|---|---|
| 11 Aug 19:25 / 12 Aug 04:25 | running max24; calibrated modal P29=`25.928003%`; raw forecast mean26.14; источник observed19:06:57Z | YES29 bid/ask `3/5¢`; $1 avg5¢, 20 shares, min5; ask depth `$13,358.88` | `RUN_CONSENSUS_PERSISTENCE` PAPER_ENTRY | causal / confirmed |
| 11 Aug 19:50 / 12 Aug 04:50 | Та же причинная surface; P29 top1, P28 top2 | YES29 `3/5¢`; $1 и $10 fully filled без slippage | `PERSISTENT_VALUE_TOP2` PAPER_ENTRY через 24s после expansion boundary | causal / confirmed |
| 12 Aug 04:35 / 13:35 | Точный 29°C print ещё не получен | Первый retained sustained move YES29: price78¢, bid/ask74/82¢ | Ранние 29 positions уже открыты ~9.16h | causal / confirmed |
| 04:46 / 13:46 | RJTT observation поднимает high-water 28→29°C | Рынок уже в сильной переоценке | Jump request создан в04:56, capture complete04:57 | causal / confirmed |
| 06:01 / 15:01 | Context max29, cooling; новый atomic book | YES29 average exit bid93¢ | TP25/50/90 mirrors обеих 29-групп закрылись по93¢, `+$17.4874` каждая | paper / confirmed |
| 06:05 / 15:05 | max29, `COOLING_STARTED`; новая surface даёт P30=`43.717155%` | YES30 bid3¢, $1 avg ask4.913715¢ | `PRICE_RECHECK_MODAL_NEXT` и `MODEL_REVISION` открывают adverse YES30 | causal paper / confirmed |
| 07:20 / 16:20 | max29 сохраняется | YES30 bid0.1¢ | mark `−$1.0282088` на lane | paper / confirmed |
| 07:40–07:43 / 16:40–16:43 | max29, current27, after window, cooling | YES29 bid/ask около99.8/99.9¢; UI 100% | HOLD29 mark `+$18.9105`; official pending | market / partial |

Главная причинная граница: дешёвый winner был взят **до** station print и до
вертикального движения. Это ранний calibrated forecast-value capture, а не
поздняя jump reaction. Jump-контур сохранил доказательство 29°C, но к его
capture рынок уже переоценился.

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Дискриминатор | Ранг |
|---|---|---|---|---|
| Run-matched probability surface действительно нашла недооценённый modal29 | P29 25.93% против ask5¢; два независимых trigger family; later max29 | Один день и official pending | Независимые official closeouts следующего cohort | 1 |
| Прибыль нарисована тонким стаканом | Низкая цена часто бывает неликвидной | $1 и $10 entry fully filled; сохранённый $10 exit avg91.03¢ | Повторная depth replay на большем размере | 3 |
| Рынок получил погодную информацию раньше WU jump receipt | Sustained move29 в04:35, exact print observed04:46 | Не объясняет entry за 9 часов до move | Внешний feed/order-flow неизвестен | 2 |
| 30°C был разумной late-reheat ставкой, просто проиграл | Surface дала P30 43.72% и ask4.91¢ | max29, cooling, 15:05 local, затем bid0.1¢ | Forward hotter-after-cooling cohort | 4 |

## Три преимущества

| Edge | Есть? | Доказательство | Точка отказа |
|---|---|---|---|
| Weather | **yes / official partial** | P29 25.93% при max24; later exact high-water29 | final WU и market settlement pending |
| Timing | **yes для 29; no для 30** | winner entry за9.16h до sustained move; 30 открыт уже при cooling/max29 | hotter-entry не потребовал continuing heat или print30 |
| Execution | **yes для paper $1 и replay $10** | книги, min5, fees, $1/$10 fills и exit depth сохранены | реального ордера не было; объёмы выше $10 не доказаны |

## Что взяли и упустили

### Взяли

- Уникальный market exposure: `YES 29°C` по average ask `5¢`.
- Его нашли две гипотезы: `RUN_CONSENSUS_PERSISTENCE` и
  `PERSISTENT_VALUE_TOP2`; это overlap, не повод складывать PnL.
- $1 lane: entry total `$1.0475`; TP90 paper exit gross `$18.60`, exit fee
  `$0.0651`, **net PnL `+$17.4874`**, ROI около `1669%` на total cost.
- $10 depth replay: 200 shares, entry total `$10.475`; exit average
  `91.03155¢`, exit fee `$0.81641`, **counterfactual PnL `+$170.77169`**.
- HOLD paper mark при bid99.8¢: `+$18.9105`; это mark, не realized official.

### Взяли неправильно

- `YES 30°C` по average ask `4.913715¢` в `06:05:33Z`, две signal family и
  пять policy mirrors каждая.
- При max29 и `COOLING_STARTED` hotter bucket не имел нового physical print.
- Последний $1 mark: `−$1.0282088` на lane; официальный результат pending.

### Не считаем

- TP25/TP50/TP90 одной entry-группы как три независимые сделки.
- Два signal family на одном token как независимый портфельный капитал без
  overlap/dedup.
- UI `100%` как официальный settlement.

## Решение по каждому действию

1. **RUN_CONSENSUS YES29:** данные причинные, modal был устойчив между run,
   after-cost edge положительный, книга исполнима. Процесс разумный; повторять
   только в bounded paper cohort.
2. **PERSISTENT_VALUE_TOP2 YES29:** новый top-K ремонт сделал именно то, чего
   не хватало в KLAX: сохранил центральную вероятную корзину, не far tail.
   Процесс разумный, но token overlap надо дедуплицировать в итоговом портфеле.
3. **TP25/50/90:** все закрылись по одной первой наблюдённой книге93¢, потому
   что рынок перепрыгнул пороги между циклами. Это честный paper exit, но не
   доказательство отдельных цен25/50/90.
4. **Hotter YES30:** поздний modal/model revision проигнорировал cooling и
   уже достигнутый29. Процесс слабый, даже если один outcome не доказывает
   универсальный запрет. Повторять только после нового causal heat proof.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `tokyo-2026-08-12-run-consensus-29c-hotter-reentry`
- `station_icao`: `RJTT`
- `market_date`: `2026-08-12`
- `claim_under_test`: early modal29 was captured; late hotter30 was adverse
- `weather_regime`: morning heating → recorded max29 → cooling
- `information_trigger`: run-consensus/persistent value, then model revision
- `failure_layer`: none for29; signal/timing for30
- `failure_mode`: hotter modal entry allowed after recorded max during cooling
- `opportunity_status`: captured winner plus captured adverse re-entry
- `weather_edge`: yes / official pending
- `timing_edge`: yes for29, no for30
- `execution_edge`: yes for paper $1/$10
- `evidence_grade`: confirmed paper chain; official partial
- `repair_hypothesis`: `POST_PEAK_HOTTER_CONFIRMATION_GUARD_V1`
- `repair_test_status`: `forward_pending`

Ближайшие случаи:

1. `LOS_ANGELES_2026-08-11_SOURCE_RACE_80F_MODAL_RECHECK`: top-K winner был
   пропущен, а post-move recheck открыл плохую корзину. Tokyo — первый
   forward пример, где persistent top-K **поддержан** и winner взят.
2. `HELSINKI_2026-08-11_REACHED_18C_MARKET_OVERSHOOT_19C`: surface оставалась
   смещена к соседним19–20 после reached18. В узком reviewed cohort
   `reached bucket + cooling/late phase + hotter model bias` совпадение **2/2**
   (EFHK, RJTT); actual adjacent hotter entry есть только в RJTT.
3. `SAO_PAULO_2026-08-11_PEAK_TRANSITION_18C_PRICE_RECHECK`: положительный
   контрпример. Там recheck покупал **достигнутую**18 при cooling, а не
   недостигнутую горячую19. Значит reached-recheck сохраняем, hotter-recheck
   отделяем.
4. `TOKYO_RJTT_26C_CONFIRMED_BUCKET_LAG_MAY26`: старый урок требовал
   удерживать printed bucket и не гнаться за +1 без нового print. Он оставался
   casebook rule и не был полностью operationalized.

## Проверка прежнего исправления

- `PERSISTENT_VALUE_TOP2` был включён `2026-08-11T19:50:20Z`; Tokyo entry29
  возник через 24 секунды. Статус ремонта: **supported одним forward case**,
  не `proven profitable strategy`.
- Same-generation books, min-order, fee, depth и exit policies сработали.
- Exact jump chain 24→29 не потеряла градусы; P0 evidence repair supported.
- Selector v2 был активирован только `06:44:03Z`, после entry/exit. Этот
  winner **не является** доказательством успеха v2 и не должен попасть в его
  forward denominator.
- Старый Tokyo printed-bucket safeguard не был жёстко применён к
  `PRICE_RECHECK_MODAL_NEXT`/`MODEL_REVISION`; этот пробел остаётся.

## Следующий честный тест

Paper/shadow `POST_PEAK_HOTTER_CONFIRMATION_GUARD_V1`:

1. Для bucket выше settlement high-water запрещать новый hotter entry, если
   causal state уже `COOLING_STARTED` или `AFTER_EXPECTED_WINDOW`.
2. Разрешать его снова только после нового same-station print, либо свежего
   `HEATING_CONTINUES` с доказанным remaining heat budget.
3. Не трогать ранние run-consensus/persistent-value entries и reached-bucket
   recheck — это разные гипотезы.
4. Forward cohort: минимум 20 независимых station-day с reached max и
   соседней hotter candidate.
5. Успех: меньше adverse hotter entries без потери late-reheat winners;
   считать official after-cost PnL, капитал, overlap и результат без
   крупнейшего winner. Stop/rollback: guard блокирует source-first late reheat
   чаще, чем предотвращает confirmed hotter losses.

По одному Tokyo thresholds и production/live поведение не меняются.

## Статус

`PROVEN captured paper reversal / PROVEN adverse hotter re-entry / official settlement pending / v2 not credited / repair forward_pending`.
