# Operational Edge divergence bridge repair V1

## Найдено

`OPERATIONAL_EDGE_SHADOW_V1` читал все post-boundary Canary 1 карточки как
FAST-кандидаты. На первой проверке Server68 35 обработанных карточек оказались повторными
поколениями одного `LLBG|2026-08-25|31→33°C` события. Их atomic request имел
`source_first_seen_status=NO_EVIDENCE` и
`trigger_source=same_station_aviation_high_water`, поэтому строгая проверка
правильно вернула `FAST_PAIR_IDENTITY_INVALID` и пары остались `0`.

В то же время доказанные WU-vs-authoritative события Парижа, Мадрида, Милана,
Панамы и Мехико сохранялись в отдельном `source_divergence_shadow_v1`, но этот
state не был входом FAST/CONTROL эксперимента.

## Исправлено

- FAST-вход теперь только `proof_eligible` post-boundary divergence-event.
- Стакан берётся исключительно из первого immutable `FAST_OPEN` snapshot для
  exact `FAST X + 1` token.
- Identity требует точные provider/station/date/variable/unit/bucket/token,
  book hash и совпадающий causal clock.
- FULL model разрешён только из карточки, которая уже существовала не позже
  `FAST_OPEN` и совпадает по station/date/reached/target/token.
- Доставка такой уже причинной карточки может ожидаться не более 300 секунд.
  Позднее рассчитанная карточка запрещена как hindsight.
- Повторные Canary generations больше не считаются FAST-кандидатами.
- Health отдельно показывает proof divergence events, causal model matches,
  pending delivery и `FAST_CAUSAL_MODEL_CARD_MISSING_AT_OPEN`.

Новая forward boundary:
`OPERATIONAL_EDGE_DIVERGENCE_BRIDGE_V1_20260825T173000Z`.

## Не изменено

Transition V2, FULL/SIMPLIFIED формулы, выбор корзины, thresholds, sizing, TP,
основные owners/positions/PnL не менялись. Live/orders/risk/Telegram выключены.
К моменту установки накопилось 45 таких отказов. Они сохранены агрегированно
как `legacy_diagnostic_receipt_count=45` и назад не пересчитываются.

## Установка и проверка

- Server68 установлен в `2026-08-25T17:34Z`.
- Узкий backup:
  `/opt/weather-hunt/backups/operational-edge-divergence-bridge-v1-20260825T173500Z`.
- Первый штатный цикл после установки завершился успешно.
- Новый state использует contract
  `OPERATIONAL_EDGE_DIVERGENCE_BRIDGE_V1_20260825T173000Z`.
- Post-boundary proof events: `0`; pairs: `0`. Это ожидаемый честный результат:
  старые события не перенесены через boundary.
- Input coverage: `PROVEN`; legacy Canary FAST input: disabled.
- Runtime topology: `117/117 PROVEN`; runtime identity: `267/267 PROVEN`.
- Paper evidence health: `NEEDS_EVIDENCE`, целевых `BROKEN` нет.
- Full suite: `6188 passed`, `29 skipped`, `180 subtests passed`.
- Shadow health фиксирует trading mutations `0`.

## Приёмка

После установки требуется новый естественный proof divergence-event. Готовая
пара должна доказать:

`divergence event → exact FAST_OPEN token/book → causal FULL card at or before FAST_OPEN → FAST evaluation → later authoritative CONTROL book`.

До такого события результат эксперимента остаётся
`ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE`.
