# Remaining server68 repairs — 2026-09-09

User authorized scorer, owner replacement, archive repairs and repeat measurements.
Orientation passed 10:40:53 UTC. Live trading, risk, orders and Telegram unchanged.

## Owner replacement: recovered and resumed

Exact cause: run() incremented state['operator_city_paused_candidates'] before
_commit hashed its previous state. On disk the counter was absent. Adding exactly
23 to a copy of the on-disk state reproduced pending.previous_state_hash. No other
field change was needed. Pending journal offset/device/inode matched production;
none of the 1,031 pending bytes had been appended.

Candidate accumulates the counter locally and only puts it into next_state.
Tests: recovered real intent on a copy, exact target state and journal length;
second recovery no-op; paused-city fixture commits and retries without incrementing
counter twice. Pytest was unavailable remotely, so this was a direct assertion
harness, not a passing pytest suite.

Installed 10:51:43 UTC, SHA af00e416aa575cee7762977bcdfe4eaf697af8b44308448e7949250a027c947e.
Under the normal runner lock, preserved state/intent/journal/report in
outputs/transition_v2_owner_replacement_shadow_v1/repair_20260909/ and changed only
the demonstrably incorrect previous_state_hash plus intent checksum. First lock
attempt was busy and made no change. Normal recovery appended exactly 1,031 bytes:
795,938 -> 796,969. Later ordinary processing produced a 10:57:21 UTC report,
680 total decisions, 612 pending positions, no outstanding intent at inspection.
Historical replay is not a newly executable opportunity or proof of profit.

## Satellite archive: repaired and exercised

Dry-run reproduced 'new files appeared in an archived day'. Verified original
archives remain immutable. Late files now go into deterministic supplemental
.late-<name-set-hash>.tar.gz archives. Synthetic roundtrip preserved the original
archive hash. An initial test fixture incorrectly placed PNGs directly in the root;
corrected to the real timestamp-directory layout and passed.

Installed 10:51:43 UTC, SHA cf0649e191e56ad88ad58aeca3832be198d94188f463bb447969e773acc0e8d1.
Normal service completed its two-day budget: Himawari 17 late files, world cloud
50 late files. All 67 were restored to a separate temporary directory and their
SHA256 values verified. Hot retention remains seven complete days; no limits or
timer changes. Older original archives were not replaced.

## Scorer: equivalence proven, runtime repair still under verification

Confirmed the old cache only committed at successful run end, so timeouts lost
intermediate pure computations. Cache identity now commits before computation;
mean cache commits every 16 misses and evaluation cache every 32 cacheable misses.
Full frozen-input report and cases.jsonl hashes matched original.
Installed 10:52:39 UTC, SHA ccc149c59c363ef490571d9c5f8d2b8dccaa634bb7de1485b2e1406dbad93024.

Runtime still timed out and reached 160 MiB / swap. A second repair retains only
small forecast metadata, loads each full forecast during evaluation, and exports
original forecast bytes from SQLite individually. Full comparison over 1,690
forecasts matched every case and summary. Test wall times under shared host load
were 43.5 s original / 78.9 s candidate: do not claim a speedup from that test.
Installed 11:05:54 UTC, SHA 5195969915ebf2a123234558986c6c435764dcc0bb2b95cfddad771931c8b3fe.
First cold production run still timed out at 60 s but used 67.5 MiB, zero swap,
5.763 CPU seconds. Thus memory improved; timeout closure was not yet proven.

Pure mean-cache values from the equal-output frozen fixture were inserted under
the scorer run lock, with exact equality checks for existing keys. No forecast,
label, evaluation or trading records were copied back. After the incremental-code
identity change reset the cache, the second priming grew 178 -> 712 mean entries.
Warm runtime verification follows; do not infer success from Result=success while
ExecMainExitTimestamp is empty.

Both code identity manifests and the nested canonical-manifest hash were updated
with each code deployment. Backups under outputs/remaining_server_repairs_20260909/
20260909T105143Z, 20260909T105239Z, 20260909T110554Z. Exact local candidates,
comparison scripts and measurements: outputs/remaining_server_repairs_20260909/.

## WAL compatibility regression from previous repair — unresolved approval

Previous-turn WAL conversion fixed writer/reader blocking but broke readers with
ProtectSystem=strict when WAL coordination sidecars were absent. Scorer's first
new failure was 'unable to open database file', distinct from its timeout.
A scoped scorer drop-in 96-wal-reader-sidecars.conf was installed to allow sidecar
creation in the two pilot directories; application source connections stay mode=ro.

Later logs proved the same intermittent issue in four more units:
- weather-five-city-pilot-v2
- weather-five-city-measurement-v1
- weather-five-city-source-comparison-v1
- weather-first-receipt-latency-v1

