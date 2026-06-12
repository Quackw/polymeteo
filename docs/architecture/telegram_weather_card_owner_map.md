# Telegram Weather Card Owner Map

Purpose: define the real ownership boundaries inside
`core/telegram_weather_card.py` before any further Phase 3 split.

Status: planning artifact only. No runtime path changes are introduced by this
document.

Progress update:

- Zone E is already extracted into
  `/Users/mac/Projects/polymeteo/core/telegram_card_contract.py`
- Zone A primitives are already extracted into
  `/Users/mac/Projects/polymeteo/core/telegram_card_primitives.py`
- a low-risk scenario-primitive slice is already extracted into
  `/Users/mac/Projects/polymeteo/core/telegram_card_scenario_primitives.py`
- the heavier canonical scenario builder now lives in
  `/Users/mac/Projects/polymeteo/core/telegram_card_scenario.py`
- the standard card reasoning / hint visibility block now lives in
  `/Users/mac/Projects/polymeteo/core/telegram_card_standard_hints.py`
- the standard card field-builder block now lives in
  `/Users/mac/Projects/polymeteo/core/telegram_card_standard_fields.py`
- the market-reference / truth-note assembly seam now lives in
  `/Users/mac/Projects/polymeteo/core/telegram_card_standard_assembly.py`
- the standard text-render assembly seam now lives in
  `/Users/mac/Projects/polymeteo/core/telegram_card_standard_render.py`
- the quant/meaning/bucket-memory seam now lives in
  `/Users/mac/Projects/polymeteo/core/telegram_card_quant_primitives.py`
- the compact quant support seam now lives in
  `/Users/mac/Projects/polymeteo/core/telegram_card_quant_support.py`
- `/Users/mac/Projects/polymeteo/core/telegram_weather_card.py` remains the
  public facade

## Public Contract

The facade still exposes four public behaviors:

- `build_telegram_weather_card()` at
  `/Users/mac/Projects/polymeteo/core/telegram_weather_card.py:716`
- `render_telegram_weather_card()` at
  `/Users/mac/Projects/polymeteo/core/telegram_weather_card.py:785`
- `get_telegram_weather_card_schema_json()` re-exported from
  `/Users/mac/Projects/polymeteo/core/telegram_card_contract.py`
- `get_example_weather_card_snapshots()` re-exported from
  `/Users/mac/Projects/polymeteo/core/telegram_card_contract.py`

The root compatibility module
`/Users/mac/Projects/polymeteo/telegram_weather_card.py` must keep forwarding
to this canonical implementation until direct root imports are retired.

## Real Consumers

Confirmed direct consumers currently include:

- `/Users/mac/Projects/polymeteo/core/card_renderers.py`
- `/Users/mac/Projects/polymeteo/analysis/project_card_clarity_audit.py`
- `/Users/mac/Projects/polymeteo/scripts/build_global_card_audit.py`
- `/Users/mac/Projects/polymeteo/scripts/build_final_card_cleanup.py`
- `/Users/mac/Projects/polymeteo/scripts/build_final_card_flow_audit.py`
- `/Users/mac/Projects/polymeteo/scripts/build_reasoning_confidence_audit.py`
- `/Users/mac/Projects/polymeteo/scripts/build_signal_stability_audit.py`
- `/Users/mac/Projects/polymeteo/tests/test_telegram_weather_card.py`
- `/Users/mac/Projects/polymeteo/tests/test_card_flow_rollout.py`
- `/Users/mac/Projects/polymeteo/tests/test_chaos_resilience.py`

This means the file is both a live renderer and a shared analysis/fixture
contract.

## Internal Ownership Zones

### Zone A — formatters and weather primitives

Approximate range:
`/Users/mac/Projects/polymeteo/core/telegram_weather_card.py:42-441`

Contains numeric formatting, clock/visibility helpers, cloud/humidity/dew-gap,
pressure, wind, sun, trend, and city-display primitives.

