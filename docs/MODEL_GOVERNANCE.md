# Model Governance

Last updated: 2026-05-05

Polymeteo should stay useful as a trading assistant without becoming a fragile
research pile. New forecast logic moves through explicit stages.

## Stages

1. `baseline`: current production logic.
2. `shadow`: computes in parallel and writes evidence, but does not change
   decisions.
3. `candidate`: beats baseline on agreed metrics over enough closeouts.
4. `champion`: allowed to influence cards and decision logic.

## Required Evidence

Every new model layer should log enough information to replay decisions:

- station/city and market id;
- timestamp and local market phase;
- source freshness and source grade;
- raw model forecasts and calibrated forecast;
- bucket probabilities;
- final BUY/WAIT/NO decision;
- settlement/closeout when known.

## Metrics

Use model-appropriate checks before promotion:

- MAE/bias for point Tmax forecasts.
- Pinball loss for quantiles.
- CRPS or probability calibration for distributions.
- Bucket Brier/log score for market probabilities.
- Dry-run PnL and avoided-loss notes for operator relevance.

## Recommended Roadmap

1. Add calibration feature logging.
2. Add BMA-lite in shadow mode.
3. Add Monte Carlo residual-volatility overlay.
4. Train QRF only after enough station-day closeout rows exist.
5. Promote only if shadow evidence is better than baseline.
