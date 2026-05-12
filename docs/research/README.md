# Research Notes

Last updated: 2026-05-12

Local research papers are stored in `docs/research/papers/` and are intentionally
ignored by git. This README keeps the durable takeaways in the repository.

## Weather Ensemble Calibration

- `Wilks&Wilby.pdf`: ensemble calibration and weather forecast skill framing.
  Useful for keeping Polymeteo probability forecasts honest before they can
  influence live trading.
- `baes model.pdf`: Bayesian Model Averaging for calibrated ensemble forecasts.
  Useful for Polymeteo as a first BMA-lite layer: rolling bias correction,
  recent model weights, and calibrated bucket probabilities.
- `[15200493 - Monthly Weather Review] Calibrated Ensemble Forecasts Using Quantile Regression Forests and Ensemble Model Output Statistics.pdf`:
  QRF/EMOS calibration paper. Useful for future quantile and bucket probability
  calibration after enough closeout history has been collected.

## Temperature Derivatives And Scenario Risk

- `2411.12013v1.pdf`: current local research paper kept for operator review.
- `It Is Normal_ The Probability Distribution of Temperature Extreme.pdf`:
  temperature-extreme distribution framing for tail/bucket risk.
- `JSFS_2015__156_1_101_0.pdf` and `pone.0280503.pdf`: supporting research
  papers for weather/statistical-model review.
- `FinalTechnicalDocumentation_WGEN_20220405.pdf`: WGEN technical reference;
  useful as background for synthetic weather generation and scenario testing.
- `2209.05918v2.pdf`: stochastic volatility model for temperature derivatives.
  Useful as inspiration for volatility regimes and tail-risk overlays in Monte
  Carlo, not as a direct same-day Tmax trading model.
- `monte-carlo-simulation-of-temperature-for-weather-derivative-pricing.pdf`:
  supporting Monte Carlo temperature-derivative research.
- `w10141.pdf`: supporting weather-derivative research material.

## Implementation Direction

1. Log calibration features before changing trading decisions.
2. Add BMA-lite as a shadow/challenger forecast layer.
3. Add residual-volatility and tail-risk overlays to Monte Carlo.
4. Train QRF only after enough station-day closeout rows exist.
