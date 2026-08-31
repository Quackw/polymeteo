# Polymeteo — переходный handoff для нового чата, 2026-08-29

## Edge Lab fail-open V1 — 2026-08-30, 07:27Z

- Edge Lab полностью вынесен из critical path Server68. Runtime reverse graph
  не содержит critical consumers у remote request/pull; старый локальный heavy
  timer выключен, fallback compute на Server68 отсутствует.
- SSH/SCP имеют timeout, максимум три попытки и короткий backoff. Ошибка Edge
  записывается отдельно (`BROKEN`, failures, last-good generation/age), а
  dedicated status 20 не создаёт failed critical unit.
- Generation сначала полностью скачивается в private incoming, затем проходит
  request/generation/path/size/SHA256 validation и лишь после этого атомарно
  устанавливается и публикуется. Partial/corrupt/hash mismatch сохраняют
  current good.
- Fail-open canary: только pull получил недостижимый `192.0.2.1`; ровно три
  timeout, Edge health `BROKEN`, systemd success/status 20, canonical hashes
  неизменны. Transition V2 lifecycle естественно продолжил работу.
- Следующий natural `:21 → :23 → :25` без ручного вмешательства создал request
  `9379134d...`, compute generation `edge-lab-9379134d...` и автоматически
  вернул pull health в `PROVEN`, failures `0`; добавлено пять shadow events.
  Latency cards `76 → 81`, прежних over-SLA по-прежнему `6`, gaps `0/0`.
- Identity `502/502 PROVEN`; topology hashes `133/133`, shared writers `0`,
  Edge Lab failed units `0`. Общий fleet остаётся честно BROKEN из-за прежних
  latency/monitor tails, не из-за Edge Lab.
- Full suite `6510 passed, 29 skipped, 182 subtests`. Proof:
  `docs/EDGE_LAB_FAIL_OPEN_V1_2026-08-30.md`. Backups:
  `/opt/weather-hunt/backups/edge-lab-fail-open-v1-20260830T065534Z`,
  `/opt/polymeteo_backups/edge-lab-fail-open-v1-20260830T065534Z`.
- Model, Transition V2/exact-next, filters, sizing, fees, TP, risk,
  owners/writers, positions/PnL, live/orders/Telegram не менялись.

## Healthcheck authority + observer-timeout closure — 20:10Z

- Legacy failed-unit tail Server68 закрыт без false green. Healthcheck теперь
  отвечает только за liveness двух observer-loop; paper/fleet `BROKEN` или
  `NEEDS_EVIDENCE` остаётся явным warning и сохраняет собственную authority в
  артефактах и deadman, но больше не вызывает рекурсивный collector recovery.
- Отдельно пойман natural timeout derived
  `build_execution_timing_proof_board` на 30s, ранее перезапускавший весь
  observer. Только этот derived step переведён в warning; unknown/combined
  failures, source failure и stale loop остаются fatal. Production canary:
  derived timeout `warning`, unknown required timeout `error`.
- Первый natural generation увидел временные AppleDouble `._*.py` metadata.
  Четыре 163-byte файла recoverably перенесены в backup; fresh integrity audit
  имеет `bad_python=0` и только ожидаемый hardening block. Guard ужесточён и
  больше не может скрыть никакой дополнительный blocker.
- Restricted storm pull повторно ловил SSH `255` на единственной попытке.
  Теперь есть две bounded attempts с задержкой 1s и прежний fail-closed после
  исчерпания budget; canonical/installed unit совпадают. Canary и два
  последующих natural pull успешны, по 50 rows.
- Отдельный failed unit temperature-capture оказался clock-bug verifier, а не
  corrupt snapshot/OOM: свежий US snapshot старел примерно с 7.9 до `10.028`
  минут, пока 90-MB primary читался под `CPUQuota=5%`. Freshness теперь
  считается на начало чтения каждого файла, но atomic replacement по-прежнему
  использует post-read clock. Canary `PASS`, age `2.067/4.642` min; следующий
  независимый timer cycle также `PASS` при неизменном `MemoryMax=100M`.
