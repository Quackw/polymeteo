# Циндао / ZSQD — 2026-08-14: TP на 32°C и отдельный shadow-capture переворота в 33°C

## Что проверяем

**Утверждение:** Polymeteo причинно и исполнимо открыл `YES 33°C` после
достижения 32°C и до финальной переоценки рынка.

**Вердикт: PARTIAL.** Отдельная frozen-линия `STATION_MAX_JUMP_FORWARD_V1`
увидела переход `31→32`, выбрала ровно следующий `YES33` и сохранила
paper-fill по 20¢ за 13 секунд до рыночного движения. Но это был
`shadow_only`, `decision_influence=false`: Cycle 4 и основная authority-строгая
reprice-линия позицию 33°C не открыли. Последняя увидела ещё один полностью
исполнимый стакан по 18¢ через десять минут, но правильно отправила кандидата
в quarantine, потому что operational max32 не был подтверждён settlement-
источником. Официальный исход пока не закрыт.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Скрин полного рынка, SHA256 `2699ab77237d6bbc44a182b12a01513c87f9b6c31d9feeca614bbd2e47b56877` | На момент снимка 33°C отображается по100%; перед финальным скачком видны несколько переворотов | Observed / high; точные часы движения не видны |
| Скрин `YES32`, SHA256 `c3f851b5bceffbaa26fd375bb5a356074b21d1e2090c8fcbade8e5c31dc5c446` | 32°C поднимался примерно до85–90%, затем упал в0 после перехода рынка к33°C | Observed / high; graph-only не доказывает fill |
| Метаданные PNG | Снимки сделаны `2026-08-14T14:42:24Z` и `14:42:40Z`, то есть около22:42 Asia/Shanghai | Observed / high |
| Reprice lab entry group `96f79…` | Единственная экономическая позиция YES32: $1 VWAP17.1429¢, 5.8333 shares, minimum5 выполнен, total cost `$1.04143` | Corroborated / high |
| Reprice split receipts | 50% закрыто по26.6857¢ в01:15:53Z; ещё25% по37¢ в01:50:57Z; 25% осталось runner | Corroborated / high |
| Station max jump receipt `d1c88b…` | Max32 observed04:00:05Z, trigger04:09:56Z, quote04:10:09Z; YES33 bid/ask15/20¢, $1 fill=5 shares, fee4¢ | Corroborated / high |
| Phase-terminal receipt `28893e…` | Та же причинная генерация дала P33=44.1322%, `HEATING_CONTINUES`, expected paper PnL `$1.16661`; это альтернативная роль, не второй риск | Corroborated / high |
| Main reprice evaluation04:20:48Z | YES33 bid/ask11/18¢, $1=5.5556 shares; отклонён из-за missing/stale settlement authority и запрещённого positive entry при `NO_EVIDENCE` | Corroborated / high |
| Later books/source | Около07:05Z YES33 уже 96/97¢; operational max33 first seen после observation07:10:06Z | Corroborated / high |
| Official closeout14:37:26Z | `station_day_registered_closeout_not_due`, official max отсутствует | Corroborated / high |

## Что происходило

Станция `ZSQD`, Asia/Shanghai, native unit °C, правило корзин — nearest integer.

| UTC / Циндао | Погода и рынок | Что сделала система |
|---|---|---|
| Aug13 19:40:55Z / Aug14 03:40:55 | Authorized max26; YES32 bid/ask16/17¢, $1 VWAP17.1429¢ | Основная reprice-линия открыла одну paper-позицию YES32 |
| 01:15:53Z / 09:15:53 | YES32 bid позволяет TP25 | Split-policy продала50%; HOLD и SPLIT не складываются |
| 01:50:57Z / 09:50:57 | YES32 bid37¢ | Split-policy продала ещё25%, оставив25% runner |
| 04:00:05Z / 12:00:05 | Быстрый operational source фиксирует max32 | Нельзя считать его settlement-authorized задним числом |
| **04:10:09Z / 12:10:09** | YES33 bid/ask15/20¢; ровно5 shares за `$1`; heating continues | **Frozen station-jump shadow записал причинный paper-fill YES33** |
| 04:20:48Z / 12:20:48 | YES33 всё ещё исполним по18¢, 5.5556 shares | Основная reprice-линия увидела кандидат, но quarantined его из-за settlement authority `NO_EVIDENCE` |
| после05:10Z / 13:10 | Ask выше20¢ и/или $1 уже даёт меньше5 shares | Дешёвое исполнимое окно закончилось |
| около07:05Z / 15:05 | YES33 уже около97¢ | Полезный вход почти исчез |
| 07:10:06Z / 15:10:06 | Operational source печатает max33 | Это уже после переоценки; settlement authority всё ещё не подтверждена |
| 14:42Z / 22:42 | Скрины: 33°C=100%, 32°C=0 | Displayed leader, не official settlement |

## Почему на графике появилась «палка снизу»

Рынок сначала переоценил достигнутые 32°C: поэтому 32°C поднялся почти к90%.
Затем продолжившийся нагрев сделал 33°C новым вероятным максимумом. Риск 32°C
почти мгновенно стал проигрышным, его цена упала к нулю, а 33°C вырос из
нижней части графика к100%. Это и есть видимый переворот между соседними
градусами. Он был реальным рыночным движением, но точные часы отдельных
изломов со скрина не извлекаются; причинные часы выше взяты из сохранённых
стаканов и источников.

## Почему взяли 32°C, а 33°C — только в shadow

- 32°C был ранней probabilistic/value позицией основной лаборатории. Вход
  произошёл до activation boundary Cycle 4, поэтому это legacy evidence, а не
  прибыль четвёртого цикла. Его transient-переоценка была успешно
  монетизирована TP25/TP90 partial exits.
