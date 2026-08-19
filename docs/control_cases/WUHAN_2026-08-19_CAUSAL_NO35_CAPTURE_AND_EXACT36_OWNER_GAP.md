# Ухань / ZHHH — 2026-08-19, переход выше 35°C пойман через NO35, но точная 36°C не стала канонической позицией

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо поймал переход Уханя выше
35°C до окончательной переоценки рынка, а не только увидел 36°C задним числом
на пользовательских скриншотах.

**Вердикт: PROVEN для отдельного research-NO контура.** После оперативного
high-water 36°C контур `causal_candidate` открыл учебный `NO 35°C` в
`06:45:50Z` по средней цене 29¢, 3.4483 контракта, с полной стоимостью
`$1.0355`. В `07:50:55Z`, ещё до устойчивого роста `YES36` к 88–97¢, он
закрыл позицию по средней цене продажи 60¢ и после комиссий зафиксировал
`+$0.992086` учебной прибыли.

Это не общий канонический успех. Экономический владелец station-day уже был
занят почти полностью оценённым `NO32`, поэтому exposure gate пометил `NO35`
как запрещённую замену. Точная `YES36` была видна в стакане и погодном
переходе, но широкая jump-линия не открыла её из-за fixed-$1 minimum-order;
вместо неё она открыла пересекающиеся `YES37` и `YES38`. Weather-first остался
в старой `YES33`, а station lifecycle — в `YES31`.

Официальный итог ещё не опубликован. Поздняя точная история ZHHH показывает
36°C в 16:00 local, а Polymarket отображает 36°C около 99.6%. Однако открытая
WU daily summary на момент разбора всё ещё показывает 35°C. Поэтому
реализованный paper TP доказан, а официальный winner/PnL — нет.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин общего рынка `codex-clipboard-f6cf8252-d318-4043-9e87-a22a47b01d9e.png`, SHA-256 `11e5bc89…cb4` | 36°C отображается99.6%, 37/38 и нижний tail ниже1%; поздний вертикальный рост36 | Наблюдаемо / высокая для интерфейса; не официальный итог и не исполнение |
| Скрин `35°C`, `codex-clipboard-a4f2eee9-3333-43a6-a5a8-c4525dc97ac6.png`, SHA-256 `2c4d4579…ec75` | 35°C долго торговалась примерно40–55%, кратко выросла около70%, затем обнулилась; карточка показывает меньше1% | Наблюдаемо / высокая для интерфейса |
| Server68 `temperature_ladder_books/books_2026-08-19.jsonl` | 134 причинных YES-стакана каждой корзины Уханя, bid/ask, глубина, minimum order и часы движения | Подтверждено / высокая |
| `causal_candidate_state.json` | Реальные учебные вход и выход NO35, комиссии и `+$0.992086` | Подтверждено / высокая |
| `paper_exposure_conflict_gate_v1/latest.json` | Владелец дня NO32; NO35 отклонена для канонического учёта как replacement без lifecycle | Подтверждено / высокая |
| `station_max_jump_forward_cohort_v1/state.json` | YES36 observation-only; одновременно созданы upper YES37 и YES38 | Подтверждено / высокая |
| WU intraday ZHHH | 19 валидных строк; 36°C наблюдается в08:00Z/16:00 local и впервые получена08:25:10Z | Подтверждено, но день открыт / высокая |
| WU open daily summary | текущий максимум35°C, строка не финализирована | Подтверждено как конфликтующий предварительный источник / высокая |
| Official closeout passport | `NO_EVIDENCE`, closeout ещё не due, официальный максимум отсутствует | Подтверждено / высокая |

Скрины сохранены около `10:57:20–10:57:33Z`, то есть 18:57 по Уханю.
Часовой пояс оси Polymarket неизвестен; точные цены ниже взяты из стаканов.

## Что происходило

Расчётная станция: `ZHHH` Wuhan/Tianhe, `Asia/Shanghai`, нативная шкала °C,
правило корзины — ближайший целый градус.