- Healthcheck canary и natural cycles exit `0`; failed units `0`; topology
  `121 PROVEN / 2 NO_EVIDENCE / 0 BROKEN`, alarms `0`, shared writers `0`;
  identity `502/502 PROVEN`. Full suite `6501 passed, 29 skipped, 182 subtests`.
- E2E: post-boundary latency `8/8 <=300s`, max около `155.35s`, gaps `0`,
  source/routes `102/102`; Transition `349` valid atomic transitions/cards,
  `403` eligible receipts, trading mutations `0`. Airport accounting:
  `39` proven settled positions, canonical realized PnL `1.81208278`, legacy
  epochs quarantined.
- Оба deadman `PROVEN`; Server68 disk `83.928%`, rollover projection `85.225%`;
  Server174 executor active, `NRestarts=0`, 51 city, stale city/source `0`.
- Финальный audit поймал новый disk warning Server174 `80.072%`: причиной
  оказался приём нескольких GiB сохранённого cold evidence Server68. Evidence,
  active `1611Z` и rollback `0920Z` не тронуты. Existing proof-gated pruner
  удалил только `25,294` повторно SHA256-проверенных duplicates
  (`450,039,813` bytes) из восьми старых inactive releases; unique сохранены,
  все receipts recoverable. Disk снова ниже 80%. Audit/receipts:
  `/opt/polymeteo_cold_archive/server174/operations/20260829T2005Z_inactive_release_dedup_v2`.
- Server68 затем дал rollover projection `88.132%` при warning `88%`.
  Active journals и 1.7-GiB historical rollback tree не тронуты. Тем же
  proof-gated pruner удалены только `15,157` SHA256-identical files
  (`295,327,818` bytes) из пяти старых 2026-08-17 inactive releases; unique,
  active `1015Z` и свежие rollback releases сохранены. Recoverable receipts:
  `/opt/weather-hunt/backups/20260829T2010Z_inactive_release_dedup_v1`.
  Topology audit обнаружил один legacy unit, pinned на duplicate-файл внутри
  `20260817T2022Z`; точный файл 12,363 bytes восстановлен из active retained
  copy (`4fb9ec68...`). Fresh topology снова
  `121 PROVEN / 2 NO_EVIDENCE / 0 BROKEN`.
  Следующий natural deadman Server68 `PROVEN`: current `84.154%`, projection
  `87.66%`, incidents `0`. Server174 также прошёл требуемые два clean cycle,
  `PROVEN`, alert закрыт.
- Fleet остаётся честно `BROKEN/RED` только из-за 24-hour OOM evidence window.
  Последний старый OOM `2026-08-29T15:18:15Z`; окно не сбрасывать, оно может
  стать доказанным только после `2026-08-30T15:18:15Z`.
- Rollback:
  `/opt/weather-hunt/backups/20260829T1935Z_healthcheck_authority_v1`,
  `/opt/weather-hunt/backups/20260829T1940Z_observer_timeout_authority_v1`,
  `/opt/weather-hunt/backups/20260829T1947Z_integrity_classifier_v1`,
  `/opt/weather-hunt/backups/20260829T1952Z_storm_pull_retry_v1`,
  `/opt/weather-hunt/backups/20260829T1957Z_temperature_health_clock_v1`.
  Proof:
  `docs/SERVER68_HEALTHCHECK_AUTHORITY_AND_OBSERVER_TIMEOUT_V1_2026-08-29.md`.
  Строго не менять model, Transition semantics, exact-next, filters, sizing,
  fees, TP, owners, positions, PnL, live, orders, risk и Telegram.

## NOAA source→request fast path closure — 19:24Z

- Главный pre-request ремонт закрыт. Новый bounded source-only projection
  запускается после двухминутного official US collector, повторно использует
  canonical ladder builder/state baseline, делает `0` CLOB book fetches и
  пишет только отдельный shadow snapshot. Canonical bridge/request writer и
  atomic book writer остались единственными и используют прежний lock.
- Boundary:
  `SERVER68_NOAA_SOURCE_FAST_PATH_V1_20260829T191600Z`. Два независимых
  natural события KATL/KAUS: source→request `19.776461s/21.120125s`,
  request→book `3.548522s/3.608761s`, total `23.324983s/25.0s`.
  Canary `2/2 <=300s`, `0 >300s`, max `25.0s`, gaps `0`, trading mutations
  `0`. Старые breaches сохранены до boundary.
