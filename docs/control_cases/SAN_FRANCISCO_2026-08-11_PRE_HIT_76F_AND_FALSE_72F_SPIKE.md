# Сан-Франциско / KSFO — 2026-08-11, ранний YES 76–77°F и ложный всплеск 72–73°F

## Что проверяем

**Claim under test:** Polymeteo мог причинно и исполнимо купить победивший
`YES 76–77°F` до финального вертикального движения рынка.

**Вердикт: PARTIAL.** Исполнимость и результат доказаны: в 14:26 local
`YES 76–77°F` имел `$1` VWAP `12.9¢`, minimum order был выполнен, а
официальный максимум KSFO позднее составил `76°F`. Но причинное разрешение
входа тогда не было доказано: три независимые формулы увидели один и тот же
token, однако контроль пометил отсутствующую run-matched калибровку,
неподтверждённую probability surface и source integrity. Поэтому это настоящий
прибыльный counterfactual, но ещё не доказанная повторяемая стратегия.

Отдельный `YES 72–73°F` действительно поднимался до примерно `91¢`, а затем
рассчитался в ноль. Это полезный ложный лидер: график показывал сильное
движение, но официальная температура ушла на две двухградусные ступени выше.

## Доказательства

| Источник | Что доказывает | Класс / уверенность |
|---|---|---|
| Screenshot SHA256 `f20ffd5f...e2ec6f1` | победитель `76–77°F` завершил рынок на 100% после позднего вертикального движения | Screenshot / medium; точный cursor и timezone отсутствуют |
| Screenshot SHA256 `d5a0046d...836f52` | `YES 72–73°F` торговался примерно 20–35%, поздно всплеснул к 85–90% и упал в 0 | Screenshot / medium |
| `official_weather_closeouts/latest.json` | exact station KSFO, official daily max `76°F`, station/date/unit aligned | Official retained closeout / high |
| `polymarket_day_ladder_replay_2026-08-11.json` | YES76 first ask `2¢`, peak/latest `99.9¢`; YES72 first `27¢`, peak `91¢`, latest `0.1¢`; по 426 наблюдений, fill-proven | Executable sampled series / high |
| `missed_opportunity_shadow_v1/latest.json` | в `21:26:24Z` три формулы независимо выдали тот же YES76 по `$1` VWAP `12.9¢`, 7.752 shares, fee `4.355¢` | Frozen paper counterfactual / high |
| `operator_paper_portfolio_v1/latest.json` | фактический paper-вход был не YES76, а `NO 70–71°F` по `57¢`; official win `+$0.73288596` | Paper accounting / high |

Официальная retained history впервые содержит `76°F` в `21:56Z` (14:56
San Francisco), на 30 минут позже counterfactual-кандидата. Следовательно,
кандидат был **pre-hit**, а не покупкой уже известного результата.

## Хронология

| UTC / KSFO local | Что было известно | Рынок | Действие Polymeteo | Оценка |
|---|---|---|---|---|
| 17:56 / 10:56 | точный итог ещё неизвестен | NO 70–71°F ask около57¢ | открыт `PRE_HIT_NEXT_BUCKET_NO` | Реальный paper-вход; позднее выиграл `+$0.7329` |
| 21:26 / 14:26 | 76°F ещё не присутствует в сохранённой official history | YES 76–77°F `$1` VWAP 12.9¢, 7.752 shares, min5 выполнен | `OVERSHOOT_ROTATION`, `PRE_HIT_NEXT_YES` и `REHEAT_REVERSAL_YES` нашли один token, но не открыли позицию | Execution PROVEN; causal calibration/source proof NO_EVIDENCE |
| 21:56 / 14:56 | первая сохранённая official-hourly строка 76°F | правильная корзина начинает превращаться в лидера | новой зафиксированной YES76 позиции нет | Miss подтверждён по outcome, не по причинной стратегии |
| позднее | official max остаётся 76°F | YES76 →99.9%; YES72 после всплеска →0.1% | NO70 закрывается в плюс; YES76 exposure отсутствует | Итог PROVEN |
| 12 Aug 07:07Z | collector впервые сохраняет финальный daily closeout | рынок ended | official max frozen | Не использовать это позднее знание для входа |

## Почему 72–73°F поднимался почти до 90%

Точно доказать причину по двум скринам нельзя: у графика нет cursor time, а
точный стакан на вершине всплеска пока не привязан к погодному receipt. Но это
не выглядит одиночной нарисованной точкой: replay хранит peak ask `91¢` и
длинную исполнимую серию.

