# Singapore and Hong Kong remaining-day repair

User authorized repair of the current-day hourly gap for WSSS/HKO. Production target verified at 2026-09-09 13:50:24 UTC: server68, 68.183.9.4, /opt/weather-hunt/new-chat. Initial install 13:59:13 UTC; final receipt-delivery fix installed 14:08:37 UTC. Server174 unchanged. No new provider/subscription; no live/risk/order/Telegram changes. An existing HKO collector received a bounded five-minute schedule after its hourly-loop bottleneck was proven.

## Changes

1. Source contract now obtains WSSS current temperature from existing last_good_metar separately from day_max_source_observation. Requires exact WSSS identity, same local date, existing `metar_noaa_fast_batch` or `metar_noaa` provenance, PROVEN first-seen status, observation ID, finite temperature and observation <= first receipt <= capture. The existing freshness check remains. High-water evidence, maxima and source authority do not change. HKO still uses HKO; VHHH cannot substitute.
2. New `core/asia_remaining_day_context_v1.py` calculates current-day remaining GFS/ICON context, attached by the existing free-model runner to WSSS/HKO events. Current observation must be <=30 minutes old, forecast cycle <=24 hours old. Both models must cover every remaining hourly grid point and supply same-cycle next-midnight bracket. The original forecast row validator checks grid, cycle, receipt times, sampled maximum and honest full-day completeness flags. No mixing cycles, extrapolation or synthetic past hours.
3. Reports raw and six-hour-decayed current-bias estimates separately, with current temperature, reached maximum, per-model future peak, forecast cycle and observation times. Equal NOAA/DWD weighting and bias decay follow existing experimental hypotheses. Absolute current bias >6C rejects calculation. This is uncalibrated research context, not new entry probabilities or an exact settlement forecast. Midnight is a forecast bracket for a linear supremum, never an observed maximum.
4. Original full-day event `status`, contracts and probabilities remain unchanged. `remaining_day_context` is explicitly separate and `decision_influence=false`, `NO_ENTRY_RESEARCH_ONLY`. Tomorrow is not processed as today's remaining window. Full-day model still honestly reports missing full-day anchors for these two current-day events.
5. New model evidence epoch: `evidence_remaining_day_context_v2` under both free-model output directories. Earlier DBs, including `evidence_complete_day_pair_v1`, remain untouched and are not pooled into the new scoreboard. `remaining_day_cases` retains seven days of compressed forward records, including relevant raw forecast rows and point receipts, input hashes, clocks and estimates. The latest context is also published under `remaining_day_context/latest.json`, including unavailable states rather than retaining stale successful data.

## Validation

101 tests passed across source contract, atomic passport, pair model and new remaining-day context. New checks cover partial-day/complete-remaining-window, last-hour midnight bracket, missing hour, missing boundary, cycle disagreement, future receipts, wrong station, stale observation, local date rollover, high-water below current, VHHH rejection, non-interference with full-day results and other cities, and proven WSSS receipt requirements.

Saved production replay: WSSS current29C/reached33C; HKO current28.7C/reached32.2C. Both raw and bias-adjusted point estimates stayed at the reached maximum in that snapshot. This is not a prediction guarantee or a profit claim. Replay evidence in outputs/asia_remaining_repair_20260909/replay_result.json.

## Deployment / rollback

Backup on server68: outputs/asia_remaining_repair_20260909/20260909T135913Z. Exact original/candidate files and installer retained locally under outputs/asia_remaining_repair_20260909/.

Installed SHA256:
- core/weather_market_source_contract.py: cb5c5e7ebc6bde2b803a81307ccf1b106196a7d9ec5f7fbbd6d846c75188b95f
- work/run_free_market_model_v2.py: 8af5ae5db13f37692a1a63aa86e2019fb3655ed25bea5601b174158c4a6b29bd
- core/asia_remaining_day_context_v1.py: 49eefa2427c1d1c3c355cd6b37a4e001d1d80e3fb704523ca99849bf27b91bea

Both runtime manifests updated; new module registered in code identity. Freeze protected artifacts validated unchanged by installer. Rollback restores the two pre-existing source files and manifests from backup and removes only the newly added module; retain research evidence directories. Do not replace runtime with the entire dirty local repository.


