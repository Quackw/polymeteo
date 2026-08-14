# Пекин / ZBAA — 2026-08-12, пропущенный ранний YES 27°C и ложная очевидность позднего дна

## Что проверяем

**Утверждение:** Polymeteo имел причинный и $1-исполнимый кандидат
`YES 27°C` по `16¢` задолго до показанного на скрине движения к `98.8%`, но
не открыл его. При этом более поздний провал примерно к `10–11¢` нельзя
честно называть очевидной сделкой: на тот момент погодный слой показывал
охлаждение, облачность и дождь, а подтверждение повторного прогрева появилось
только после фактического достижения 27°C.

**Вердикт: PROVEN для пропущенного раннего paper-кандидата и исполнимости;
PROVEN, что позднее дно не было подтверждено моделью; PARTIAL для официального
исхода.** Скрин показывает `27°C 98.8%`, но это цена UI, а не официальный
settlement. Последний atomic passport уже содержит operational max `27°C`,
однако official daily history ещё был открыт и конфликтовал на `26°C`.

Главный архитектурный промах здесь двойной:

1. Правильная 27°C была оценена по `16¢` при raw probability `28.61%`, полном
   $1 fill, min-size и положительном after-cost expectation, но calibration
   gate сделал строку `REJECTED_FINAL`, а не отдельную измеримую paper-позицию.
