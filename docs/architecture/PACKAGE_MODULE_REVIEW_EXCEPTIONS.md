# Package Module Review Exceptions

This document records **accepted keep-decisions** for large active package
modules that remain intentionally unsplit after Phase 3 structural cleanup.

Rule:

- an exception is allowed only for an **active** package module;
- the root-surface cleanup must already be complete for that module family;
- direct test evidence must exist;
- the keep decision must be mirrored in
  [config/package_module_review_exceptions.json](/Users/mac/Projects/polymeteo/config/package_module_review_exceptions.json).

These are not silent waivers. They are explicit architecture decisions that
keep public facades stable while postponing deeper internal decomposition to a
separate task.

## Accepted Keep Decisions

| Module | Owner | Why it stays intact now | Evidence |
| --- | --- | --- | --- |
| `trading/project_auto_trading_bot.py` | `trading-runtime` | Official auto-bot facade. Phase 3 already moved it out of root behind a compatibility wrapper; further split is a separate runtime design task. | `tests/test_auto_trading_bot.py`, `tests/test_auto_trading_bot_risk_controls.py`, `tests/test_auto_trading_bot_live_routing.py`, `tests/test_auto_trading_bot_notifications.py`, `tests/test_promotion_matrix_live_gate_audit.py`, `tests/test_safety_recovery_audit.py` |
| `evidence/project_temperature_truth.py` | `truth-consensus` | Truth contract builder is a stable evidence boundary; forced splitting would mix cleanup with truth model redesign. | `tests/test_temperature_truth.py`, `tests/test_range_hint_layer.py`, `tests/test_model_signal_layer.py` |
| `evidence/project_parallel_consensus.py` | `truth-consensus` | Consensus facade has direct tests and a clear public role; no root-surface risk remains that would justify immediate decomposition. | `tests/test_parallel_consensus.py` |
| `core/project_explanations.py` | `runtime-narrative` | Explanation assembly remains the public narrative facade after root cleanup; future decomposition belongs to a narrative refactor, not Phase 3. | `tests/test_weather_math.py`, `tests/test_weather_math_narrative.py` |
| `core/bot_minute_runtime.py` | `runtime-minute-health` | Minute runtime health is a stable core facade behind the old root alias and active runtime checks; a split here belongs to a dedicated runtime redesign track, not cleanup. | `tests/test_minute_runtime_health.py`, `tests/test_minute_runtime_health_source_policy.py`, `tests/test_minute_runtime_health_source_policy_followup.py`, `tests/test_bot_minute_runtime_partial_trade_feed.py`, `tests/test_auto_trading_bot_risk_controls.py` |

## Exit Criteria For Removing An Exception

Remove an exception only when all are true:

1. a cohesive internal split target is identified;
2. public import contract stays stable or is wrapped;
3. focused tests exist for the extracted seam;
4. `scripts/package_cleanup_review_plan.py --no-write --fail-on-review-rows`
   stays green afterward.
