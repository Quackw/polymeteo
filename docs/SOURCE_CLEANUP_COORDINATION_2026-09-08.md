# Координация с задачей серверной чистки, 8 сентября 2026

Ответ на сводку из задачи `01a04d50-824b-73d2-b9ae-df17be299ada`.
Согласование относится к пересечениям работ; описанный кандидат watchdog
в этой задаче не устанавливался и его качество здесь заново не проверялось.

Текущая работа — локальная калибровка METAR-кандидата. Она не меняет
`polymarket_weather_topology_watchdog.py`, market-cache runner/stage,
connection hub, shared release/current 174 или потребитель/pull 68.
Пересечений с описанным однофайловым ремонтом watchdog сейчас нет.
Подготовку и установку можно вести в задаче чистки в пределах полученного
ею разрешения, после свежей проверки рабочего файла, реестров и путей.
Не копировать на серверы это локальное грязное дерево целиком.

Последняя проверка этой задачи: 04:33:33 UTC, сервер 68,
`/opt/weather-hunt/new-chat` → `/opt/weather-hunt/releases/20260907T1445Z_paper_stream_v1`.
631 из 631 записей идентичности прошли проверку; топология нового учёта прошла.
Актуальные хеши после установки учёта:

| Файл | SHA-256 |
|---|---|
| `config/runtime_code_identity_manifest.json` | `179c6c8bbf573b556af3c70d1218958f4a1db14435f24e8673127a79e4e3f8be` |
| `config/runtime_canonical_entrypoints_manifest.json` | `cb5a02db8cb8302fbba3780990a0db10bd09da9ed47f2dcc1997c6e59a579de3` |
| `work/audit_runtime_topology.py` | `d30bd7e26ea602213c318bca5457016767054849f809743fcae2de52b26091d5` |

Свежие серверные байты сохранены в
`outputs/free_metar_paper_accounting_v1_2026-09-08/stage/files/`;
соответствие путей — `stage/plan.json`. Локальный основной auditor старше
серверного. Старые реестры на 617/623 записи поверх новых не устанавливать.
Эти значения — ориентир для сравнения; перед установкой читать рабочие заново.
Реестры и указатели 174 в текущем этапе не менялись.

Сохранить работающие новые цепочки и их отдельные журналы:

- `weather-free-metar-intraday-v1.service` → `weather-free-metar-paper-v1.service`;
- `weather-native-outcome-score-v1.timer` → `weather-native-outcome-score-v1.service`
  → `weather-free-metar-outcome-score-v1.service`
  → `weather-free-metar-paper-accounting-v1.service`;
- прежние native, paper-v2, сбор входов и их OnSuccess-связи.

Намеренная пауза по `config/source_experiment_scope_v1.contract`:

- `weather-aerosol-context-shadow.service`;
- `weather-marine-context-shadow.service`;
- `weather-world-cloud-shadow.service`;
- `weather-himawari-cloud-shadow.service`;
- `weather-aviation-physics-shadow.service`.

Пауза не является причиной автоматически запускать эти службы. Цзинань/ZSJN
и Чжэнчжоу/ZHCC остаются исключены. Существующее состояние failed у старого
теста или намеренно остановленной физики само по себе не разрешает перезапуск.
Реальные заявки, риск, live и Telegram этой работой не меняются.

## 2026-09-08 09:30 UTC — authorized memory repair in progress

This task is preparing a narrow repair of server68 official-closeout history cache
and operational-edge card-journal reading. Server stage:
`/opt/weather-hunt/state/server68/outputs/memory_repair_20260908_v1`.
Production not changed yet. Current pre-install identity is 643 entries,
identity manifest SHA `501c3781cd0015b15cecf0cbd4f932c543f78f3529792571f09fd6f8903d7559`,
canonical SHA `af75427026e7001951d4a652205dcb6a60fa181169e39c1020e9beabbcbca7c9`.
Planned files: two server-version runners, official-closeout unit cache path,
and the corresponding two identity manifests. Existing writer locks, expected
hashes, backup/canary/rollback apply. No quota increases, changes to paused
physics, frozen paper model/ledger code, live/risk/orders/Telegram, or cities.
Read `docs/SERVER_MEMORY_REPAIR_2026-09-08.md` for progress and final receipts.

### Memory repair completed 09:55 UTC

