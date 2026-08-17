# Тель-Авив / LLBG — 2026-08-17, ранний 31°C заблокирован, быстрый источник показал 32°C

## Проверяемое утверждение и вердикт

**Утверждение:** Polymeteo могла причинно и исполнимо купить YES 31°C до того,
как рынок поднял эту корзину к 99.5%.

**Вердикт: PARTIAL.** Система причинно сохранила несколько книг YES 31°C по
29–30¢ утром, задолго до screenshot с 99.5%. Однако фиксированный paper-бюджет
`$1` давал лишь 3.33–3.45 shares и не проходил биржевой minimum 5 shares.
Адаптивный minimum сделал бы вход технически возможным примерно за `$1.50`,
но такой forward paper-entry в этом случае не был создан. Официальный
settlement ещё не завершён, поэтому 31°C пока является только почти
определившимся рыночным исходом, а не доказанным победителем.

## Источники и градация доказательств

| Источник | Что подтверждает | Grade |
|---|---|---|
| Polymarket screenshot, SHA256 `da4c98d8…` | 31°C отображается 99.5%; 32°C и 33°C ниже 1%; поздняя смена лидера | observed / medium |
| Station-max jump cohort, server68 | ранние книги YES31 при max29, max30 и max31; bid/ask, depth и причины отказа | corroborated / high |
| Opportunity lifecycle, server68 | canonical slot уже удерживал YES30; YES31 остался rejected | corroborated / high |
| WU daily-history receipt / LLBG | settlement-aligned high-water 31°C, exact station/date | corroborated / high |
| NOAA/METAR/aviation receipt | retained observed maximum 31°C | corroborated / high |
| WU fast current API | operational 24h maximum 32°C, но `settlement_role=operational_observation_only` | corroborated / high |
| Official closeout passport | `NO_EVIDENCE`, closeout not due, official maximum pending | corroborated / high |

## Временная реконструкция

Время дано в UTC; LLBG работает в `Asia/Jerusalem` (UTC+3 в эту дату).

| Время | Что было известно | Рыночное действие системы |
|---|---|---|
| 06:13:22Z (09:13) | быстрый контур видит новый max29°C | YES31 quote 06:17:02Z: bid/ask 27/30¢; observation-only из-за minimum order |
| 06:23:22Z (09:23) | новый max30°C, нагрев продолжается | YES31 quote 06:28:02Z: bid/ask 27/29¢; снова нет paper-entry |
| 06:43:20Z (09:43) | max31°C, `HEATING_CONTINUES`, ещё до ожидаемого peak window | YES31 quote 06:49:05Z: bid/ask 27/30¢; canonical lifecycle уже удерживает более ранний YES30 |
| 07:20Z (10:20) | settlement-aligned LLBG history впервые достигает 31°C | retained settlement high-water остаётся 31°C |
| 07:43:19Z (10:43) | fast operational source сообщает max32°C | YES32 quote 07:52:13Z: bid/ask 68/82¢; observation-only; это значение нельзя использовать как settlement bucket |
| 14:37–14:40Z | WU daily history и NOAA/METAR всё ещё удерживают 31°C; official closeout не наступил | система должна считать 31°C settlement-authorized high-water, а operational 32°C — только movement evidence |
| 14:42:42Z (17:42 Kyiv) | screenshot | 31°C 99.5%, остальные видимые корзины ниже 1% |

Точный момент первого рыночного переворота не виден: screenshot не содержит
cursor timestamp. Поэтому доказано только, что ранние книги существовали до
позднего near-lock, но не точное количество минут преимущества перед началом
роста 31°C.

## Что произошло по сути

1. Polymeteo не пропустила саму корзину 31°C: она увидела её как `+2`, затем
   `+1`, затем как уже достигнутую корзину и сохранила причинные книги.
2. Старый `$1` executor не мог сформировать minimum 5 shares по 29–30¢.
3. Canonical lifecycle к этому времени уже занял единственный station-day slot
   ранней корзиной 30°C и не повысил позицию до позднее достигнутой 31°C.
4. Позже fast operational API сообщил 32°C. Settlement-history и авиационные
   источники этого не подтвердили: их high-water остался 31°C.
5. Значит, здесь одновременно видны два разрыва: execution minimum и lifecycle
   slot lock; дополнительно обнаружен source-role leak, способный продвинуть
   operational observation в логику достигнутой settlement-корзины.

## Weather, timing и execution edge

