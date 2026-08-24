# Pending Exact Claim Reschedule v1 — Dale Proof — 2026-08-24

## Простой итог

Новый reached мог появиться, пока полный ladder collector уже работал.
`systemctl start` для уже активной oneshot-службы корректно не запускал второй
процесс, но claim считался использованным навсегда. Следующий свежий generation
ждал обычный timer, что дало фактические задержки 10–31 минут.

## Repair

- Claim по-прежнему создаётся один раз и не переписывается.
- Пока exact station/date/observation/clocks/previous/new max не дошли до
  canonical ladder high-water, неизменный claim можно повторно поставить на
  запуск при следующем минутном executor pull.
- Systemd не допускает параллельный второй экземпляр того же collector.
- Любое изменение immutable identity получает
  `source_observation_claim_identity_changed` и не запускается.

## Boundary

- `PENDING_EXACT_CLAIM_RESCHEDULE_V1_20260824T072742Z`.
- Backup:
  `/opt/weather-hunt/backups/pending-claim-reschedule-v1-20260824T072720Z`.

## Dale Proof

### PROVEN

- Старые LLBG/UUWW runtime timestamps показывают claim раньше atomic на
  10–31 минут.
- Unit contract запускает ladder через `systemctl start`; повторный start во
  время active run не создаёт второй процесс.
- Regression tests доказывают повторную постановку только exact pending claim
  и fail-closed при изменении causal identity.
- Совместный targeted scope: `89 passed`.
- Full suite: `6090 passed`, `29 skipped`, `180 subtests`; единственный failure
  — уже существующие hash mismatches других файлов большого dirty package в
  общем server68 closure test.
- Установленные Server68 hashes совпадают с локальными; executor/ladder timers
  active, executor pull result success/restarts 0.

### PARTIAL

- Fresh post-boundary end-to-end latency acceptance пока `0/2`: после новой
  boundary ещё нет двух независимых reached station-day.
- Первый clock-boundary event FACT был accepted exact-book, но его общий путь
  observation `07:20:43Z` → edge `07:27:16Z` занял около 6m33s и относится к
  другому request producer, поэтому не доказывает этот trigger repair.

### NO_EVIDENCE

- Нет официального результата RKPK/Пусан 2026-08-24.
- Нет основания размечать 34→35 отрицательной official строкой.

### CONTRADICTED

- Предыдущая надежда, что одного первичного start достаточно при любом
  состоянии ladder unit, опровергнута runtime ordering.

## Safety / rollback

- Trading mutations `0`; model/bucket/sizing/TP/owner/PnL не менялись.
- Live/orders/risk/Telegram выключены.
- Rollback: вернуть trigger script и manifests из backup; claim state и
  исторические строки не переписывать.