- Full-ladder equivalence: interval rosters `77/77`; canonical state SHA не
  менялся; fast cycle `0` CLOB fetches. Requests `7481→7483`, обе новые
  карточки `PROVEN`. Runtime identity `500/500 PROVEN`.
- Полный suite: `6491 passed, 29 skipped, 182 subtests`; boundary/fleet tests
  `30 passed`. Backup:
  `/opt/weather-hunt/backups/20260829T1918Z_source_fast_path_v1`.
- Latency repair зелёный, но весь fleet пока честно `BROKEN`: topology gate
  сохраняет три старых OOM в 24-hour окне и видит посторонние failed units.
  Не сбрасывать это доказательство. Оба deadman `PROVEN`; Server174 executor
  active, `NRestarts=0`.
- Полное доказательство:
  `docs/SERVER68_NOAA_SOURCE_FAST_PATH_V1_2026-08-29.md`.
- Следующий ход: накапливать post-boundary natural cards; отдельно разбирать
  topology/legacy failed-unit хвосты. Model, Transition semantics, exact-next,
  filters, sizing, TP, owners, PnL, live, orders, risk и Telegram не менять.

## Owner-blocked C-contour closure — 18:35Z

- Full-journal reread в `transition_v2_owner_blocked_shadow_v1` закрыт
  durable byte-offset projection. Baseline: `391,473` rows / `205.3 MB`,
  `557s / 51.171 CPU-s`, `723 MB` swap. Natural catch-up: `660` rows,
  `121s / 12.021 CPU-s`, `84.7 MB`, swap `0`, то есть CPU ниже примерно на
  `76.5%`.
- Offline replay дал byte-equal state и semantically equal report. Production
  projection `PROVEN`; main owner/position/PnL и live-order mutations `0`.
- Новая latency boundary:
  `SERVER68_OWNER_BLOCKED_INCREMENTAL_PROJECTION_V1_20260829T183200Z`.
  Старый CYYZ breach `363.062499s` сохранён в истории; новый cohort пока
  `0` карточек, поэтому статус честно `NEEDS_EVIDENCE`, gaps `0`.
- Identity `495/495 PROVEN`, source/routes `102/102`. Fleet остаётся RED только
  из-за обязательного 24-hour post-OOM topology window. Failed units `0` на
  обоих серверах, оба deadman `PROVEN`.
- Full suite: `6488 passed, 29 skipped`. Rollback:
  `/opt/weather-hunt/backups/owner-blocked-lifecycle-incremental-projection-v1-20260829T1822Z`.
- Дальше: дождаться независимых natural cards после boundary и только затем
  брать следующий отдельно измеренный C-контур. Model, Transition semantics,
  sizing, TP, owners, PnL, live, orders, risk и Telegram не менять.

## Closure update — 17:55Z

- Fahrenheit atomic mismatch закрыт interval-aware validation. Естественные
  KORD и KAUS requests стали `PROVEN`, exact book около `3.45s/3.06s`, pending
  queue вернулась к `0`.
- Source-divergence C-контур сжат без потери evidence: hot state
  `54.75MB -> 4.55MB`, natural cycle `472s / 42.8 CPU-s -> 19s / 1.893 CPU-s`,
  report semantics равны, trading mutations `0`.
- Boundary
  `SERVER68_ATOMIC_INTERVAL_AND_C_COMPACTION_V1_20260829T173124Z`: первая
  независимая карточка `1/1 <=300s`, source-to-book `164.427406s`, gaps `0`.
  Runtime identity `495/495`, source identities/routes `102/102`.
- Fleet всё ещё честно `BROKEN/RED`: единственный hard failure — topology
  `NO_EVIDENCE` из-за обязательного 24-часового stability window после двух
  исторических kernel OOM. Текущих failed units `0`; окно не сбрасывать.
- Server68 deadman `PROVEN`, disk около `82.207%`, projection `83.537%`.
  Ошибка retention-аудита с internal symlink dependency полностью откатана из
  проверенного cold archive; последующие atomic/reprice/healthcheck успешны.
