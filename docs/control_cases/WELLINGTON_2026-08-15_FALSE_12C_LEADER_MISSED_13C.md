# Веллингтон / NZWN — 15 августа 2026: ложный лидер 12°C и пропущенный YES 13°C

## Что проверяем

**Claim under test:** до финальной переоценки `YES 13°C` существовал причинный,
минимально исполнимый paper-вход, и действующая система могла выбрать именно
следующий градус после settlement-authorized максимума 12°C.

**Вердикт: PROVEN для существования исполнимого входа; CONTRADICTED для его
фактического захвата системой; PARTIAL для причины блокировки; NO_EVIDENCE для
официального результата.** Система сохранила полноценный receipt `YES 13°C` по
ask `8¢`, но не открыла позицию. Источник settlement показывал максимум 12°C,
быстрый operational-контур — 11°C; общий source-authority verdict стал `BROKEN`
и заблокировал paper entry. Cycle 5 активирован уже после движения и этот случай
его честно не тестирует.

## Доказательства

| Источник | Что доказывает | Статус |
|---|---|---|
| Скрин полного рынка | 13°C отображается 99.9%; перед финалом была серия резких переоценок | observed / medium |
| Скрин `YES 12°C` | поздний рост примерно до 60–65% и обвал к 0% | observed / medium |
| Timestamped books server68 | цены, спред, глубина, minimum order и длинное окно `YES 13°C <=20¢` | PROVEN |
| Atomic passport + architecture shadow | P13, settlement max12, operational max11, source conflict и сохранённый положительный receipt | PROVEN |
| Strategy-lab state | фактически открыты YES14 и YES15; позиции YES13 нет | PROVEN |
| Official closeout | `official_daily_max=null`, closeout ещё не due | NO_EVIDENCE |

SHA-256 скринов:

- full market: `8b713a711eeaf5d18ef25ef654c82e577fe28b565956739283878a48ac63c890`;
- YES12: `47e67697af2f5f605511f694d236f9b2822fd5d4acd6c8c1e095cbb26b7421a2`.

## Хронология

В августе Wellington использует `Pacific/Auckland = UTC+12`.

| UTC / Wellington | Погода и причинное знание | Рынок / решение |
|---|---|---|
| 14 Aug 13:35:56 / 15 Aug 01:35:56 | WU settlement max12 PROVEN | первый чистый минимум-совместимый YES13: bid/ask 11/14¢, 7.1429 shares на $1 |
| 14 Aug 15:30:52 / 15 Aug 03:30:52 | settlement max12; operational max11; P13=13.865857% | минимум окна: bid/ask 5/8¢, 12.5 shares, fee $0.046, total $1.046, expected official hold PnL +$0.687232; entry заблокирован source conflict и timing verdict |
| 14 Aug 23:05:44 / 15 Aug 11:05:44 | верхняя surface всё ещё доминирует | Cycle 4 покупает YES15 по14¢ |
| 14 Aug 23:25:41 / 15 Aug 11:25:41 | тот же station-day | Cycle 4 покупает YES14 по19¢ |
| 15 Aug 00:00:51 / 12:00:51 | settlement high-water12 | YES12 временно лидирует: bid36.7¢ / ask50¢; YES13 bid31¢ / ask34¢ |
| 15 Aug 00:05:38 / 12:05:38 | max12 всё ещё доказан | последний чистый YES13 <=20¢: bid15¢ / ask19¢, 5.2632 shares на $1 |
| 15 Aug 01:00:39 / 13:00:39 | WU observation13 имеет observed time 01:00Z, но receipt ещё не получен | YES13 уже bid84¢ / ask88¢; YES12 bid0.2¢ / ask1¢ — ложный лидер развёрнут |
| 15 Aug 01:25:37 / 13:25:37 | fast source впервые показывает max13 | рынок уже переоценён |
| 15 Aug 02:15:06 / 14:15:06 | settlement-authorized receipt max13 впервые получен | поздно для дешёвого входа |
| 15 Aug 08:58 / 20:58 | пользовательские скрины | 13°C displayed99.9%, 12°C <1%; это не official settlement |

Окно `YES13 <=20¢` длилось примерно 10 часов 30 минут. Это не одиночная
палка графика и не hindsight-only возможность.

## Что увидела и что сделала система

- Сбор данных **увидел** правильную корзину 13°C, её causal book и положительный
  after-cost receipt.
- Действующая торговая paper-линия **не взяла** 13°C.
- Cycle 4 вместо неё открыл две отдельные token-позиции: YES15 и YES14. Это два
  вложения одного station-day, а TP/HOLD-политики внутри каждого токена не
  складываются как независимая прибыль.
- Блокировка была не из-за отсутствия цены или ликвидности. Она пришла от
  `settlement_operational_source_conflict`, `source_authority_not_green:BROKEN`
  и отсутствия доказанного heating verdict.
- Cycle 5 был активирован после основного переворота, поэтому его статус на
  этом случае — `not_fairly_testable`, а не failure.

## Три преимущества

| Edge | Вердикт | Почему |
|---|---|---|
| Weather | **PARTIAL / bounded** | settlement max12 делал 13 ровно следующим градусом; P13=13.87% превышал ask8¢, но surface сильнее предпочитала 14/15 |
| Timing | **PROVEN для наблюдения, missed для action** | причинное окно существовало более десяти часов, receipt был сохранён до движения |
| Execution | **PROVEN paper counterfactual** | bid/ask5/8¢, 12.5 shares на $1, min5 пройден, spread3¢, fee сохранена; реальных orders не было |

## Связь с прошлыми случаями

На Wellington 14 августа достигнутые 13°C были куплены по9¢ и сопровождались
TP25/50/90. На следующий день снова победителем графика стал 13°C, но surface
предпочла более горячие 14/15 и система выбрала их. В двух соседних Wellington
днях upper bias присутствовал оба раза, а правильная exact корзина была
фактически захвачена только в одном из двух. Это повторяет класс
`reached/next bucket under-selected while upper tail dominates`, уже отмеченный
в Helsinki, Cape Town, Manila и других control cases.

## Learning fingerprint

- `case_id`: `wellington-2026-08-15-false-12c-leader-missed-13c`
- `station_icao`: `NZWN`
- `weather_regime`: maritime morning build with adjacent false leader
- `information_trigger`: settlement max12 plus executable exact-next YES13
- `failure_layer`: source-authority gating plus basket selection
- `failure_mode`: lower operational high overruled an authoritative higher settlement high; upper surface then received actual entries
- `opportunity_status`: missed by logic; executable
- `weather_edge`: partial, bounded
- `timing_edge`: yes for collection, missed for action
- `execution_edge`: yes, paper counterfactual
- `repair_hypothesis`: distinguish a harmless lower fast indicator from a genuine settlement conflict; keep quarantine for identity, unit, date and higher-fast-source conflicts
- `repair_test_status`: Cycle 5 not fairly testable because activation followed the move

## Следующий честный тест

Не переписывать текущую когорту. В отдельной forward-only линии проверять:

1. settlement-authorized max остаётся единственным выборщиком текущей корзины;
2. fast max ниже settlement high-water отмечается как lag/diagnostic, а не
   автоматически как противоречие, если station/date/unit/generation совпадают;
3. exact-next receipt должен иметь causal book, min order, fees и положительный
   after-cost edge;
4. heating signal остаётся отдельным обязательным доказательством для входа;
5. результат считать только по official settlement, отдельно от TP и open mark.

Live, orders, risk и Telegram не менялись.
