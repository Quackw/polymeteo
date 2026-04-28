# Contour Status Report

## Live contour

Real live contour:

- `scripts/polymeteo_run_foreground.sh`
- `polymeteo_unified.py`
- `card_renderers.py`
- `telegram_weather_card.py`
- `runtime_preview_gate.py`

This contour now owns the runtime, Telegram delivery, preview gate logging, and export artifacts. It remains non-trading.

## Nightly contour

Real nightly contour:

- `scripts/polymeteo_source_upgrade_package.py`

This contour now canonically generates:

- source health/freshness
- market repricing
- signal quality
- market edge study
- nightly decision brief
- threshold policy
- shadow guardrails
- existing verification/readiness/ECMWF artifacts

## What is really integrated in live

- Forecast/runtime state generation
- Telegram rendering through `telegram_weather_card.py`
- `/pm` handling in the main weather bot
- Runtime preview gate logging/reporting
- Preview gate history + preview decision timeline artifacts

## What is really integrated in nightly

- Verification, readiness, maturity, stress, and pilot artifacts
- ECMWF AI benchmark/deepening
- source health/freshness outputs
- market repricing outputs
- signal quality outputs
- market edge outputs
- nightly decision outputs
- threshold + guardrail outputs

## What was only on paper before this pass

- `project_source_health.py`
- `project_market_repricing.py`
- `project_signal_quality.py`
- `project_market_edge_study.py`
- `project_nightly_decision.py`

These were producing useful standalone artifacts, but they were not part of the canonical nightly contour.

## Real working components

- live weather runtime
- canonical Telegram renderer
- canonical nightly orchestrator
- verification/evidence package
- preview-only policy/guardrail layer
- runtime preview gate logging

## Prepared but not canonical

- most of the `city_reply_*` stack (`city_reply_payload.py` remains only as a legacy tomorrow/fallback schema)
- `polytrade_bot.py`
- `trader/bot/main.py`
- `polymarket_monitor.py` as a utility/fallback surface
- `night_runner.py`

## Next cleanup step

1. Retire or rename more of `city_reply_*` now that standard/full live cards no longer depend on it.
2. Tighten preview-gate policy from history/timeline into stricter preview decision enforcement.
3. Decide whether `project_trade_feed.py` stays a supported export surface or is demoted to parked-only.