- Финальный suite: `6486 passed, 29 skipped`. Следующий ремонт — измеряемый
  `transition_v2_owner_blocked_shadow_v1`/full-journal C-контур. Строго не
  менять model, Transition semantics, sizing, TP, owners, PnL, live, orders,
  risk и Telegram.
- Полное доказательство:
  `docs/SERVER68_ATOMIC_INTERVAL_AND_C_COMPACTION_CLOSURE_V1_2026-08-29.md`.

## Atomic pending retry repair — 16:35Z

- Boundary `ATOMIC_PENDING_RETRY_BOUND_V1_20260829T163356Z` keeps fresh exact
  requests unchanged but bounds old pending work to one request and one
  capture attempt per quote-cache generation, with fair queue rotation.
- Two natural cache canaries fell from about `52-56s / 7.7-8.8 CPU-s` to
  `9-10s / 2.176-2.210 CPU-s`; both pending requests remain explicit,
  `BROKEN=0`.
- Freeze and identity are `PROVEN`; topology `0 BROKEN`, shared writers `0`.
  Full suite: `6483 passed, 29 skipped, 182 subtests passed`.
- Do not call latency repaired yet. Fleet remains cumulative `BROKEN`, `15/46`
  over `300s`; no natural card has a source-first-seen clock after this new
  boundary yet. Wait for forward evidence without resetting history.

## Runtime stabilization update — 16:22Z

- Implementation checkpoint is commit
  `3ea8618a7b60a341a78da57ac9a6905f972d6a9e` on
  `codex/server68-resource-latency-v1`.
- Server68 paper lifecycle full-reread/OOM is repaired with an incremental
  byte-offset SQLite projection. Initial build scanned `129425` rows; a no-op
  canary scanned `0`; later natural cycles used about `1.2-1.5 CPU-s`, with no
  new OOM, no new entries and no live mutations. Runtime identity is
  `495/495 PROVEN`; topology has `0 BROKEN`; deadman is `PROVEN`.
- A later topology audit found only an identity-registration gap for the
  already-running executor connection hub. Its exact installed SHA is now
  pinned as an external supervisor entrypoint; no service was restarted and
  no runtime behavior changed. Fresh identity is `495/495 PROVEN`; topology is
  `119 PROVEN`, `4 NO_EVIDENCE`, `0 BROKEN`, shared writers `0`.
- Server68 disk is about `86%`; current projection `88.046%` is just over the
  `88%` warning boundary but below the `92%` critical boundary. Do not truncate
  active current-day journals. Use only the existing proof-gated sealer or the
  closed-day rollover archive.
- Server174 disk duplicate debt was repaired using SHA256-retained-copy proof:
  `6.53 GB` pruned from inactive release `20260731T182500Z`, unique files kept,
  disk now about `74-75%`, deadman `PROVEN`. Audit/receipt live under
  `/opt/polymeteo_cold_archive/server174/operations/20260829T160000Z_inactive_release_dedup_v1/`.
- A real Server174 executor crash was also repaired: nested `datetime` values
  in source high-water observations are normalized to ISO before JSON hashing
  and persistence. Active immutable release is `20260829T1611Z`; executor is
  active with `NRestarts=0`; synthetic production-function canary passed.
- Full suite: `6481 passed, 29 skipped, 182 subtests passed`.
- Do not call the whole fleet green: latest fleet health is still `BROKEN`
  because `14/45` post-boundary cards exceed `300s`. Delivery gaps remain `0`;
  exact request-to-event is short; the remaining tail is before request.
  Next work is a measured Server68 timer-storm/pre-request serialization
  repair. Do not change the model, Transition V2, exact-next, sizing, fees,
  TP, owners, positions, historical PnL, live, orders, risk or Telegram.

Этот файл — компактная точка входа. Новый агент сначала должен полностью
прочитать:

1. `docs/CHAT_HANDOFF_2026-08-29.md`;
2. `docs/HANDOFF_CURRENT.md`;
3. `docs/SERVER68_CRITICAL_PATH_LOAD_AUDIT_2026-08-29.md`;
4. `docs/MODEL_CONTEXT_12_EVENT_AUDIT_2026-08-29.md`;
5. `docs/SERVER68_SERVER174_BALANCE_CLOSURE_V2_2026-08-29.md`.

