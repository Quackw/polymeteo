# Лос-Анджелес / KLAX — 2026-08-11, source race и ошибочный recheck 78–79°F

## Что проверяем

**Утверждение:** Polymeteo мог причинно и исполнимо купить `YES 80–81°F`
ниже `13¢` до вертикальной переоценки, но экспериментальная лаборатория
пропустила эту корзину и после переворота открыла `YES 78–79°F` по уже
устаревшему погодному состоянию.

**Вердикт: PROVEN для пропущенного исполнимого окна, рыночной переоценки и
ошибочного paper-entry 78–79°F.** В `14:01:06Z` модель давала корзине
`80–81°F` вероятность `22.093125%`; сохранённая книга позволяла купить за $1
`18.17428571` акций по средней цене `5.50228¢`, minimum `5` был пройден. В
`17:55:53Z` лучший bid той же корзины был `91¢`, а его размер `28` акций
полностью покрывал этот объём. После обеих комиссий такой заранее допустимый
TP90-контрфакт дал бы `+$15.41693`.

Фактически laboratory position на `80–81°F` не открывалась. В момент, когда
рынок уже поднял её к `91/94¢` и обрушил `78–79°F` к `0.1/0.2¢`,
`PRICE_RECHECK_MODAL_NEXT` открыл paper `YES 78–79°F`: оперативный источник
ещё показывал max `77°F`, а exact WU print `80°F`, observed `17:53Z`, был
получен контуром только после переворота, first seen `18:00:09Z`.

Официальный WU closeout и market settlement ещё pending. Поэтому этот кейс
доказывает пропущенную рыночную возможность и дефект выбора, но не
официальную прибыль по settlement. Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин `codex-clipboard-8a6630f6-a65e-47d3-9ae7-f0a35214713d.png` | `80–81°F` отображается около `94%`; `84–85°F` 2.9%, `82–83°F` 1.4% | Observed / high для UI, не settlement |
| Скрин `codex-clipboard-5779c5e6-3987-4495-8887-189bbcc115ba.png` | `78–79°F` рос примерно с 35% к 70%, затем вертикально упал почти к нулю | Observed / high для формы движения; точный cursor time неизвестен |
| 138 сохранённых atomic passports KLAX за `00:01–18:25Z` | Причинные модельные вероятности, источники и same-generation книги | Corroborated / high |
| Atomic generation `44d4234e-...` | В `14:01:06Z` P80=`22.093125%`, $1 avg ask=`5.50228¢`, shares=`18.17428571`, min5 | Corroborated / high |
| Atomic generation `7b2e47b3-...` | В `17:55:53Z` bid/ask80=`91/94¢`; top bid `28` акций; источник ещё max77°F | Corroborated / high |
| WU intraday proof | Exact max80°F observed `17:53Z`, first seen `18:00:09Z` | Corroborated / high; receipt clock не переносится назад |
| `weather_reprice_strategy_lab_v1` state/latest | Нет entry80; есть `PRICE_RECHECK_MODAL_NEXT YES78` по avg `0.200254¢`, expected PnL `+$222.07` на lagged surface | Corroborated / high |

Filesystem capture times скринов: `18:04:30Z` и `18:04:44Z` (локально
`21:04 +03:00`). Это время снимка, не точное время каждого участка графика.

## Контракт

- Город / станция: Los Angeles / `KLAX`.
- Station timezone: `America/Los_Angeles`, PDT (`UTC-7`) на дату рынка.
- Market unit: native `F`.
- Internal paired labels: `78`, `80`, `82`, `84`; UI ranges соответственно
  `78–79°F`, `80–81°F`, `82–83°F`, `84–85°F`.
- Bucket `80` имеет interval `79.5–81.5°F` (в atomic сохранён как
  `26.388889–27.5°C`).
- Правило: `nearest_integer` с парными Fahrenheit ranges.
- Settlement source: Weather Underground history / KLAX; official pending.

## Что происходило