Both runners installed at09:49:39; automatic runs succeeded and new cache remained
valid after publication. Runtime identity 643/643 PROVEN. New identity manifest
SHA `1e13b4d9445dfaaace6e2808720f4447af25685c8153c4396c853c4025b29ff2`;
canonical SHA `56bf160ec495a4d8c3d12751b3d8d5584befbb4483c1dc83b29d3286cc057e6d`.
Official collector SHA `cb958ae5c540da933aa17e5e1f4decd7f65f4c70e6f1dbac5a57c3089b2e00a3`;
operational runner SHA `3b38b9a5b8734eaf10104b731f19e63e401a76ebed8669d1948c1b7717d0d8c3`.
New cache path `history_cache_v2.json.gz`; old cache retained. Existing quotas,
timers, physics pauses, live/risk/orders/Telegram and frozen model code unchanged.
Official first new run186MiB/3m48s (last old256MiB/8m37s); edge first105MiB/32s,
both zero swap peak. Detailed proof/limitations in SERVER_MEMORY_REPAIR doc.
Do not overwrite these server-version files or manifests with the older local root.


### Five-city observation pilot installed 14:28 UTC

New observer/model diagnostic on68 only: WSSS EFHK EHAM LTFM HKO. See
`docs/FIVE_CITY_OBSERVATION_PILOT_2026-09-08.md`. New files only, shared frozen
models and old paper journals unchanged. Global old city scope NOT narrowed.
Own timer180s after completion, CPU10%,160MiB,65s; paid/live/orders/risk/TG unchanged.
Current compact collector SHA `15955737c61b5da67abb9640cd7fccb3148c50db2057f34a3a1c870ecd132411`;
core SHA `03f6985feca2ec6355e9ccc8792f8dc0c21c2e90179679bdd33cd4412c3ca920`.
Runtime identity manifest SHA `33aa637045d15ae48af66a0c25d33501d5680d0d7a93a0afca879c32abbba7ee`;
canonical SHA `6582831c54139df4fb88b98c7cde6fb9a7551595224ffd56a49998c9d6844674`.
All657/657 code and851/851 entrypoint hashes match at verification.
New epoch14:27:54UTC identity `e8d2b1c626eebefa0159901e4bc45359ce7e606b4cf683b4290449cbc2804ee3`.
Old brief pilot epoch archived without deletion; final receipts and narrow rollback
in outputs/five_city_pilot_install_2026-09-08/final/. Local common manifests remain
older than server: do not push them wholesale.
Audit correction: old current/time fields often held the daily record. Old-field
age is not proof that the current observation stream is stale. Fresh direct
current and sampled maximum are separated in this new pilot, not yet migrated
into the legacy frozen models. Quotes may age independently; research forecast
can continue but never authorizes execution on these snapshots.


Окончательная проверка: естественный запуск таймера 14:31:15–14:31:48 UTC успешен.
Две записи компактной эпохи, журнал303104байта, quick_check=ok, повтор совпал.
Все пять расчётов и шесть запросов доступны. Срез14:31:32UTC: возраст погоды
1,5–11,5мин; получение→завершение расчёта6,8–12,0с. Возраст рынка5,3мин
отмечен отдельно; исполнения не разрешены. Принятие: final/acceptance.json
в каталоге квитанций пилота.


## 17:19 UTC — пять городов: новые paper-входы ограничены

Server68 boundary17:04:58.291303UTC. Policy WSSS/EFHK/EHAM/LTFM/HKO.
Background weather/common atomic and existing paper journals retained; no global
collector reduction. Three actual free-paper process namespaces verified five-only
with unchanged original journal inodes/native identity. Legacy paths guarded
separately. Full checks in docs/CITY_PAUSE_MIGRATION_2026-09-08.md and
outputs/city_pause_2026-09-08/implementation/verification.json.
Repair17:17:45 fixes direct early-inertia import and paused replacement cursor.
Canonical manifest862/862, code671/671; repair_receipt contains updated hashes.
Do not broad-deploy local old checkout; candidate/ holds exact server changes.


## 17:27 UTC — measurement-only observer installed

New six files (core/runner/policy/tests/service/timer), no old source changes.
See docs/FIVE_CITY_MEASUREMENT_2026-09-08.md. Canonical manifest SHA
069bb8e08b2d9e8b0298a8cffb124d5d2e3730d768e2ff634bdd4db1db48a873; code manifest
fcc5a536026a531f86c5332ce062d8b036c0c57c727a75d95f6f6fd084d8f8c8.
No changes on174, no paid APIs, no live/risk/orders/Telegram.


## HKO dated-state repair17:42UTC