После этого обязательно выполнить read-only ориентацию:

```bash
python3 -B scripts/verify_runtime_orientation.py --surface daily_pnl
python3 -B scripts/verify_runtime_orientation.py --surface executor_health
```

Не выбирать сервер из памяти или старого отчёта.

## Каноническая архитектура

- Server68 — единственный authoritative owner для observation/reached,
  causal/atomic capture, Transition V2, cards, paper owners, lifecycle,
  settlement и PnL.
- Server174 — bounded compute для forecast/shadow/research. Он публикует
  immutable generations с SHA256, которые Server68 проверяет и потребляет.
- Shared writers: `0` по последней доказанной balance closure.
- Текущая Git-ветка: `codex/server68-resource-latency-v1`.
- Родительская переходная точка:
  `codex/missed-ledger-projection-v1` / `ec17dcf60e6f1563cf244d7d7a930f71b7985261`.
- Канонический checkpoint-tag после reconciliation:
  `checkpoint/polymeteo-2026-08-29-handoff-v2`. Точный commit всегда получать
  через `git rev-list -n 1 checkpoint/polymeteo-2026-08-29-handoff-v2`.
- Canonical remote: `https://github.com/Quackw/polymeteo.git`.
- Финальный hash переходного commit надо получать через `git rev-parse HEAD`;
  сам handoff намеренно не хранит циклическую ссылку на содержащий его commit.

## Что доказано к переходу

### Source → exact book → card

- Актуальная latency boundary:
  `EXACT_CAUSAL_METAR_CLOCK_V1_20260829T074800Z`.
- После неё: `17/17` измеримых естественных карточек получили causal book не
  позднее 300 секунд; over-SLA `0`.
- Bridge delivery gaps `0`, canary delivery gaps `0`.
- Exact HTTP/CLOB не является главным bottleneck: после старта capture его
  p50 около `3.3 s`, p95 около `27.2 s`.
- Главный устойчивый bottleneck:
  `source_first_seen → request_created`, p50 `165.8 s`, p95 `220.6 s`.
- LIMC `27→28` доказал настоящий локальный tail: request ждал atomic worker
  `119.629 s`, предыдущий worker исчерпал 120-second timeout, а sysstat в
  окне показал run queue `21` и load `26.90`.

### Server68 resources

- Server68 имеет `2 vCPU / 3.8 GiB RAM`.
- CPU PSI `some` около `99%`; оба CPU практически полностью заняты.
- Текущий load в canary был около `12–14`, queue значительно выше двух CPU.
- Активен swap; memory/IO pressure усиливает scheduler latency.
- После latency boundary systemd запускал до `66 weather-* jobs/minute`.
- Это доказанный thundering herd, а не просто косметический load average.

### Fleet/model context

- Fleet source identity и transition routes: `102/102` доказаны.
- Fleet health: `AMBER / NEEDS_COVERAGE`, а не GREEN.
- Причина AMBER — `12` строк model-context = шесть cold-start stations × две
  market dates. Это `EXPECTED_MISSING`, не потерянные cards и не runtime gap.
- Классификация 12 строк:
  `EXPECTED_MISSING=12`, `TRUE_COVERAGE_GAP=0`,
  `RECOVERABLE_EVIDENCE=0`.
- Frozen profiles нельзя backfill задним числом. Legitimate путь — новая
  versioned model-history boundary после накопления causal station-days.
- ZSJN имеет отдельный upstream хвост
  `atomic_event_source_incomplete`; его не смешивать с cold-start context.

### Placement/retention

- Edge Lab и Source Lead compute уже остаются на Server174 через immutable
  generations.
- Retention удалил более 2 GiB проверенных старых generations, не меняя ready
  outputs.
- Server68 authoritative causality/economy не переносилась.
- Следующий offload разрешён только для отдельно доказанного immutable-input
  research-кандидата.

## Главный следующий ремонт

