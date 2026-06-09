# Weather Brain 7-Phase Repair Execution

Historical snapshot: this document preserves the 2026-06-09 operator repair
thread. Do not treat embedded counts, P0/P1 lists, PnL rows, or VPS status as
current truth. Current operational state must come from the active boards listed
in `docs/ACTIVE_RUNTIME_MAP.md`.

Updated: 2026-06-09

This is the working execution sheet for the current Polymeteo weather-brain
repair plan. It is an operator/control document only: it does not enable live
trading, change risk limits, change core forecast logic, change Telegram/live
watcher behavior, or place orders.

## Goal

Turn the current broad weather-brain surface into a narrow, auditable money-lane
control flow:

- data stays fresh and explainable;
- source conflicts are resolved or kept hard-blocked;
- uncertain early rows are collected only as paper evidence;
- strict and soft paper rows close out separately;
- Telegram only sees strict, fresh, source-clean operator-watch candidates;
- confidence cannot be treated as strong if calibration says it is overconfident.

## Current Baseline

Latest VPS state after the source resolution split on 2026-06-09:

- go/no-go: `hold_quality_repairs`;
- active P0 in gap/go-no-go: `LLBG`;
- active P1 in gap/go-no-go: none;
- `weather_brain_gap_repair_board`: `P0=1`, `P2=46`;
- `temperature_core_audit_board`: source-blocked `EGLC`, `FACT`, `LLBG`;
- `source_conflict_resolution_board`: `source_repair_required=3`
  (`EGLC`, `FACT`, `LLBG`);
- `FACT` was moved out of generic source P0 and into a `P1`
  TAF/observed-heating repair path;
- `EGLC` can still appear in source-blocked runtime snapshots, but the gap
  board keeps it as late/timing/pending-truth context rather than a go/no-go
  P0 when the current source blocker is not the LLBG-style hard split;
- `OEJN` was moved out of hard source repair after current observed evidence
  showed fresh METAR, WU/METAR agreement, strong source consistency, and high
  observation trust; it remains non-TG because preview/closeout gates still
  block it;
- `EGLC` moved out of the hard source-blocked set after the supported
  late-context PWS/METAR split was classified as advisory, not LLBG-like hard
  source repair;
- `weather_brain_source_reliability_drilldown_board` now separates
  `resolution_class`: `timing_wait=19`,
  `source_split_validation_required=1`,
  `observed_support_refresh_required=1`,
  `nowcast_replay_required=1`,
  `source_context_conflict=5`,
  `source_context_missing=2`,
  `truth_bucket_wait=2`;
- strict paper signal candidates remain `0`;
- strict paper Telegram watcher remains `selected=0`, `sent=0`, `failed=0`;
- strict supported closed rows are `2` current money-lane in the refreshed
  go/no-go summary, with `supported_pnl_usd=3998.0`;
- no live flags, risk limits, orders, or Telegram sends were changed by this
  repair.

Earlier checked VPS artifacts showed:

- evidence queue: fresh, `queue_age_sec=1`;
- go/no-go: `hold_quality_repairs`;
- active P0 in go/no-go/source layer: `LLBG`;
- active P1 in go/no-go/source layer: `KLAX`;
- source-blocked ICAOs in go/no-go: `LLBG`;
- source drilldown rows: `33`;
- strict paper Telegram candidates: `0`;
- strict-like price blockers: `0`;
- source drilldown policy artifact gaps: `24`;
- policy coverage missing: `0`;
- closeout review required: `23`;
- true nowcast conflicts: `2`;
- explicit hard source root causes now split into:
  `pws_metar_local_hotspot_conflict=1` and
  `post_peak_forecast_above_daymax_conflict=3`;
- strict paper Telegram candidates: `0`;
- strict supported rows: `4` current money-lane / `15` all supported-like;
- strict closed rows: `4` current money-lane / `15` all supported-like;
- soft supported rows: `6`;
- soft closed rows: `2`;
- forecast/truth scored snapshots: `6781`;
- probability scored observations: `4050`;
- overall calibration quality: `needs_penalty_or_review`.

## Phase 1 - P1 Source / Nowcast Repair

Purpose: close or explain the P1 source conflicts for `HKO` and `KBKF`.

Active artifacts:

- `reports/analysis/weather_brain_gap_repair_board.json`
- `reports/analysis/weather_brain_source_reliability_drilldown_board.json`
- `reports/analysis/source_conflict_resolution_board.json`
- `reports/analysis/source_response_integrity_audit.json`

Acceptance:

- each blocked ICAO has an explicit root cause: stale source, parser issue,
  TAF conflict, source mismatch, or insufficient observation;
- if conflict is unresolved, the ICAO remains blocked for Telegram/strict
  promotion;
- if a single source is bad, downgrade that source rather than quarantine the
  entire city forever.

Current status: diagnostic taxonomy implemented; upstream source repairs still
needed.

