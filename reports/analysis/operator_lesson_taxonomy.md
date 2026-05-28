# Operator Lesson Taxonomy

This taxonomy turns the manual casebook into strategy memory. Each new lesson should map to one primary class, optional secondary classes, and a promotion status.

## Counts

- Total lessons in casebook: `47`
- Polymarket source lessons: `46`
- Rule-only foundation lessons: `1`
- Current branch/worktree: `codex/operator-lesson-chat` at `/Users/mac/Projects/polymeteo-operator-lesson-chat`

## Primary Classes

### `confirmed_bucket_lag`

The resolving source has already printed or strongly anchored bucket `T`, but the market still prices neighbors as if `T` is not settled.

- Primary action: `YES T` only while underpriced.
- Neighbor action: `T+1` confirmation-only; stale lower neighbors avoid/NO after source proof.
- Live status: shadow/replay unless city/source maturity and exit rules are proven.
- Examples: `TOKYO_RJTT_26C_CONFIRMED_BUCKET_LAG_MAY26`, `WELLINGTON_NZWN_16C_SWINGY_ANCHOR_17C_FALSE_UPPER_MAY26`.

### `quiet_exact_bucket_anchor`

The winning bucket is not dramatic; it becomes inevitable after source print plus peak/rollback, while the upper neighbor keeps stealing attention.

- Primary action: `YES T` if the market has not fully locked.
- Neighbor action: `T+1` avoid/NO only after heating runway closes.
- Examples: `MILAN_LIMC_33C_QUIET_ANCHOR_34C_FALSE_UPPER_MAY26`, `LONDON_EGLC_34C_ANCHOR_35C_FALSE_UPPER_MAY26`.

### `source_disco_exact_bucket_anchor`

Adjacent buckets flicker because proxy/METAR and WU daily summary disagree or update out of phase.

- Primary action: wait for resolving-source direction, then `YES T` if still underpriced.
- Guardrail: block automation while source divergence is active.
- Examples: `AMSTERDAM_EHAM_30C_SOURCE_DISCO_29_31_FALSE_NEIGHBORS_MAY26`.

### `receiver_bucket_low_entry`

The market prices a next-degree story, but the actual winning bucket is still cheap or secondary.

- Primary action: buy the receiver bucket before vertical closeout.
- Secondary action: upper-neighbor NO/avoid after source/peak support fails.
- Examples: `MOSCOW_UUWW_19C_RECEIVER_BUCKET_LOW_ENTRY_MAY25`, `MUNICH_EDDM_29C_RECEIVER_30C_UPPER_NO_MAY25`.

### `false_upper_neighbor`

The market overpays for `T+1` or higher without a resolving-source print.

- Primary action: avoid upper YES; possible shadow NO after failed follow-through.
- Guardrail: do not short boundary bucket before the source and remaining heating window deny it.
- Examples: `ISTANBUL_LTFM_23C_CONFIRMED_24C_FALSE_UPSIDE_MAY13`, `PARIS_LFPB_32C_UPPER_NO_31C_RECEIVER_MAY25`.

### `next_bucket_breakout`

The market crowns the lower bucket too early, then the resolving station/source crosses into `T+1`.

- Primary action: `YES T+1` when source confirms the new max before market accepts it.
- Guardrail: do not convert a one-degree breakout into broad upper-tail chasing.
- Examples: `TAIPEI_RCSS_38C_NEXT_BUCKET_BREAKOUT_MAY26`, `HELSINKI_EFHK_LATE_NEXT_BUCKET_BREAKOUT_MAY12`.

### `asia_swing_upper_range_anchor`

An Asian market where a broad upper-range bucket is correct, but lower neighbors spike late from source/finality fear.

- Primary action: `YES T+` only if the resolving source already supports the upper range.
- Neighbor action: lower-neighbor spikes are stale/finality fear unless source routing actually drops the max.
- Guardrail: do not buy the upper range merely because it was an early favorite.
- Examples: `SEOUL_RKSI_25C_PLUS_ASIA_SWING_UPPER_ANCHOR_MAY27`.

### `asia_false_lower_receiver_edge`

An Asian exact-bucket market where the true bucket is underpriced because a lower neighbor spikes late from settlement/finality fear.

- Primary action: `YES T` on the true receiver bucket while price is compressed.
- Neighbor action: lower `T-1` is stale/finality fear unless source evidence disproves `T`.
- Guardrail: require a real source print/support for `T`; do not fade lower-neighbor spikes blindly.
- Examples: `BUSAN_RKPK_23C_FALSE_LOWER_RECEIVER_EDGE_MAY27`.

### `chengdu_basin_exact_anchor_false_uppers`

Chengdu/ZUUU basin market where the exact source-held bucket wins while upper neighbors retain late heat optionality.

- Primary action: `YES T` on the source-held exact bucket if still underpriced.
- Neighbor action: `T+1` confirmation-only, then NO/avoid after runway closes.
- Guardrail: Sichuan Basin volatility means no live action without source finality and forward closeout replay.
- Examples: `CHENGDU_ZUUU_29C_BASIN_ANCHOR_FALSE_UPPERS_MAY27`.

### `tokyo_printed_bucket_finality_wobble`

Tokyo/RJTT market where the correct printed bucket is known, but late source/finality fear temporarily discounts it.