Точная позднее полученная история дня:
`29@08:00 → 31@09:00 → 33@10:00–11:00 → 34@12:00 → 35@13:00–15:00 →
36@16:00 → 35@17:00 → 33@18:00`.

| UTC / Ухань | Что было известно тогда | Рынок | Действие Polymeteo |
|---|---|---|---|
| 00:01 / 08:01 | max28; модельная средняя33.73; AIFS34.50, IFS32.96 | YES36 bid31¢ / ask33¢; $1=3.03 shares, ниже min5 | дешёвая цена сама по себе не создаёт основание для36 |
| 01:27–01:31 / 09:27–09:31 | новый max32, heating continues | terminal36 ask32¢, но $1 не проходит minimum | weather-first открывает exact-next YES33 по4.376¢; station-day позже остаётся занят старой ступенью |
| 02:37–02:43 / 10:37–10:43 | новый max34, прогрев ещё продолжается | YES36 ask38¢, $1=2.63 shares | exact36/+2 только наблюдение; broad открывает YES34, но не36 |
| 05:14–05:21 / 13:14–13:21 | новый max35 в ожидаемом окне пика | YES36 ask35¢, min5 требует около$1.75 до комиссии | YES36 снова observation-only; broad покупает верхнюю YES37 по средней7.273¢ |
| 05:54–05:58 / 13:54–13:58 | оперативный high-water повышается35→36 | YES36 около38–39¢; рынок ещё не признал исход | exact36 опять блокируется fixed-$1 minimum; broad повторяет YES37 и открывает YES38 |
| 06:45–06:50 / 14:45–14:50 | fast/aviation high-water36, current35; official history ещё отсутствует | NO35 вход29¢; YES36 падает до ask23¢, min5 стоит$1.15 до комиссии | research-NO открывает NO35; канонический gate позже блокирует эту замену из-за владельца NO32 |
| 06:55–07:45 / 14:55–15:45 | источник всё ещё конфликтный; current35/max36 | YES36 резко прыгает86¢, возвращается28–67¢; YES35 колеблется36–75¢ | рынок не сразу доверяет36; точная winner-позиция не создаётся |
| 07:50 / 15:50 | fast max36 сохраняется, открытая summary вскоре показывает35 | NO35 исполнимо выходит по bid60¢; YES36 ask67¢ | NO35 закрывается с реализованным paper `+$0.992086` |
| 08:00–08:05 / 16:00–16:05 | точная станция фактически печатает36, но intraday receipt ещё не получен | YES36 ask88→97¢; YES35 ask13¢→0.1¢ | окончательная переоценка начинается раньше exact receipt |
| 08:25 / 16:25 | точная строка36 впервые появляется в Polymeteo | YES36 bid91¢ / ask94¢ | строгая exact-покупка уже экономически поздняя |
| 10:57–11:01 / 18:57–19:01 | exact max36; open daily summary35; official pending | скрин36=99.6%; книга bid99.5¢ / ask99.9¢ | outcome рынка виден, официальный итог ещё не доказан |

## Альтернативные объяснения

1. **Был реальный короткий пик36, который быстрый/авиационный контур увидел
   раньше почасовой истории.** Это лучше всего объясняет NO35 в06:45, позднюю
   точную строку36 и финальный рынок.
2. **Ранний fast high-water36 был 24-часовым или source-semantic загрязнением,
   а независимая настоящая36 появилась только в16:00 local.** Версия остаётся
   возможной: open daily summary ещё показывает35, а ранняя exact history
   держала35. Это не отменяет причинный paper TP, но снижает уверенность в
   строгом settlement-aligned входе06:45.
3. **Финальная вертикаль была только тонким рынком.** Ослабляется устойчивым
   поздним bid99.5¢, ask99.9¢ и глубиной; движение не было одним тиком.

## Три преимущества

