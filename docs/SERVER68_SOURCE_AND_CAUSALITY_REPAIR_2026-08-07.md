# Server 68 source and causality repair — 2026-08-07

## Scope

Paper/shadow only. Live, Telegram, risk and orders were not changed.

## Findings

- Several active server entrypoints were byte-identical to tracked scripts but
  ran from the historical `work/` path. Runtime aliases are now explicit in
  the canonical identity manifest instead of appearing as unknown code.
- Compute-worker generations are checksum-verified, constrained to a fixed
  file list, atomic, shadow-only and freshness-limited.
- The Moscow NOAA WRH/Synoptic observer produced no usable observation in
  5,628 captures: 2 `credentials_required` and 5,626 `unavailable`; the
  current failure is HTTP 403. Its output never had settlement permission.
- The legacy Herbie live-fusion bias memory learned from provisional same-day
  outcome labels. That violates causal training and could affect the exact
  bucket surface through the ladder capture.

## Repairs

- Provisional outcomes can no longer train Herbie bias memory.
- A new, empty official-only bias epoch is used; the old journal is retained.
- Herbie fusion remains an observation but has `decision_influence=false`.
- The ladder and atomic probability passport exclude Herbie unless explicit
  decision influence is present. IFS and AIFS remain available.
- The Moscow observer is retired without deleting its latest snapshot or
  append-only history.
- A retired-unit manifest makes accidental reactivation a `BROKEN` topology
  state rather than a silent green state.

## Preserved Moscow evidence

- latest snapshot SHA-256:
  `93e40b4bbdf87d0afe075a284e02f54fab7f69f3069bb6167bdfd36160eb83bc`
- history SHA-256:
  `d74a572072eebc8e5e7733bc5a0ba91584800a1fcb89967da741b669e4c82b94`
- history rows: `5628`

This repair does not prove profitability. It removes one source of target
leakage and one permanently unavailable polling loop.

## Server 68 canary acceptance

Fresh checks after deployment of commit `fa7d9e7c`:

- `weather-hunt.service`: active, `NRestarts=0`;
- failed systemd units: `0`;
- `weather-paper-evidence-health.service`: successful;
- runtime code identity: `PROVEN`, 20 of 20 frozen entries match;
- runtime topology: 77 active timers, 56 `PROVEN`, 21 `NO_EVIDENCE`,
  0 `BROKEN`;
- retired units reactivated: `0`;
- fresh kernel OOM events on 2026-08-07: `0`;
- WeatherBuck v2 remains `NO_EVIDENCE` until its 24-hour OOM-free stability
  window completes; its latest run succeeded under the existing memory limit;
- compute sync from server 174: `ok`, `shadow_only=true`,
  `live_trading_allowed=false`; AIFS, GEFS, HRRR, IFS and NBM generations are
  present, and the latest HRRR generation was published successfully;
- the latest temperature-ladder generation has 1,738 retained rows, zero
  fetch errors and a paper-only safety contract;
- the matching atomic passport contains 79 events: 47 current or past events
  have current YES, current NO, +1 YES and +2 YES in one generation; 32 future
  events are explicitly pending their market day;
- Herbie is retained in all ladder observations with
  `decision_influence=false`; the exact-bucket proxy used two models
  (IFS+AIFS), and the atomic passport contains no Herbie forecast model.

Server 174 was read-only checked: zero failed units, no fresh kernel OOM and
the collector plus read-only observers remain active. Its long-standing dirty
working tree was not changed.

## Canonical runtime closure follow-up

The remaining historical research/accounting runtime was imported without
changing its behavior:

- 28 server-only files, including the complete transitive import closure, are
  now owned by canonical Git;
- each imported file was byte-compared with the running server copy before
  import;
- all imported modules compile and import locally;
- an AST safety regression forbids process spawning and external HTTP write
  methods in this closure;
- the full local suite passed: 5,068 tests, 21 skipped, 179 subtests;
- after canary deployment of the two manifests, runtime code identity is
  48/48 `PROVEN` and active entrypoint identity is 100/100 matched;
- runtime topology is now 76/77 `PROVEN`, 1 `NO_EVIDENCE`, 0 `BROKEN`.

