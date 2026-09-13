# Prospective US guidance comparison

Installed 2026-09-09 08:46:57 UTC, activated08:47:04.340556 UTC. Server68 isolated state/server68/us-guidance-comparison-v1/run_us_guidance_comparison_v1.py; timer weather-us-guidance-comparison-v1 every600s, CPU5%,128MiB,45s,AF_UNIXonly. No production-release files overwritten. Output state/server68/outputs/us_guidance_comparison_v1/latest.json and journal.sqlite. Install_receipt.json pins code and units; three hashes verified. Manual canary and initial timer run succeeded,416ms CPU latest, five immutable cases, second run no duplicates. Seven tests pass.

Comparison uses identical observed high for all variants: base GFS+ICON, plusHRRR, plusNBM, plusboth. Fixed equal weights on remaining hourly forecast maxima floored at observed high. This is a diagnostic weather estimator, NOT a reproduction of the current probability model. No fitting, orders, fees, execution or PnL. First cutoff each local hour is frozen, including failures. Different products retain cycle and full curve, input SHA retained. Coverage must extend to last local hour with no hourly gaps; HRRR maxcycleage4h,NBM8h,global12h.

Existing finalized closeout passports supply exact labels only if status, station/day alignment, settlement-source identity, finalized flag, source SHA and receipt clock all pass. 126 of190 inspected US passports satisfy initial final-identity flags; this does not label current unfinisheddays. First five cases await exact targets. Labels retain versions; forecast records never overwritten. Pairwise errors refer to the same cutoff; hourly observations correlated, compare equal station-days before promotion. Journal64MiB hard cap, stopat60MiB without deleting.

First observed results: base/NBM available for KATL,KDAL,KAUS,KHOU. HRRR rejected for insufficient remaining horizon. KMIA rejected because day_max observation03:53UTC is23:53 previous local day although received04:01:55UTC today. The experiment catches this; upstream us_official_source_snapshot still needs a separate local-day repair. Do not say all sources fixed. HRRR needs a justified horizon solution, not disabling completeness checks.

No pilot/trading city expansion. No probability comparison, market execution or profit proof. Rollback: disable this timer and preserve evidence; no overwritten source files to restore. Multi-day outcomes remain pending.

## 08:55 UTC — local-day repair and HRRR-tail v2

Production capture_us_official_sources.py repaired from exact remote version.
Observation time must belong to captured local day before becoming day_max;
prior maxima with a different observation day are quarantined. Synoptic maximum
now retains observation time and has the same day guard. Latest current observations
are still retained independently. Backups of code/state/two manifests are under
outputs/us_day_repair_20260909_backup on68. Bounded64MiB history-tail replay verified
it begins before earliest US midnight, recovered same-day observations. Corrected
KMIA and KLGA state only; no history deletion. KMIA27.2C now04:53UTC ratherthan
previous-day03:53UTC; KLGA23.3C04:51UTC. Both registered code hashes match. Collector
08:54:43 snapshot verified, service successful, timer active.

Guidance v2 under state/server68/us-guidance-comparison-v2, independent new journal
outputs/us_guidance_comparison_v2. Existing timer/service name retained, service
points to v2, previous.service rollback stored alongside installreceipt. V1journal
preserved. HRRR uses its contiguous hourly window; beyond last available future
HRRR point, uses coincident GFS/ICON hourly mean. No silent filling of HRRR gaps;
missing/stale global tail blocks. Variants explicitly named plus_hrrr_global_tail
and plus_both_global_tail; never claim a pure full-day HRRR forecast. Fixedweights
are a diagnostic experiment, not a calibrated independent ensemble; global tail
is correlated with base. No production probability-model changes.

13 tests passed (three rollover/recovery, seven baseline guards, three HRRRtail).
V2 initialrun08:55:42.886501UTC: all five stations, all fourvariants, no rejections.
Service exit0, both timers active. New cases wait for exact finalized labels;
quality improvement not yet measured. This was narrow source-state repair plus
isolated experimental forecast replacement, not a complete system audit.
