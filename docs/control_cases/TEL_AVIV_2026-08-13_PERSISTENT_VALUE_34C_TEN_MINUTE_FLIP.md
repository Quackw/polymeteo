# Тель-Авив / LLBG — 2026-08-13, YES 34°C пойман за десять минут до переворота

## Проверяемое утверждение и вердикт

**Утверждение:** Polymeteo причинно зафиксировала исполнимый бумажный вход в
YES 34°C до быстрого перехода цены примерно с 6¢ к 94¢.

**Вердикт: PROVEN для экспериментального paper-entry и исполнимого paper-exit;
UNPROVEN для реального ордера и официального settlement.** Reprice laboratory
сохранила вход `2026-08-13T09:45:36Z` (`12:45:36` Asia/Jerusalem) по средней
цене 6¢: `$1` купил `16.66666667` shares, fee `$0.047`, total cost `$1.047`.
В `09:55:58Z` исполнимый average bid уже был 94¢; бумажный TP90 закрыл ту же
позицию с PnL `+$14.57266667` после входной и выходной комиссии. Это произошло
до screenshot и не является подгонкой по финальному графику.

Сделки реальными деньгами не было: все записи имеют `paper_only=true`,
`orders_sent=false`, `monetary_permission=false`. Новый execution-entry lab
активирован только в `15:32:58Z`, то есть этот исторический сигнал в него не
попадал и не может считаться canary нового maker/limit контура.

## Источники и градация доказательств

| Источник | Что подтверждает | Grade |
|---|---|---|
| Polymarket screenshot, SHA256 `a4485cb2…` | 34°C отображается 99.8%, 33°C ниже1%; почти вертикальная смена лидера | displayed / medium |
| Reprice selector v2, server68 | exact LLBG/date/token, 34°C probability27.236%, book6¢, entry group и причины strict suppression | corroborated / high |
| Reprice strategy lab state, server68 | paper entry, shares, fees, TP90 receipt, current bid and `$10` depth simulation | corroborated / high |
| Station-max jump cohort, server68 | max32→33, затем 33→34, exact books and 11-second event capture latency | corroborated / high |
| Atomic passport / WU receipt | 34°C observed09:50Z and first seen10:00:10Z at exact LLBG settlement station | corroborated / high |
| Official closeout passport | official outcome not yet available | corroborated / high |

## Временная реконструкция

Время дано в UTC и в скобках `Asia/Jerusalem`, UTC+3.

| Время | Погода / модель | Рынок / действие |
|---|---|---|
| 09:34:06Z (12:34) | event source sees LLBG max32→33; expected peak window, heating continues | event snapshot at09:42:26: YES33 bid/ask89/92¢; рынок всё ещё уверен в33°C |
| **09:45:36Z (12:45)** | `PERSISTENT_VALUE_TOP2`: P(34)=27.236%; exact station/date/unit/token | **paper YES34 entry: bid/ask4/6¢, $1 fully filled, 16.6667 shares, total cost $1.047** |
| 09:50:00Z (12:50) | LLBG settlement history records 34°C | физический print возникает через4м24с после paper entry |
| **09:55:58Z (12:55)** | same token book captured | **average bid94¢; TP25/50/90 executable. TP90 PnL +$14.5727 after costs** |
| 10:00:10Z (13:00) | 34°C first appears in frozen WU receipt | система получает settlement-aligned confirmation уже после market repricing |
| 10:03:30Z (13:03) | event path processes max33→34 | YES34 bid/ask93/94¢ and `$1` no longer meets five-share minimum; cheap entry window closed |
| 15:36:02Z (18:36) | retained daily max34, current temp31 | executable bid99.8¢; HOLD mark +$15.5847 for the original `$1` paper entry |

Screenshot was saved at `15:27:10Z` (`18:27` Kyiv). Its chart timezone and
exact cursor times are unknown, so the timeline above comes from frozen server
receipts, not from visually estimating the chart axis.

## Что произошло по сути

1. Рынок почти полностью держал 33°C, пока модель сохраняла существенную
   вероятность следующей корзины 34°C.
2. При ask6¢ модельная вероятность27.24% дала сильную raw mispricing idea.
   `PERSISTENT_VALUE_TOP2` открыл экспериментальную paper-позицию.
3. Через4м24с exact settlement station впервые напечатала34°C, а ещё примерно
   через6 минут исполнимый bid уже достиг94¢. Полное полезное окно было около
   десяти минут.
4. Event-driven jump path увидел сам max33→34 только в10:03Z, когда YES34 уже
   стоил94¢ и `$1` не проходил minimum order. Следовательно этот winner был
   взят forecast/value сигналом **до** print, а не реакцией на print.

## Weather, timing и execution edge

- `weather edge`: **PARTIAL/PROVEN for forecast paper** — P34=27.24% при exact
  LLBG identity, но сам34°C ещё не был достигнут и official outcome pending.
- `timing edge`: **PROVEN** — вход предшествует print на4м24с и repricing на
  10м22с; expected peak window и heating continues были сохранены заранее.
- `execution edge`: **PROVEN for paper** — bid/ask, depth, shares, fee и exact
  token frozen; последующий выход использует реальный executable bid ladder.
- `real trade`: **нет** — ордера не отправлялись.