Automatic approval review REJECTED the proposed persistent ReadWritePaths extension
for these four production services as too broad without explicit user approval.
It was NOT applied or bypassed. Concrete proposed drop-ins are saved locally in
outputs/remaining_server_repairs_20260909/proposed_wal_permissions/. They allow
filesystem writes in the two pilot output directories, while the application uses
SQLite mode=ro for source DBs. This is still a real permission expansion requiring
an explicit decision. Do not report all pipeline consumers healthy.

## Measurements

Three probes record CPU, swap and latest model receipt times. Some overlapped
bounded verification jobs, so they cannot prove sustained whole-host improvement.
Probe 1: 10:58:16–46 UTC, idle47%, swap in226MiB/out118MiB (30s).
Probe 2: 11:02:19–49 UTC, idle2.6%, swap in7.4MiB/out20MiB (30s).
Measurement snapshots showed receive-to-ready about13–17s, but observation age
varied by airport and snapshot. Provider_to_receive is a separate metric and must
not be confused with timestamp subtraction or model processing time.
Several complete healthy post-repair pipeline cycles remain unproven, particularly
because four WAL consumers remain intermittently broken pending approval.

## Follow-up 11:14 UTC

The first warm streaming run still timed out 11:07:42–11:08:42, zero swap,
about65MiB peak. Owner replacement subsequently also timed out 11:08:48–11:09:18;
its historical commit conflict is repaired, but continuous runtime health is not
fully proven. Satellite archive completed successfully 10:54:06–10:54:08.

A further scorer change removes repeated encoding/compression of identical
passport+final evidence for each forecast of the same station/day/event. Full
comparison again matched every exported case and summary; shared-host test wall
60.52s ->37.54s. Installed11:13:52, incremental SHA
5555d5f8044dc544aa64a7a44cfada8dccaebd16f81c3c6f4cff2472e2932729.
Known-equivalent disposable cache identity was migrated under scorer run.lock,
with old identity checked and a before/after receipt saved in the code backup.
No cache entries or historical forecasts/evaluations were deleted.

Probe3,11:06:27–57: idle3.9%, swapin350MiB/out604MiB over30s. The server still
has substantial bursts. These probes overlap diagnostics and are not controlled
before/after benchmarks; no all-server load-repair claim is justified.

## Follow-up 11:21 UTC — pending-passport cache guard

After evidence compression repair, production still timed out11:14:15–11:15:16,
6.008 CPU seconds,73.1MiB,zero swap. A missing publication timestamp in a non-final
passport caused the wrapper to reject otherwise reusable WAITING results.
CachedEvaluator now skips the timestamp cache guard ONLY when exact_label returns
WAITING_FINAL_STATION_TEMPERATURE from its time-independent authority/identity
checks. Future qualifying final passports retain the old no-reuse guard. Keys,
math and output fields are unchanged.

Six existing unittest cases and two direct pending/future guard cases passed.
Full frozen report and case hashes matched again (test wall32.60s vs27.82s).
Installed11:20:57 with prior cache identity checked and known-equivalent cache
retained. Wrapper SHA ffb4cbe9a8fbfcdf9c4d50c54dbd28007424399ce3f6cb7a42d692411031ea73.
Warm natural runtime closure remains pending at this note.

Additional logs after11:00 also prove WAL open failures in
weather-five-city-context-ablation-v1. The proposed permission review now names
FIVE confirmed readers, including this unit; no rejected multi-unit permission
change has been applied. The requested access is filesystem write access to two
pilot directories, not an OS-enforced sidecar-only restriction. Application
connections to source databases remain SQLite mode=ro.

## Final checkpoint 11:24 UTC — NOT all repairs complete

Pending-passport guard retained1,440 evaluations after first bounded run, but the
next warm run11:22:44–11:23:44 STILL timed out:5.970CPU seconds,47.2MiB,zero swap.
The published scorer performance/report remained06:16:54UTC. Do not claim the
scorer is caught up, or that multiple automatic scorer cycles passed. Remaining
scorer work is profiling/reducing the full export/aggregation path or designing
bounded work continuation while preserving corrected-label re-evaluation.

Scorer memory and correctness equivalence are proven; minute-deadline completion
is CONTRADICTED by the latest run. Owner commit bug/recovery is proven, but later
resource timeout remains. Archive repair and all67-file restore are proven.
Read-only/WAL coordination remains pending explicit permission for five units.
No rejected permission expansion was applied. No real orders/risk/TG changes.

## 2026-09-09 11:32 UTC — explicit WAL permission approval applied

