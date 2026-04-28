# Phase 2 Integration Spec: Consensus to Trading Logic

## Purpose

This phase prepares the trading system to measure how the Parallel Consensus Engine behaves against the current primary forecast. It does not give consensus control over trading. The integration layer computes alignment, decision state, logging, and dashboard outputs in shadow mode.

## Implemented Modules

- `monitoring/alignment_metrics.py`
- `trading/decision_interface.py`

## Runtime Integration

`polymeteo_unified.refresh_trade_snapshot()` now builds three shadow objects:

- `alignment_metrics`
- `decision_engine_state`
- `consensus_summary`

These objects are added next to the existing snapshot fields. Existing primary fields such as `predicted_max`, `display_tmax`, `forecast_max`, `decision`, `edge_pct`, alert state, settlement state, and truth contract are not replaced.

## Decision States

- `PRIMARY_LOCK`: primary remains the only usable path.
- `PRIMARY_WITH_CONSENSUS_SUPPORT`: consensus agrees with primary and supports confidence.
- `DIVERGENCE_MONITOR`: primary and consensus diverge; monitor only.
- `CONSENSUS_CANDIDATE`: consensus looks stronger but remains a future candidate only.
- `BREAKDOWN_STATE`: one path is missing, invalid, or unsafe.

## Hard Safety Rule

Every decision object has `shadow_mode: true` and `rollout_gate_passed: false`. No live execution override is possible from this layer.