| UTC / PDT | Что было известно тогда | Рынок YES80–81 | Действие Polymeteo |
|---|---|---|---|
| 14:01 / 07:01 | operational max около70°F; exact max70°F; P80 `22.09%` | bid/ask `3/5¢`, $1 avg `5.50228¢`, 18.17 акций, min5 пройден | Вход80 отсутствует; single-candidate early lane уже занят дешёвым YES84 |
| 15:20 / 08:20 | operational max72°F; P80 `21.12%` | `3/6¢`, $1=16.67 акций | Вход80 отсутствует |
| 16:15 / 09:15 | operational max74°F; P80 `22.09%` | `3/6¢`, $1=16.67 акций | Heat/station families выбирают нижний reached bucket74, не persistent value80 |
| 17:35 / 10:35 | operational max76°F; exact retained max74°F; P80 `25.90%` | `7/9¢`, $1=11.11 акций | Всё ещё нет entry80 |
| 17:50 / 10:50 | operational max76°F; exact retained max74°F | `7/13¢`, $1=7.69 акций, min5 пройден | Последнее дешёвое доказанное окно |
| **17:53 / 10:53** | Внешняя exact history позже сообщает print80°F | Рынок начинает перекладываться в80–81 | Polymeteo ещё не получил этот exact print |
| **17:55:53 / 10:55:53** | operational source max77°F; exact retained max всё ещё74°F; stale surface P78=`44.68%`, P80=`30.59%` | **80 bid/ask `91/94¢`; 78 bid/ask `0.1/0.2¢`** | **Recheck открывает wrong-side paper YES78, 499.37 акций, cost+fee `$1.04990`** |
| **18:00:09 / 11:00:09** | Exact collector впервые получает max80°F, observed `17:53Z` | 80 уже около94–95¢ | Подтверждённый source пришёл слишком поздно для дешёвого fact-based entry |
| 18:15 / 11:15 | operational current/max79°F; exact retained max80°F | 80 bid/ask `92/95¢` | Поздний80 правильно не проходит $1 min-order; wrong78 уже не имеет bid |

Ключевая причинная граница: нельзя считать exact80 известным в `17:53Z` —
контур получил его лишь в `18:00:09Z`. Но model-value вход80 был доступен
задолго до print и не требовал будущей информации: тогдашняя P80
`21–26%` была выше исполнимых `5.5–13¢`.

## Альтернативные объяснения

1. **Рынок первым увидел новый station print.** Это главный механизм:
   80°F observed `17:53Z`, рынок уже перевернулся к `17:55:29Z`, а exact
   collector получил print только `18:00:09Z`.
2. **Тонкая книга нарисовала ложный скачок.** Слабо: до движения $1
   полностью исполнялся, после движения top bid91 имел 28 акций и покрывал
   все 18.17 акций контрфактического входа.
3. **Модель до print не давала weather edge.** Против: P80 держалась
   `21–26%` при $1 average ask `5.5–13¢`; edge существовал до результата.
4. **Скрин/UI показывает временный spike, а финал будет иной.** Возможно для
   official outcome. Это не объясняет сохранённые книги и ошибочный entry78.

## Три преимущества

| Преимущество | Статус | Доказательство | Точка отказа |
|---|---|---|---|
| Weather edge | partial / strong pre-settlement | P80 `21–26%` против avg ask `5.5–13¢`; later exact max80 | official final ещё pending |
| Timing edge | yes для раннего model-value окна; no для exact-print race | окно длилось часы; exact source пришёл через ~7 минут после observation и после market move | trigger architecture не поддерживала candidate80; receipt проиграл рынку |
| Execution edge | yes for $1 | точный ask ladder, min5, fee; поздний top bid91 size28 | больший бюджет требует отдельного depth replay |

## Что взяли и упустили

### Упустили

- `YES 80–81°F`: **missed by logic/selection architecture**.
- Доказанное окно: минимум `14:01–17:50Z`, average $1 ask `5.5–13¢`.
- Контрфакт $1 at14:01 → TP90 at17:55:
  - 18.17428571 shares;
  - entry cost `$1`, fee `$0.04725`;
  - exit avg bid `91¢`, gross `$16.53860`, fee `$0.07442`;
  - **after-cost PnL `+$15.41693`**, ROI около `1472%` на total cost.

Это не actual paper PnL и не official settlement. Это bounded replay на двух
сохранённых исполнимых книгах и заранее существующей TP90 логике.

### Взяли неправильно

- `PRICE_RECHECK_MODAL_NEXT YES78–79°F` в `17:55:29Z`:
  avg entry `0.200254¢`, 499.3667 shares, total cost `$1.04990`.
- Вход сделал внутренний expected settlement PnL `+$222.06693`, потому что
  stale source/surface всё ещё давали P78 `44.68%` после того, как рынок уже
  показал противоположный cross-bucket move.
- Последний доказанный bid давал mark `−$0.57547`; затем bid исчез.

### Остальной шум KLAX

- EARLY_RUN_MATCHED открыл YES84 предыдущим вечером; TP25 временно закрыл
  `+$2.26073`, но HOLD mark позднее `−$0.23182` (max temporary PnL `+$5.49163`).
- HEATING_MOMENTUM / REMAINING_HEAT_BUDGET / STATION_JUMP_LAG покупали YES74;
  эти policy mirrors не независимые идеи и имеют отрицательные marks.

