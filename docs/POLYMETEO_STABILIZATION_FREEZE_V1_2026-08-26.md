# Polymeteo Stabilization Freeze V1 — 2026-08-26

## Решение

Boundary: `POLYMETEO_STABILIZATION_FREEZE_V1_20260826T164000Z`.

После этой границы текущая Transition V2 paper-цепочка заморожена. До
достижения доказательной выборки запрещены изменения модели, вероятностей,
value threshold, exact-next, sizing, minimum `$1`, fees, owner semantics, TP и
lifecycle policy.

Разрешены только узкие ремонты пяти классов:

- `DELIVERY_GAP`;
- `SOURCE_IDENTITY`;
- `EXACT_BOOK_IDENTITY`;
- `LIFECYCLE_DELIVERY`;
- `TRUE_HEALTH_FAILURE`.

Любое изменение одного из 13 защищённых artifacts без новой явной boundary
даёт `STABILIZATION_FREEZE_DRIFT`. Natural Paper Bridge не создаёт новые
paper-entry, а lifecycle observer не публикует новые mark/TP события, пока
identity closure не восстановлена. Наблюдательные источники продолжают
собирать raw/atomic evidence.

## Цели выборки

- минимум `3` полностью строгих завершённых paper TP;
- предпочтительно `5` полностью строгих завершённых paper TP;
- минимум `30` независимых station-day после boundary;
- `delivery_gaps = 0`;
- freeze integrity `PROVEN`.

Строгая завершённая сделка обязана иметь post-boundary entry, exact token,
причинный ask ladder, `$1 AND order_min_size`, fee, непрерывное exact-token
lifecycle evidence и точный bid exit. Старые сделки не засчитываются.

Независимость station-day считается только один раз по `station + local_date`.
Повторные reached-step и refresh одного дня остаются видимыми, но не увеличивают
размер независимой выборки.

## Автоматический статус

Отдельный observer публикует:

- `strict_entries`;
- `strict_completed_trades`;
- `independent_station_days`;
- `decision_ready_station_days`;
- `delivery_gaps`;
- `freeze_integrity`;
- `conclusion_allowed`.

Пока обе цели не достигнуты, статус — `NEEDS_EVIDENCE`, а действие —
`FREEZE_AND_COLLECT`. Это не ошибка и не повод менять модель.

## Безопасность

- live trading: off;
- real orders: off;
- production risk: off;
- Telegram influence: off;
- historical PnL rewritten: false;
- существующие позиции и owners не изменяются установкой границы.

## Installation proof

- freeze integrity: `13/13 PROVEN`;
- initial progress: strict completed `0/3` (preferred `5`), independent
  station-days `0/30`, delivery gaps `0`;
- action: `FREEZE_AND_COLLECT`, conclusion allowed: `false`;
- bridge, lifecycle и freeze status canary: exit `0/SUCCESS`;
- runtime identity: `287/287 PROVEN`;
- topology: `120/120 PROVEN`, shared writers `0`;
- failed units: `0`, paper health BROKEN checks: `0`;
- owners/positions: `48/48`, new entries/TP/marks: `0/0/0`;
- paper state SHA-256 до/после:
  `44800790f8b6b9f031bce3a882a5526665444e43718a8823c1a0d1fe2d12caea`;
- focused tests: `88 passed`; full suite: `6257 passed`, `29 skipped`,
  `180` subtests;
- backup:
  `/opt/weather-hunt/backups/polymeteo-stabilization-freeze-v1-20260826T164000Z`.

Первый canary выявил только namespace-путь нового read-only отчёта: systemd
проверял ещё не созданный дочерний output-каталог до `ExecStartPre`. Запись
разрешена на уже существующий parent `outputs`, после чего canary и общий
health стали зелёными. Торговая цепочка этим ремонтом не изменялась.
