# Милан / LIMC — 2026-08-17, лестница 28→30→31 и дешёвый paper YES31 без единого TP lifecycle

## Проверяемое утверждение и вердикт

**Утверждение:** Polymeteo причинно и исполнимо купила YES 31°C дешевле 5¢ до
того, как рынок поднял эту корзину к 99%.

**Вердикт: PROVEN для paper-entry; PARTIAL для полного торгового результата.**
При observed max 26°C система сохранила exact YES31 paper-entry по average ask
3¢ (`33.33333333` shares, total cost `$1.0485`) в `09:35:35Z`. В тот момент
пятый слой подтверждал `HEATING_CONTINUES`, время было до ожидаемого peak window,
а модельная вероятность 31°C составляла `31.961358%`. Поздний server book в
`17:05:40Z` показывает исполнимый bid 98.4¢, а screenshot — 31°C 98.8%.

Однако эта broad receipt не была заведена в единый canonical lifecycle с
TP25/50/90. Официальный settlement ещё pending. Поэтому вход доказан, текущий
исполняемый mark можно посчитать, но realized paper TP и official PnL по YES31
пока равны нулю.

## Источники и градация доказательств

| Источник | Что подтверждает | Grade |
|---|---|---|
| Polymarket screenshot, SHA256 `16707b32…` | 31°C 98.8%; 28°C ранее поднималась примерно к 90%, затем обнулилась; резкая поздняя ротация | observed / medium |
| Station-max jump forward cohort | exact token, causal max26 trigger, 3¢ YES31 fill, shares, fee, depth, calibrated probability | corroborated / high |
| Temperature ladder book at 17:05:40Z | YES31 bid/ask 98.4/99.1¢ and depth | atomic execution / high |
| Station-jump lifecycle | canonical YES28 TP25 closed at executable bid 38.4¢, realized `+$2.15269154` | realized paper / high |
| Cycle6 immediate TP state | YES30 market and limit paper entries; executable exit near 30.8¢ | realized paper / high, overlapping policies |
| WU current-day daily-history summary | settlement-aligned current maximum 31°C; row open, not finalized | provisional weather / high |
| Official closeout passport | `NO_EVIDENCE`, closeout not due | official / high |

## Временная реконструкция

Время UTC; Милан работает в `Europe/Rome` (UTC+2).

| Время | Доступная погода | Рынок и решение |
|---|---|---|
| 02:27:42Z | max20→21°C, далеко до peak | broad paper YES28 по 11.641791¢; canonical lifecycle занимает station-day slot корзиной 28°C |
| 08:47:20Z | max24→25°C, `HEATING_CONTINUES` | phase-terminal YES31 paper по 10.47619¢ |
| **09:28:57Z** | **max25→26°C, `HEATING_CONTINUES`, до peak window** | **09:35:35Z: YES31 bid/ask 2/3¢, average3¢, 33.3333 shares, total cost `$1.0485`** |
| 09:58:54Z | max26→27°C | новая overlapping YES31 receipt по 14.038372¢ |
| 11:18:50Z | max27→28°C | 28°C достигнута; canonical YES28 имеет доказанную executable bid ladder |
| 11:31:04Z | settlement-aligned running max28°C | canonical YES28 закрывается TP25 по average bid38.4¢, realized paper PnL `+$2.15269154` |
| 12:58:44Z | max28→29°C, expected peak window, нагрев продолжается | overlapping YES31 receipt по0.970937¢; YES30 paper по14¢ |
| 13:52–14:00Z | confirmed Cycle6 transition | отдельные market/limit YES30 paper entries около10–12¢ |
| 14:45:42Z | рынок переоценивает 30°C | Cycle6 exits по average bid≈30.8¢: market `+$1.4469384`, limit `+$1.928432` |
| 15:08:33Z | max29→30°C, after expected window | YES31 уже ask23.6¢; фиксированный `$1` не проходит minimum order |
| 15:28:32Z | max30→31°C, reheating extension | YES31 bid/ask85.2/93.6¢; reached entry уже поздний |
| 17:03–17:05Z | WU current-day settlement summary показывает31°C, но ещё не final | YES31 bid/ask98.4/99.1¢; screenshot31°C 98.8% |

Точное время пика 28°C на screenshot неизвестно, поэтому его визуальный high
не используется как exit fill. Realized TP28 и Cycle6 TP30 взяты только из
замороженных bid ladders.

## Что произошло по корзинам

1. **28°C:** система купила рано по 11.64¢, корзина затем действительно стала
   достигнутой и на графике поднималась примерно к 90%. Canonical lifecycle
   дисциплинированно зафиксировал `+$2.1527` на первом причинном TP25, не пытаясь
   угадать визуальный пик.
2. **30°C:** отдельный Cycle6 вошёл позднее и закрыл исполнимое движение с
   положительным realized paper PnL. Market и limit — альтернативные execution
   policies одного риска, их нельзя складывать; TP25/50/90 закрылись одним и тем
   же immediate snapshot и также не являются тремя независимыми прибылями.
