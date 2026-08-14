# Гуанчжоу / ZGGG — 2026-08-13, ранний YES35 и противоположный NO35

## Что проверяем

**Утверждение:** Polymeteo мог причинно выбрать 35°C до вертикального движения,
а не только узнать победившую корзину по позднему графику.

**Вердикт: PROVEN для forward-paper входа YES35; official outcome pending.**
В `07:10:43Z`, примерно за двадцать минут до физического наблюдения 35°C и
до рыночного скачка, три независимые исследовательские линии выбрали один и
тот же YES35 по среднему ask `20¢`. Каждый условный `$1` дал ровно 5 shares,
то есть прошёл exchange minimum 5; комиссия составила `$0.04`, полная стоимость
`$1.04`. Один экономический вход нельзя складывать трижды только потому, что
его одновременно нашли три стратегии.

К свежему отчёту executable bid достиг `99.9¢`. Для одной дедуплицированной
HOLD-позиции это даёт доказанный mark `+$3.95475`; split TP25/TP90/HOLD уже
зафиксировал `$3.35813` net proceeds и показывал mark `+$3.56682`. Это ещё не
официальный или реализованный settlement PnL.

В `07:35:34Z` другая линия `ADJACENT_EXCLUSION` открыла противоположный NO35
по `10¢`, хотя YES35 уже был в paper-портфеле, а рыночный YES35 стоял около
`90/92¢`. Последний доказанный максимум выхода этого NO был около `−$0.09`, а
текущий mark стал `NO_EVIDENCE` из-за поздней односторонней книги. Это
архитектурный конфликт экспозиций, а не основание отменять успешный YES-вход.

Live, orders, risk и Telegram не менялись.

## Доказательства

| Источник | Что доказывает | Класс |
|---|---|---|
| Скрин `codex-clipboard-809adf10-5ba4-4ad2-80d1-d049879043d9.png`, SHA256 `d607966b…` | В `11:14Z` UI показывает 35°C 99.9%, остальные видимые корзины ниже 1% | Observed / high для UI; не settlement и не fill |
| Atomic archive `07:00–07:50Z` | До движения max34, модель P35=46.59%; затем книги YES35 13/38¢ → 13/20¢ → 90/92¢; fast max35 появляется позднее | Corroborated / high |
| Reprice strategy lab generation `b21a7d7d…` | Причинные `$1` paper-входы YES35 в 07:10:43Z, ask20¢, 5 shares, fee4¢ | Corroborated / high |
| Reprice strategy lab generation `c3771afa…` | Противоположный paper NO35 в 07:35:34Z, ask10¢, 10 shares | Corroborated / high |
| WU intraday receipt | 35°C наблюдались в `07:30Z`, но first-seen системой только `09:35:07Z` | Corroborated / high |
| Official weather closeout `11:22Z` | Для ZGGG 13 Aug официального паспорта ещё нет | Corroborated / high |

Файловое время скрина — `2026-08-13T11:14:15Z`, или `19:14:15`
`Asia/Shanghai`. Часовой пояс шкалы графика и точные cursor-times неизвестны.

## Причинная временная линия

Контракт: `ZGGG`, `Asia/Shanghai`, Celsius, exact bucket35.

| UTC / Guangzhou | Что было известно тогда | Стакан YES35 | Действие системы | Вывод |
|---|---|---:|---|---|
| 07:00 / 15:00 | running max34; model mean35.065; P34=16.67%, P35=46.59%, P36=29.61% | bid/ask `13/38¢`; `$1`=2.63 shares < min5 | входа35 ещё нет | Дорого для минимального ордера |
| 07:10 / 15:10 | max всё ещё34, forecast/run consensus устойчив около35 | bid/ask `13/20¢`; `$1`=5 shares, min met | TOP2, PRICE_RECHECK и RUN_CONSENSUS открывают YES35 | Настоящий дешёвый причинный capture |
| 07:30 / 15:30 | Физическое WU-наблюдение достигает35, но receipt ещё не доставлен системе | перед скачком книги волатильны | строгий reached-path ещё не имеет settlement proof | Weather fact существует, causal receipt отсутствует |
| 07:35 / 15:35 | Система всё ещё видит max34; рынок уже резко переоценился | bid/ask `90/92¢` | `ADJACENT_EXCLUSION` покупает NO35 по10¢ | Противоположная линия торгует против рынка и уже открытого YES |
| 07:45 / 15:45 | fast source max35, history34; settlement intraday всё ещё max34 | bid/ask `92/93¢` | новый strict YES не проходит edge/minimum | Поздний отказ правилен |
| 09:35 / 17:35 | WU settlement receipt впервые PROVEN: max35, observation07:30 | bid/ask `99.6/99.8¢` | reached35 доказан слишком поздно для value entry | Источник отстал от рынка на 2ч05м |
| 11:14 / 19:14 | UI показывает35 99.9% | screenshot only | — | Наблюдаемый рынок, official closeout pending |

