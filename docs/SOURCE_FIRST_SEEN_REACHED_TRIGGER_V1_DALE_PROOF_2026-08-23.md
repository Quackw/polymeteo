# Source First-Seen Reached Trigger V1 — Dale Proof — 2026-08-23

## Простой итог

У LLBG/Tel Aviv модель не думала семь минут. Новый максимум попал в
канонический first-seen в `08:54:31Z`, но минутный pull на server68 получил
предыдущее поколение, а уже начавшийся полный сбор стаканов завершился без
нового максимума. Следующий шанс появился только на штатном пятиминутном
проходе. Основная потеря была в расписании между серверами, а не в погодной
формуле, корзине или Transition V2.

## Что изменено

- Добавлен `work/check_source_first_seen_reached_trigger_v1.py`.
- После каждого успешно проверенного executor-state pull запускается лёгкий
  gate.
- Gate требует точного совпадения health-guarded и executor identity, доказанный
  first-seen clock, текущую температуру на новом station-day high-water и
  отставание канонического ladder high-water.
- Только при выполнении всех условий gate запускает уже существующий
  `weather-temperature-ladder-books.service`.
- Новый владелец стакана, proposal, позиции или PnL не создан.

## Activation boundary

`SOURCE_FIRST_SEEN_REACHED_TRIGGER_V1_20260823T103306Z`

Только естественные reached-события после этой границы могут доказывать
фактическую задержку ремонта.

## Dale Proof

### PROVEN

- Runtime identity: server68 = `68.183.9.4:/opt/weather-hunt/new-chat`,
  server174 = `174.138.0.113:/opt/polymeteo_executor`.
- LLBG chronology before repair:
  - source observation: `08:50:00Z`;
  - canonical first seen: `08:54:31Z`;
  - weather snapshot: `09:00:36Z`;
  - edge evaluation: `09:01:52.741222Z`;
  - first-seen → edge: `441.741222s`.
- Existing minute publish/pull phases could deliver the previous generation
  immediately before the five-minute ladder pass.
- Technical canary 1: no new high-water, gate exited by `ExecCondition=1`, and
  the ladder `InvocationID` did not change.
- Technical canary 2: on an isolated copy with canonical 31°C and exact proven
  source 32°C, gate selected only `LLBG|2026-08-23`; runtime was not mutated.
- Automatic minute passes at `10:33`, `10:34`, `10:35Z` skipped correctly when
  there was no exact new high-water.
- The new entrypoint hash is registered in both runtime manifests.
- Trading mutations: `0`.

### PARTIAL

- The deterministic five-minute scheduling hole is closed architecturally.
- Actual `first_seen → edge <= 5 minutes` is not yet a forward fact; it needs
  two independent natural station-days after the boundary.

### NO_EVIDENCE / UNPROVEN

- Natural forward canary: `0/2` at activation time.
- No claim about increased paper profit, hit rate, TP or settlement is made.

### CONTRADICTED

- The earlier interpretation that Transition V2 itself consumed about seven
  minutes is contradicted. Its downstream part after the causal weather
  snapshot was much shorter; the main delay was before that snapshot.

## Tests

- Targeted repair/source/latency/systemd scope: `29 passed`.
- Manifest overlap additions: `9 passed`.
- Full project suite: `6081 passed, 29 skipped, 1 failed`.
- The single full-suite failure is the already-existing broad dirty-package
  hash freeze mismatch in `test_server68_runtime_dependency_closure...`; the
  new entrypoint-specific manifest checks pass.

## Runtime health

- Ladder and executor pull: successful.
- RAM: about 2.8 GiB available.
- Swap: about 44 MiB used of 2 GiB.
- Disk: 80% used, projected below the 88% warning boundary by UTC midnight.
- Three existing health alarms remain: stale `PAPER_EVIDENCE_HEALTH.json` and
  three pre-existing manifest hash mismatches. They were not caused or hidden
  by this repair.

## Что намеренно не менялось

Weather formula, remaining heat, exact-next selector, FULL/SIMPLIFIED,
thresholds, sizing, TP, owner, positions, current cohort, PnL accounting,
live trading, orders, risk and Telegram.

## Rollback

Backup:

`/opt/weather-hunt/backups/source-first-seen-reached-trigger-v1-20260823T1032Z`

Rollback removes only the new pull drop-in/unit/script, restores the two
manifest files from this backup, runs `systemctl daemon-reload`, and leaves the
original five-minute ladder timer untouched.

## Влияние на входы и прибыль

- Количество paper-входов: напрямую не меняется.
- Выбор корзины: не меняется.
- Исполнение: тот же полный причинный стакан может прийти раньше.
- TP: не меняется.
- Доказательство прибыли: улучшается причинная хронология, но сама прибыль этим
  ремонтом не доказана.