## Additional production delivery defect

The first regular run correctly rejected WSSS: the old overlay copied the maximum's first-seen clock into last_good_metar fields. It also exposed a slower full weather snapshot: source main METAR had14:00 observation received14:00:54, while weather projection still showed13:30. The final overlay preserves two separate current-METAR evidence candidates (original weather state and canonical source state), each retaining its own exact ID/receipt/provider. The contract validates both and selects newest valid observation. No high-water fields or weather health flags are promoted/replaced for this purpose.

Final changed ladder SHA: 699923242ddabdf96024054ec3b8595d5b7b77aca2498e480be8850abddd4532. Exact production candidate is outputs/asia_remaining_repair_20260909/ladder_v3.py; local ladder file predates previous production-only changes, so it was not overwritten wholesale.

Additional backups:14:05:15 UTC (before first overlay repair) and14:08:37 UTC (before final candidate selection), under the same server output repair directory. For full pre-task rollback restore contract/runner/manifests from13:59:13 backup, ladder from14:05:15 backup, remove newly added asia module; retain all evidence DBs. The small v1 context evidence epoch from initial unavailable runs is retained separately.


## HKO source scheduling repair

Production proved the HKO file had not advanced since13:45:25. Existing owner was `work/run_live_preprint_pult_loop.py --interval-sec 3600 --weather-refresh-sec 3600`, so a source required to be <=30min old was only collected inside an hourly report loop.

Installed `weather-hko-source-refresh-v1.service` + `.timer` in /etc/systemd/system: every five minutes at second30, timeout75s, CPU15%, memory128MiB. It invokes the existing official collector; it is not a new provider. Existing file lock serializes all writers. Added CLI-default120s minimum repeat interval inside the same lock; a cache hit preserves original timestamp and requires same local date/station/provisional-valid status. Failed and future-dated snapshots do not qualify. Direct function default remains0 for historical/replay compatibility. The hourly loop remains running; its occasional duplicate invocation skips a recently successful collection.

Collector final SHA: c53750453eec13415e3dd27b95f9749779fa9e8ce9734e5651c2b2e5532b2c3a. Backup: outputs/asia_remaining_repair_20260909/20260909T141644Z. New unit files and exact collector candidate in local repair evidence directory. For scheduling rollback disable/remove only these two new units, restore collector+manifests from corresponding backup, daemon-reload. Full pre-task rollback must also remove new units and restore the collector original.

Source runtime proof: service14:17:25–14:17:33 UTC success,0.389CPU seconds. New snapshot generated14:17:32, observation14:00, HKO28.7C/runningmax32.2C, verified_live_provisional, no source_errors. Candidate HKO suite12passed plus direct shared-cache no-refetch/no-relabel check. Combined selected suites113passed (101 core/delivery +12 HKO).

## Final production proof,14:23:31 UTC

Both actual consumers now publish `remaining_day_context_available=2`:
- full model output generated14:21:50.838793 UTC,12 persisted remaining-day records;
- ten-city scoped output generated14:22:06.770549 UTC,16 persisted remaining-day records.

| Station | Observation UTC | Receipt UTC | Current C | Reached max C | Raw/adjusted remaining-day maximum estimate C |
|---|---|---|---:|---:|---:|
| HKO |14:10:00|14:20:36|28.7|32.2|32.2 /32.2|
| WSSS |14:00:00|14:00:54|29.0|33.0|33.0 /33.0|

Both contexts `REMAINING_DAY_CONTEXT_AVAILABLE`, no rejection, `decision_influence=false`. Original full-day status deliberately remains unavailable: this is a separately labelled remaining-day estimate, not a falsified whole-day forecast. The context is now available to the current pipeline and its journal, but is not promoted into automatic entry probabilities.

HKO scheduled refresh also succeeded14:20:31–14:20:36, independently of the hourly report loop. At14:20:15 both runtime manifests and all protected freeze artifacts had zero mismatches. New unit files are stored under deploy/systemd locally. No evidence of profitability or probability calibration is asserted by this repair.