## Почему архитектура выбрала не то

1. Пять entry families не являются полным сканером всех after-cost buckets.
   Каждая выбирает один raw-EV/modal/reached candidate.
2. `EARLY_RUN_MATCHED` уже занял свою station-day lane YES84; последующие
   кандидаты отклонялись `one_entry_per_lane_station_date`.
3. Heat/jump families повторно выбирали reached/lower bucket74, а P80 с
   устойчивым положительным edge не имел отдельного persistent-value lane.
4. Price recheck реагировал на падение собственной modal bucket78, но не
   требовал, чтобы weather evidence предшествовало price move.
5. Не было cross-bucket circuit breaker: одновременный collapse78 и jump80
   должен был остановить contrarian catch, запустить exact-source refresh и
   ждать нового causal state.

Это не повод покупать любой рыночный лидер. Рыночный move должен быть risk
trigger, а не weather proof.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `los-angeles-2026-08-11-source-race-80f-modal-recheck`
- `station_icao`: `KLAX`
- `market_date`: `2026-08-11`
- `weather_regime`: marine-influenced morning heating / late station jump
- `information_trigger`: model-value window, then external exact80 print
- `failure_layer`: signal selection + timing + source arrival
- `failure_mode`: persistent value bucket omitted; stale-modal falling knife after cross-bucket flip
- `opportunity_status`: YES80 missed by logic; YES78 captured adverse paper
- `weather_edge`: partial pending official
- `timing_edge`: early yes / exact-source no
- `execution_edge`: yes for $1
- `evidence_grade`: confirmed market/book/paper behavior; official pending
- `repair_hypothesis`: `CROSS_BUCKET_SOURCE_RACE_GUARD_V1` plus bounded persistent-value top-K lane
- `repair_test_status`: `forward_pending`

Ближайшие случаи:

1. `SEOUL_2026-08-11_SOURCE_LAG_UPPER_BIAS_33C.md`: рынок победившей корзины
   ушёл раньше retained source, после чего система открыла соседнюю adverse
   корзину. В узком cohort `market-ahead-of-retained-source + actual adverse
   paper entry` совпадение **2/2**: Seoul и KLAX.
2. `SAO_PAULO_2026-08-11_PEAK_TRANSITION_18C_PRICE_RECHECK.md`: положительный
   контрпример. Там reached max18 и cooling proof существовали **до** price
   collapse, поэтому recheck был причинным. Здесь рынок перескочил в80 до
   source receipt, и такой же recheck стал falling knife.
3. `BUSAN_2026-08-11_PRICE_ONLY_DISLOCATION_31C.md`: price move также опередил
   retained source, но actual adverse recheck entry отсутствовал.

В comparable forward receiver/reprice cohort из Ankara, São Paulo и KLAX:
**2/3** дали source-aligned capture, **1/3** (KLAX) открыл bucket,
немедленно опровергнутый cross-bucket move. Это ослабляет unconditional
recheck, но поддерживает его при условии `weather evidence precedes move`.

## Проверка прежнего исправления

- Same-generation books, fees, minimum order и causal receipt clocks
  сработали и позволили доказать ошибку без выдумки.
- Price-recheck ремонт `supported` в São Paulo, но **weakened** как
  безусловное правило этим KLAX-контрпримером.
- Правильный safeguard остаётся: не использовать observed-at до receipt и
  не считать market move доказательством погоды.
- Нужен новый risk guard, а не снятие freshness/source/min-order фильтров.

## Следующий честный тест

Paper/shadow `CROSS_BUCKET_SOURCE_RACE_GUARD_V1`:

1. Если текущая bucket падает на ≥25 пунктов, а соседняя верхняя растёт на
   ≥25 пунктов между двумя atomic generations, запретить новый contrarian
   entry в упавшую bucket до post-move source refresh.
2. Немедленно запросить exact same-station high-water и атомарный снимок всех
   корзин; market move остаётся только risk trigger.
3. Параллельно вести bounded top-K persistent-value lane: не более двух
   $1 paper candidates на station-day, только positive after-cost edge,
   min-order, свежая книга и полный overlap/dedup accounting.
4. Forward cohort: минимум 20 независимых station-day с cross-bucket move.
5. Успех: guard уменьшает adverse falling-knife entries без потери
   source-first winners; top-K улучшает official after-cost PnL и результат
   без крупнейшей сделки. Провал: эффект держится только на KLAX/одном winner
   либо растёт капитал/убыток без улучшения denominator.

До forward-серии production thresholds и live поведение не менять.

## Статус

`PROVEN missed executable reversal / PROVEN wrong paper recheck / official outcome pending / repair forward_pending`.
