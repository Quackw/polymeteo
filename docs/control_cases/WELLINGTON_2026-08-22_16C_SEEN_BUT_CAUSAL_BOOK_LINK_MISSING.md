# Веллингтон 22 августа 2026 — 16°C увидены, но причинный стакан потерян ниже по цепочке

## Простой итог

Погодный «глаз» NZWN в этот день сработал: оперативный источник увидел 14°C, 15°C и 16°C, строгая история той же станции также подтвердила максимум 16°C. Transition V2 своевременно посчитал переходы, а atomic-пакеты сохранили стаканы нужных exact-next токенов.

Но отдельный downstream-модуль `transition_calibration_edge_v1` записал `CAUSAL_MARKET_EVIDENCE_MISSING`, хотя причинный стакан той же generation уже лежал в atomic evidence bundle. Это техническая потеря связи между сохранёнными доказательствами и калибровочным отчётом. Она не блокировала сделку: Transition V2 оставался `shadow_only`, а старая paper-линия уже владела station-day через ранний YES13.

## Что видно на скриншотах

- Итоговая рыночная линия 16°C поднялась почти к 100%.
- Отдельная линия YES15 сначала доходила примерно до 90%, затем обнулилась.
- Скриншоты доказывают направление рыночной переоценки, но не доказывают точные моменты исполнения, официальный settlement или paper-PnL.

SHA-256:

- общий рынок: `fc16af379fcf41ef3a202264f8cc7e912af84d6ec50e02b57f1d6a81b4c683c4`;
- YES15: `cdc27d35cab615ad979911cddf207d5cd9fe985a88ad0541fb19a4fc43f46062`.

## Причинная шкала времени

Все времена local относятся к `Pacific/Auckland` (UTC+12).

| Достигнуто | Наблюдение источника | Локальное время | Atomic book | Наблюдение → book |
|---|---:|---:|---:|---:|
| 14°C | 2026-08-21 22:35:51Z | 10:35:51 | 22:40:36Z | ~4м45с |
| 15°C | 2026-08-22 01:55:45Z | 13:55:45 | 02:00:23Z | ~4м38с |
| 16°C | 2026-08-22 02:05:44Z | 14:05:44 | 02:11:24Z | ~5м40с |

Строгая история NZWN в пакете 16°C уже содержала 16°C в 14:00 local. Station identity, timezone, единица C и дата совпали; конфликта двух физических станций не найдено.

## Что знала модель и что уже знал рынок

### После 14°C, exact-next 15°C

- Погода: `HEATING_LIMITED`, ожидаемое окно пика, сильный ветер около 20 kt с порывами до 32 kt.
- Atomic final-Tmax surface: P(15)=54.95%, P(16)=14.57%.
- Стакан YES15: bid 74¢ / ask 78¢, большая глубина; $1 давал только 1.282 shares, ниже venue minimum 5.
- Рынок оценивал 15°C сильнее atomic surface; положительного ценового преимущества на покупке YES15 не было.

### После 15°C, exact-next 16°C

- Погода: `HEATING_LIMITED`, p50 пика уже позади, p90 ещё примерно через 43 минуты.
- FULL: 13.53%; SIMPLIFIED: 19.27% для перехода 15→16.
- Стакан YES16: bid 59¢ / ask 97¢, спред 38¢; $1 давал около 1.03 shares, ниже minimum 5.
- К моменту причинной карточки рынок уже почти полностью переоценил 16°C. Дешёвого доказанного входа до движения нет.

### После 16°C, exact-next 17°C

- Atomic final-Tmax surface: P(16)=88.48%, P(17)=11.49%.
- FULL: 9.19%; SIMPLIFIED: 11.93% для 16→17.
- Стакан YES16 уже был bid 97.2¢ / ask 99¢; YES17 — bid 0.9¢ / ask 2.7¢.

FULL/SIMPLIFIED здесь только аналитические вероятности. Они не открывали позиции и не имели экономических полномочий.

## Найденный разрыв

В `transition_calibration_edge_v1/edge_journal.jsonl` переходы NZWN получили:

- `WAITING`;
- `CAUSAL_MARKET_EVIDENCE_MISSING`;
- `POST_DECISION_CAUSAL_MARKET_EVIDENCE_MISSING`.

Это противоречит atomic evidence bundles той же station/date/generation: в них есть exact-next token, bid, ask, ladders, depth, minimum order, tick size, timestamps и book hash.

Минимальный будущий ремонт: калибровочный market adapter должен читать exact-next стакан из того же atomic bundle по строгой identity `station + local_date + reached request/generation + target token`. Поздний глобальный стакан подставлять нельзя. Если identity или время не совпадают, статус обязан остаться `WAITING/NEEDS_EVIDENCE`.

Этот кейс произошёл до новых Weak-Link activation boundaries и не может считаться одним из двух forward canary.

## Экономическая линия — отдельно

В проверенных поверхностях найден один старый economic owner:

- стратегия `PRE_HIT_NEXT_YES`;
- YES13;
- вход 07:21:58 local по ask 2¢;
- 20 shares;
- principal $0.40, fee $0.0196, total cost $0.4196;
- статус `OPEN`;
- текущий mark: `NO_EVIDENCE / missing_bid`.

Это не realized loss и не official result. Transition V2 новых paper-позиций не создавал.

Проверены семь поверхностей: legacy operator portfolio, Transition V2 shadow observer, calibration edge, Edge Receipt, canonical event ledger, official closeout и atomic bundles. Полная вселенная writers формально не доказана; конфликт двух экономических владельцев в проверенных поверхностях не найден.

## Dale Proof

### PROVEN

- Оперативный источник NZWN увидел 14°C, 15°C и 16°C.
- Строгая история той же станции подтвердила 16°C.
- Atomic-пакеты сохранили same-generation causal books.
- FULL/SIMPLIFIED посчитали переходы без торговых полномочий.
- Calibration edge ошибочно пометил причинный стакан отсутствующим.
- При reached15 рынок YES16 уже был 59/97, поэтому доказанного раннего дешёвого входа нет.

### PARTIAL

- Наблюдение→book для 16°C заняло около 5м40с, то есть немного хуже цели ≤5 минут; отдельный вклад polling, request и book capture виден, но новый post-boundary canary ещё отсутствует.
- Скриншоты согласуются с максимумом 16°C и обнулением YES15, но не дают исполнимого bid/depth в точке максимума графика.

### NO_EVIDENCE

- Официальный settlement NZWN за 22 августа.
- Официальный PnL.
- Исполнимый TP старой позиции YES13.
- Два независимых forward canary после Weak-Link boundary.

### CONTRADICTED

- «Transition calibration сохранил доступный причинный стакан» — нет, он записал missing при наличии стакана в atomic bundle.
- «Система имела дешёвый исполнимый YES16 после reached15 до движения рынка» — нет, к карточке ask уже был 97¢.

## Что меняет для входов и прибыли

Пока ничего: bucket, FULL, SIMPLIFIED, thresholds, sizing, TP, owner и paper-entry не меняются. Ремонт нужен для честного измерения исполнимого преимущества, а не для добавления нового входа. Live, orders, risk и Telegram остаются выключенными.

## Связанный кейс

- `WELLINGTON_2026-08-21_FAST_SOURCE_MISSED_15C_MARKET_COUPLED_REPRICE.md`: 21 августа быстрый источник пропустил короткий 15°C, а строгая история пришла после движения рынка. 22 августа источник уже увидел максимум корректно; новый дефект находится ниже — в связи atomic book с calibration edge.