## Что реально взяла система

В `07:10:43Z` один и тот же YES35 был независимо найден тремя семьями:

1. `PERSISTENT_VALUE_TOP2`;
2. `PRICE_RECHECK_MODAL_NEXT`;
3. `RUN_CONSENSUS_PERSISTENCE`.

У всех совпадают generation, token, время, цена, stake и shares. Для оценки
экономического результата это **одна дедуплицированная возможность**, а для
сравнения стратегий — три одинаково успешных сигнала. Складывать их marks как
три независимых заработка нельзя.

Отдельный `ADJACENT_EXCLUSION` NO35 — другой token-side и другой тезис. Он
создан после переоценки и конфликтует с уже открытым YES35. Кейс требует
портфельного coherence gate: новая противоположная ставка на тот же exact
bucket не должна автоматически добавлять экспозицию, пока существующая
позиция не закрыта или не оформлена как явно измеряемый hedge.

## Почему хороший вход получился

1. Run-matched surface ещё до 35°C давала этой корзине `46.59%`.
2. Ask временно упал с38¢ до20¢, поэтому появился положительный after-cost edge.
3. При20¢ `$1` купил ровно minimum5 shares; это не условная цена без возможности
   разместить минимальный ордер.
4. Вход произошёл до физического print35 и до вертикального рыночного движения.
5. Поздний stale settlement receipt не создавал этот сигнал: его создали
   прогноз и устойчивость run consensus.

## Почему это ещё не доказанная прибыльная стратегия

- Официальный settlement отсутствует.
- Один сильный выигрыш не доказывает устойчивую доходность семейства.
- Три совпавших strategy labels не являются тремя независимыми наблюдениями.
- Последующий NO35 показывает, что портфельная координация между семьями пока
  слабее качества лучшего отдельного сигнала.

## Три преимущества

| Edge | Оценка | Причина |
|---|---|---|
| Weather | **yes** | P35=46.59% при forecast mean35.065 до фактического high35 |
| Timing | **yes для run consensus; no для settlement reached-path** | вход07:10 предшествует print07:30; receipt пришёл09:35 |
| Execution | **yes в paper** | ask20¢, 5 shares, min met, fee учтена; live fill отсутствует |

## Связь с предыдущими случаями

- **Гуанчжоу 12 Aug:** система выбрала дешёвый upper40 и пропустила winner39.
  Текущий день — положительный same-city control: центральный run consensus35
  был выбран правильно и исполнительно до движения.
- **Милан 12 Aug:** TOP2 правильно предпочёл второй по вероятности дешёвый36
  дорогому35. Вместе два кейса поддерживают идею value-within-top2, но выборка
  ещё мала.
- **Буэнос-Айрес 12 Aug:** `ADJACENT_EXCLUSION` торговал против экстремального
  рынка и быстро получил неблагоприятный mark. NO35 Гуанчжоу повторяет этот
  механизм.
- **Сингапур 12 Aug:** внутри одного station-day возникали противоположные
  thesis. Это второй прямой контроль необходимости same-event exposure
  coherence.

Learning fingerprint:

- `case_id`: `guangzhou-2026-08-13-run-consensus-35c-capture-and-contradictory-no35`
- `station_icao`: `ZGGG`
- `market_date`: `2026-08-13`
- `failure_layer`: portfolio coordination / settlement latency
- `failure_mode`: successful early YES followed by contradictory NO; late settlement receipt
- `opportunity_status`: captured forward paper / official pending
- `repair_hypothesis`: `SAME_BUCKET_OPPOSITE_SIDE_COHERENCE_GATE`
- `repair_test_status`: `forward_pending`

## Следующий честный тест

1. Не менять формулу run consensus по одному победителю.
2. Заморозить cohort и считать TOP2/PRICE_RECHECK/RUN_CONSENSUS раздельно как
   strategy signals, но дедуплицировать одинаковую token-time экспозицию в PnL.
3. В shadow добавить coherence gate: противоположный side того же exact bucket
   при активной позиции — `BLOCKED_CONFLICT` либо явно помеченный hedge, не новая
   независимая ставка.
4. Отдельно измерять latency settlement observation→first-seen; этот кейс
   `2h05m`, поэтому reached-path не мог поймать раннюю цену.
5. После official closeout зафиксировать HOLD, split и NO35 без hindsight и
   сравнить на следующих независимых station-days.

## Статус

`PROVEN early paper capture / PROVEN contradictory later exposure / official pending`.