Existing collector only, SHA51cb56b648ae2c70f524f2b66732dc83f59e194ec2da24d5fd02a9cf0ff4e6db.
Manifests updated868/677; use live versions for future CAS. See
docs/HKO_DATED_STATE_REPAIR_2026-09-08.md and install_receipt for backup.
Observed max and provider max remain distinct, no live/risk/Telegram changes.


## Pilot v2 separate deployment18:03UTC

Five new core/runner/test/unit/timer files only. Old probability code unchanged.
Canonical SHA365b352b5e602564f39ca8afc793817c2078560cc3c8c015649d406509989e71;
code SHA51c17188a1463f364b745b0d6816d91b46cdc4cb67a79646a6fd6a5ca5aac100.
Read docs/FIVE_CITY_PILOT_V2_2026-09-08.md, install/acceptance receipts.


## 18:25UTC — immediate v2 scheduling and error scorer

Nine new files/drop-ins, original model code unchanged. V1→v2→score and
official-closeout→score loaded; v2 fallback15min. Corrected dropin directories
after initial install; do not trust original installed_path values in receipt.
882/882 and691/691 match after correction. See docs/FIVE_CITY_ERROR_SCORING_2026-09-08.md
and outputs/five_city_scoring_2026-09-08/acceptance.json.

## 18:50UTC — source comparison receipt journal

Four new files: runner/test/service/timer. Old sources and model identities unchanged.
Five-minute no-HTTP reader of pilot v1 and v2, first receipt deduplication and
whole initial FMI history exclusion. Seven targeted tests passed.
See docs/FIVE_CITY_SOURCE_COMPARISON_2026-09-08.md and
outputs/source_comparison_install_20260908/. Canonical886/code695 verified.
Canonical SHA27cc66f861f606de4a826ce77c150751434c8a799c805d673e4581bb8e823cd6;
code SHA f26f5338ce1f82ed197c84dd3845408785bfd8f9fdc27e7374693413cd921568.
KNMI shared API key returns429; no KNMI recurring requests. Await registered
Open Data API key, then station/format canary. Source ablation not implemented;
FMI/NEA remain context-only. No live/risk/orders/Telegram changes.

## Sep9 03:59UTC — fixed context ablation

Five new files, separate context-ablation service/timer, no old formula edits.
Read docs/FIVE_CITY_CONTEXT_ABLATION_2026-09-09.md. Immutable epoch03:57:57UTC,
first historical1175cases/140paired/69exactpaired, EFHKone-day7hourcontrols.
FMI residualtrend vsbaseMAE improvement0.0074C; simplebias-offbetterthanboth.
No promotion. Four tests passed. Olderror-scorer timeouts unresolved; new
experiment reads fresh officialcloseoutpassports independently.
Canonical SHAea1032d61a6b6616443b67974eff7712d8814c9df103cd3cb9b24d8a5e42aa40;
code SHAa009f4af3a7ff7ed65483a66c92785959a5d07e42e0dae86e78808b485c7b7f5.
Backup outputs/source_ablation_20260909/backup_035920 on68.

## Sep9 04:16UTC — error scorer performance repair

Four new files: cached launcher, incremental reader, test, service drop-in.
Original core math/scoring identity unchanged; no history reset. 1185 export
rows identical bytes on fixed snapshot; 13tests passed. First inadequate
cache-only canary timed out and was never installed. Final canary passed.
New launcher has persisted input-keyed evaluation cache and v1 observation
projection; original forecast bytes reused for identical export.
See docs/FIVE_CITY_ERROR_SCORE_REPAIR_2026-09-09.md and receipts under
outputs/error_score_repair_20260909. CPU10%,RAM160M,timeout60s unchanged.
Backup041526, install04:16:21UTC; runtime checks follow in acceptance.
Canonical SHA3dd38b3a1985e5ab3ac7fd36482104ce031410f0cfa75e76816b64dd6f278e50;
code SHA237cdefe62c3006f37804c5669419bf3b9ecb8c6ee4eac6b0404ba502a5d8f4f.
No live/risk/orders/Telegram changes. Do not broad-sync local old modules.

## Sep9 04:34–04:40UTC — error scorer final cache refinement

