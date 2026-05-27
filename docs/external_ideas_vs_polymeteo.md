# External Ideas Vs Polymeteo

| Idea | weatherbot | polymarket-kalshi-weather-bot | PolyWeather | Polymeteo Now | Integration |
|---|---|---|---|---|---|
| Ensemble probabilities | Multi-source weather stack | GFS ensemble through Open-Meteo | Model stack with family handling | Bucket probability surfaces + Herbie | Add DEB blend and ladder replay |
| Bucket EV | EV gate | Edge > threshold | Model-market diff | Edge scoreboard | Keep 8pp default shadow threshold |
| Kelly | Kelly + caps | Fractional Kelly | Not central | Paper/micro only | Add reusable `trading/kelly_sizer.py` |
| Ladder | Risk/trade structuring | Sizing layer | Not primary | Manual buttons + micro range | Add `trading/ladder_sizer.py` shadow output |
| City calibration | Self-calibration | Signal calibration | DEB by city/source | Herbie trust/bias tables | Use city/source error weights |
| Tail strategy | Avoid low-quality trades | Edge filters | Market secondary | NO/avoid shadow replay | Add NO/avoid v2 tail labels |
| Paper mode | Simulation first | Backtest/dashboard | Evaluation stack | Auto-paper and replay | Keep all new ideas shadow-only |

Decision: borrow concepts and formulas, not source code. Market prices stay outside weather core and are used only after weather probabilities exist.