3. **31°C:** широкая jump/phase линия сделала лучший вход дня — 3¢ при max26°C,
   с положительным причинным weather edge. Но canonical lifecycle был занят
   28°C, поэтому 31°C осталась receipt, а не сопровождаемой позицией с TP.
4. **32°C:** после достижения31°C система видела дешёвый overshoot, но это уже
   другая, пока не доказанная гипотеза; она не относится к прибыли YES31.

## Три edge

- **Weather edge: PROVEN для решения на входе.** Вероятность31°C `31.96%` при
  ask3¢, exact run calibration и `HEATING_CONTINUES`; решение не использовало
  будущий максимум31°C.
- **Timing edge: PROVEN.** 3¢ receipt появилась примерно за 5ч53м до первого
  достигнутого31°C trigger и намного раньше финального рыночного near-lock.
- **Execution edge: PROVEN для входа и позднего mark.** Входной ask ladder
  полностью заполнил `$1`, minimum 5 shares соблюдён, depth сохранён. Поздний
  bid98.4¢ также сохранён; но конкретный TP31 не был реализован.
- **Live trade:** отсутствует; `paper_only=true`, `orders_sent=false`.

## Финансовое разделение

- `official settlement`: pending;
- `realized canonical YES28 TP25`: `+$2.15269154`;
- `realized Cycle6 YES30`: `+$1.4469384` market **или** `+$1.928432` limit;
- `realized YES31 TP`: `$0`;
- `YES31 executable mark` для 3¢ receipt при bid98.4¢: derived примерно
  `+$31.72526` после входной и оценочной выходной комиссии;
- `real money`: `$0`.

Все YES28/30/31 линии относятся к одному `LIMC|2026-08-17` economic risk.
Нельзя складывать их между собой, складывать market с limit или считать три
TP-lane тремя сделками. Более поздняя YES31 по0.97¢ также overlapping receipt и
не прибавляется к 3¢ receipt.

## Альтернативные объяснения

1. **Реальная ступенчатая реакция на новые максимумы.** Лучше всего согласуется
   с station triggers 28→29→30→31 и последовательными frozen books.
2. **Тонкий стакан или единичные сделки создали визуальные пики.** Возможны для
   формы графика, но не отменяют entry/exit receipts: в доказанных точках depth
   был достаточен и fills рассчитаны по ladders.
3. **Screenshot устарел или линии визуально перепутаны.** Точный cursor
   отсутствует, однако token-specific server books отдельно подтверждают 31°C
   near99 и replay подтверждает peak ask28=90.4¢.
4. **31°C ещё может проиграть из-за позднего overshoot32°C.** Не исключено до
   official settlement; поэтому HOLD result и winner status остаются pending.

## Сравнение с предыдущими случаями

- **Milan 12 Aug:** value-линия тоже выбрала соседнюю будущую корзину до
  физического print. Текущий случай сильнее: exact 3¢ fill появился в frozen
  forward jump cohort с matched calibration.
- **Tel Aviv 17 Aug:** там правильная31°C была замечена, но minimum order и
  slot lock не дали paper-entry. В Милане minimum не мешал и broad receipt
  состоялась, однако тот же slot lock не позволил дать ей canonical TP lifecycle.
- **Jeddah / SF / Mexico lifecycle cases:** подтверждается общий разрыв между
  широким causal capture и единственной canonical позицией.
- **Istanbul 17 Aug:** другой успешный тип — reached-bucket lag receiver;
  Милан демонстрирует pre-hit phase-terminal edge.

## Что этот кейс проверяет в ремонте

Кейс поддерживает `unified lifecycle v2`, но не требует новой формулы:

1. broad causal receipt должна становиться экономическим кандидатом, а не
   теряться вне lifecycle;
2. один station-day может проходить последовательные ступени, но одновременно
   должен иметь один deduplicated economic risk;
3. перед upgrade необходимо сохранить/реализовать TP старой корзины;
4. upgrade к 31°C разрешается только по заранее зафиксированному causal rule,
   без знания будущего settlement;
5. TP25/50/90 должны иметь независимый causal clock, а не закрываться задним
   числом одним snapshot;
6. official settlement, realized TP и open mark остаются раздельными.

До новой activation boundary этот кейс является доказательством входного edge,
но не разрешением переписать старую когорту или включить live trading.

## Learning fingerprint

- `case_id`: `milan-2026-08-17-multi-stage-28-30-31-capture-unrealized-31`
- `weather_regime`: sustained heating / late reheating / sequential degree ladder
- `information_trigger`: max25→26 with calibrated phase-terminal31 probability
- `market_behavior`: transient 28 spike, intermediate30 move, final31 near-lock
- `entry_mechanism`: JUMP_PHASE_TERMINAL_YES_V1, 3¢ YES31
- `exit_mechanism`: none for31; canonical TP25 for28; immediate Cycle6 TP for30
- `failure_mode`: broad winning receipt excluded from canonical lifecycle by occupied station-day slot
- `opportunity_status`: 31 captured and executable; mark proven; TP unrealized; official pending
- `repair_hypothesis`: unified deduplicated lifecycle with causal upgrade and preserved TP state
