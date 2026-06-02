# Temperature Core Work Plan

Generated: 2026-06-02

Mode: read-only planning for the weather-first core. This plan does not enable live trading, change risk limits, or place orders.

## Goal

Make the core answer one question before any market logic:

> What is the real weather path of this city today, and which bucket can still be reached before the local peak?

The market layer can only ask whether the price is attractive after the weather core has produced a clean verdict.

## Current Map

Existing useful pieces:

- `project_thermal_core.py`: thermal trace, warm rates, peak/stall classes, source risk.
- `forecast/project_temperature_trajectory.py`: current path versus predicted max, required rate, trajectory risk.
- `forecast/project_day_state.py`: local day phase, peak lock, build/stall/accelerating state.
- `forecast/bucket_probability_surface.py`: calibrated normal bucket probability surface.
- `reports/analysis/*_forecast_error_memory.csv`: city-level calibration memory.
- `reports/analysis/polymeteo_2_0_herbie_bucket_probabilities_latest.*`: model probability surfaces.
- `reports/analysis/weather_core_pre_helicopter_detector.*`: market-facing pre-signal detector.
- `reports/analysis/polymeteo_quality_command_center.*`: source/signal/strategy/money command center.

Main gap:

The pieces are useful but not yet audited as one strict temperature-core contract across every active city.

## Core Contract

Every active city should have one compact temperature-core row with:

- `icao`, `city`, `local_date`, `timezone`
- `current_temp`, `day_max`, `day_max_time`
- `forecast_tmax`, `model_tmax`, `herbie_tmax`
- `market_unit`, `current_bucket`, `day_max_bucket`, `forecast_bucket`
- `next_bucket`, `distance_to_next_bucket`
- `local_hour`, `sunrise`, `sunset`, `peak_window`
- `time_of_day_phase`, `temperature_phase`, `closeout_mode`
- `warm_rate_30m`, `warm_rate_60m`, `warm_rate_120m`
- `required_rate_to_next_bucket`, `required_rate_to_forecast_bucket`
- `trajectory_status`, `day_state`, `stall/accelerating/building verdict`
- `bucket_probability_surface`
- `top_bucket_probability`, `neighbor_bucket_probabilities`
- `source_grade`, `source_flags`, `source_repair_status`
- `core_verdict`: `ignore`, `watch`, `paper`, `manual_review`, `blocked_source`, `blocked_late`, `blocked_missing_trace`
- `core_blockers`

## Work Phases

### Phase 1: Temperature Core Audit Board

Build `temperature_core_audit_board` as a read-only report.

Inputs:

- dry-run feature log
- day state
- city/source passports
- source runtime repair progress
- Herbie / normal probability surfaces where available

Outputs:

- `reports/analysis/temperature_core_audit_board.json`
- `reports/analysis/temperature_core_audit_board.csv`
- `reports/analysis/temperature_core_audit_board.md`

Checks:

- current/day max exists and is fresh enough
- market unit is correct: C versus F
- current bucket and day-max bucket match unit
- next bucket distance is sane
- peak window exists or is marked unknown
- closeout mode is consistent with local time and day max
- no city has contradictory `past_peak` plus high remaining gain without a blocker

Success condition:

- every active city has a row;
- missing values are explicit blockers, not silent blanks;
- no source-repair city can produce money-ready core verdict.

### Phase 2: Heating Path And Peak Logic

Strengthen the path logic around:

- warm-rate trend
- required rate to next bucket
- local peak window
- post-peak stall
- morning false negatives
- late-day false positives

New derived fields:

- `next_bucket_reachable`: yes/no/maybe
- `forecast_bucket_reachable`: yes/no/maybe
- `peak_window_confidence`
- `heating_path_verdict`: `preheat`, `building`, `accelerating`, `fragile`, `stalling`, `peak_locked`

Tests:

- morning case should not be falsely blocked as stalling;
- post-peak case should not allow upper-tail YES without new day-max evidence;
- required rate above possible warming should block bucket reach;
- fresh strong warm-rate should allow watch/paper but not money without source/signal checks.

### Phase 3: Bucket Probability Core

Unify normal probability, Herbie probability, and observed path into a single surface.

Rules:

- bucket probabilities are weather probabilities, not market prices;
- C/F markets are normalized before probability math;
- neighbor buckets are first-class: target bucket plus left/right buckets;
- probabilities must expose uncertainty, not just best bucket.

Outputs:

- `bucket_probability_core_surface`
- `neighbor_bucket_shape`
- `probability_shift_since_last_cycle`
- `bucket_reach_confidence`

Success condition:

- every active city can say: best bucket, next bucket probability, and whether the neighbor ladder supports the idea.

### Phase 4: Core Versus Market Mispricing

Only after weather-core verdict:

- join core rows with Polymarket prices;
- find low-price YES candidates where weather says bucket is reachable;
- find overpriced upper NO candidates after peak/stall;
- reject after-fact cases where price already moved.

Outputs:

- `temperature_core_market_mispricing_board`
- `core_pre_helicopter_candidates`
- `core_upper_no_candidates`

Success condition:

- every candidate includes weather-first reason, price reason, source reason, and ladder reason separately.

### Phase 5: Forward Verification

The core must prove it saw the move before the move.

For each candidate:

- snapshot core verdict at signal time;
- record quote path every 1-3 minutes;
- record bucket ladder shape;
- close out as `forward_clean`, `late_after_fact`, `died`, or `blocked_source`.

Success condition:

- first `forward_clean > 0`;
- then top city+strategy packages can move toward `$1 manual_micro_review`.

## Priority Queue

P0:

- Build `temperature_core_audit_board`.
- Add tests for C/F market unit, next-bucket distance, and closeout-mode consistency.
- Ensure source repair cities cannot get money-ready core verdict.

P1:

- Add heating-path verdict and required-rate-to-next-bucket.
- Add neighbor bucket probability surface.
- Add morning/late-day guardrail tests.

P2:

- Join core verdict with market mispricing.
- Feed only clean core candidates into pre-helicopter detector.
- Track forward closeout from core snapshot, not post-fact market move.

## Operator Rules

- The core is weather-first.
- Price never creates a weather signal.
- A dirty source can still be used for learning, but not for money.
- A post-peak closeout can support Upper NO, but only when source and day-max are clean.
- A low YES price is useful only when next-bucket reach is physically plausible.
- Neighbor bucket shape is mandatory for promotion; full-market shape is diagnostic only.

## Done Criteria

The topic "main core" is ready for money-promotion work when:

- `temperature_core_audit_board` covers all active cities.
- Source-repair cities are clearly blocked from money but still included in simulation/evidence.
- At least one city produces a clean pre-signal core snapshot before market movement.
- The same case closes as `forward_clean`.
- The manual micro package can show: weather path, bucket probability, source status, ladder shape, quote path, and exit logic.