64-entry transient numerical-node cache plus persisted scalar mean cache.
14tests;1185cases still byte-identical. Forced re-evaluation test2058numeric
hits,0numeric recalculations. First cold production run timed out; disposable
cache primed from verified fixture, source/history untouched. Subsequent
04:39:27–04:40:05 production run passed,1230forecasts,2132hits/16newmeans.
Final implementation a90d358c925c9466b1196a9397083bde920e0d094d45084b2c1413a3fed71349.
Canonical76bbad817fcfba77e60e1d1411611f99891742324fcd86c975996892ba0db300;
code edc50b65ba38f56a7ae34788548824795e54094d564bf1c6660e83b6f457125c.
See acceptance.json for subsequent regular runs. Separate transientv2 SQLite
writer lock failure observed04:21, laterv2successful; not a global lock repair.

Error-scorer acceptance: final version three successful runs04:39:27–04:43:31,
service wall38/42/37s, originalCPU10%/RAM160M/timeout60s. Last two natural.
Third1230evaluationhits/5newcases; scalar8hits/2newmeans. Three receipts in
outputs/error_score_repair_20260909/acceptance.json. Registry895/704match.
Cold-cache bootstrap remains an explicit operational requirement; no profit claim.

### 2026-09-09 06:54 UTC — approved source optimization, bounded installed block

See `docs/SOURCE_OPTIMIZATION_2026-09-09.md` for exact scope, proofs and remaining
work. Server68 installed HGEFS immutable-manifest delivery, Synoptic-only pause,
pure CDF cache wrappers (original pilot identities/journals unchanged), two-minute
chain health, five-minute isolated forecast-family ablation. HGEFS producer and
consumer snapshot match. Pair SHA matches both hosts; new IFS cycle still404 at
06:35, not receiver corruption. V2 backlog3 was drained sequentially to0 without
skipping history. 31 focused tests pass; manifests718/909 entries, zero drift.
Backups under outputs/source_optimization_20260909/backups. Live/risk/orders/TG
unchanged. Full HTTP broker/event dedup, all-provider error instrumentation,
archive cadence optimization and complete source/PnL ablations remain open; do
not describe six-part project as finished. New ablation has five initial paired
cases, no finalized outcomes yet.

### 2026-09-09 07:50 UTC — OMO prospective comparison activated

User explicitly requested launching the persistent experiment. Installed
work/run_omo_source_experiment_v1.py with isolated netCDF4==1.7.4 venv; new
weather-omo-source-experiment-v1 timer60s, service15%CPU/192MiB/75s. Direct OMO
current+previous hour, conditional GET, only two raw caches. Existing AWC/NWS and
WU snapshots read locally; no additional calls or changes to their collectors.
WU context identity remains unproven, no settlement promotion. KBKF not substituted.
Activation07:49:11.798086UTC. First two natural runs success; second240duplicates,
0new/0rejected; journal remains240records. Ten stations all four sources, KBKF three.
Initial records left-censored, corrections retained, snapshot clocks explicitly
not per-request HTTP clocks. No book/execution/PnL proof. No model/entry consumers.
Backup outputs/source_optimization_20260909/backups/20260909T074848Z; acceptance
outputs/omo_experiment_install_20260909/acceptance.json. Morning automation
polymeteo updated to check exact unit/output and stale threshold3min. Details in
docs/OMO_SOURCE_EXPERIMENT_2026-09-09.md. Original five-city scope, live/risk/TG
unchanged. Disk bounded; no history deletion. Unit failures must not be hidden.

### 2026-09-09 08:38 UTC — ten-city prospective readiness observer

Authorized separate consumer installed under state/server68/ten-city-readiness-v1/code,
not release tree. New weather-ten-city-readiness-v1 timer120s,5%CPU/96MiB/45s,
no HTTP, AF_UNIX only. Two runs successful (canary + first timer), all10 cities,
no inputerrors; journal cap128MiB stopsat120MiB. Same-directory install_receipt.json
records four filehashes, verified. Details TEN_CITY_SOURCE_READINESS_2026-09-09.md.
Diagnostic remaining-day coverage only; no production forecast-selection changes,
no expansion of trading/pilot scope. US candidates still research-only. Multi-day
stability and exactsettlement/market evidence pending. Do not claim all sources fixed.

### 2026-09-09 08:47 UTC — US guidance comparison started

Separate state/server68/us-guidance-comparison-v1 script and timer600s installed,
5%CPU/128MiB/45s; no releasefiles or tradingchanges. Two runs success, five frozen
hourlycases, secondno duplicates. See US_GUIDANCE_COMPARISON_2026-09-09.md.
Fourbase/NBMpairs; HRRRremaininghorizon insufficient; KMIApreviouslocaldayhigh
caught and excluded (03:53UTC Sep9 =23:53local Sep8, receivedaftermidnight).
Upstreamrepair stillneeded; do not weaken guard. Exactlabels from proven existing
passports only; currentcasespending. Diagnosticfixedmeans, notcurrentprobmodel.

