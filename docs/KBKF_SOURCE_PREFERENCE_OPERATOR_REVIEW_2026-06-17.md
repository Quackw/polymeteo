# KBKF Source Preference Operator Review - 2026-06-17

Runtime-safe operator review note for the current source watch follow-up tail.

No live trading was enabled. No risk limits were changed. No orders were
placed. Telegram/live gates were not weakened.

## Current Board State

- ICAO: `KBKF`
- City: Denver
- Source queue status: `watch_only_followup`
- Source lane: `source_drilldown_watch_queue`
- Source action: `review_source_preference`
- Required action from board:
  `operator_review_source_preference_keep_tg_suppressed`
- Hard runtime source blocking rows: `0`
- Runtime sampling rows: `0`
- Source watch follow-up rows: `1`

## Evidence

The source-quality row reports:

- issue: `taf_vs_observed_conflict`
- sample blockers:
  - `taf_conflict`
  - `source_context_replay`
  - `source_preference_review`
- immediate operator state: `repair_review_ready`

The weak-grade evidence row reports:

- `source_grade=D`
- `weak_grade_status=settlement_actual_shadow_ok_money_blocked`
- WU age: `9.0m`
- METAR age: `52.0m`
- source flags:
  - `consensus_sparse_support`
  - `metar_duplicate`
  - `stale_metar`
- meaning: fresh settlement actual is usable for simulations; money remains
  blocked until grade A/B.

The weather-brain decision row reports:

- `source_clearance_verdict=clear_to_watch`
- `source_trust=medium_weather_trust`
- `temperature_core_source_grade=C`
- `temperature_core_source_conflict_class=advisory_taf_mapping_conflict`
- `temperature_core_brain_gate_reason=source_preference_review_ready`
- `weather_trust_verdict=late_weather_context_only`
- `heating_path=stalling`
- `brain_verdict=brain_uncertain`

The strict paper row reports:

- `strict_paper_signal_candidate=false`
- `paper_permission=paper_blocked_by_signal_state`
- `effective_flow_blocker_class=timing`
- `control_primary_blocker_class=timing_preheat_wait`
- `post_timing_primary_blocker_class=source_preference_review_ready_after_window`
- `telegram_policy=operator_watch_only`
- `telegram_row_state=observe_blocked`
- `telegram_primary_next_action=operator_review_source_preference_keep_tg_suppressed`

## Operator Decision

Do not clear `KBKF` into money/paper promotion automatically.

Keep it as watch-only source preference review:

- WU is fresher than METAR, but the board still reports source grade C/D
  context and TAF/observed conflict.
- Core context is late/context-only, not a clean current paper entry.
- Telegram suppression is correct and should remain in place.
- This row can stay useful for simulation/lesson context, but not for a strict
  paper signal or money-lane promotion.

## Next Safe Step

Keep `KBKF` suppressed until a fresh entry-window row appears with:

- no source preference review blocker;
- no TAF/observed conflict blocker;
- current core confidence no longer late/context-only;
- strict paper candidate still passing all Telegram gates.

If the row remains `watch_only_followup`, it should stay documented as a manual
source-review tail, not treated as broad repo cleanup or an automatic repair.