Наиболее вероятная реконструкция — временный cooler-max consensus до позднего
роста KSFO. Затем новое температурное подтверждение перенесло массу сразу в
`76–77°F`. Важный вывод: покупать графический всплеск 72 нельзя было — он был
не погодным edge, а временным рыночным убеждением и закончился полным
проигрышем.

## Три преимущества

| Edge | Есть? | Доказательство | Где сломалось |
|---|---|---|---|
| Weather | **partial** | система до hit сформировала три YES76-кандидата | source integrity и probability calibration не были PROVEN |
| Timing | **yes** | кандидат возник за 30 минут до первого retained 76°F | не был превращён в отдельный forward-paper entry |
| Execution | **yes** | `$1` VWAP 12.9¢, 7.752 shares > min5, fee сохранена | формула оставила opportunity counterfactual-only |

## Что взяли и что упустили

- **Фактически взяли:** NO 70–71°F по `57¢`, official paper PnL
  `+$0.73288596`.
- **Правильно не взяли:** YES 72–73°F на позднем всплеске — он рассчитался в
  ноль.
- **Потенциально упустили:** YES 76–77°F по `12.9¢`. При `$1` principal и
  сохранённых 7.75194 shares hypothetical official hold PnL после entry costs
  составил `+$6.70839`.
- **Не складывать три стратегии:** все три записи 21:26 — один и тот же token,
  цена и exposure, а не три независимые сделки.
- **Не считать first ask 2¢ прибылью:** replay не доказывает, что в тот ранний
  момент у модели был причинный сигнал.

## Альтернативные объяснения

| Объяснение | За | Против | Ранг |
|---|---|---|---|
| Реальный pre-hit forecast edge на 76°F | три формулы независимо выбрали YES76; fill и outcome доказаны | все три разделяют одну data surface; calibration/source proof отсутствовали | 1 |
| Случайное совпадение дешёвой tail с итогом | точный hit появился лишь через30 минут | выбор повторился в трёх формулах, но это не независимые источники | 2 |
| Поздний 72°F spike был торговым сигналом | spike достигал ~91¢ | official loss и погодный сдвиг вверх полностью его опровергли | 3 |
| Подмена станции или °C/°F | нет подтверждения | closeout exact KSFO, market/weather both native F | исключено |

## Learning fingerprint

- `case_id`: `san-francisco-2026-08-11-pre-hit-76f-false-72f-spike`
- `station_icao`: `KSFO`
- `weather_regime`: late dry heating / two-degree Fahrenheit ranges / pre-hit upper receiver
- `information_trigger`: pre-hit model/reheat agreement on YES76 before first retained 76°F
- `failure_layer`: causal calibration and source-integrity authorization
- `failure_mode`: executable correct token quarantined while three duplicate strategy observations were not deduplicated into one forward exposure
- `opportunity_status`: profitable counterfactual without causal proof
- `weather_edge`: partial
- `timing_edge`: yes
- `execution_edge`: yes
- `evidence_grade`: confirmed for books/outcome/accounting; partial for causal selection quality
- `repair_hypothesis`: deduplicated pre-hit central-bucket forward cohort, gated by fresh exact station, run-matched calibration and price recheck
- `repair_test_status`: `forward_pending`

Сходство с последними central-bucket случаями: Beijing27, Shenzhen36 и KSFO76
все показывают дешёвую будущую центральную корзину до финального lock. Но
механизмы различаются: Shenzhen была фактически взята, Beijing и KSFO были
заблокированы разными evidence gates. Это уже повторяющаяся зона исследования,
но ещё не доказанная одна формула.

## Следующий честный тест

1. Создать только paper/shadow cohort `PRE_HIT_CENTRAL_RECEIVER_V1`.
2. Дедуплицировать одинаковые station/date/token: максимум одна `$1` позиция,
   даже если её одновременно нашли несколько стратегий.
3. Требовать fresh exact station receipt, station/date/unit identity, current
   run-matched probability, min-order, spread/depth/fee и after-cost edge.
4. Не разрешать вход только из-за графического spike и не использовать
   official closeout до решения.
5. Сравнить HOLD, TP25/50/90/95 на одном и том же entry receipt.
6. Минимум 20 независимых station-days; публиковать after-cost PnL, результат
   без крупнейшего winner, drawdown и долю результата от одного случая.

До forward-проверки формулу строгого контура не ослаблять. Live/orders/risk и
Telegram не менялись.