Completed later on 2026-06-09:

- added KBKF source registry/settlement context so WU KBKF is treated as the
  settlement-facing observed source and METAR/TAF remain support evidence;
- added a narrow `wu_primary_taf_missing_support_advisory` path so fresh WU
  fact + scanned actual bucket + missing TAF support does not become a generic
  hard source repair;
- added `weak_source_grade_D_intraday_pending` so a pre-sunrise / rollover
  row with fresh source and no usable actual bucket is classified as
  `grade_only_watch`, not `source_repair_required`;
- aligned `weather_brain_source_reliability_drilldown_board` so
  `actual_bucket_pending_intraday` becomes `intraday_pending_bucket` with
  conditional status and Telegram suppressed until first usable bucket, fresh
  timing, and real price;
- kept LLBG hard-blocked because it still has real `pws_metar_divergence`,
  local-hotspot/source conflict, runner-up too close, broad surface, and
  weather-variable disagreement;
- deployed source policy, source response audit, registry config, drilldown
  board, and tests to the VPS;
- rebuilt source, temperature core, decision, gap, quality, go/no-go, strict
  paper, and strict Telegram watcher boards on the VPS.

Latest VPS effect after KBKF/LLBG split:

- `source_response_integrity_audit`: `warning=47`, `critical=0`,
  `weak_source_rows=0`;
- `source_conflict_resolution_board`: `source_repair_required=2`
  (`LLBG`, `ZUCK`);
- `temperature_core_audit_board`: `source_blocked_icaos=['LLBG']`;
- `weather_brain_gap_repair_board`: active P0 `LLBG`, active P1 `KLAX`;
- `weather_brain_go_no_go_control_board`: source-blocked `LLBG`,
  verdict remains `hold_quality_repairs`;
- `weather_brain_source_reliability_drilldown_board`: `KBKF` is
  `intraday_pending_bucket`, status `conditional`, TG risk `medium`;
- strict paper signal candidates remain `0`;
- strict paper Telegram watcher remains `selected=0`, `sent=0`, `failed=0`.

Completed later on 2026-06-09:

- refined source reliability drilldown so LLBG-like `pws_metar_divergence` +
  `consensus_local_hotspot` rows no longer appear as a generic
  `source_conflict`;
- added `pws_metar_local_hotspot_conflict` with
  `data_gap_type=pws_metar_local_hotspot_divergence` and a hard promotion state
  `blocked_until_local_hotspot_source_split_resolved`;
- refined ZUCK-like closeout rows so `closeout_mode` +
  `forecast_above_daymax_after_peak` is separated as
  `post_peak_forecast_above_daymax_conflict`;
- kept both classes hard for Telegram/strict promotion: this is diagnostic
  clarity, not filter loosening;
- rebuilt source drilldown, quality repair, go/no-go, strict paper signal, and
  strict paper Telegram watcher boards on the VPS.

Latest VPS effect after all-city hard source taxonomy split:

- `weather_brain_source_reliability_drilldown_board` rows: `33`;
- root causes:
  `intraday_pending_bucket=1`, `late_context_conflict=19`,
  `nowcast_conflict=2`, `parser_issue=3`,
  `post_peak_forecast_above_daymax_conflict=3`,
  `pws_metar_local_hotspot_conflict=1`, `taf_conflict=3`,
  `taf_missing=1`;
- `LLBG`: `pws_metar_local_hotspot_conflict`,
  `data_gap_type=pws_metar_local_hotspot_divergence`,
  `operational_status=blocked`, `telegram_candidate_risk=high`;
- `ZUCK`: `post_peak_forecast_above_daymax_conflict`,
  `data_gap_type=post_peak_forecast_vs_observed_daymax_conflict`,
  `operational_status=blocked`, `telegram_candidate_risk=high`;
- `KBKF`: still `intraday_pending_bucket`, `operational_status=conditional`,
  `telegram_candidate_risk=medium`;
- strict paper signal candidates remain `0`;
- strict paper Telegram watcher remains `selected=0`, `sent=0`, `failed=0`.

Completed later on 2026-06-09:

- fixed a diagnostic false positive where `consensus_sparse_support` matched
  the substring `parse` and incorrectly became `parser_issue`;
- fixed a similar broad `stale` match so `nearby_partly_stale` support noise no
  longer becomes the primary `stale_observation` root cause when the observed
  source itself is fresh;
- after rebuilding on the VPS, `KLAX` moved from `parser_issue` to
  `low_reliability_or_bootstrap`;
- active go/no-go P1 list cleared; active P0 remains `LLBG`;
- `weather_brain_quality_repair_action_board` dropped from `305` to `304`
  actions and from `P1=238` to `P1=237`;
- strict paper signal candidates remain `0`;
- strict paper Telegram watcher remains `selected=0`, `sent=0`, `failed=0`.