The only remaining topology `NO_EVIDENCE` is WeatherBuck v2. Its last three
memory-cgroup OOM events occurred at 06:34, 06:49 and 07:04 UTC on
2026-08-06. Subsequent scheduled runs succeeded under the unchanged 500 MiB
limit: 61 successful runs and zero failed runs after the final OOM, with
recent peaks mostly around 350 MiB. It must remain
`NO_EVIDENCE` until 07:04 UTC on 2026-08-07 and a new health audit confirms a
complete 24-hour OOM-free window.

Storage was checked separately because the raw ladder journals are large.
The server has 19 GiB free (76% used); hot outputs occupy about 28 GiB and the
verified cold archive about 5.4 GiB. The canonical archive timer keeps the
current and previous UTC day hot, verifies gzip restoration before removing a
hot copy, and had zero conflicts. A fresh dry run found zero overdue archive
candidates. Large current-day files are therefore expected hot evidence, not
an unbounded archive failure; capacity still remains a monitored server
surface.

The evidence health report remains `NEEDS_EVIDENCE`, with 21 `PROVEN`, 11
`NO_EVIDENCE` and 0 `BROKEN` invariants. The remaining non-topology gaps are
causal evidence gaps: new official closures, a real fresh executable paper
entry, a completed replacement with real bid/ask/depth/fees, and same-event
v11/v12 comparison. They cannot be honestly converted to `PROVEN` by a code
change or by replaying with knowledge of the result.

## Supervisor scheduling and direct-service ownership

A later load investigation found one remaining audit blind spot: the topology
census covered active timer-backed services but not the long-running
`weather-hunt.service`. Its hot-city worker was rebuilding essentially the
same broad derived report chain as the main worker roughly every three
minutes whenever the watchlist was non-empty. The source-specific HKO, WU,
METAR and order-book captures already run independently, so these duplicate
derived runs added CPU and I/O pressure without preserving unique raw facts.

The repair is deliberately limited to the paper/watch supervisor:

- `weather-hunt.service`, its supervisor, both worker entrypoints and its
  systemd cadence override are now frozen by the runtime identity contract;
- the runtime topology audit includes direct `weather-hunt.service` ownership
  instead of silently reporting a timer-only census as complete;
- the hot-city worker defers its duplicate derived chain when the main cycle
  is not older than 15 minutes or one-minute host load is at least `2.0`;
- the worker retains the hot-city watchlist and an explicit deferred reason;
- both supervisor cadences are 600 seconds; fast source/book timers are
  unchanged;
- live, Telegram, risk and orders remain disabled by the systemd environment.

Local acceptance passed 5,073 tests, 21 skipped and 179 subtests. On server 68
two consecutive natural canary hot cycles reported
`hot_deferred_recent_main_cycle`. The second cycle retained five hot cities,
updated the watchlist in 0.293 seconds and explicitly deferred the duplicate
broad chain. The service stayed active with zero restarts, failed units
remained zero, and no new kernel OOM appeared. After the canary it used about
125 MiB, compared with roughly 861 MiB before the controlled restart. Runtime
identity is 53/53 `PROVEN`. Runtime topology now audits 77 timers plus one
direct service: 77/78 are `PROVEN`, with the only `NO_EVIDENCE` still the
pre-existing WeatherBuck v2 24-hour OOM window.

The fresh international ladder capture also passed its atomic verifier: 1,738
rows, zero fetch errors and one `capture_generation_id` propagated into the
79-event probability passport. The passport reported `complete`, zero row
generation mismatches and an empty `source_missing` list. The verifier's 704
weather/observation warnings belong to future rows retained in the wide raw
capture; they do not masquerade as complete current events. The 47 current or
past four-way event captures remain complete, while future events remain
explicitly non-decision evidence.

An independent cold-archive audit then replayed all four preserved July 30/31
international and US ladder journals together with the causal WU snapshots,
the AIFS/IFS histories, the frozen peak profiles and the settlement cache. It
reproduced exactly 5/18 `PROVEN`, 13/18 `NO_EVIDENCE` and 0 `BROKEN` readiness
results. The remaining cases are not missing books or model rows: their
historical books contain four roles and model values, but no settlement-aligned
station-day source existed at decision time; nine also lacked a peak profile
that had been generated before the target date. These fields cannot be added
retrospectively without hindsight. The current atomic generation contract now
persists them prospectively, so this is a bounded historical evidence gap, not
an active silent-green path.