## Почему строгий новый селектор это не одобрил

Тот же кандидат в selector v2 имеет `selection_status=OBSERVATION_ONLY`:

- raw probability 27.236%;
- family posterior 9.420%;
- conservative lower probability 5.332%;
- break-even probability 6.282%;
- поэтому conservative expected PnL `−$0.1583`;
- дополнительные причины: family не tail-eligible, ask6¢ выше текущего tail cap.

То есть успех не доказывает, что строгий фильтр надо снять. Он показывает
конкретный tension: experimental value line поймала крупный winner, а
conservative calibration его отвергла на небольшом запасе. Проверять нужно всю
официально закрытую когорту таких borderline cases, а не продвигать правило по
одному победителю.

## Масштабирование и выходы

- `$1` TP90: `+$14.5727` after all costs.
- `$1` HOLD current executable mark: `+$15.5847`; official payout pending.
- Контрфактуальный `$10` taker entry был fully filled по VWAP `6.7676¢`, fee
  `$0.46616`, total `$10.46616`.
- `$10` executable exit at09:55 по VWAP `92.2464¢`: PnL `+$125.31096`.
- `$10` current bid99.8¢: mark `+$136.98607`.

Это нелинейная depth simulation, не реально заработанные деньги. Она полезна
тем, что показывает: именно здесь размер `$10` всё ещё помещался в стакан, хотя
вход был хуже6¢ из-за проскальзывания.

## Decision audit

### Что сработало

- точная связка `LLBG / 2026-08-13 / °C / YES34 / token`;
- forecast/value линия не ждала подтверждения уже случившегося результата;
- входная книга была двухсторонней и глубокой;
- TP90 и HOLD сохранили почти весь вертикальный переход;
- server receipts позволяют доказать событие без доверия форме графика.

### Что не следует считать готовым

- official settlement ещё не завершён;
- это одна физическая opportunity, пять exit policies нельзя складывать;
- new execution-entry lab был активирован после случая;
- event jump reaction сама опоздала: в момент max34 book уже94¢;
- family `PERSISTENT_VALUE_TOP2` остаётся PROBATION, а не promoted strategy.

## Сравнение с контрольными случаями

- **Milan Aug12 / YES36:** тот же forecast/value механизм купил второй по
  вероятности дешёвый bucket до физического print; это близкий успешный control.
- **Guangzhou Aug13 / YES35:** run-consensus/value entry по20¢ до print также
  сработал, но затем появился конфликтующий NO35 — reminder о coherence guard.
- **Shenzhen Aug13 / YES36:** ранний 9–11¢ winner был виден, но after-cost edge
  был отрицательным, а legacy line позже купила неверный YES35. Значит правило
  «всегда покупать дешёвый next bucket» опровергнуто.
- **Istanbul Aug13 / YES27:** другой механизм — reached bucket + cooling +
  price recheck. Tel Aviv относится к pre-hit forecast value, а не receiver.

## Альтернативные объяснения

1. **«Это только красивый график задним числом».** Опровергнуто для paper:
   frozen entry09:45 и exit09:55 существовали до screenshot.
2. **«Система купила после того, как увидела34°C».** Опровергнуто: entry на
   4м24с раньше observed print и на14м34с раньше frozen receipt.
3. **«Надо реагировать на jump быстрее».** Для этого кейса недостаточно:
   receipt/jump confirmation появилась, когда цена уже94¢. Нужен pre-hit value
   signal или заранее стоящая лимитная заявка.
4. **«Раз получилось, можно включать live».** Опровергнуто объёмом данных:
   official pending и одна крупная победа не дают стабильную expectancy.

## Следующий paper-тест

Не менять live, risk или формулу по одному кейсу. В execution-entry lab после
его activation boundary отдельно сравнивать для новых `PERSISTENT_VALUE_TOP2`
кандидатов:

1. `TAKER_NOW` на доказанной книге;
2. `MAKER_JOIN_BID` с TTL180s и fill только по trade-through;
3. `LIMIT_LADDER` ниже текущей цены;
4. один физический token/station-day без двойного счёта exit policies;
5. official hold result и результат без крупнейшего winner.

Особый cohort tag: `pre_hit_second_bucket_borderline_conservative`. Promotion
рассматривать только после независимых official closeouts и анализа того,
сколько проигравших candidates strict calibration спасла.

## Learning fingerprint

- `case_id`: `tel-aviv-2026-08-13-persistent-value-34c-ten-minute-flip`
- `weather_regime`: expected peak window / heating continues / one-degree pre-hit
- `information_trigger`: P34 materially above 6¢ market before physical print
- `market_behavior`: 33°C ~90% leader, then near-vertical 33→34 transfer
- `entry_mechanism`: PERSISTENT_VALUE_TOP2 taker paper at6¢
- `exit_mechanism`: TP25/50/90 and HOLD; TP90 at94¢ after10m22s
- `failure_mode`: strict conservative selector suppressed borderline candidate;
  event jump confirmation arrived after repricing
- `opportunity_status`: captured in experimental paper / not real / official pending
- `repair_hypothesis`: preserve frozen cohort and compare taker/maker/ladder on
  new post-boundary cases; do not loosen calibration from this winner alone