Verification after sparse/stale diagnostic fix:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_source_response_integrity_audit.py \
  tests/test_source_conflict_resolution_board.py \
  tests/test_weather_brain_strict_paper_signal_board.py \
  tests/test_weather_brain_strict_paper_telegram_watcher.py

bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

Result: focused source/strict tests passed (`82 passed`), money/weather smoke
passed (`62 passed`), runner safety smoke passed (`21 passed`).

Completed later on 2026-06-09:

- refined nowcast repair classes so WU-leading / METAR-lag rows are separated
  from direct nowcast-vs-observed replay;
- `EPWA` now remains `nowcast_conflict`, but its `nowcast_repair_class` is
  `repair_observed_support_before_nowcast_judgment` with tags
  `forecast_conflict` and `wu_leads_stale_metar`;
- `LTFM` remains `nowcast_conflict`, with
  `nowcast_repair_class=direct_nowcast_vs_observed_replay`;
- this keeps both rows conditional/high TG risk and does not promote either to
  Telegram/strict;
- active go/no-go P0 remains `LLBG`; active P1 remains empty;
- strict paper signal candidates remain `0`;
- strict paper Telegram watcher remains `selected=0`, `sent=0`, `failed=0`.

Verification after nowcast repair split:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_source_response_integrity_audit.py \
  tests/test_source_conflict_resolution_board.py \
  tests/test_weather_brain_strict_paper_signal_board.py \
  tests/test_weather_brain_strict_paper_telegram_watcher.py

bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

Result: focused source/strict tests passed (`83 passed`), money/weather smoke
passed (`62 passed`), runner safety smoke passed (`21 passed`).

Completed later on 2026-06-09:

- added source-split evidence fields to `source_response_integrity_audit` and
  `weather_brain_source_reliability_drilldown_board`;
- fields now include `wu_metar_delta_c`, `pws_metar_delta_c`,
  `source_consistency_score`, `observation_trust_score`,
  `pws_support_rate`, `pws_metar_divergence_rate`, `nearby_support_rate`,
  `source_reliability_score`, and `source_reliability_sample_size`;
- rebuilt source response, conflict resolution, source drilldown, quality,
  go/no-go, strict paper, and strict Telegram watcher boards on the VPS;
- `LLBG` now shows the actual evidence behind the P0:
  `fastest_obs_source=pws`, `pws_metar_delta_c=-5.0`,
  `source_consistency_score=0.45`, `observation_trust_score=0.58`,
  `pws_support_rate=0.0`, `pws_metar_divergence_rate=1.0`,
  `nearby_support_rate=0.0`, `source_reliability_score=0.014`,
  `source_reliability_sample_size=1`;
- `LLBG` remains hard-blocked as `source_repair_required` with cap `20`;
- strict paper signal candidates remain `0`;
- strict paper Telegram watcher remains `selected=0`, `sent=0`, `failed=0`.

Verification after source-split evidence plumbing:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_source_response_integrity_audit.py \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_source_conflict_resolution_board.py

bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

Result: focused source/drilldown tests passed (`67 passed`), money/weather
smoke passed (`62 passed`), runner safety smoke passed (`21 passed`).

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_source_response_integrity_audit.py \
  tests/test_source_conflict_resolution_board.py \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_weather_brain_decision_board.py \
  tests/test_temperature_core_audit_board.py \
  tests/test_weather_brain_quality_repair_action_board.py \
  tests/test_weather_brain_go_no_go_control_board.py

bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

Result: source/decision focused suites passed (`96 passed`, then `70 passed`);
money/weather smoke passed (`62 passed`); runner safety smoke passed (`21
passed`).

Immediate next action: repair true source blockers `LLBG` and `ZUCK`; treat
`KBKF` as timing/first-bucket wait plus shadow calibration cap work, not as an
active source P0.

Completed on 2026-06-09:

- deployed a source drilldown diagnostic fix to keep explicit `taf_conflict`
  separate from `taf_missing`;
- rebuilt `weather_brain_source_reliability_drilldown_board` on the VPS;
- rebuilt `weather_brain_quality_repair_action_board` on the VPS;
- `HKO` is now classified as `taf_missing`;
- `KBKF` initially surfaced as `nowcast_conflict`;
- both remain high Telegram risk and suppressed until their source root cause is
  resolved.

Completed later on 2026-06-09:

- refined source drilldown taxonomy so `late_context_conflict_watch` is not
  mislabeled as true `nowcast_conflict`;
- added `late_context_conflict` with `data_gap_type =
  late_context_or_stale_observed_support`;
- added `thermal_issues` to the drilldown rows so missing trace / closeout
  context is visible next to source flags;
- rebuilt source drilldown and quality repair boards on the VPS.

Latest VPS distribution after the first taxonomy split:

