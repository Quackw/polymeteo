# Integration Status Report

## Rule applied

If a module does not influence `polymeteo_unified.py` runtime output and is not called by `scripts/polymeteo_source_upgrade_package.py`, it is not treated as deployed.

## Integrated now

- `project_source_health.py`
- source freshness runtime reports from `scripts/build_source_freshness_reports.py`
- `project_market_repricing.py`
- `project_signal_quality.py`
- `project_market_edge_study.py`
- `project_nightly_decision.py`
- `project_threshold_policy.py`
- `project_shadow_action_guardrails.py`
- `runtime_preview_gate.py` in live runtime export/logging

## Prepared only

- `city_reply_*` stack
  Standard/full live cards no longer depend on it. Most of the stack is helper-only or parked; `city_reply_payload.py` survives only as a legacy tomorrow/fallback schema and should not be treated as deployed rendering.
- `polytrade_bot.py`
- `trader/bot/main.py`
- `night_runner.py`
  These do not belong to canonical live/nightly contours.

## What changed

- Nightly analysis blocks that previously existed only as standalone builders now run through the canonical nightly package.
- Threshold/policy/guardrail outputs now depend on same-run nightly inputs instead of stale files from an older run.
- Runtime now evaluates a preview-only gate and records `allow_preview`, `needs_review`, or `block_preview` without sending any live action.
- Runtime preview gate now keeps both a cycle-level history and a compressed decision timeline instead of only a last-snapshot CSV.
