# Веллингтон / NZWN — 14 августа 2026: достигнутые 13°C куплены до переоценки

## Что проверяем

**Claim under test:** Polymeteo реалистично и исполнимо купил `YES 13°C` до
позднего перехода рынка к 100%, когда settlement-authority уже подтверждал
достигнутые 13°C.

**Вердикт: PROVEN для paper-входа и исполнимого движения; PARTIAL для
денежного результата.** Лаборатория открыла один экономический entry group
`PRICE_RECHECK_REACHED` по средней ask `9¢`, сохранила exact bid/ask, глубину,
minimum order, fees и GREEN-receipt от WU settlement station. TP25/50/90 имеют
исполненные paper receipts, а HOLD получил исполнимый bid `99.9¢`. Однако
официальный settlement ещё `null`, а вход сделан до Cycle-4 boundary и должен
оставаться `cycle3_legacy`.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Открытая пользователем страница Polymarket | `13°C` отображается как 100%; Max-график показывает глубокий провал и поздний вертикальный рост | Observed / medium: точного cursor-time нет, 100% не равно settlement |
| Правила рынка на странице | Settlement: WU `Daily Observations`, NZWN, целые °C; результат ждёт первый datapoint следующей даты | Observed / high |
| `weather_reprice_strategy_lab_v1/state.json` на server68 | Paper entry `YES13` по ask9¢, 11.111 shares, fee и GREEN source receipt | Corroborated primary / high |
| `actions.jsonl` и market observations | Фактические paper OPEN/TP receipts и последовательные исполнимые bids до99.9¢ | Corroborated primary / high |
| `cycle_boundaries/cycle4.json` | Entry `12:50:55Z` предшествует boundary `22:01:58Z` | Corroborated primary / high |
| Текущее состояние позиции | `official_settlement=null`; market mark не подменяет официальный исход | Corroborated primary / high |

## Что происходило

В августе Wellington использует `Pacific/Auckland = UTC+12`.

| UTC / Wellington | Что было известно | Рынок и действие системы |
|---|---|---|
| 13 Aug 12:50:55 / 14 Aug 00:50:55 | WU settlement station: authorized=operational=13°C, GREEN; вероятность линии13 только12.61% | bid/ask6/9¢, spread3¢; `$1` полностью исполним, 11.111 shares, min5 пройден; открыт один paper entry group |
| 13 Aug 23:40:50 / 14 Aug 11:40:50 | Достигнутые13°C сохраняются | TP25: полный альтернативный exit по avg bid14.26291¢, after-cost `+$0.47133`; split продаёт50% по14.3¢ |
| 13 Aug 23:45:52 / 14 Aug 11:45:52 | Рынок начал подтверждать13°C | TP50 и TP90 пересечены между пятиминутными captures и закрыты по avg bid18.72657¢, each `+$0.95068`; split продаёт ещё25% по18.9¢ |
| 14 Aug 00:10–01:15 / 12:10–13:15 | Новый градус не подтверждён | доказанный bid13 растёт20¢ →76¢ с промежуточной волатильностью |
| 14 Aug 02:15 / 14:15 | 13°C остаётся рабочим high-water | bid95.4¢ |
| 14 Aug 04:10–09:40 / 16:10–21:40 | рынок почти полностью принял13°C | bid99.8–99.9¢; HOLD executable mark `+$10.05395` на paper `$1` entry |
| После 09:40Z | Следующий локальный день ещё не дал обязательный settlement datapoint | Polymarket показывает100%, но official settlement в лаборатории остаётся pending |

Точный момент каждого изгиба на UI-графике не восстанавливается без cursor.
Хронология цены выше основана только на timestamped server books.

## Альтернативные объяснения

1. **Рынок догнал уже достигнутые13°C** — основная версия. Её поддерживают
   GREEN WU receipt на входе и последующий устойчивый bid к99.9¢.
2. **Тонкий стакан или одиночная сделка создали часть графического скачка** —
   возможно для отдельных колебаний, но не объясняет последовательные
   пятиминутные исполнимые bids20→76→95→99.9¢.
3. **Поздняя ревизия WU может изменить официальный максимум** — пока не
   исключено контрактом; поэтому settlement и прибыль остаются PARTIAL.

## Три преимущества