- `late_context_conflict`: `20`;
- true `nowcast_conflict`: `2`;
- `parser_issue`: `6`;
- `stale_observation`: `1`;
- `taf_conflict`: `3`;
- `taf_missing`: `1`.

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_weather_brain_quality_repair_action_board.py
```

Result: `13 passed`.

Immediate next action: repair true nowcast conflicts first (`EFHK`, `WMKK`),
then repair late-context/stale/trace classes separately instead of treating all
of them as nowcast failures.

Completed later on 2026-06-09:

- added `preview_policy_class` to source drilldown so every blocked/noisy city
  separates source quality from preview/policy state;
- added `policy_artifact_state` and `policy_artifact_gaps` so missing coverage
  identifies the exact missing artifacts instead of only saying "policy rows are
  missing";
- deployed the updated source drilldown board to the VPS;
- rebuilt source drilldown and quality repair boards on the VPS.

Latest VPS distribution after policy artifact diagnostics:

- root causes: `late_context_conflict=21`, `nowcast_conflict=2`,
  `parser_issue=6`, `taf_conflict=3`, `taf_missing=1`;
- nowcast repair classes:
  `repair_policy_rows_before_nowcast_promotion=1`,
  `shadow_policy_nowcast_review=1`;
- preview policy classes:
  `policy_coverage_missing=16`, `closeout_review_required=7`,
  `shadow_only_policy=3`, `no_current_action_signal=2`,
  `forward_collection_required=1`, `other_preview_policy_block=4`;
- policy artifact states: `policy_artifact_gap=24`,
  `policy_artifacts_complete=9`;
- for all `policy_coverage_missing` rows, the missing artifacts are
  `current_positioning_matrix`, `city_status_matrix`, and
  `city_promotion_or_maturity`;
- `EFHK`: true nowcast conflict, but policy state is `shadow_only_policy`;
- `WMKK`: true nowcast conflict plus missing policy/maturity coverage, so
  coverage must be restored before source promotion can be judged.

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_weather_brain_quality_repair_action_board.py

bash scripts/money_weather_brain_smoke.sh
```

Result: `15 passed` for source/quality hardening boards and `56 passed` for
the money/weather brain smoke.

Immediate next action: restore nightly policy/maturity coverage for the 16
`policy_coverage_missing` ICAOs, then replay `WMKK` nowcast-vs-observed with
fresh observed support. Keep `EFHK` shadow-only until its nowcast conflict is
replayed under current policy.

Completed later on 2026-06-09:

- fixed `runtime_preview_gate.py` so `city_promotion_review.csv` is treated as
  the specific promotion subset and `city_maturity_report.csv` remains fallback
  coverage for cities missing from that subset;
- added an empty-startup guard so a blank imported/manual state cannot overwrite
  a non-empty `preview_gate_log.csv`;
- added `scripts/build_city_maturity_report.py --no-refresh-audit` for fast
  operator rebuilds from existing `city_trade_base_audit.csv` when the full
  runtime snapshot audit is too heavy for immediate repair;
- deployed `runtime_preview_gate.py` and `build_city_maturity_report.py` to the
  VPS;
- rebuilt `city_maturity_report.csv` on the VPS from existing trade-base audit:
  row count moved to `49`, and all 16 previously missing ICAOs are present in
  maturity coverage.

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_runtime_preview_gate.py \
  tests/test_city_maturity_report.py \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_weather_brain_quality_repair_action_board.py

bash scripts/money_weather_brain_smoke.sh
```

Result: `30 passed` for targeted tests and `56 passed` for the money/weather
brain smoke.

VPS status:

- `city_maturity_report.csv`: `49` rows;
- all 16 previously missing policy/maturity ICAOs are present in maturity
  coverage;
- `polymeteo-executor.service` was restarted and is active on the new code;
- `preview_gate_log.csv` has not yet been refreshed by a post-restart runtime
  export, so source drilldown may still show stale `policy_coverage_missing`
  until the next full runtime export completes.

Immediate next action: wait for or trigger a clean post-restart trade-feed
export from the active runtime, then rerun `source_response_integrity_audit`,
`weather_brain_source_reliability_drilldown_board`, and
`weather_brain_strict_paper_signal_board` to confirm the stale
`policy_coverage_missing` class clears on current server artifacts.

Completed later on 2026-06-09:

- added `--fast-artifact-refresh` to `scripts/audit_city_trade_bases.py` so
  archive/config counts can be refreshed without a heavy runtime snapshot scan;
- synced the real local `LFPB` hourly/daily artifacts to the VPS;
- added verified IEM/ASOS targets for `CYYZ`, `KBKF`, `KSFO`, and `ZUCK` in
  `scripts/asian_history_scraper.py`;
- added a high-priority IEM backfill repair path for those four ICAOs in
  `scripts/weather_brain_historical_prior_coverage_audit.py`;
- ran a safe probe backfill on the VPS for `2026-05-15` through `2026-05-26`;
- rebuilt audit/maturity/source/strict boards on the VPS;
- fixed stale `base_config_error` correction in
  `scripts/source_response_integrity_audit.py` so source drilldown trusts the
  current maturity state instead of stale preview text.

Latest VPS effect after the base-config repair:

- `BASE_CONFIG_ERROR`: `0`;
- city trade-base audit:
  `SHADOW_BASE_NEEDS_CLOSEOUT_PROOF=30`, `SUPPORT_ONLY_ALERT_GATED=7`,
  `TRADE_ALERT_BASE_OK=7`, `SHADOW_BASE_OK_FORWARD_REQUIRED=2`,
  `SHADOW_BASE_CLOSEOUT_REVIEW_REQUIRED=1`;
- `CYYZ`, `KBKF`, `KSFO`, and `ZUCK` now have verified hourly/daily probe
  artifacts and moved from base-config failure to closeout/proof collection;
- these four still lack forecast-error memory and are not promotion/TG-ready;
- source drilldown no longer reports `base_config_error` for those cities.

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_source_response_integrity_audit.py \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_asian_history_scraper_targets.py \
  tests/test_weather_brain_historical_prior_coverage_audit.py \
  tests/test_city_trade_base_audit.py \
  tests/test_city_maturity_report.py
```