User explicitly approved the five-unit directory access. Orientation passed
11:29:21UTC. Installed exactly five96-wal-reader-sidecars.conf drop-ins11:29:51UTC:
pilot-v2, measurement, source-comparison, first-receipt-latency, context-ablation.
ProtectSystem and application source mode=ro retained. OS write access is scoped
to the two approved pilot directories, not restricted to individual sidecar names.
Pre-state and receipt:
/opt/weather-hunt/state/server68/outputs/wal_reader_access_repair_20260909/20260909T112951Z/.
Drop-in SHA330e3b635de2a18837e4b140ffae40438df20c098bca94ce1752832f6cf22141.
Rollback: remove only these five newly introduced drop-ins and daemon-reload;
never delete SQLite WAL/SHM files or restore old DBs over current data.

Actual post-install completions and fresh reports verified:
- v2 11:30:12–11:30:45, latest generated11:30:44;
- measurement11:29:56–11:30:13, subsequent latest generated11:31:19;
- source-comparison11:30:45–11:30:47, latest generated11:30:47;
- first-receipt11:30:12–11:30:33, subsequent latest generated11:31:40;
- context-ablation started11:30:45, fresh completed report modified11:31:34.
All five code integrations inspected: source SQLite connections use mode=ro.
No model, source API, risk, orders, Telegram, limits or schedules changed.
This closes the approved WAL permission repair, not the remaining scorer timeout:
scorer published performance still06:16:54UTC at11:31 inspection.

## 2026-09-09 12:33 UTC — scorer continuation and replacement encoding repair

User approved continuing the repair block. Orientation was verified for server68
at 12:04:23 UTC. No server174 changes. Existing five-unit WAL permission approval
remains applied; no further permission expansion was requested or made.

Scorer changes installed narrowly, with output-equivalence checks:
- Cache small forecast metadata keyed by original source SHA, retaining full raw
  blob integrity checks. Parse full forecast JSON only on evaluation-cache misses.
- Commit complete forecast import/cursor, metadata, and observation projections
  independently so a later timeout does not roll back completed preparation.
  Final evaluation/report publication still follows complete evaluation.
- Cache up to 8192 repeated UTC string conversions per invocation, restoring
  original math function afterwards. No formula, labels, filters or limits changed.
- Log CPU timestamps at import, metadata, observations, labels, evaluation, export.

Evidence in outputs/scorer_incremental_finish_20260909/:
full frozen case export SHA 2584f7e4688d1764d3f151403e8532e7bd7ff7887d02c586b9a5d9fdbe0e9366
and complete report equality in all comparisons (database physical size excluded).
Metadata/lazy warm comparison: 5.726 -> 2.788 CPU seconds.
Time-cache comparison with 300 forced evaluation misses: 3.901 -> 3.430 CPU seconds.

Final installed scorer worker SHA:
29044504da4415b549421cd544804f4a6976f6eb6340b41bddfd4bec771d8cd1
Final wrapper SHA:
2138d48fc30dc708d24ce96f2be5a590f1df47f2691dab5f468b9539eac74a9c
Backups under production outputs/remaining_server_repairs_20260909/:
20260909T121303Z, 20260909T121958Z, 20260909T122859Z, 20260909T123145Z.
Both runtime identity manifests updated and their existing file hashes verified.
Pure memoization cache identity retained only on proven equivalent computation;
no old forecast/evaluation database copied over production.

Runtime evidence: old report stalled at 06:16:54 UTC. Fresh successful reports at
12:22:46 (35.11s), 12:24:32 (35.29s), 12:27:57 (29.57s), 12:31:28.
There WAS a further timeout at 12:26:06 before the final time-cache installation.
Final-version canary completed 12:32:11, 22.81s / 2.529 CPU seconds, 1800 cache hits,
zero evaluations. This proves unchanged-input completion, not yet repeated
changed-input deadline compliance. Do not claim all timeout risk removed.

Replacement experiment: removed duplicate gain projection after migration has
already checked it, and reuse the exact canonical intent bytes for SHA and write.
All identity, prior-state, journal inode/offset/prefix checks and fsync preserved.
Copy test: identical state/report/appended text, repeat recovery adds no duplicates;
CPU 1.159 -> 0.987 seconds. Installed 12:19:17 UTC, backup 20260909T121917Z,
SHA d6e790cea216b106d78a77a278ea9064e5a5bbede25d600afe534a9e1ef58f55.
Successful staged commit at 12:19:56; another timeout at 12:22:58 (1.169 CPU s).
Staged commit succeeded 12:25:57; recovery finished 12:28:08 with 689 total
receipts / 535 pending. Persistent worst-case timeout remains PARTIAL.
GC-suppression experiment was tested on copies, gave no benefit, NOT installed.