The first current fully evidenced monetary shadow case is Wellington
`NZWN|2026-08-07`, `NO 12C`. Its entry retained a fresh two-sided book, depth,
spread, fees, station/date identity and post-peak timing. A later check joined
WU history and METAR at 11C, BKN cloud and 16 kt wind, while the market still
priced 12C YES near 94%. This remains an open paper position: the evidence
supports the reason for entry but does not prove profit until the official
daily final and market settlement are attached.

System capacity is not currently saturated: the host has two CPUs; since UTC
midnight its average one-minute load is 1.42, average CPU idle is 48.39%,
average I/O wait is 0.56%, and the run queue shows no persistently blocked
work. The historical hostname still says `1vcpu-1gb`, but the running host
reports two CPUs and 3.8 GiB RAM; capacity decisions use the live facts, not
the stale hostname.

## Calibration provenance replay repair and fresh acceptance

The first strict replay export still carried an integration defect: archived
events contained a usable calibrated probability surface, but did not freeze
the forecast-model set and calibration anchor-model set that current runtime
contracts require. As a result, all causally ready generations were rejected
as if model/horizon compatibility had never been checked.

The exporter now fails closed and records the distinction explicitly:

- missing calibration anchor provenance is `NO_EVIDENCE`;
- a disjoint forecast and calibration model set is `BROKEN`;
- a non-empty overlapping set freezes both lists and records compatibility as
  `PROVEN` in the event and historical replay provenance;
- official final and settlement remain excluded from decision-time input.

Local acceptance after this change passed 5,075 tests, 21 skipped and 179
subtests. Commit `4d21ed9f` was pushed, and the server exporter was replaced
only after retaining the previous untracked server copy in `/tmp` and matching
the new SHA-256 (`aa6fb150...a1eb3e0c`). No service restart was required.

A KATL canary exported 177 strict generations with zero `BROKEN` and proved
that the old `calibration_model_horizon_compatibility_not_proven` rejection
disappeared. The full immutable v9 input set then exported 771 generations:
zero `BROKEN`, 5 causally ready station-days and 13 retained `NO_EVIDENCE`
station-days. Replay v35 kept all 18 cases and all 771 generations, but made
zero monetary actions. The remaining universal blockers are not missing
model identity: the old dates did not causally freeze a forward calibration
for forecast-only money or a replay-proven mark-to-market exit policy for the
three transition strategies. Removing either blocker after seeing settlement
would introduce hindsight, so they remain explicit `NO_EVIDENCE`.

The settlement side is complete for the same control set: all 18 cases now
have a `PROVEN` official weather final and a `PROVEN` market payout bucket,
with zero station/settlement mismatch. The five causally ready station-days
are KATL, KLAX, KSFO, LIMC and RJTT. The other 13 remain `NO_EVIDENCE` only on
decision-time replay inputs: most lack the settlement-aligned station source
and same-generation weather/model/book join, and nine also lack a peak profile
frozen before the target date. Thus official resolution and bucket identity
are repaired for 18/18; historical strategy PnL is still intentionally
unscored rather than backfilled with hindsight.

Fresh server acceptance at 2026-08-07 03:36 UTC showed:

- `weather-hunt.service` active, zero restarts and no warning log entries in
  the preceding two hours;
- zero failed units, 3.2 GiB available RAM and 19 GiB free disk;
- current station-day contracts 47/47 `PROVEN`, zero `BROKEN`;
- current/past four-book generations 47/47 complete; 32 future events remain
  explicit pending observations;
- evidence health 21 `PROVEN`, 11 `NO_EVIDENCE`, zero `BROKEN`;
- WeatherBuck v2 completed 64 scheduled runs and zero failed runs after its
  final 2026-08-06 07:04 UTC memory-cgroup OOM. Its existing 500 MiB limit was
  not raised; recent peaks are mostly 350--424 MiB. The topology gate remains
  `NO_EVIDENCE` only because server time has not yet reached the end of the
  required 24-hour stability window;
- server 174 refreshed to health `ok`, warning count zero, failed units zero,
  Telegram disabled, real orders zero, and live/risk flags unchanged.

The Wellington position remains open and unscored. New open-day evidence now
shows an operational high-water value of 12C while the provisional WU history
summary and same-station METAR context still show 11C. The divergence is
retained as a provisional source conflict; no new monetary selection was made.
Its current lifecycle board proves that a quick exit is executable, but only
at an estimated realised paper loss of about USD 0.54. Hold, quick exit and a
25% partial sale remain parallel shadow observations until the official final
and settlement are attached; this report does not choose one with hindsight.