Result: `85 passed` before the final strict-board observability patch.

Immediate next action: collect/repair forecast-error memory for the probe
backfilled cities and keep them in closeout/proof mode until enough verified
history exists. Do not promote them to Telegram or live based only on hourly
archive presence.

## Phase 2 - Surface Concentration Repair

Purpose: handle `RPLL`, `WMKK`, and then `WSSS` without forcing weak surfaces.

Active artifacts:

- `reports/analysis/weather_brain_gap_repair_board.json`
- `reports/analysis/bucket_ladder_health_board.json`
- `reports/analysis/weather_variable_impact_board.json`
- `reports/analysis/heating_path_quality_board.json`

Acceptance:

- each ICAO is tagged as `uncertain_by_weather`, `needs_fresh_obs`,
  `surface_repaired`, or `keep_blocked`;
- broad surface remains uncertainty, not a forced signal;
- runner-up distance and weather-variable disagreement are visible.

Current status: in progress.

Immediate next action: compare top bucket vs runner-up distance for `RPLL` and
`WMKK`, then check whether the broad surface comes from missing/late data or a
real ambiguous weather day.

## Phase 3 - Price / Bucket Availability Audit

Purpose: make `price_defaulted_or_missing` explainable instead of one opaque
blocker.

Active artifacts:

- `reports/analysis/weather_brain_strict_paper_signal_board.json`
- `reports/analysis/weather_brain_paper_trade_simulator.json`

Acceptance:

- price blockers are split into diagnostic classes;
- missing/defaulted/invalid prices stay hard-blocked for Telegram;
- paper can retain diagnostic evidence without pretending default prices are
  real executable prices.

Current status: implemented for diagnostics, paper price propagation, and strict
watch timing discipline.

Completed on 2026-06-09:

- added `price_diagnostic_class` to
  `scripts/weather_brain_strict_paper_signal_board.py`;
- added summary fields `by_price_diagnostic_class` and `price_blocker_icaos`;
- kept existing strict/TG blocker behavior intact;
- added tests for defaulted, missing raw, and invalid raw prices.

Completed later on 2026-06-09:

- added paper-only price enrichment from `weather_brain_pre_flip_alert_board`
  market comparison when `strategy_price` is missing;
- supported explicit `candidate_market_no_price` and fallback
  `1 - candidate_market_yes_price` for NO side paper rows;
- added `entry_price_source` to paper simulator rows and strict signal rows;
- deployed paper simulator and strict signal board to the VPS;
- rebuilt both boards on the VPS.

Latest VPS effect:

- strict board rows: `165`;
- strict paper TG candidates: `0`;
- `defaulted_price` reduced from `58` to `46`;
- real price rows increased from `107` to `119`;
- `12` rows now use `preflip_market_no`;
- Telegram/live gates remained unchanged.

Completed later on 2026-06-09:

- narrowed price blockers to rows that are otherwise plausible strict
  operator-watch entries;
- kept broad price diagnostics visible while removing non-entry/WAIT noise from
  `price_blocker_icaos`;
- added source-clean diagnostics to strict signal board using
  `source_conflict_resolution_board`;
- strict-like rows now require both real price and clean source context.

Latest VPS effect after the strict source-clean repair:

- strict board rows: `162`;
- strict paper TG candidates: `0`;
- broad `defaulted_price`: `38`;
- required strict-entry `defaulted_price`: `5`;
- price blocker ICAOs: `CYYZ`, `KHOU`, `WSSS`, `ZGSZ`, `ZSPD`;
- `CYYZ` and `KHOU` also have
  `source_not_clean_for_strict_signal:source_repair_required`;