| Часть | Оценка | Доказательство | Место отказа |
|---|---|---|---|
| Понимание погоды | частично да | operational high-water36 появился до финального движения; exact history позже подтвердила36 | открытая authority summary оставалась35, ранняя природа36 не полностью разрешена |
| Выбор момента | да для NO35 | вход06:45, выход07:50, окончательная переоценка08:00–08:05 | exact YES36 не стала каноническим выбором |
| Исполнение | да для NO35 | 29¢ вход и60¢ выход с глубиной и комиссиями | YES36 fixed-$1 не проходила min5, adaptive minimum не подключился |
| Согласованность | нет | NO32 owner, закрытая NO35, старые YES31/33 и broad YES37/38 сосуществуют | нет единого replacement lifecycle |

## Сверка контуров стратегий

Проверено 14 известных контуров; полное число возможных исследовательских
поверхностей формально не установлено.

| Контур | Сторона / корзина | Состояние | Класс результата |
|---|---|---|---|
| Causal candidate | NO35 | вход29¢, выход60¢, `+$0.992086` | реализованная учебная прибыль; исключена из канонического учёта из-за конфликта владельца |
| Exposure gate / operator owner | NO32 | открыт по99.6¢; поздняя исполнимая оценка около`+$0.00276` | открытая оценка, не официальный результат |
| Weather-first adaptive | YES33 | вход4.376¢; target достигнут; последняя сохранённая оценка около`−$0.896` | открытая пересекающаяся учебная позиция |
| Station transition lifecycle | YES31 | ранний вход0.789¢ остаётся ACTIVE | старый владелец перехода; результат pending |
| Station-max forward | YES36 | observation-only из-за $1<min5 | точный winner не исполнен |
| Station-max forward | YES37 ×2 и YES38 | учебные входы после35/36 | верхние пересекающиеся позиции; не складывать |
| Causal orchestrator | 36 | погодные эпохи записаны, отдельной opportunity нет | наблюдение без позиции |
| Adaptive minimum / exact-boundary / unified owner / Cycle6 / lag / early inertia / reprice | 36 | ZHHH19 позиция не найдена в проверенных состояниях | ограниченное отсутствие |

Случай имеет **ECONOMIC_CONFLICT**. Реализованный NO35 нельзя складывать с
NO32, YES31/33 или upper YES37/38 как независимые прибыли одного дня.

## Что взяли и упустили

- Переход `max>35`: **взяли, исполнение и учебный выход доказаны** через NO35.
- Точную winner-корзину YES36: **погодно увидели, но канонически не исполнили**.
  До строгого exact receipt источник был предварительным; после receipt цена
  уже была94¢. Поэтому это доказанный paper/shadow gap, но не доказанный
  строгий денежный пропуск.
- Раннюю YES36 по33¢ в08:01 local: **правильно не считаем упущенной** — тогда
  станция имела только28°C, а $1 не проходил minimum.
- Верхние YES37/38: **неправильное накопление broad observer**, закончившееся
  против финального лидера; не канонический PnL.
- NO32: вероятно окажется официально выигрышной при winner36, но заплачено
  почти100¢ и доступная прибыль микроскопическая. Она заняла владельца и не
  позволила перенести риск в более содержательную NO35.

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `wuhan-2026-08-19-causal-no35-captured-exact36-owner-gap`
- `station_icao`: `ZHHH`
- `market_date`: `2026-08-19`
- `claim_under_test`: operational max36 enabled executable NO35 paper capture before final reprice
- `weather_story`: rapid29→35 heating, operational36, volatile market acceptance, exact hourly36, cooling
- `model_path`: old owner NO32; weather-first33; exact36 minimum-blocked; research NO35 captured; broad advanced37/38
- `weather_regime`: humid strong heating / late peak / source-conflicted maximum
- `information_trigger`: operational fast/aviation high-water35→36; exact receipt arrived later
- `failure_layer`: source semantics + minimum execution routing + canonical replacement ownership
- `failure_mode`: profitable step-pass captured outside canonical owner while exact winner remained observation-only and upper duplicates accumulated
- `opportunity_status`: captured and executable through research NO35; exact YES36 canonical gap
- `weather_edge`: partial
- `timing_edge`: yes for NO35
- `execution_edge`: yes for NO35; no admission for exact36
- `evidence_grade`: confirmed paper entry/exit and books; official pending/source conflict
- `repair_hypothesis`: one owner may supersede a low-information position with a post-boundary causally proven stronger position; exact minimum sizing after selection
- `repair_test_status`: single-owner guard supported for dedup but replacement capability weakened
- `producer_coverage`: checked14 producers; total universe unknown
- `economic_conflict`: yes
- `missing_evidence`: finalized WU daily summary and official Polymarket resolution; provenance of early operational36
- `repair_decision`: repair canonical replacement/provenance routing; preserve dedup and source-authority safeguards