## Active-position weather contradiction and daily-health propagation

The entry passport is intentionally immutable, but that made a later adverse
weather observation easy to miss: an entry could remain individually
`PROVEN` even after the current station-day maximum had reached a held `NO`
bucket or passed a held `YES` bucket. The paper position and all observations
remain unchanged, but the transition health now evaluates the active position
against the newest operational station-day maximum on every generation.

The added invariant is `active_position_current_weather_alignment`:

- an open-day operational contradiction is `NO_EVIDENCE`, because the source
  is still provisional;
- a finalized official contradiction while the position remains active is
  `BROKEN`;
- no active positions, or current weather that does not contradict the held
  exact bucket, is `PROVEN`;
- HKO is joined by settlement station and uses its one-decimal-floor contract;
  VHHH remains context only;
- unknown sides, non-finite maxima, missing events and non-numeric bucket
  labels fail to `NO_EVIDENCE`, never to silent green.

The first server canary exposed a second integration gap: the lower transition
health showed the new `NO_EVIDENCE`, but `PAPER_EVIDENCE_HEALTH` did not yet
require that invariant. The aggregate health contract now requires it, so an
adverse active-position weather state cannot be hidden by otherwise healthy
entry, book and exit checks.

Local acceptance passed 5,080 tests, 21 skipped and 179 subtests. Commits
`32f3948a` and `61a6d158` were pushed. Deployment replaced only the two
paper/shadow builders and their frozen hash manifests, with the previous
server copies retained in `/tmp`; no main-service restart occurred.

The 2026-08-07 04:00 UTC server canary confirmed:

- runtime code identity 53/53 `PROVEN`, with zero canonical hash mismatch;
- board/state/master generation and state hash aligned and fresh;
- zero failed units and safety `paper_shadow_only`;
- NZWN `NO 12C` is explicitly
  `NO_EVIDENCE: operational_station_day_adverse_to_active_position`, because
  the operational station-day maximum is now 12C while the official daily
  history remains provisional;
- the same `NO_EVIDENCE` is propagated into the required invariants of the
  daily airport-transition runtime contract;
- no position, live order, Telegram notification or risk setting was changed.

Runtime topology remains 77/78 `PROVEN` only because three historical OOM
records still lie inside the rolling 24-hour window. WeatherBuck v2 continues
to complete under the unchanged 500 MiB limit, with no new OOM after the
2026-08-06 07:04 UTC repair point. The final topology claim must wait until
that exact server-time boundary passes and a fresh audit reports zero recent
OOM events.

## Executor 174 health-path discrepancy

A follow-up read-only check found that the legacy root
`/opt/polymeteo_executor/check_health.sh` reports `CRITICAL`, while the
collector process and the state generation consumed by server 68 are fresh.
This is not evidence that the executor stopped. The exact cause is a runtime
path split introduced by the release layout:

- `polymeteo-executor.service` runs
  `/opt/polymeteo_releases/current/polymeteo_unified.py` in collector-only
  mode;
- that process writes its current PID, heartbeat, minute state and trade feed
  under `/opt/polymeteo_releases/current/runtime`;
- the legacy shell check derives its runtime directory from
  `/opt/polymeteo_executor` and therefore reads the last files written on
  2026-07-31, including the PID of an exited release;
- `polymeteo-executor-state-publish.service` already reads the active release
  correctly and publishes a new content-addressed generation every minute.

At the time of the check the active release heartbeat, minute state and trade
feed were current, the service had one process, and the publisher completed
successfully. The stale legacy command was not reclassified as healthy.
Instead, commit `d3170e2d` made the stable wrapper select the active release
only when systemd explicitly proves collector-only mode. In that profile the
health check still requires one live PID, a fresh heartbeat owned by that PID,
fresh minute state, healthy METAR and a fresh trade snapshot. It excludes only
the legacy preview gate, which collector-only mode does not produce.

The full local suite passed 5,082 tests, 21 skipped and 179 subtests before the
final wrapper routing adjustment; its focused regression and wrapper suite
then passed 4/4, with shell syntax and diff checks clean. The two monitoring
files were installed with `/tmp` rollback copies and matching SHA-256 values.
The server canary returned `Detailed health: OK`, one process, the current PID,
fresh heartbeat, fresh 48-city trade snapshot and healthy NOAA-primary METAR.
`polymeteo-executor.service` remained active with zero restarts. No executor
restart, live flag, Telegram setting, order path or risk setting was changed.

