# Legacy And Research

These files do not participate in the canonical live contour or the canonical nightly contour. They must not be described as deployed system behavior.

## Legacy

- `night_runner.py`
  Older orchestration path superseded by `scripts/polymeteo_source_upgrade_package.py`.

## Parked / research-only

- `polytrade_bot.py`
  Separate trade Telegram surface that is not part of the canonical weather workflow.
- `trader/bot/main.py`
  Separate trading runtime/supervisor outside the weather bot contour.
- `polymarket_monitor.py`
  Fallback/utility monitor rather than the canonical market surface.
- `scripts/build_market_repricing_reports.py`
- `scripts/build_signal_quality_audit.py`
- `scripts/build_market_edge_study.py`
- `scripts/build_nightly_decision_pipeline.py`
  These standalone builders remain useful for direct reruns, but the canonical nightly path now flows through `scripts/polymeteo_source_upgrade_package.py`.