- `WSSS` and `ZGSZ` also have
  `source_not_clean_for_strict_signal:source_advisory_conflict`;
- `ZSPD` is source-clean but still has defaulted price and unknown paper
  timing, so it remains blocked for strict/TG;
- source diagnostics: `clean_source=22`, `source_advisory_conflict=110`,
  `source_repair_required=29`, `source_status_missing=1`.

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_strict_paper_signal_board.py \
  tests/test_weather_brain_paper_trade_simulator.py \
  tests/test_weather_brain_soft_support_control_board.py
```

Result: `56 passed` in `scripts/money_weather_brain_smoke.sh`, plus
`13 passed` for source/quality hardening boards.

Immediate next action: repair the three strict-like rows only when both problems
are resolved: real price and source-clean status for `FACT`, `WMKK`, `ZGSZ`.

Completed later on 2026-06-09:

- added `entry_price_effective`, `entry_price_raw`, and
  `entry_price_defaulted` to
  `weather_brain_strict_paper_signal_board` rows and CSV output;
- kept strict/TG behavior unchanged: defaulted or missing strict-entry prices
  still hard-block operator-watch candidates;
- deployed the strict-board observability patch to the VPS and rebuilt the
  board.

Latest VPS price trace after the observability patch:

- all 5 remaining required price blockers have
  `entry_price_source=default_entry_price`,
  `entry_price_raw=null`, `entry_price_defaulted=true`, and
  `paper_timing_label=unknown`;
- this means the remaining bottleneck is missing linked fresh market/timing
  context, not a reason to loosen Telegram filters.

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_strict_paper_signal_board.py \
  tests/test_weather_brain_paper_trade_simulator.py \
  tests/test_source_response_integrity_audit.py \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_asian_history_scraper_targets.py \
  tests/test_weather_brain_historical_prior_coverage_audit.py \
  tests/test_city_trade_base_audit.py \
  tests/test_city_maturity_report.py

bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

Result: `127 passed`, then smoke suites `56 passed` and `21 passed`.

Immediate next action: for the 5 remaining price blockers, inspect why
`pre_peak_stall_upper_NO` is not linked to a fresh preflip market snapshot. If
no real market snapshot exists, keep the block; do not substitute the default
`0.5` as a usable price.

Completed later on 2026-06-09:

- added `price_context_diagnostic_class` to the strict signal board so defaulted
  price blockers are split into `no_candidate_bucket`,
  `candidate_bucket_mismatch`, `candidate_quote_missing_price`,
  `missing_preflip_city_snapshot`, and related context classes;
- added strict signal timing discipline:
  `paper_timing_label` must be `entry_window` for an operator-watch candidate;
- updated paper simulator context linking so city/date preflip context can
  supply timing/signal state even when the exact strategy bucket is not linked;
- guarded paper price enrichment so a market price from a different candidate
  bucket is not reused as the strategy bucket price;
- deployed paper simulator and strict signal board to the VPS and rebuilt paper,
  strict, closeout, soft, go/no-go, strict Telegram watcher, and Telegram gate
  audit boards.

Latest VPS effect after price-context and timing repair:

- strict paper signal board rows: `163`;
- strict paper TG/operator-watch candidates: `0`;
- `price_blocker_icaos`: `[]`;
- `by_required_price_context_diagnostic_class`: `{}`;
- remaining strict-watch blocker pressure is no longer price-default; it is
  timing/source/quality:
  `timing_not_entry_window:unknown` and source advisory/repair classes;
- paper simulator rows: `163`;
- strict supported rows: `12`, all `12` closed/scored;
- soft supported rows: `6`, with `2` closed/scored and `4` still open-day;
- closeout diagnostic has `join_repair_rows=0`;
- strict paper Telegram watcher selected/sent/failed: `0/0/0`;
- Telegram gate audit: `active_p0=0`, `active_p1=0`,
  `telegram_candidates=0`, `telegram_sent=0`.

Verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_weather_brain_strict_paper_signal_board.py \
  tests/test_weather_brain_paper_trade_simulator.py \
  tests/test_source_response_integrity_audit.py \
  tests/test_weather_brain_shadow_hardening_boards.py \
  tests/test_asian_history_scraper_targets.py \
  tests/test_weather_brain_historical_prior_coverage_audit.py \
  tests/test_city_trade_base_audit.py \
  tests/test_city_maturity_report.py

bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

Result: `133 passed`, then smoke suites `62 passed` and `21 passed`.

Immediate next action: move from price repair to source/quality repair. Focus
on active go/no-go P0 source layer rows (`KBKF`, `LLBG`) and remaining true
nowcast conflicts; keep Telegram at `0` candidates until source is clean,
timing is `entry_window`, and a real price is present.

## Phase 4 - Probability Overconfidence Repair

Purpose: keep overconfident probability segments from supporting Telegram on
their own.

Active artifacts:

- `reports/analysis/weather_brain_probability_repair_board.json`
- `reports/analysis/weather_brain_calibration_hardening_board.json`

Acceptance:

- bin `60-69` remains a strong shadow-cap repair until validated;
- bins `20-29` and `30-39` remain medium overconfidence repairs;
- candidate safety labels mention when a signal relies only on an overconfident
  bin;
- no direct core forecast or risk change is made from this phase.

Current status: board evidence exists; no core/TG behavior change.

Immediate next action: keep caps shadow-only and surface them in operator
reports when a candidate depends on these bins.

## Phase 5 - Timing Discipline

Purpose: separate local-time problems from model/source problems.

Active artifacts:

- `reports/analysis/weather_brain_city_entry_timing_board.json`
- `reports/analysis/weather_brain_strict_paper_signal_board.json`

Acceptance:

- `preheat_wait`, `preheat_watch_only`, `entry_window`,
  `sniper_window_watch`, `late_watch_only`, and `post_close_block` are visible;
- Telegram remains blocked for late/preheat-only rows;
- paper can retain early evidence with timing labels.

Current status: implemented as board discipline.

Immediate next action: keep monitoring `currently_tg_timing_allowed_icaos` and
late/preheat ICAO changes in the heartbeat.

## Phase 6 - Closeout / Evidence Control

Purpose: judge strict and soft evidence only after closeout.

Active artifacts:

- `reports/analysis/weather_brain_supported_closeout_diagnostic_board.json`
- `reports/analysis/weather_brain_soft_support_control_board.json`
- `reports/analysis/weather_brain_go_no_go_control_board.json`

Acceptance:

- strict and soft rows are counted separately;
- pending reasons are explicit;
- no join-repair rows are hidden;
- soft promotion uses `10/25/40` closed rows and max target
  `strict_review_only`.

Current status: operational; waiting for more closeouts.

Immediate next action: collect closeout, then compare strict and soft rows by
strategy, ICAO, blocker class, and result.

## Phase 7 - Automation / Watchdog Discipline

Purpose: keep the automation set useful and low-noise.

Active automations:

- `upper-no-micro-live-watch`: alarm/watch every 30 minutes;
- `polymeteo-morning-report`: daily operator plan;
- `polymeteo-2-0-daily-edge-scoreboard`: evening closeout/scoreboard;
- `nightly-source-package`: temporary cleanup/organization until stabilized.

Acceptance:

- heartbeat reports only meaningful changes;
- morning report explains the day plan;
- evening closeout judges results;
- cleanup task can later move to weekly or paused;
- all paths use `/Users/mac/Projects/polymeteo` as the canonical workspace.

Current status: mostly implemented; cleanup automation remains temporary.

Immediate next action: after cleanup stabilizes, pause or reduce
`nightly-source-package`.

## Definition Of Done

The 7-phase plan is done when:

- active P1 source blockers are resolved or have explicit hard-block root cause;
- broad-surface ICAOs are classified rather than forced;
- price blockers are split by reason on the strict signal board;
- overconfidence caps are visible in shadow/operator outputs;
- timing labels explain local-window blockers;
- strict/soft rows reach closeout thresholds and remain separated;
- automation remains at 3 permanent jobs plus optional temporary cleanup.

## 2026-06-09 Checkpoint - All-City Diagnostic Repair

Implemented and deployed read-only diagnostic fixes:

- `runtime_preview_gate.py` now reports maturity fallback rows with an
  explicit `base_config_error` gate when a city has `BASE_CONFIG_ERROR` or
  blocked trade readiness. This prevents broken base/config/data contracts
  from being misread as missing policy rows.
- `scripts/source_response_integrity_audit.py` now writes
  `preview_blocking_gates` and corrects stale `policy_missing` preview context
  using the current `city_maturity_report.csv`.
- `scripts/weather_brain_source_reliability_drilldown_board.py` now separates
  `base_config_error` from `policy_coverage_missing` and marks nowcast repairs
  blocked by base/config as `repair_base_config_before_nowcast_promotion`.

VPS read-only board result after deploy:

- `policy_coverage_missing`: 1 (`ZSQD`) instead of the previous broad false
  policy-missing bucket.
- `base_config_error`: 9 (`KSFO`, `RPLL`, `WSSS`, `CYYZ`, `RCSS`, `WMKK`,
  `KBKF`, `ZHHH`, `ZUCK`).
- `closeout_review_required`: 15.
- `forward_collection_required`: 1 (`HKO`).
- strict paper candidates: 0.
- strict price-required blockers: `FACT`, `KMIA`, `WMKK`, `ZGSZ`, `ZSPD`.
- Telegram remains operator-watch-only; no TG/live gate was loosened.

Verified:

- `python3 -m py_compile runtime_preview_gate.py scripts/source_response_integrity_audit.py scripts/weather_brain_source_reliability_drilldown_board.py`
- `pytest tests/test_runtime_preview_gate.py tests/test_source_response_integrity_audit.py tests/test_weather_brain_shadow_hardening_boards.py tests/test_city_maturity_report.py`
  -> 71 passed.
- `bash scripts/money_weather_brain_smoke.sh` -> 56 passed.

Next repair order:

1. Fix `base_config_error` city contracts first: hourly archive, daily archive,
   forecast-error memory.
2. Keep HKO as forward collection, not a TAF-only emergency: it needs two more
   forward snapshot days before promotion review.
3. Resolve the remaining true policy coverage gap: `ZSQD`.
4. Then replay nowcast vs observed trace for `CYYZ`, `RCSS`, `WMKK`, `KMIA`,
   `EDDM`, `EFHK`, `EPWA` after base/config and stale-observed-support are
   separated.
5. Keep strict/TG closed until a row has clean source, fresh timing, and real
   price.

## 2026-06-09 Checkpoint - Fast Base Artifact Refresh

Implemented a fast read-only audit refresh path:

- `scripts/audit_city_trade_bases.py --fast-artifact-refresh` refreshes
  archive/config/error-memory counts while reusing the existing runtime forward
  snapshot counts. This avoids the heavy `build_station_day_runtime_index()`
  scan during operator repair loops.
- Added regression coverage proving the fast path does not call the heavy
  runtime scan and still updates artifact counts.
- Synced existing `LFPB_hourly_archive.csv` and `LFPB_daily_max_series.csv`
  from local workspace to the VPS, then rebuilt audit/maturity/source/strict
  boards.

VPS result after fast refresh:

- `BASE_CONFIG_ERROR` in `city_trade_base_audit`: `17 -> 4`.
- Remaining base/config contract gaps: `CYYZ`, `KBKF`, `KSFO`, `ZUCK`.
- `base_config_error` in source drilldown: `9 -> 4`.
- `repair_base_config_before_nowcast_promotion`: `3 -> 1`.
- strict paper candidates remain `0`.
- Telegram remains `operator_watch_only`; no TG/live gate was loosened.

Remaining base-config repair:

- `CYYZ`, `KBKF`, `KSFO`, `ZUCK` need real hourly archive, daily max series,
  and forecast-error memory before nowcast/source promotion can be judged.
- Do not fake these artifacts. Either backfill verified archive data or keep
  the cities hard-blocked from strict/TG promotion.

## 2026-06-09 Checkpoint - Source Block Narrowing and Strict Paper Guard

Implemented and deployed narrow read-only fixes:

- `temperature_core_audit_board` now normalizes source response vs source
  conflict resolution before honoring stale `source_runtime_repair_progress`.
  This prevents stale repair rows from re-blocking a city after the current
  source gate has downgraded it to advisory/watch.
- `weather_brain_source_reliability_drilldown_board` now separates
  `nocturnal_daymax_taf_nowcast_conflict` with
  `resolution_class=nocturnal_daymax_replay_required`.
  This is the Cape Town/FACT-like case where an overnight daymax plus
  TAF/nowcast disagreement must be replayed against daytime heating before
  any promotion.
- `weather_brain_strict_paper_signal_board` now reads the current
  `weather_brain_decision_board` and records
  `current_brain_verdict`, `current_source_trust`, and
  `decision_snapshot_mismatch`. Otherwise strict paper rows could display a
  stale brain verdict from paper history.

VPS result after deploy:

- Source conflict board: `hard_source_conflict=1`,
  `source_repair_required=1`.
- Temperature core: `blocked_source=1`, `source_blocked_icaos=['FACT']`.
- `EGLC` moved to watch/advisory source status.
- `LLBG` moved out of source repair; remaining state is late-context/pending
  truth, not source P0.
- Gap repair board: no P0; one active P1 remains, `FACT`.
- Go/no-go: `stage=collecting_supported_closes`,
  `verdict=hold_quality_repairs`, `closed=2`.
- Strict paper signal board: `strict_paper_signal_candidates=0`.
- Strict paper Telegram watcher: `selected=0`, `sent=0`, `failed=0`,
  `enabled=False`.

Verified locally:

- focused tests for source drilldown, temperature core, gap repair, strict
  paper signal, paper simulator, and Telegram watcher.
- `bash scripts/money_weather_brain_smoke.sh` -> 63 passed.
- `bash scripts/runner_safety_smoke.sh` -> 21 passed.

Next repair order:

1. Resolve `FACT`: replay daytime heating vs overnight daymax and reconcile
   TAF/nowcast/WU-METAR disagreement before strict/TG promotion.
2. Keep `EGLC` and `LLBG` out of source P0 unless fresh evidence returns to a
   true hard conflict; validate advisory status against next truth.
3. Continue watching strict/soft closeout rows. Do not promote soft or
   advisory source classes above `strict_review_only` without 10/25/40 closed
   evidence.