### 2026-09-09 08:55 UTC — US day-boundary and HRRR continuation repair

Remote capture_us_official_sources.py updated from verified currentsource; both
identity manifests patched only matching entry. Backupcode/state/manifests under
outputs/us_day_repair_20260909_backup. Replayed bounded64MiB historytail with
before-midnight coverageproof; repaired KMIA/KLGA daymax clocks. No archive edits.
Observer now refuses yesterday/future maxobservations, retains currents separately.
USguidance service retainsname but points to isolated v2/newjournal; v1preserved.
HRRRcontiguoushours followed by GFS/ICONtail, explicitly hybridvariants. Fivecities
fourvariants, no initialrejections;13tests pass. See US_GUIDANCE_COMPARISON doc.
No model/risk/live/order/TG changes. Probability accuracy and profitability unproven.

### 2026-09-09 09:55 UTC — priority server repair, partial completion

Read SERVER_PRIORITY_REPAIR_2026-09-09.md before changing runtime. Nestedidentity
hash fixed; health/deadman returned success. Sourcebridge maxpasses4→1, pending
inputs preserved, one later13.69srun pendingfalse. Evaluator streamingpassport
reader score-equivalent on3340logicalreceipts; repeatedcheckpointserialization
removed. Old3%CPU/64M/30s canarypassed butactualunitstilltimedout0.838CPU-s.
Nowattemptgate300s +shortCPUQuota10%, memory/timeoutunchanged; productionreport
09:54:28updated3367receipts/1968scored. Bothidentitymanifestspatched recursively,
backupsliveunderoutputs/server_repair_20260909/{bridge_backup,evaluator_backup,
evaluator_stream_backup}. Gatecode/dropinreceipt in state/server68/evaluator_load_gate_v1.
Localrootolderthanserver: candidates in localoutputs/server_repair_20260909.
No live/risk/orders/TG/citygate changes. Transitionpendingcommit exactprior notfound,
nojournalappend occurred; preserveallstate. Satellitefailure stillundiagnosed.
Sustainedloadrelief unproven; do not claimallsegmentcompleted or pausedcitiesceased
allbackgroundwork. Furtherregularcompletionchecks needed.

## 2026-09-09 10:36 UTC — Canary memory / SQLite repair

Read docs/CANARY_MEMORY_AND_PILOT_SQLITE_REPAIR_2026-09-09.md before further deployment.
Exact Canary production code compacted historical in-memory cards; persisted journals unchanged.
Two frozen full-output equivalence comparisons passed (including three new cards).
Both manifests plus nested manifest digest updated. Natural run: 121.5 MiB / zero swap,
5.138 CPU seconds. Candidate SHA cd921cd104910178a300bdaf7c70cf9c07666cb9d01e582df4745753556bbfc8.
Pilot v1/v2 journal.sqlite now WAL with consistent pre-change backups. Post-change v1/v2
writes and completions confirmed. Do not remove WAL/SHM or restore old DB over fresh rows.
No limits, timers, model formulas, trading or Telegram changes. Scorer timeout remains separate.

## 2026-09-09 11:24 UTC — remaining repairs PARTIAL, approval pending

Read docs/REMAINING_SERVER_REPAIRS_2026-09-09.md before any further edits.
Current scorer wrapper SHA ffb4cbe9a8fbfcdf9c4d50c54dbd28007424399ce3f6cb7a42d692411031ea73;
incremental SHA5555d5f8044dc544aa64a7a44cfada8dccaebd16f81c3c6f4cff2472e2932729.
All corresponding manifests+nested hashes updated; backups in outputs/remaining_server_repairs_20260909.
Full copy comparisons passed; scorer memory47.2MiB/0swap but STILL60s timeout,
reportstale06:16:54. Do NOT call it fixed. No limits/timers raised.
Owner paused-city mutation corrupted previous-state hash; exact23counter reproducedit.
Fixed code, backedup intent/state/journal, repaired only provenhash underlock;
recovered1031bytes once, then ordinary report680decisions. Later30s timeoutstillobserved.
Archive late-evidence supplements fixed; normal2-dayrun succeeded67files; allrestoredandhashed.
WALregression: scorer-only sidecar access dropin installed. Automaticreview REJECTED
multiunit ReadWritePaths expansion; NOTapplied/bypassed. Five confirmed affectedreaders:
pilot-v2,measurement,source-comparison,first-receipt-latency,context-ablation.
Concrete proposedconfigs localoutputs/remaining_server_repairs_20260909/proposed_wal_permissions/.
Needexplicituserdecision for directorywriteaccess tobothpilotdirs, sourceconnectionsstillmode=ro.
Fullpipeline/sustainedhosthealthNOTproven. Live/risk/orders/Telegram unchanged.

