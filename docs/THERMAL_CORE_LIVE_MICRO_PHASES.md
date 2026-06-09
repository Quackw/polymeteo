# Thermal Core Live Micro Runner Phase Manifest

Status: structural map only. This file documents the current runner order and
does not change execution behavior.

Runner: `scripts/thermal_core_live_micro_runner.sh`

## Safety Preamble

The runner starts by setting live-disabled and shadow defaults:

- auto bot disabled unless explicitly allowed;
- live trading disabled;
- Telegram alert families gated by env flags;
- legacy early executors skipped unless explicitly allowed;
- a lock file prevents concurrent runner cycles.

## Phases

| Phase | Approx runner lines | Purpose | Examples |
|---|---:|---|---|
| 1. Source and market capture | 148-155 | Refresh market topology, quotes, source integrity and source registry state. | `polymarket_quote_history_recorder`, `source_response_integrity_audit` |
| 2. Optional legacy/candidate generation | 157-165 | Run legacy early executors or candidate generator only when env flags allow. | `thermal_core_candidate_generator`, `thermal_core_upper_no_early_executor` |
| 3. Thermal core review | 167-191 | Build quote enrichment, live review, corridors, strategy router, city profile. | `thermal_core_live_review`, `thermal_core_live_corridor` |
| 4. Bucket/strategy simulation | 198-220 | Build bucket flip, YES/NO simulation, paper order and blocker boards. | `thermal_core_paper_order_simulator`, `thermal_core_blocker_audit` |
| 5. Source/runtime repairs | 226-239 | Generate source conflict, P0/P1, repair progress and weak-grade evidence. | `source_runtime_repair_worklist`, `source_quality_execution_board` |
| 6. Temperature/weather core | 240-263 | Build temperature, heating path, weather variable, probability and quality boards. | `temperature_core_audit_board`, `weather_brain_decision_board` |
| 7. Live readiness audit only | 264-270 | Refresh live readiness and bridge audits; live fill alert watcher remains env-gated. | `polymeteo_2_0_live_readiness` |
| 8. Weather core evidence | 272-288 | Refresh watch evidence queue, helicopter matrix, survival, money ladder and manual package. | `weather_core_watch_evidence_queue --fast` |
| 9. Strategy and quality command center | 289-312 | Build quality closure, money readiness, strategy playbook and alignment boards. | `strategy_money_readiness_board`, `weather_brain_strategy_alignment_board` |
| 10. Weather brain paper/TG control | 313-323 | Build pre-flip board, paper simulator, city timing, strict paper TG watch and blocker boards. | `weather_brain_paper_trade_simulator`, `weather_brain_strict_paper_telegram_watcher` |
| 11. Calibration/source hardening | 324-337 | Build calibration, intraday replay evidence, source reliability, probability repair, settlement and consensus shadow boards. | `weather_brain_calibration_source_scoring_board`, `weather_brain_intraday_replay` |
| 12. Money/release diagnostics | 338-351 | Build alert inventory, money readiness, session watches and release audit. | `strategy_money_lane_board`, `weather_brain_go_no_go_control_board` |

## Cleanup Rule

Do not split or rename this runner in a cleanup-only task. Any future split must
preserve the phase order above and include a targeted smoke run.
