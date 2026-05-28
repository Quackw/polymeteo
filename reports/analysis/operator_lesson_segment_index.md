# Operator Lesson Segment Index

This index groups the 47 casebook lessons by trading segment. It is meant to help the operator and future replay code find comparable cases quickly.

## Segment Counts

| Segment | Count | Purpose |
| --- | ---: | --- |
| Foundation / global rules | 2 | Generic exact-bucket and confirmed-lag rules. |
| London / EGLC | 6 | Cloud-cap, headline-vs-station, exact-bucket heat anchors, post-heatwave reset anchors. |
| Europe exact-bucket anchors and upper-neighbor failures | 14 | Paris, Milan, Munich, Amsterdam, Warsaw, Helsinki, Madrid. |
| Middle East / Turkey station behavior | 6 | LLBG/LTFM/LTAC false centers, late confirmation, NOAA/WU station reads. |
| Asia exact-bucket and breakout memory | 11 | Tokyo, Shanghai, Seoul, Busan, Taipei, Chengdu. |
| Moscow / UUWW NOAA bucket memory | 4 | Radiative/fog caps and receiver-bucket entries. |
| Wellington / NZWN swing regime | 1 | Swingy exact-bucket anchor, shadow-only. |
| North America Celsius / Fahrenheit onboarding | 3 | Toronto/CYYZ starts the Canada Celsius lane; Seattle/KSEA and Los Angeles/KLAX start the US Fahrenheit range lane. |
| Source-divergence guard cases | 4 | Cross-cutting cases where source mismatch is the main lesson. |

Counts are intentionally overlapping for source-divergence guard cases; the total by segment is not expected to sum to 38.

## Foundation / Global Rules

- `CONFIRMED_BUCKET_LAG_AFTER_OFFICIAL_PRINT`
- `TOKYO_EXACT_BUCKET_ANCHOR_GUARD`

## London / EGLC

- `LONDON_CLOUD_CAP_EARLY_PEAK`
- `LONDON_CLOUD_CAP_REPEAT_CONFIRMATION_MAY5`
- `LONDON_CLOUD_CAP_BOUNDARY_BUCKET_MAY6`
- `LONDON_EGLC_HEADLINE_HEAT_UPPER_FADE_MAY25`
- `LONDON_EGLC_34C_ANCHOR_35C_FALSE_UPPER_MAY26`
- `LONDON_EGLC_24C_RESET_ANCHOR_25C_FALSE_UPPER_MAY27`

## Europe Exact-Bucket Anchors And Upper-Neighbor Failures

- `AMSTERDAM_SHOWER_CAP_BORDERLINE_BUCKET_MAY5`
- `WARSAW_WU_RADIATIVE_RIDGE_BOUNDARY_BUCKET_MAY5`
- `WARSAW_WU_SOURCE_DIVERGENCE_BUCKET_MAY6`
- `HELSINKI_WU_SPRING_BOUNDARY_BUCKET_MAY5`
- `MADRID_WU_SUBDUED_INSOLATION_BOUNDARY_BUCKET_MAY5`
- `HELSINKI_WU_SPRING_BOUNDARY_BUCKET_MAY6`
- `WARSAW_EPWA_COLD_CAP_SOURCE_DIVERGENCE_MAY8`
- `HELSINKI_EFHK_LATE_NEXT_BUCKET_BREAKOUT_MAY12`
- `WARSAW_EPWA_12C_HOLDS_AGAINST_13_14_MAY13`
- `PARIS_LFPB_32C_UPPER_NO_31C_RECEIVER_MAY25`
- `PARIS_LFPB_31C_ANCHOR_32C_TRADE_WINDOW_MAY27`
- `MUNICH_EDDM_29C_RECEIVER_30C_UPPER_NO_MAY25`
- `AMSTERDAM_EHAM_30C_SOURCE_DISCO_29_31_FALSE_NEIGHBORS_MAY26`
- `MILAN_LIMC_33C_QUIET_ANCHOR_34C_FALSE_UPPER_MAY26`

## Middle East / Turkey