## 2026-09-09 11:32 UTC — WAL access approval fulfilled

Explicit user approval received and exactlyfive approved reader drop-ins installed
11:29:51UTC. Allfive actual completions/fresh outputs verified; source connections
remain SQLite mode=ro. See latest section of docs/REMAINING_SERVER_REPAIRS_2026-09-09.md.
Backup: state/server68/outputs/wal_reader_access_repair_20260909/20260909T112951Z/.
Prior approval block is resolved. Scorer timeout still unresolved; published
performance remained06:16:54 at11:31. Do not conflate successful WAL reads with
complete server/quality-scoring repair. No trading/risk/orders/TG changes.

## 2026-09-09 12:33 UTC — server68 repair continuation

Scorer metadata/lazy cache and durable preparation stages installed; UTC parse
memoization installed after full output-equivalence comparison. Latest final
version canary12:32:11 UTC,22.81s,1800 cache hits/no evaluations. Fresh evaluations
restored after06:16 stale report, but changed-input sustained deadline compliance
not yet proven; earlier12:26 timeout remains part of evidence.
Replacement compact intent encoding installed; exact copy/recovery equivalence
passed. Latest confirmed recovery12:28:08;535 pending. Earlier12:22 timeout means
worst-case reliability remains partial. GC experiment rejected for no benefit.
Clean host probes still show large episodic swap. No limits/timers/trading changes.
Details and exact production hashes/backups: docs/REMAINING_SERVER_REPAIRS_2026-09-09.md,
section12:33; evidence outputs/scorer_incremental_finish_20260909/.
Next: changed-input automatic scorer cycles; isolate remaining replacement cost
and capture per-service resource activity during a large swap burst. Do not claim
whole-server stability or sufficient forecast days for calibration.
Final12:35 check: final scorer automatic changed-input run succeeded12:34:52,
28.42s /338 evaluations; together with22.81s canary gives two final-version
completions. Replacement staged commit12:35:05 succeeded; recovery still pending.
12:48 UTC: explicit Canary freeze reconciliation applied;23/23 protected files
match, negative control rejects drift. Contract SHA38f41a2994e30d92ec65942db0044a82259994d572fc952040105138cdac8c39.
Main bridge resumed successfully12:47:28;555 positions retained,16 backlog events.
See docs/REMAINING_SERVER_REPAIRS_2026-09-09.md latest section for backup/proof.

2026-09-09 13:08 UTC: explicit ten-city admission deployed: addedKAUS KHOU KORD
KSEA KATL to existing5. Freeze23/23 and bothmanifests verified; consumer all10,
main bridge succeeded13:07:11. Policy SHA576f3deb6f34cf6a49efcb3b9853cf12616b9042b258a3932b6dccb7085a9307.
See docs/TEN_CITY_ACTIVATION_2026-09-09.md forbackup/proof/source audit.
New5 have fresh public sources but stale actual passport weather; four missing
pair-model hourly anchor. Source authority and freshness protections unchanged.

2026-09-09 13:43 UTC repair: current AWC/NWS observation separated from retained
high-water timestamp in source contract; proven reaching main+10-city passports.
Free-model runner caches4 verified whole forecast pairs and uses newest complete
pair only to repair hourly_anchor_missing. Today8/10 active city-days available;
HKO/WSSS still require remaining-day model. New evidence epoch, old DB preserved.
See CURRENT_OBSERVATION_AND_HOURLY_REPAIR_2026-09-09.md for hashes/rollback/proof.

2026-09-09 14:23 UTC: completed WSSS current-METAR receipt separation and HKO
source scheduling repair. Added remaining-day context for these2 to existing
free-model/ten-city outputs, research-only; both available in14:22 packet with
journal records. HKO own collector now every5min with lock+120s dedup, previously
inside hourly pult. Exact proof/rollback: ASIA_REMAINING_DAY_REPAIR_2026-09-09.md.