## Four-book replacement economics acceptance

The retained server observer was checked row by row rather than accepted from
its aggregate counters. At 2026-08-07 04:24 UTC it contained 158 selection
transitions from 50 incremental source records:

- 84 replacements were `PROVEN`;
- 74 replacements remained `NO_EVIDENCE`;
- zero integrity errors and zero false-`PROVEN` violations were found;
- every `PROVEN` receipt kept `decision_influence=false`.

Every one of the 84 `PROVEN` transitions had all of the following evidence at
the decision timestamp: a real old-position bid, sufficient bid depth for a
full exit, quote age no greater than 300 seconds, an exit fee, a real new ask,
sufficient ask depth for a full entry, a second quote age no greater than 300
seconds, an entry fee and an explicit switching-friction value. The maximum
observed old and new quote ages were 299.036 and 298.944 seconds respectively.
No `PROVEN` transition had a missing bid.

The 74 non-proven transitions were retained, not discarded: 21 had no old
bid, 13 used a stale old quote, 13 lacked enough old-side depth for a full
exit, and 27 referred to a previous token outside the current four-role
capture. Thus current YES, current NO, +1 YES and +2 YES observations remain
available while an unexecutable replacement cannot masquerade as a paper
fill. This proves the observer's execution accounting contract; it does not
prove that a replacement is meteorologically correct or profitable.

## Observer cadence and integrity-latch repair

A fresh natural cycle exposed a false critical state after the earlier server
load reduction. The hot-city observer now runs every 600 seconds and can
explicitly defer its duplicate derived chain when the main cycle is fresh or
host load is high. Two older health checks still required a five-minute hot
report or literal `mode=hot`. They therefore converted the safe
`hot_deferred_recent_main_cycle` state into `blocked_integrity`, which then
latched through the hardening and project-integrity reports.

The repair aligns both health readers with the installed cadence while
remaining fail closed:

- a ten-minute hot interval has a five-minute publication allowance;
- only `hot`, `hot_deferred_recent_main_cycle` and
  `hot_deferred_server_load` prove hotlist coverage;
- `idle`, unknown modes, process errors and reports older than the bounded
  allowance still do not pass;
- source and book capture timers remain unchanged.

Local acceptance passed 5,085 tests, 21 skipped and 179 subtests. Commit
`999a2fa8` was pushed. The two paper/watch audit builders were deployed with
rollback copies in `/tmp` and matching SHA-256 values; no service restart was
needed.

The next natural server cycle completed without the false critical latch:

- core data integrity: `watch_warnings`, zero blockers;
- hardening guard: `warn`, zero blockers;
- bounded project integrity: `warn`, zero blockers;
- main loop: `warning_integrity_incomplete`, zero failed steps;
- hot loop safe deferral remained explicit, not silently green;
- `weather-hunt.service` stayed active with zero restarts;
- about 3.2 GiB host memory remained available.

The main service's roughly 0.9 GiB cgroup reading was decomposed before any
limit change: about 0.13 GiB was anonymous memory and about 0.87 GiB was
reclaimable file cache charged while the bounded audit read current artifacts.
It is retained as a resource warning, not mislabeled as a process leak or an
OOM. Live, Telegram, risk and orders were not changed.

## Executor 174 shadow-worker process-count repair

A later health sample briefly reported two `polymeteo_unified.py` processes.
The second PID was resolved before any process was stopped. Journal metadata
proved that it belonged to `weather-storm-context-shadow.service`, whose real
command was `weather_storm_context_shadow.py`; the canonical runtime path was
only a data argument passed through `--station-source`. The worker remained
strictly shadow-only and recorded zero orders, zero Telegram sends and no live
or risk changes.

The health matcher previously searched the entire command line for
`polymeteo_unified.py`. It now counts a process only when the first Python
script in argv is the unified runtime itself. A regression fixture includes a
simultaneous storm worker with the canonical file in `--station-source` and
requires `Process count: 1`. The focused tests passed 2/2; the complete suite
passed 5,085 tests, 21 skipped and 179 subtests. Commit `ffdea050` was pushed.

