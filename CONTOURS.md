# Contours

## Live Contour

The canonical live contour is the only supported production path for weather runtime and Telegram delivery.

- `scripts/polymeteo_run_foreground.sh`
  Boots the live service and fixes the canonical entrypoint for production runs.
- `polymeteo_unified.py`
  Owns runtime state, weather/model ingestion, verification capture, `/pm` handling, station snapshots, and preview-gate evaluation.
- `card_renderers.py`
  Bridges runtime snapshots into the canonical Telegram text surface.
- `telegram_weather_card.py`
  Is the single canonical user-facing renderer for city weather cards.

## Nightly Contour

The canonical nightly contour is the only supported batch-analysis and artifact-generation path.

- `scripts/polymeteo_source_upgrade_package.py`
  Orchestrates the nightly package, writes canonical analysis artifacts, and owns nightly artifact integrity.

## Rules

- If a layer does not affect the live contour and is not called by the nightly contour, it is not deployed.
- Prepared-only code must be tagged `canonical-analysis`, `legacy`, or `parked`; it must not be described as live.
