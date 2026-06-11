# Polymeteo 2.0

Polymeteo 2.0 is the new probability-first track for the weather markets.
The goal is to move from smart descriptive cards toward calibrated bucket
probabilities that can be compared with Polymarket prices.

## Strategy & Risk Layer Charter

The current shadow strategy layer is governed by:

- `docs/POLYMETEO_2_0_STRATEGY_RISK_LAYER.md`

This charter defines the Strategy & Risk Layer Engineer scope:

- close NO/avoid candidates against confirmed facts
- replay NO strategies with risk = 100
- maintain the city radar/trust table
- measure anti-bad-YES usefulness
- update Herbie T-window/regime bias
- produce a morning report from artifacts

The charter also freezes the safety boundary: this layer does **not** place
trades, change live BUY/WAIT/NO strength, or rewrite the primary weather core
without a separate explicit task.

## Core Rule

Weather decides the truth. The market only gives us the price.

The weather core must not use Polymarket prices when estimating temperature
bucket probabilities. The market layer can compare those probabilities with
prices afterward.

## Target Shape

For every city and market date, Polymeteo 2.0 should produce a probability
surface such as:

```text
17C = 12%
18C = 54%
19C = 28%
20C = 6%
```

Then the market layer compares:

```text
our probability - market price = edge
```

## Phases

### 1. Baseline Lock

Record the current state of the forecast stack, active models, market-free
weather core, dry-run behavior, and card outputs.

Deliverable: architecture and ensemble coverage reports.

### 2. Weather/Market Split

Keep the weather core market-free. The weather core outputs forecast Tmax,
neighbor buckets, source agreement, confidence, and bucket probabilities.

The market layer only compares weather probabilities with Polymarket prices.

### 3. Ensemble Registry

Maintain a single registry of active and candidate forecast models:

- active global models: GFS, ECMWF IFS, ICON
- active regional models: JMA MSM for Tokyo, CMA GRAPES for Shanghai
- candidate expansion: Herbie/xarray NWP feeds, GEFS, AIFS, HRRR/RAP where useful

Deliverable: per-city model coverage and missing-model report.

### 4. Herbie/xarray Shadow Integration

Use Herbie and xarray in shadow mode to fetch and extract gridded NWP Tmax
without touching live BUY/WAIT/NO logic.

Deliverable: `city, model, run_time, forecast_tmax_c` rows.

### 5. Bucket Probability Layer

Convert forecasts into exact-bucket probabilities using ensemble spread and
historical forecast error. Start with a simple calibrated distribution; only
then evaluate KDE.

Deliverable: bucket probability table per city and date.

### 6. Probability Scoring

Use proper scoring to verify that probabilities are honest. A 60% forecast
should win roughly like a 60% forecast over time.

Deliverable: Brier/CRPS-style reports by city, month, regime, and lead time.

### 7. Entry Window Study

Test entry windows instead of assuming them:

- 36-48 hours before resolution
- 24-36 hours
- 18-30 hours
- 12-18 hours
- 6-12 hours

Deliverable: edge and hit-rate report by window.

### 8. Shadow Strategy Replay

Replay trades using only weather probabilities vs market prices. No live
execution. Track expected edge, realized outcome, and drawdown.

Deliverable: city-level and regime-level shadow PnL.

### 9. Sizing and Execution

Only after probabilities are calibrated:

- fixed small stake first
- capped Kelly later
- maker-only execution last
- TP/stop-loss only after replay proves usefulness

## Started On 2026-05-08

The first safe package is implemented in shadow mode:

- ensemble registry and coverage report
- exact-bucket probability surface report
- weather-probability vs market-price edge report
- edge scoreboard against available confirmed/provisional truth
- stricter positive-edge guard against dead exact buckets, far-above-observed
  tails, and far-above-market-leader tails
- model readiness report for Herbie/xarray/properscoring and candidate model
  pilot order

None of these reports affect BUY/WAIT/NO. They are for learning, calibration,
and strategy replay before any sizing or execution logic is considered.

## Current Next Step

Run the edge scoreboard after daily closeout and use confirmed-only results to
separate real edge from noisy probability tails. The first run shows the current
normal-calibration bridge is useful for avoiding expensive contracts, but not
ready as a positive-entry signal. The closeout run must execute the probability
surface, edge report, and edge scoreboard sequentially so the scoreboard always
reads the freshest edge file.

For the model-expansion track, the working scientific runtime is now the
ASCII-only venv at `/Users/mac/.venvs/polymeteo2`. The GRIB stack cannot be
trusted inside the iCloud/Cyrillic project path because `pygrib` can fail on
non-ASCII paths. Use:

```bash
HERBIE_CONFIG_PATH=/private/tmp/polymeteo2_herbie_config.toml /Users/mac/.venvs/polymeteo2/bin/python ...
```

Installed and smoke-tested there: `numpy`, `pandas`, `xarray`, `cfgrib`,
`eccodes`, `ecmwflibs`, `herbie`, `pygrib`, `properscoring`, and
`urllib3<2` for macOS LibreSSL compatibility.

Next model-expansion step: run a no-download Herbie metadata probe for
London/Amsterdam/Shanghai, then one tiny shadow download only if metadata is
clean. Existing AIFS/Meteoblue shadow paths can be inspected first, but they
still must be scored before influencing probabilities.

## Detailed Shadow Progress Log

The long-form Herbie/shadow implementation journal now lives separately:

- `docs/polymeteo_2_0/HERBIE_SHADOW_PROGRESS.md`

That split keeps this document as the compact plan/charter surface, while the
historical runtime notes, compare runs, calibration snapshots, and shadow
closeout progress remain preserved in a dedicated progress log.