Clean host samples without transient proof jobs:
12:20:10–40 idle57%, swap in0/out2.53 MiB;
12:21:16–46 idle7.4%, swap in420.32/out568.59 MiB;
12:22:41–12:23:11 idle0.7%, swap in243.54/out343.72 MiB;
12:32:09–39 idle37.1%, swap in0.68/out2.77 MiB.
This disproves whole-host stability. The later per-cgroup capture missed the
large transient and does NOT attribute those spikes to a particular service.
It did observe edge-receipt hitting its memory limit and hunt resident swap;
that is insufficient for blaming either for the earlier large burst.

Pilot measurement snapshots: receive-to-ready roughly14–19 seconds, but input
observation age often5–30 minutes. These snapshots are not p95/p99 or proof of
first temperature-change arrival. Provider-delay field differs from displayed
observation time; do not conflate them.
Forecast quality: 1 completed forward station-day each for EFHK/EHAM/LTFM,
0 for WSSS/HKO; replay kept separate. Insufficient for calibration or profitability.
No model training, live/risk/order/Telegram changes, timer or resource-limit increases.
Production-tested sources and installers are saved as evidence; do not broadly
sync this dirty local checkout to either server.

### 12:35 UTC final check
Final scorer version also passed a natural changed-input run: report12:34:51.784775,
finished12:34:52,28.4236s,1467 cache hits,338 evaluations,6 mean calculations.
Thus both unchanged and changed inputs completed after final installation; this
is two final-version completions, not yet a long sustained automatic series.
Replacement natural staged commit completed12:35:05,1.303 CPU seconds. Its pending
intent awaits ordinary recovery; do not mistake COMMIT_PENDING for a published
new report. Previous timeout evidence remains relevant.

## 2026-09-09 12:40 UTC — position review found higher-priority blocker

Read-only daily_pnl routing: actual orientation CLI accepts --target server68;
passed12:38:19. Server identity envelope12:38:29 PROVEN, paper_strategy_state.
Main transition_v2_natural_paper_bridge report is stale10:28:46 UTC, state same.
Unit failed12:36:26 with explicit error:
STABILIZATION_FREEZE_DRIFT:PROTECTED_ARTIFACT_DRIFT:work/run_transition_canary1_observer_v1.py
This separate stabilization contract mismatch was not covered by runtime identity
manifest checks. The earlier Canary repair must be reconciled with frozen cohort
identity using its saved equivalence evidence; do NOT bypass freeze or silently
bless arbitrary current hashes. No repair or contract changes made in this review.

Saved main state:555 positions,448 CLOSED_OFFICIAL,106 CLOSED_TP,1 OPEN.
Today3 entries (also3 since Kyiv midnight), last24h14 by book capture timestamp.
WSSS01:04:04 UTC,4-cent average ask,cost1.048,OPEN;
EHAM06:27:39 UTC,13-cent ask,cost1.0435,CLOSED_TP,paper realized0.40730846;
EFHK06:52:54 UTC,56-cent ask,cost2.8616,CLOSED_TP,paper realized1.14993.
Allthree absent from proof excluded_position_ids. Combined two TP results1.55723846;
not official settlement PnL and not real-money execution proof.
Do not infer no later opportunities: main consumer has stopped on freeze drift.
Separate owner-blocked shadow has4 today entries (WSSSx2,EFHK,EHAM),not additive.

## 2026-09-09 12:48 UTC — Canary freeze reconciliation completed

User explicitly authorized reconciling the proven Canary repair without disabling
protection. Orientation server68 passed12:43:04. Frozen old Canary SHA117a0fbd...
matched saved original; installed SHAcd921cd... matched tested candidate. Existing
same-history and3-new-card full-output equivalence evidence reused (7480 cards).
Before validation exactly one drift, Canary; after validation23/23 PROVEN.
Updated only that protected hash and appended permitted technical repair revision
CANARY_MEMORY_EQUIVALENT_REPAIR_20260909. Original activation, strategy/economic
semantics, safety, evidence targets, all22 other hashes unchanged. Negative
control (different protected hash altered in an in-memory copy) still BROKEN.
Both runtime identity manifests updated and verified. State unchanged by install.
Backup /opt/weather-hunt/new-chat/outputs/canary_freeze_repair_20260909/20260909T124537Z/.
Contract SHA38f41a2994e30d92ec65942db0044a82259994d572fc952040105138cdac8c39.
Local evidence outputs/canary_freeze_repair_20260909/.

Main bridge started12:45:48, finished successfully12:47:28; fresh report12:47:25.
Processed16 accumulated card events; source7496, processed6848; no new entries.
All555 old positions retained:448 CLOSED_OFFICIAL,106 CLOSED_TP,1 OPEN.
20.01CPU seconds, approximately100seconds elapsed, observed~68MiB/no swap.
This closes the freeze conflict and proves one actual resumed completion; it does
not claim whole-server stability or repaired unrelated scorer/replacement tails.
No live, risk, real orders, Telegram, quotas or timer changes.
