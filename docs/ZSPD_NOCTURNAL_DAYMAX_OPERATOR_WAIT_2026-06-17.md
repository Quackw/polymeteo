# ZSPD Nocturnal Daymax Operator Wait - 2026-06-17

Runtime-safe operator note for the current source watch follow-up tail.

No live trading was enabled. No risk limits were changed. No orders were
placed. Telegram/live gates were not weakened.

## Current Board State

- ICAO: `ZSPD`
- City: Shanghai
- Source queue status: `watch_only_followup`
- Source lane: `source_drilldown_watch_queue`
- Source action: `replay_nocturnal_daymax_context`
- Required action from board:
  `wait for current truth and next valid local entry window`
- Immediate operator state: `wait_current_truth_and_timing`
- Replay state: `current_truth_pending`
- Source runtime blocking rows: `0`
- Runtime sampling rows: `0`

## Evidence

The source-quality row reports:

- issue: `nocturnal_daymax_vs_daytime_heating_conflict`
- sample blockers:
  - `nocturnal_daymax_taf_nowcast_conflict`
  - `regime_replay_with_timing_context`
  - `nocturnal_daymax_replay`
- replay status: `observe_only_replay`
- replay evidence state: `current_truth_pending`
- replay operator action: `wait for current truth and next valid local entry window`

The weather-brain decision row reports:

- `source_clearance_verdict=continue_sampling`
- `source_trust=low_or_watch_weather_trust`
- `temperature_core_source_grade=C`
- `temperature_core_source_conflict_class=advisory_taf_mapping_conflict`
- `temperature_core_brain_gate_reason=advisory_taf_mapping_conflict`
- `weather_trust_verdict=weather_warns_against_bucket_chase`
- `heating_path=preheat`
- `brain_verdict=brain_uncertain`
- probability summary: `24:56.7% / 25:21.2% / 26:10.2% / 27:6.5% / 28:3.3%`

The strict paper rows report:

- `strict_paper_signal_candidate=false`
- `paper_permission=paper_blocked_by_signal_state`
- `effective_flow_blocker_class=timing`
- `control_primary_blocker_class=timing_preheat_wait`
- `post_timing_primary_blocker_class=nocturnal_daymax_replay_after_window`
- `post_timing_primary_next_action=replay daytime heating against overnight daymax before source promotion`
- `telegram_policy=operator_watch_only`
- `telegram_row_state=observe_blocked`

## Operator Decision

Do not clear `ZSPD` into paper promotion automatically.

Keep it in wait-only replay/watch state:

- current truth is still pending;
- the row needs a valid local entry window before source replay is useful;
- source context is only grade C with advisory TAF mapping conflict;
- weather trust warns against bucket chase;
- core is watch-only and not suitable for Telegram or money promotion.

## Next Safe Step

Wait for:

- current truth/settlement context to become available;
- next valid local entry window;
- replay to resolve the nocturnal daymax versus daytime heating conflict;
- core/weather context to become stronger without weakening Telegram gates.

If `ZSPD` remains `wait_current_truth_and_timing`, keep it documented as a
wait-only source replay tail, not an automatic repair or broad cleanup item.