Candidate future owner:
`core/telegram_card_primitives.py`

Status:
extracted behind the existing facade.

### Zone B — scenario derivation and confidence calibration

Approximate range:
`/Users/mac/Projects/polymeteo/core/telegram_weather_card.py:442-1600`

Contains regime/actionability/chance logic, canonical scenario derivation,
support diagnostics, and confidence calibration.

Candidate future owner:
`core/telegram_card_scenario.py`

Current progress:
the lowest-risk scenario primitive subset already lives in
`core/telegram_card_scenario_primitives.py`, and the heavier canonical
scenario builder now lives in `core/telegram_card_scenario.py`, while the
public facade still remains `core/telegram_weather_card.py`.

### Zone C — standard live card assembly

Approximate range:
`/Users/mac/Projects/polymeteo/core/telegram_weather_card.py:1601-2697`

Contains standard outlook wording, field builders, reasoning lines, sensor and
conclusion assembly, and `build_telegram_weather_card()`.

Candidate future owner:
`core/telegram_card_standard.py`

Current progress:
the reasoning / hint visibility slice already lives in
`core/telegram_card_standard_hints.py`, the standard field-builders now live
in `core/telegram_card_standard_fields.py`, the market-reference / truth-note
assembly seam now lives in `core/telegram_card_standard_assembly.py`, the
standard text-render assembly seam now lives in
`core/telegram_card_standard_render.py`, and the remaining final standard card
assembly still remains in the facade.

### Zone D — quant / battle / contract card surface

Approximate range:
`/Users/mac/Projects/polymeteo/core/telegram_weather_card.py:2773-4003`

Contains bucket, edge, truth, gate, RR, bias, market anchor, conflict, and
compact quant-card render logic.

Candidate future owner:
`core/telegram_card_quant.py`

Current progress:
the quant/meaning/bucket-memory helper seam now lives in
`core/telegram_card_quant_primitives.py`, the compact quant support seam now
lives in `core/telegram_card_quant_support.py`, and the compact quant-card
render/public facade still remain in `core/telegram_weather_card.py`.

### Zone E — schema and deterministic fixtures

Approximate range:
`/Users/mac/Projects/polymeteo/core/telegram_weather_card.py:4004-EOF`

Contains schema export and example snapshots.

Candidate future owner:
`core/telegram_card_contract.py`

Status:
extracted behind the existing facade.

## External Dependencies That Must Stay Stable

Current boundary imports:

- `forecast.project_historical_hint`
- `forecast.project_model_signal`
- `forecast.project_range_hint`
- `forecast.project_scene_markers`
- `forecast.project_weather_scene_narrative`
- `project_support_layer_rollout`
- `project_temperature_truth`
- `project_wu_history_confirm`

Any split should preserve these behind the public facade first, not fan them
out across callers.

## Safe Split Order

1. Keep `telegram_weather_card.py` root alias unchanged.
2. Keep `core/telegram_weather_card.py` as the public facade.
3. Zone E and Zone A are already extracted.
4. A low-risk Zone B primitive slice is already extracted.
5. The main Zone B scenario graph is now extracted behind the unchanged facade.
6. A first Zone C reasoning/hint slice is now extracted.
7. Continue the remaining standard-card / compact-card facade seams with
   helper-only extracts.
8. Keep Zone D compact-card rendering behind the unchanged facade.

## Not Safe Yet

The following are not safe as a first move:

- renaming the public module
- changing `render_telegram_weather_card()` call shape
- moving tests/scripts to direct submodule imports
- splitting quant card logic and standard card logic in one patch

## Next Concrete Migration Batch

The next controlled Phase 3 batch should:

1. keep `core/telegram_weather_card.py` as the only public import target
2. treat further card splits as optional dependency-aware cleanup, not as an
   active package-review blocker
3. rerun card, chaos, and renderer smoke before any further split
4. open a separate migration batch only if a new ownership or dependency seam
   becomes worth the extra complexity