Only the active release health script was installed on executor 174, with the
rollback copy `/tmp/check_health.sh.bak_20260807_shadow_arg`; no collector or
observer service was restarted. During the next natural storm-context run,
the storm PID was active in its own cgroup while the health check still
reported one canonical collector, fresh heartbeat and trade snapshot, healthy
METAR and `Detailed health: OK`. This closes the false duplicate alert without
weakening detection of two real unified runtimes.

## Atomic passport archive growth and bounded migration

The remaining server-68 storage growth was traced to the atomic probability
passport archive. It contained 1,070 uncompressed generation files using about
5.04 GB and added another multi-megabyte JSON file every two minutes. The
current and previous daily ladder books were left hot because runtime readers
still depend on that window; the atomic generation archive was the safe target.

Commit `0997958a` changed new generation archives to deterministic compact
gzip while keeping `latest.json` uncompressed, and made the airport transition
reader accept both the legacy `.json` and new `.json.gz` formats. The existing
journal archiver gained an in-place mode which verifies the uncompressed SHA,
line count and a full restore before removing a raw source. A real canary
reduced 549,015 bytes to 34,629 bytes with identical restored SHA.

The first migration attempt exposed two additional controls before data loss:

- memory rose with a single 1,067-file process, so the archive service was
  deliberately stopped before its 512 MiB limit; already completed files were
  valid and the in-flight raw source remained present;
- one generation ID existed in both the old and new builder versions. Their
  events and order books were equal, but builder identity, build time and
  snapshot age differed, so byte identity correctly reported a conflict.

Commits `0ce9dde9` and `7de64565` therefore bound each apply run to 150 files
and preserve a conflicting source as a separately named, SHA-addressed gzip.
The primary and historical versions remain recoverable and the manifest records
the conflict instead of overwriting either copy. The complete local suite after
the final repair passed 5,090 tests, 21 skipped and 179 subtests.

Server migration acceptance:

- four bounded batches completed; the interrupted attempt was replaced by
  successful service results;
- the largest observed bounded batch used about 84 MiB, below the unchanged
  512 MiB limit;
- 1,070 atomic manifest rows have `restore_verified=true`, including one
  `archived_conflict_preserved` row;
- all 1,076 resulting gzip files passed `gzip -t`;
- raw generation count is zero after a later natural writer cycle, proving new
  cycles write gzip directly;
- filesystem use fell from 79% to 74%, increasing available space from roughly
  17 GB to 21 GB;
- the latest passport generation exists in its compressed archive and the next
  natural airport-transition cycle consumed the same generation successfully.

After the migration and hash-manifest refresh, runtime topology reported 78/78
active units `PROVEN`, 101/101 canonical entrypoints matched, zero failed last
runs, zero shared write targets and zero kernel OOM events in the rolling
24-hour window. `PAPER_EVIDENCE_HEALTH` is `NEEDS_EVIDENCE`, not `BROKEN`: the
remaining gaps are forward official settlements, causal comparison and proven
paper PnL. Live, Telegram, risk and orders were not changed.

## Forecast-horizon calibration repair — 2026-08-10

A later forward-paper miss audit exposed a narrower mathematical contract
violation. Station calibration v2 is trained from the last IFS/AIFS forecast
available **before station-local midnight**, but the atomic passport checked
only model names. It therefore applied a day-ahead station mean error to
same-day model updates generated after midnight. The effect was material: the
RCSS calibration added about `+3.946 C` to same-day forecasts and moved the
exact-degree mode several buckets above the official result.

`market_interval_run_aligned_normal_v2` now freezes each contributing model's
cycle and generation time. For calibration memories with anchor run
`latest_available_before_station_midnight`, all contributing forecasts must
also have been available before that station-day began. Missing clocks or an
after-midnight cycle fail closed; the historical station bias is not applied
and the existing uncalibrated fallback surface is retained for observation.
The contributing model set must also match exactly; partial overlap such as
`IFS` versus calibrated `IFS+AIFS` is no longer accepted.
The mismatch remains explicit in `calibration_compatibility`, so it cannot
silently authorize money.

The missed-opportunity observer records that repaired fallback as the separate
`RUN_ALIGNED_UNCALIBRATED_FALLBACK` forward-paper variant. It can accumulate
future official outcomes without weakening the strict monetary gate. This
repair does not claim that the fallback is profitable. A horizon-matched
same-day calibration needs multiple independent forward dates before it can
replace the fallback.