- `ISTANBUL_NOAA_COLD_POOL_BORDERLINE_BUCKET_MAY5`
- `ISTANBUL_NOAA_SETTLEMENT_UNDERREAD_BUCKET_MAY7`
- `TEL_AVIV_LLBG_COASTAL_CAP_UPPER_NEIGHBOR_MAY7`
- `TEL_AVIV_LLBG_26_TO_27_LATE_CONFIRMATION_MAY13`
- `ISTANBUL_LTFM_23C_CONFIRMED_24C_FALSE_UPSIDE_MAY13`
- `TEL_AVIV_LLBG_25C_RECEIVER_26C_FALSE_CENTER_MAY25`

## Asia Exact-Bucket And Breakout Memory

- `TOKYO_WU_EXACT_BUCKET_CLOSEOUT_MAY6`
- `SHANGHAI_EXACT_BUCKET_CLOSEOUT_MAY6`
- `SEOUL_WU_SHADOW_ONBOARDING_SOURCE_GAP_MAY7`
- `BUSAN_RKPK_26C_HOLDS_AGAINST_27_28_MAY14`
- `SHANGHAI_ZSPD_24C_PEAK_LOCK_UPPER_TAIL_FADE_MAY14`
- `TOKYO_RJTT_26C_CONFIRMED_BUCKET_LAG_MAY26`
- `TAIPEI_RCSS_38C_NEXT_BUCKET_BREAKOUT_MAY26`
- `SEOUL_RKSI_25C_PLUS_ASIA_SWING_UPPER_ANCHOR_MAY27`
- `BUSAN_RKPK_23C_FALSE_LOWER_RECEIVER_EDGE_MAY27`
- `CHENGDU_ZUUU_29C_BASIN_ANCHOR_FALSE_UPPERS_MAY27`
- `TOKYO_RJTT_27C_ANCHOR_28C_FALSE_UPPER_MAY27`

## Moscow / UUWW

- `MOSCOW_NOAA_RADIATIVE_BOUNDARY_BUCKET_MAY5`
- `MOSCOW_UUWW_FOG_CAP_14_15_16_BUCKET_MAY12`
- `MOSCOW_UUWW_19C_RECEIVER_BUCKET_LOW_ENTRY_MAY25`
- `MOSCOW_UUWW_13C_0900_LOW_ENTRY_14C_FALSE_UPPER_MAY27`

## Wellington / NZWN

- `WELLINGTON_NZWN_16C_SWINGY_ANCHOR_17C_FALSE_UPPER_MAY26`

## North America

- `TORONTO_CYYZ_28C_NORTH_AMERICA_CELSIUS_ANCHOR_MAY26`
- `SEATTLE_KSEA_60_61F_US_FAHRENHEIT_ANCHOR_MAY26`
- `LOS_ANGELES_KLAX_68_69F_LOW_ENTRY_RANGE_ANCHOR_MAY26`

US stations are present in runtime/config as shadow or promotion-review candidates, but they are not yet mature for live lesson-driven execution. This segment needs dedicated Celsius/Fahrenheit separation before live promotion:

- Celsius Canada lane: `CYYZ` and future Canadian stations.
- Fahrenheit US lane: `KSEA` now has a range-anchor case; `KLAX` now has a low-entry range-anchor case; `KLGA`, `KAUS`, `KDAL`, `KATL`, `KHOU`, `KORD`, and `KMIA` still need comparable lessons.

## Source-Divergence Guard Cases

- `WARSAW_WU_SOURCE_DIVERGENCE_BUCKET_MAY6`
- `WARSAW_EPWA_COLD_CAP_SOURCE_DIVERGENCE_MAY8`
- `SEOUL_WU_SHADOW_ONBOARDING_SOURCE_GAP_MAY7`
- `AMSTERDAM_EHAM_30C_SOURCE_DISCO_29_31_FALSE_NEIGHBORS_MAY26`

## Immediate Engineering Follow-Ups

- Add taxonomy class fields to exported JSON or a sidecar index.
- Add a validator that checks every casebook lesson has a taxonomy class and segment.
- Teach candidate generation to recognize `source_disco_exact_bucket_anchor` and `quiet_exact_bucket_anchor` as shadow-only review classes.
- Add North America unit handling tests that keep Celsius Toronto separate from Fahrenheit US range contracts.