2. Лаборатория всё же открыла четыре другие группы: `YES29`, два варианта
   `YES28` и поздний `YES26`. Поэтому это не ситуация «строгие фильтры не дали
   торговать вообще»: они отфильтровали правильный кандидат, одновременно
   разрешив соседние ошибочные гипотезы.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-0b72f7d8-f50e-4807-8566-d6bb5d41d18e.png`, SHA256 `7facf14f…` | UI в `08:26:32Z`: 27°C 98.8%, 28°C 1.4%, 29°C и нижний tail ниже 1% | Observed / high для UI |
| `weather_reprice_strategy_lab_v1/state.json`, update `08:21:27Z` | Ранний кандидат 27°C, причины reject и фактические paper-группы 29/28/26 | Corroborated / high |
| `temperature_ladder_books/books_2026-08-12.jsonl` | 103 same-token snapshots YES27, точные bid/ask/depth/min-size и поздний bid98.5¢ | Corroborated / high |
| `aviation_weather_enriched_v1/journal.jsonl` | До 27°C: `COOLING_STARTED`; после print27: `HEATING_CONTINUES` и post-shower recovery | Corroborated / high |
| `atomic_probability_passport/latest.json`, capture `08:25:54Z` | current/max27, same-generation books, official open conflict и late probability surface | Corroborated / high |
| `weather_reprice_selector_v2/state.json`, update `08:24:35Z` | Selector v2 activated only at `06:44Z`; он не может быть credited/blamed for the early miss and correctly rejected late wrong26 | Corroborated / high |

Файловое время скрина: `2026-08-12T11:26:32+03:00`, то есть
`08:26:32Z` / `16:26:32 Asia/Shanghai`. Часовой пояс шкалы графика и точное
время курсора неизвестны.

## Причинная временная линия

| UTC / Beijing | Что было известно | Стакан YES27 | Решение | Класс |
|---|---|---|---|---|
| 11 Aug 23:45 / 12 Aug 07:45 | max25; forecast mean26.232; P27=`28.613765%`; before expected peak; fifth layer формально cooling/unstable | bid/ask `15/16¢`; $1 avg `16¢`, 6.25 shares, fee `$0.042`, ask depth `$11,980.68`, min5 | `PERSISTENT_VALUE_TOP2` сформировал технически допустимый PAPER_ENTRY, но writer записал `REJECTED_FINAL` | causal / confirmed |
| 12 Aug 00:25–00:51 / 08:25–08:51 | Та же модельная сигнатура и P27; max25 | bid/ask примерно `12–16/16–19¢`; $1 fill сохраняется | Повторные 27°C кандидаты снова отклонены: calibration unproven/sample too small и retry expiry | causal / confirmed |
| 03:10 / 11:10 | Рынок начинает устойчиво переоценивать 27°C | около bid/ask `50/52¢` | Дешёвое раннее окно уже почти закрыто | market / confirmed |
| 05:35 / 13:35 | source current25/max26; падение на1°C, облачность, near-saturated boundary layer; `COOLING_STARTED`; raw P27=`4.7077%` | bid/ask `9/10¢`; $1 avg `10.47619¢`, 9.545 shares, ask depth `$5,668` | Книга была исполнима, но модель **не** имела положительного edge; покупать по одному красивому дну было бы hindsight | causal / confirmed |
| 06:00–07:25 / 14:00–15:25 | source возвращается26, но долго остаётся plateau/cooling; P27 позже `45.83%` | ask растёт `19¢ → 34¢ → 61¢ → 92¢` | При 61¢ $1 уже ниже min-size и after-cost edge отрицателен | causal / confirmed |
| 07:30–07:55 / 15:30–15:55 | observation27 приходит; только теперь fifth layer меняется на `HEATING_CONTINUES` и фиксирует recovery after convective shower | bid быстро уходит к `96¢+` | Физическое подтверждение появляется слишком поздно для дешёвого входа | causal / confirmed |
| 08:20–08:26 / 16:20–16:26 | current/max27; official history всё ещё open/conflicting26 | bid/ask `98/99.5¢`; UI 98.8% | Новая покупка не проходит min-size/economics; screenshot не settlement | observed / official partial |

## Что система реально сделала

На один Beijing station-day лаборатория держит 17 policy mirrors, но это лишь
четыре уникальные entry groups, а не 17 независимых сделок:

- `EARLY_RUN_MATCHED YES29`: avg ask `7¢`, 2 mirrors;
- `RUN_CONSENSUS_PERSISTENCE YES28`: avg ask `14.285714¢`, 5 mirrors;
- `PERSISTENT_VALUE_TOP2 YES28`: avg ask `15¢`, 5 mirrors;
- `PRICE_RECHECK_REACHED YES26`: avg ask `8¢`, 5 mirrors.

Правильной paper-позиции `YES27` нет. К последнему снимку все четыре группы
находились на неправильных корзинах относительно показанного графиком 27°C.
Их нельзя складывать как 17 независимых ставок или использовать как official
PnL до settlement.

## Реалистичный контрфакт правильного раннего входа

Если взять сохранённую $1 книгу `16¢` и последний доказанный bid `98.5¢`:

- 6.25 shares;
- entry fee `$0.042`, total cost `$1.042`;
- exit fee на bid98.5¢ `$0.00462`;
- counterfactual after-cost mark `+$5.10963`.

Это **не фактическая прибыль** и не гарантия official settlement. Это bounded
counterfactual по двум сохранённым исполнимым книгам. Поздний вход по avg
`10.47619¢` дал бы около `+$8.35046`, но он не засчитывается как missed model
trade: в этот момент model P27 был лишь `4.71%` и physical layer блокировал
прогрев.

## Почему фильтр промахнулся

1. `run_matched_calibration_not_proven` и `sample_too_small` использовались как
   полный запрет paper entry, хотя lane предназначен для измерения ещё не
   доказанных гипотез. Без позиции мы теряем честный forward outcome именно
   там, где калибровку и нужно накапливать.
2. Та же осторожность не была симметричной: соседние 28/29 были ранее открыты
   другими signal families, а reached26 позднее также получил paper entry.
3. Retry semantics неверно связали старый дешёвый candidate с поздним дорогим
   рынком: к моменту повторной оценки 27°C ask уже был61¢, после чего сигнал
   окончательно умер по cap/min-size/economics.
4. Скрин визуально подчёркивает поздний провал, но historical weather доказывает,
   что это не был честный причинный buy signal. Ремонт не должен превращаться в
   правило «покупать каждый V-shaped dip».

## Альтернативные объяснения

| Объяснение | Поддержка | Против | Ранг |
|---|---|---|---|
| 27°C по16¢ был настоящий недооценённый ранний modal candidate | P28.61%, ask16¢, полный стакан, ещё до peak | calibration ещё не proven; fifth layer осторожный | 1 |
| Поздний 10¢ провал был очевидным post-rain reheat | Цена затем стала98.8%; Beijing уже имел похожий Jul30 кейс | В момент дна temp25 после max26, cloud/rain, cooling, model P4.71%; reheat proof только после27 | 3 |
| Ошибка только в погодной модели | Surface позже сильно менялась | Writer всё равно открыл 29/28/26 и не создал отдельный calibration-forward lane для27 | 2 |
| 27°C ещё может проиграть official settlement | Official day open/conflict26 | operational max27 и рынок98.8 | 4; поэтому official PARTIAL |

## Три преимущества

| Edge | Ранний 27°C | Позднее дно 27°C |
|---|---|---|
| Weather | **model yes / calibration partial**: P28.61%, mean26.232 | **no**: P4.71%, current below max, cooling/rain |
| Timing | **partial**: before expected peak, но fifth layer осторожный | **no** до достижения27; подтверждение запоздало |
| Execution | **yes**: avg16¢, depth, min-size, fees доказаны | **yes технически**: avg10.476¢, но signal edge отсутствовал |

## Связь с прошлыми случаями

Learning fingerprint:

- `case_id`: `beijing-2026-08-12-missed-27c-false-post-rain-hindsight`
- `station_icao`: `ZBAA`
- `market_date`: `2026-08-12`
- `claim_under_test`: early 27°C was executable and missed; late dip was not causally supported
- `weather_regime`: humid cloudy plateau, temporary cooling, eventual late reheat to27
- `information_trigger`: persistent top2 before peak; later price-only V-shape
- `failure_layer`: calibration gating and retry lifecycle
- `failure_mode`: correct calibration-pending candidate discarded instead of measured; wrong adjacent lanes remain open
- `opportunity_status`: missed paper candidate; official pending
- `evidence_grade`: confirmed books/process; official partial
- `repair_hypothesis`: `CALIBRATION_PENDING_FORWARD_LANE_V1`
- `repair_test_status`: `forward_pending`

Ближайшие аналоги:

1. Beijing 30 Jul: после краткого дождевого охлаждения город снова прогрелся и
   верхняя корзина была недооценена. Теперь same-station reviewed post-rain
   reheat pattern повторился 2/2, но текущий кейс показывает, что точное дно
   ещё не было причинно распознаваемо.
2. Shanghai 12 Aug: правильная достигнутая корзина поймана, но соседняя hotter
   линия позже дала adverse entry.
3. Tokyo 12 Aug: правильный ранний modal winner пойман, затем ошибочно открыт
   hotter bucket после reached max/cooling.
4. São Paulo 11 Aug — положительный контроль price recheck: reached bucket и
   cooling были уже доказаны **до** входа, поэтому там сделка причинная.

## Что проверяет прежний ремонт

- Same-token books, min-size, fee, source timestamps и generation binding
  сработали: evidence chain **supported**.
- Selector v2 activated `06:44:03Z`, после раннего 16¢ окна. Он правильно не
  выбрал поздний `YES26`, но его нельзя считать спасителем раннего27 или
  виновником пропуска.
- Run-matched calibration gate сработал технически, но его продуктовая роль
  слишком жёсткая для forward paper laboratory: repair **PARTIAL**.
- Никаких live/risk/orders/Telegram действий этот разбор не меняет.

## Следующий честный тест

Paper-only `CALIBRATION_PENDING_FORWARD_LANE_V1`:

1. Кандидат, который проходит identity, causal time, $1 fill, min-size,
   fees/depth и имеет положительный raw after-cost edge, но не проходит только
   calibration sample/proof, не становится денежным selection.
2. Вместо полного исчезновения он открывает ровно одну отдельную
   `CALIBRATION_PENDING` policy mirror с явным warning и stake `$1 paper`.
3. Не переносить старую цену: если candidate задержан, новый вход требует
   свежую книгу и повторный положительный edge; поздний ask61¢ не наследует
   раннюю16¢ гипотезу.
4. Price-only V-dip без свежего weather/timing improvement остаётся
   observation-only; Beijing 13:35 не должен стать автоматическим входом.
5. Набрать минимум 20 independent station-day, считать official after-cost
   PnL отдельно от production-eligible линий; rollback, если lane добавляет
   шум/нагрузку или не улучшает диагностику.

По одному Beijing formula/live thresholds не меняются.

## Статус

`PROVEN early executable miss / PROVEN late dip lacked causal edge / official pending / selector v2 not credited / repair forward_pending`.