- **Weather edge: PARTIAL.** Settlement-aligned источники поддерживают 31°C,
  рынок почти определился, но официальный результат ещё pending.
- **Timing edge: PARTIAL.** Ранние книги 29–30¢ доказаны до screenshot с
  99.5%; точный clock начала repricing неизвестен.
- **Execution edge:** фиксированный `$1` — **CONTRADICTED**; adaptive minimum —
  **counterfactually executable**, но фактической forward paper-позиции нет.
- **Real trade:** нет; live/orders/risk оставались выключены.

## Исполнимость и bounded counterfactual

Лучший ранний доказанный ask YES31 — 29¢. Minimum 5 shares требует `$1.45`
cash. При используемой paper fee-модели комиссия равна `$0.051475`, total cost
`$1.501475`. Если официальный winner позже будет 31°C, payout составит `$5`,
а derived PnL — `+$3.498525`.

Это **не заработанная paper-прибыль** и не официальный PnL: адаптивный вход
задним числом не создаётся, а settlement pending. Counterfactual показывает
лишь, что отказ был вызван размером позиции, а не отсутствием глубины или
нужного token identity.

## Конфликт источников

Сохранённый fast-current receipt показал running 24h maximum 32°C, но сам
receipt маркирован `operational_observation_only` и запрещает bucket projection.
WU daily history exact LLBG и NOAA/METAR удерживали 31°C. Поэтому:

- operational 32°C допустим как признак движения и возможной задержки;
- он не может повышать settlement-authorized reached bucket;
- затронутый YES32 candidate должен быть quarantined локально;
- подтверждённый YES31 не должен глобально останавливаться из-за конфликта.

Это технический дефект границы authority, а не доказательство ошибки самой
температурной модели.

## Сравнение и повторяемость

- **Тель-Авив 13 августа:** pre-hit value line действительно взяла YES34 по
  6¢; другой механизм, но показывает, что ранние переходы в LLBG бывают
  исполнимыми.
- **Тель-Авив 15–16 августа:** уже наблюдались неверные соседние корзины и
  step-skip; текущий случай подтверждает, что выбор/сопровождение bucket остаётся
  слабее самого обнаружения движения.
- **Сан-Франциско и Мехико 16 августа:** canonical lifecycle также удерживал
  ранний неправильный slot вместо позднее достигнутого winner. Это повторение
  lifecycle-gap.
- В текущей hand-reviewed когорте четырёх lifecycle-gap cases (Джидда,
  Сан-Франциско, Мехико, Тель-Авив) во всех 4/4 есть поздний более сильный
  кандидат, который не заменил ранний slot. Официально закрыты только два;
  поэтому это повторяемая архитектурная проблема, но ещё не PnL-доказательство.

## Единый ремонт и что нельзя ослаблять

Этот кейс не требует отдельной формулы. Он добавляется в frozen design
`unified lifecycle v2`:

1. immutable candidate receipts — accepted evidence нельзя перезаписывать
   поздним rejection;
2. adaptive minimum execution отделён от выбора корзины;
3. slot upgrade разрешён только к settlement-authorized reached bucket;
4. **source-role barrier:** operational-only maximum не может продвигать reached
   bucket или official lifecycle;
5. при source conflict карантинится только затронутый candidate;
6. TP25/50/90 сохраняется до upgrade, overlapping стратегии не складываются;
7. probability/value gate остаётся отдельным и не ослабляется этим winner-like
   screenshot.

До forward-проверки этот ремонт имеет статус `not_tested`. Текущие Cycle 6 и
официальные settlement не переписываются задним числом.

## Learning fingerprint

- `case_id`: `tel-aviv-2026-08-17-market-31c-fast-source-32c-conflict-30c-slot-lock`
- `weather_regime`: morning heating / reached 31 / conflicting operational 32
- `information_trigger`: max29→30→31 with repeated YES31 books
- `market_behavior`: 32°C long leader, late rotation to 31°C near 100%
- `entry_mechanism`: station-max jump receipt; no actual entry
- `failure_mode`: fixed-$1 minimum + wrong-token slot lock + source-role leak
- `opportunity_status`: captured causally, fixed-$1 not executable, adaptive entry counterfactual only, official pending
- `closest_prior_pattern`: Mexico/San Francisco wrong-token lifecycle lock
- `repair_hypothesis`: unified lifecycle v2 with adaptive minimum and strict settlement-authority barrier
