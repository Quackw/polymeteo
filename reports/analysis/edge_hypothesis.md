# Edge Hypothesis

## Core Statement
Weather edge существует, если погодный сигнал меняет нашу вероятностную картину дня раньше, чем рынок успевает это полностью учесть.

## Primary Hypotheses

### H1. Forecast Delta Edge
Новый forecast run или forecast blend меняет `forecast_max / display_tmax / boundary probability` раньше, чем двигается рынок.

Что это значит practically:

- у нас появился новый forecast-driven signal;
- рынок ещё держит старую implied probability;
- между этими двумя моментами есть exploitable lag.

### H2. Nowcast Delta Edge
Краткосрочный nowcast risk может быть виден раньше, чем рынок отреагирует на дождь/TS/convective break/cooling disruption.

Это особенно важно для:

- near-peak regimes;
- closing-day regimes;
- convective / rain-sensitive days.

### H3. Peak Timing Correction Edge
Если рынок ещё живёт по грубому представлению "пик около 14:00", а реальный пик/closeout уже сместился, то correction в timing может менять temperature probability раньше рынка.

Это особенно важно для:

- late-day cases;
- closeout transitions;
- days with delayed heating or prolonged late upticks.

### H4. Station / Local Bias Edge
Если local stack (`METAR / WU / PWS / nearby`) раньше показывает, что airport-city signal уже ушёл от общего baseline, это может быть локальным опережающим сигналом до market repricing.

Это особенно важно для:

- microclimate-sensitive cities;
- sparse nearby regimes;
- cities with fragile local source stack.

## Secondary Hypotheses

### H5. Source Fragility Edge Avoidance
Иногда edge — это не "раньше войти", а "раньше не поверить плохому сигналу".

То есть advantage может появляться через:

- earlier no-go;
- earlier low-trust downgrade;
- earlier rejection of false upside.

### H6. Closeout Semantics Edge
Если система раньше рынка понимает, что день уже в `fact-first closeout`, она может быстрее убрать upside narrative, чем рынок перестроит implied probabilities.

### H7. Warsaw / Cheap Exact-Next Repricing

**Status:** `HYPOTHESIS / OBSERVE ONLY`

После фактического достижения температуры `X` старая линия часто правильно предсказывает, что будет физически достигнута следующая ступень `X+1`. Возможный edge может быть не в удержании точной корзины `YES(X+1)` до settlement, а в покупке дешёвого `YES(X+1)` до касания и исполнимом выходе после рыночной переоценки.

Это отдельная исследовательская формулировка, близкая к существующему семейству `touch_exit_repricing`, но пока не является новой стратегией, runtime-слоем или разрешением на торговлю.

Наблюдаемая опора:

- выборка: **97 закрытых случаев**;
- `X+1` была физически достигнута в **89/97 (91.75%)**;
- точная корзина `X+1` финально выиграла только в **6/97 (6.19%)**;
- кейс Варшавы: вход `YES 23°C` около **16¢**.

Рабочая интерпретация: старая линия может быть сильнее как сигнал достижения следующей ступени и последующей переоценки, чем как прогноз финальной exact-корзины. Эти числа не доказывают исполнимую прибыль: для неё отдельно нужны наблюдения реального времени с `bid`, доступной глубиной и временем выхода.

Текущий режим:

- только собирать похожие screenshot-кейсы и смотреть повторяемость;
- сейчас ничего не внедрять;
- не создавать новый runtime-слой;
- не менять модель, TP, sizing, owner или торговлю.

Критерий возврата к гипотезе: несколько новых независимых кейсов, где `YES(X+1)` была дешёвой до достижения `X+1`, а затем произошла заметная рыночная переоценка. Только после этого отдельно решить, нужен ли `forward shadow bid/depth/TP observer`; сам критерий не разрешает его автоматическое создание или запуск.

## What Must Be True For Hypotheses To Hold
Чтобы любая из гипотез считалась реальной, должны выполняться три условия:

1. Сигнал появляется до market move.
2. Сигнал не заблокирован source fragility / weak sample.
3. После settlement видно, что сигнал был полезным, а не случайным.

## What Would Falsify The Hypothesis
Edge hypothesis считается ослабленной или ложной, если:

- forecast change приходит уже после market repricing;
- nowcast чаще создаёт false alarms, чем полезный lead;
- peak timing correction не меняет useful boundary probability;
- station/local bias даёт больше noise, чем verified support;
- signal красивый, но не повторяется по live evidence.

## Evidence Needed Per Hypothesis

### Forecast Delta
Нужно видеть:

- old forecast state;
- new forecast state;
- timestamp forecast change;
- timestamp market change;
- settlement direction.

### Nowcast Delta
Нужно видеть:

- nowcast signal time;
- nowcast expected event;
- realized event or non-event;
- market reaction lag;
- false-alarm and miss rates.

### Peak Timing Correction
Нужно видеть:

- predicted peak at issue time;
- actual closeout / actual peak markers;
- whether timing change altered boundary relevance;
- whether market repriced after timing correction.

### Station / Local Bias
Нужно видеть:

- metar vs WU/PWS/nearby deltas;
- source quality state;
- whether local divergence preceded market change;
- whether divergence later matched settlement outcome.

## Edge Measurement Principle
Мы не меряем edge фразой "кажется, система это заметила раньше".  
Мы меряем edge только как:

- `signal_time < market_reprice_time`
- `signal_quality >= actionable threshold`
- `settlement outcome supports signal`

## Current Project Position
Сейчас проект уже умеет:

- формировать погодный signal;
- собирать source quality;
- писать verification rows;
- строить readiness / no-go logic.

Но проект пока ещё слабее именно в двух местах:

- market lead measurement ещё не накоплен как зрелый слой;
- часть live evidence всё ещё недостаточно плотная по городам/режимам.

Поэтому текущий verdict такой:

**edge hypothesis plausible, partially instrumented, not yet fully proven.**