Сравнение:

1. [`WUHAN_2026-08-13_REACHED_26C_UPPER_SURFACE_BIAS.md`](WUHAN_2026-08-13_REACHED_26C_UPPER_SURFACE_BIAS.md):
   достигнутая корзина не становилась строгой позицией, а модель смотрела выше.
2. [`WUHAN_2026-08-17_EXECUTABLE_34C_HINDSIGHT_REHEAT_AND_WRONG_UPPER_PAPER.md`](WUHAN_2026-08-17_EXECUTABLE_34C_HINDSIGHT_REHEAT_AND_WRONG_UPPER_PAPER.md):
   winner была исполнима, но причинное основание появилось поздно; upper
   observer снова создавал35/36.
3. [`GUANGZHOU_2026-08-19_CAPTURED_35C_AND_FAST_36C_SOURCE_CONFLICT.md`](GUANGZHOU_2026-08-19_CAPTURED_35C_AND_FAST_36C_SOURCE_CONFLICT.md):
   один владелец также остался в старой корзине, а правильная ступень жила в
   широком контуре. Wuhan отличается тем, что NO35 уже имеет доказанный выход.

В трёх вручную разобранных днях Wuhan (`13,17,19 Aug`) точная будущая winner
не стала канонической strict position в `3/3`, и во всех трёх присутствовала
upper exposure. Причины разные, поэтому это повтор результата, а не одна
доказанная общая поломка.

## Проверка прежнего исправления

- Single-owner gate сработал по назначению: не допустил вторую station-day
  позицию в канонический учёт. Это правильный safeguard.
- Но он подтвердил известный replacement gap: почти бесполезный NO32 нельзя
  было безопасно supersede в более содержательный NO35 или exact36.
- Adaptive minimum существует, но не получил exact36 после погодного выбора;
  broad fixed-$1 слой оставил её observation-only. Эта связка ослаблена.
- Source guard нельзя убирать: ранний high-water36 был предварительным, а open
  authority summary всё ещё35. Успешный outcome не делает источник официальным.

## Следующий честный тест

Отдельная будущая paper/shadow гипотеза, без изменения текущей когорты:

1. Один station-day owner может заменить старую позицию только после нового
   post-boundary causal transition, с явным `SUPERSEDED` старого leg и без
   удвоения капитала.
2. После погодного выбора exact winner применять existing adaptive minimum:
   ровно5 контрактов в пределах cap, но только при чистой source provenance и
   положительном преимуществе после комиссии.
3. Fast/aviation high-water хранить как provisional до timestamped same-date
   settlement-station observation; конфликт не разрешать outcome-графиком.
4. Минимум20 независимых station-days. Метрики: official after-cost PnL,
   результат без крупнейшего winner, winner retention, duplicate exposure,
   valid replacement rate и false provisional-high rate.
5. Stop, если replacement увеличивает общий риск, отменяет правильный dedup,
   либо provisional guard систематически пропускает реальные короткие пики.

## Статус

`PROVEN causal/executable/realized paper NO35 capture / exact YES36 canonical
gap / ECONOMIC_CONFLICT / operational and exact intraday36 versus open daily
summary35 / official pending / single-owner replacement and source provenance
repair needed / live-orders-risk-Telegram unchanged`.