- После operational max32 jump-линия выполнила именно механику
  `следующий градус`: выбрала33°C и зафиксировала paper-fill по20¢.
- Эта jump-линия намеренно наблюдательная: она не влияет на Cycle 4 и не имеет
  права подменять settlement authority быстрым источником.
- Основная линия потребовала settlement-authorized max. Подтверждения не было,
  поэтому её отказ по18¢ был безопасно правильным по действующему контракту,
  даже хотя результат рынка затем оказался выгодным для33°C.
- Новая `PRE_REACHED_NEXT_DEGREE_FLIP` активирована только после этого события,
  поэтому данный кейс не является её тестом и не может быть записан ей в плюс.

## Три преимущества

| Edge | Статус | Почему |
|---|---|---|
| Weather | partial/corroborated | Operational max32 + `HEATING_CONTINUES` + P33 44.13% были доступны; settlement max32 не подтверждён |
| Timing | yes в shadow | Котировка20¢ сохранена примерно за2ч55м до рынка около97¢ |
| Execution | yes в shadow | Best ask20¢, $1 VWAP20¢, 5 shares=min5, depth и fee сохранены |

Для основной authority-строгой стратегии weather permission остаётся
`NO_EVIDENCE`, поэтому её no-entry нельзя назвать модельной слепотой.

## Что взяли и что упустили

- Реальных ордеров не было.
- YES32 — одна legacy экономическая позиция, открытая до Cycle 4. HOLD/SPLIT и
  TP-строки являются альтернативными выходами и не складываются.
- Realized paper TP: в SPLIT продано75% позиции двумя ступенями; официального
  settlement PnL ещё нет, оставшиеся25% нельзя смешивать с realized proceeds.
- YES33 — одна причинная shadow-возможность с двумя альтернативными ролями
  (`higher_step_1_yes` и `phase_terminal_yes`), а не две сделки.
- Cycle 4 YES33 не открыл. Поэтому прибыль jump-shadow нельзя приписывать
  основной когорте.
- Official settlement: pending. Displayed33=100% — только состояние рынка.

## Альтернативные объяснения

1. **Настоящее продолжение нагрева 32→33.** Сильнее всего поддерживается
   последовательностью operational observations и совпадением с market move.
2. **Рынок опередил наш источник или реагировал на другой быстрый источник.**
   Вероятно: цена приблизилась к97¢ раньше, чем наш collector впервые увидел33.
3. **Settlement-source lag/conflict.** Доказан как причина quarantine основной
   линии, но пока не доказывает официальный33°C.
4. **Тонкий стакан/артефакт графика.** Не объясняет сохранённый полный $1 fill
   по20/18¢, но может объяснять отдельные резкие изломы линии.

## Связь с прошлыми случаями

- `QINGDAO_2026-08-12_MISSED_32C_STALE_TIMING_CHEAP_33C`: тогда система не
  взяла32 и поздно купила верхний33; 14 августа механизм иной — 32 взят и TP
  сохранён, а следующий33 причинно замечен shadow-линией.
- `SINGAPORE_2026-08-14_32C_REPRICE_BEFORE_33C_FINAL_FLIP`: тот же рисунок
  transient32 → final+1, но ранний33 там не прошёл minimum order.
- `GUANGZHOU_2026-08-14_33C_FALSE_LEADER_34C_AUTHORITY_LAG`: ближайший строгий
  аналог дешёвого исполнимого next-degree winner, заблокированного из-за
  отсутствия settlement-authority. В этой узкой паре это повторилось `2/2`.

Learning fingerprint:

- `case_id`: `qingdao-2026-08-14-captured-32c-tp-shadow-33c-flip`
- `station_icao`: `ZSQD`
- `market_date`: `2026-08-14`
- `weather_regime`: rapid continued heating through expected peak window
- `information_trigger`: operational max32 jump
- `failure_layer`: authority availability, not next-degree detection
- `failure_mode`: main strategy quarantined executable next degree while isolated shadow captured it
- `opportunity_status`: seen and executable in shadow; correctly filtered in authority-strict line
- `weather_edge`: partial
- `timing_edge`: yes_shadow
- `execution_edge`: yes_shadow
- `evidence_grade`: causal paper/book proof; official pending
- `repair_hypothesis`: keep authority gate; score isolated fast-source next-degree shadow forward-only
- `repair_test_status`: station-jump shadow supported; pre-reached-next-degree not_tested_pre_activation

## Проверка прежнего исправления

- TP25/50/runner архитектура сработала: часть крупного движения32 сохранена до
  финального переворота.
- Station jump observer сработал: exact next-degree33, causal clock, depth,
  minimum order и fee сохранены.
- Settlement-authority safeguard сработал fail-closed и не должен ослабляться
  по одному выигрышному fast-source случаю.
- `PRE_REACHED_NEXT_DEGREE_FLIP` не тестировался: activation boundary позже
  события. Это `not_tested`, а не успех и не провал.

## Следующий честный тест

Оставить формулы и текущую когорту frozen. В отдельной forward-only линии
сравнивать:

1. settlement-authorized exact-next вход;
2. operational-fast exact-next shadow с явным quarantine-флагом;
3. market и limit execution отдельно;
4. TP25/50/90 и runner как альтернативные политики.

Решение принимать после официальных закрытий и достаточного числа независимых
station-days, показывая результат после fees, без крупнейшего winner,
winner-concentration и unmarkable positions. Любой settlement identity conflict
остаётся stop-condition для основной стратегии.

## Статус

`PARTIAL: YES32 transient move captured with paper TP; YES33 causal executable
shadow capture proven; Cycle4/main YES33 absent by authority quarantine; official
settlement pending; no live/orders/risk/Telegram or formula change`.