| Edge | Есть? | Доказательство | Остаточный разрыв |
|---|---|---|---|
| Weather | **yes, bounded** | точный достигнутый max13 был авторизован settlement station | неизвестно, останется ли13 финальным до official closeout |
| Timing | **yes** | paper entry примерно за11 часов до первых TP и более чем за13 часов до bid95¢ | этот winner относится к старой когорте |
| Execution | **yes** | bid/ask, spread, 11.111 shares, min5, fee; `$10` fill тоже полностью исполним по10.2326¢ | реальных orders не было; paper-only |

## Что взяли и упустили

- Система **увидела и взяла** правильную достигнутую корзину13°C.
- Это не hindsight-only график: entry receipt существовал до движения.
- TP25 полностью закрыл альтернативную линию с `+$0.47133`.
- TP50 и TP90 из-за пятиминутной дискретности получили один receipt и каждый
  закрыл альтернативную линию с `+$0.95068`.
- Split-линия вернула net `$1.26411` при initial total cost `$1.04550` и
  сохранила25% shares. Это уже положительный cash surplus, но позиция ещё
  открыта и не является official settlement PnL.
- HOLD не реализован: `+$10.05395` — только свежий исполнимый mark.
- Все пять exit policies относятся к одному token risk и **не складываются**.

## Связь с прошлыми случаями

Механизм совпадает с классом `reached bucket undervalued while the probability
surface still favors upper continuation`.

- **Helsinki 2026-08-11:** YES18 по18.1¢ был исполним, но система его не взяла;
  `PRICE_RECHECK_REACHED` тогда ещё не мог помочь. Wellington показывает
  желаемое forward-поведение старой repair-линии.
- **Cape Town 2026-08-12:** receiver23 был доказан и исполним, но остался
  observation-only. Wellington пошёл дальше и создал paper lifecycle.
- **Wellington 2026-07-25:** прежний скрин оставался prospective/pending.
  Новый случай впервые даёт NZWN exact books, source receipt и paper action.

В узком comparable cohort `Helsinki18 / CapeTown23 / Wellington13` желаемый
reached-bucket механизм сформировал actual paper position в **1/3** случаев.
Это поддержка ремонта, но не доказательство общей прибыльности.

## Learning fingerprint

- `case_id`: `wellington-2026-08-14-reached-13c-paper-capture`
- `station_icao`: `NZWN`
- `weather_regime`: maritime overnight high-water followed by daytime plateau
- `information_trigger`: exact WU settlement-authorized max13
- `failure_layer`: none for capture; cohort attribution and official closeout pending
- `failure_mode`: no capture failure; current source-authority receipt later becomes missing while market remains open
- `opportunity_status`: captured and executable
- `weather_edge`: yes, bounded to reached max
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed paper execution; official result pending
- `repair_hypothesis`: keep exact reached-bucket receiver as a separate frozen line
- `repair_test_status`: supported on one pre-Cycle-4 case

## Проверка прежнего исправления

`PRICE_RECHECK_REACHED` сработал именно так, как требовалось: не купил upper
tail, а переоценил уже достигнутую exact корзину после GREEN settlement
receipt. Это **supported**, а не `fixed`: случай предшествует Cycle 4 и один
winner не доказывает устойчивость.

Новый симптом — поздний source-authority receipt стал `NO_EVIDENCE` при
operational13. Это не отменяет неизменяемый GREEN entry receipt и не должно
задним числом переписывать позицию, но требует наблюдения за свежестью receipt
в новых кандидатах.

## Следующий честный тест

1. Формулу текущего Cycle 4 не менять.
2. В отдельной frozen reached-vs-next линии считать только post-boundary
   entries с exact station/date/unit/token/generation, GREEN settlement
   authority, min-order book и fees.
3. На каждом случае сравнивать reached YES, next-degree YES и disciplined
   no-trade без объединения рисков.
4. Acceptance: минимум20 независимых official station-days / 3 даты,
   положительный after-cost HOLD без крупнейшего winner, полное раскрытие
   missing marks и winner concentration.
5. Stop: source reversals, отрицательный net official PnL или исчезновение
   преимущества после token/station-day deduplication.

## Статус

`confirmed` для capture, source identity, paper entry, minimum-order execution
и TP receipts; `partial` для прибыли из-за pending official settlement и
pre-Cycle-4 attribution.

Live, orders, risk и Telegram не менялись.