Первый технический шаг уже установлен отдельной boundary
`SOURCE_TRIGGER_FULL_LADDER_DECOUPLE_V1_20260829T114800Z`: два source-trigger
unit больше не запускают полный 1,760-token ladder после canonical bridge.
Full ladder остаётся на пятиминутном timer; exact atomic и request writer
остаются единственными. Installation technical canary был `PROVEN`, но
расширенная natural-выборка к `2026-08-29T14:43Z` опровергла latency
acceptance: `10` строгих измеримых cards, `6 <=300s`, `4 >300s`, max `443s`,
delivery gaps `0`. Главный хвост снова находится до request; exact capture
после request остаётся коротким. Fleet health сейчас `RED / BROKEN`, topology
`BROKEN`, а Server68 также зафиксировал два memory-cgroup OOM и критическую
disk projection. Следующий offload не активировать до отдельного ремонта и
нового natural proof. Proof:
`docs/SOURCE_TRIGGER_FULL_LADDER_DECOUPLE_V1_2026-08-29.md`.

Модель не менять. Нужен отдельный узкий resource/latency repair:

1. устранить thundering herd вокруг единственного canonical atomic worker;
2. сохранить exact atomic как единственного writer;
3. по одному вынести C-контуры на Server174 через
   `immutable generation + SHA256 → Server68 consume`;
4. первые кандидаты: Source Divergence, Owner Blocked research,
   Reprice/Flip reporting;
5. full ladder не удалять — развести его с event-driven exact atomic;
6. заменить полные перечитывания card journals инкрементальными projections;
7. после каждого шага ждать natural canary и сравнивать p50/p95/max,
   delivery gaps, shared writers и paper-state hash.

Реалистичный первый резерв: `60–120 s` в latency tail. Покупка CPU до
завершения этой разгрузки не доказана необходимой.

## Что нельзя смешивать или менять

- Model formulas, calibration, Transition V2, reached semantics, exact-next,
  filters, $1 sizing, fee, TP и owner rules заморожены.
- Не переписывать исторические позиции или PnL.
- TP realized, open mark и official settlement показывать раздельно.
- Source Lead/Operational Edge/Source Divergence/new-tech ensemble — shadow,
  не основной PnL.
- Не создавать shared writers и не передавать causal capture через mutable
  `latest.json`.
- Live trading, orders, risk и Telegram остаются выключенными.

## Открытые хвосты

- Server68 в конце read-only resource audit показывал один failed unit:
  `polymeteo-deadman-68.service`. Не маскировать; сначала диагностировать.
- Synoptic trial наблюдается только в shadow до конца `2026-09-02` по Киеву;
  токен запрещено выводить или коммитить. Цель — доказать возможность
  бесплатной замены публичным NOAA/WRH + AviationWeather.
- В документации есть WeatherBuck retirement/closeout материалы. Перед любым
  новым действием по WeatherBuck заново проверить фактически активные timers:
  resource audit видел `weather-weatherbuck-v2.timer`, поэтому не полагаться
  только на старое слово «retired».
- Не объявлять систему готовой к live до минимум 3–5 полностью строгих
  завершённых paper TP и 30 независимых station-day.

## Новые отчёты в переходном commit

- `docs/SERVER68_CRITICAL_PATH_LOAD_AUDIT_2026-08-29.md`
- `docs/MODEL_CONTEXT_12_EVENT_AUDIT_2026-08-29.md`
- `docs/SOURCE_LEAD_SHADOW_307_83_FORENSIC_AUDIT_2026-08-27.md`
- `docs/SYNOPTIC_CURRENT_ACCESS_47_STATION_AUDIT_2026-08-26.md`
- `docs/WEATHERBUCK_DEEP_DIVE_V1_2026-08-26.md`
- `docs/WEATHERBUCK_CONTROLLED_RETIREMENT_V1_2026-08-26.md`
- новые PSF control cases и обновлённый screenshot registry.

## Проверки локального переходного пакета

- secret-pattern scan новых файлов: совпадений credentials не найдено;
- `market_screenshot_cases.json`: valid JSON;
- новые Python scripts: `py_compile` passed;
- `tests/test_weatherbuck_deep_dive_v1.py` и
  `tests/test_weatherbuck_retirement_readiness.py`: `8 passed`.

Создание этого handoff и resource audit не меняли runtime, модель, paper state
или PnL. Сервисы не перезапускались. Live/orders/risk/Telegram не включались.