- Primary action: `YES T` on the printed bucket during late underpricing.
- Neighbor action: `T+1` remains confirmation-only unless RJTT/WU prints it.
- Guardrail: verify source timestamp and event slug before treating the wobble as stale.
- Examples: `TOKYO_RJTT_27C_ANCHOR_28C_FALSE_UPPER_MAY27`.

### `london_post_heatwave_reset_false_upper`

London/EGLC cooldown day where the market overpays for `T+1` because recent heat keeps the upper-neighbor story alive.

- Primary action: `YES T` on the source-held reset bucket if still underpriced.
- Neighbor action: `T+1` confirmation-only, then NO/avoid after runway closes.
- Guardrail: separate generic London heat headlines from EGLC station prints.
- Examples: `LONDON_EGLC_24C_RESET_ANCHOR_25C_FALSE_UPPER_MAY27`.

### `dual_window_boundary_trade`

Boundary market where the next bucket is tradeable early, but the lower bucket becomes the final settlement anchor later.

- Primary action: allow `T+1` only as a timed momentum/boundary trade while source runway remains open.
- Settlement action: switch to `YES T` once `T+1` fails source confirmation.
- Guardrail: never treat an early momentum window as hold-to-close conviction.
- Examples: `PARIS_LFPB_31C_ANCHOR_32C_TRADE_WINDOW_MAY27`.

### `moscow_early_receiver_low_entry`

Moscow/UUWW exact-bucket market where the final receiver is cheap in the morning before the market accepts a cap.

- Primary action: `YES T` while the source path supports the morning cap and price remains low.
- Neighbor action: `T+1` confirmation-only until physically printed; avoid/NO after runway closes.
- Guardrail: require actual source path weakness, not just a cheap lower bucket.
- Examples: `MOSCOW_UUWW_13C_0900_LOW_ENTRY_14C_FALSE_UPPER_MAY27`.

### `boundary_bucket_confirmation`

The market is split between adjacent exact buckets; the operator must wait for a real whole-degree source confirmation.

- Primary action: confirmation-only until the station clears or fails the boundary.
- Examples: `AMSTERDAM_SHOWER_CAP_BORDERLINE_BUCKET_MAY5`, `WARSAW_WU_RADIATIVE_RIDGE_BOUNDARY_BUCKET_MAY5`.

### `source_divergence_guard`

The lesson is mainly about resolving-source mismatch, station routing, or proxy-vs-settlement conflict.

- Primary action: block live automation.
- Follow-up: improve station passport, WU closeout proof, and stale-odds filtering.
- Examples: `WARSAW_WU_SOURCE_DIVERGENCE_BUCKET_MAY6`, `WARSAW_EPWA_COLD_CAP_SOURCE_DIVERGENCE_MAY8`.

### `city_regime_memory`

The lesson stores a city-specific weather behavior that should change how future candidates are interpreted.

- London/EGLC: headline heat vs resolving station, cloud-cap caution.
- Wellington/NZWN: swingy exact bucket, upper-neighbor fear.
- Taipei/RCSS: one-degree hot breakout, shadow-only onboarding.
- Toronto/CYYZ: North America Celsius exact-bucket lane.

### `north_america_celsius_exact_anchor`

North America market resolves in Celsius exact degrees rather than US Fahrenheit ranges.

- Primary action: source-confirmed `YES T` while underpriced.
- Guardrail: do not merge with US Fahrenheit bucket-range logic.
- Examples: `TORONTO_CYYZ_28C_NORTH_AMERICA_CELSIUS_ANCHOR_MAY26`.

### `north_america_fahrenheit_range_anchor`

US market resolves in Fahrenheit ranges such as `60-61°F`, where adjacent contracts are ranges, not single degrees.

- Primary action: source-confirmed `YES R` on the anchored range while underpriced.
- Neighbor action: adjacent hotter range confirmation-only, then NO/avoid after the heating window closes.
- Guardrail: require Fahrenheit range normalization before any automation.
- Examples: `SEATTLE_KSEA_60_61F_US_FAHRENHEIT_ANCHOR_MAY26`.

### `north_america_fahrenheit_range_low_entry`

US Fahrenheit market where the eventual winning range stays near the floor or low-mid pricing before late closeout.

- Primary action: `YES R` on the underpriced winning range once source path supports it.
- Neighbor action: hotter adjacent ranges remain confirmation-only until physically printed.
- Guardrail: require range parsing, station passport, and closeout replay before promotion.
- Examples: `LOS_ANGELES_KLAX_68_69F_LOW_ENTRY_RANGE_ANCHOR_MAY26`.

## Promotion Status

### `casebook_only`

Manual memory only. Use for operator review and future replay.

### `shadow_replay`

Candidate class exists in code or can be mapped from existing fields, but needs quote coverage, source maturity, and closeout replay.

### `review_for_live`

The pattern is mature enough for manual review, but not automatic execution.

### `live_allowed`

Not currently assigned by this taxonomy. A lesson alone cannot grant live permission.

## New Lesson Checklist

- Confirm event URL and resolving station from page text.
- Record final market state and neighbor topology.
- Separate screenshot market chronology from local cached odds.
- Mark source finality: finalized, WU open-day, proxy-only, or direct observation.
- Assign one primary taxonomy class.
- Add machine rule as `candidate rule only` unless tests and promotion evidence exist.
- Export JSON with `scripts/export_operator_lessons.py`.
- Run parser verification before relying on the case in automation.
