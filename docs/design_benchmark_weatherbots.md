# Weatherbot Benchmark For Polymeteo 2.0

Scope: concept-level research only. We do not copy external code into Polymeteo.

## alteregoeth-ai/weatherbot

Main idea: trade only when model probability creates positive expected value after costs and risk filters.

Useful concepts:

- Multi-source weather stack: ECMWF, HRRR/GFS, METAR-style fact checks.
- EV gate before any trade.
- Kelly sizing with hard caps.
- Self-calibration from resolved historical trades.
- Simulation mode first, live later.

Polymeteo mapping:

- We already have weather core, Herbie, METAR/WU/Open-Meteo checks, and shadow replay.
- We added a standalone fractional Kelly helper so sizing can be tested without execution.
- Live trading remains off.

## suislanchez/polymarket-kalshi-weather-bot

Main idea: use an ensemble distribution, compare its bucket probability with market implied probability, then act only above an edge threshold.

Useful concepts:

- Ensemble probability rather than a single temperature point.
- Edge threshold around 8 percentage points.
- Fractional Kelly around 15-25% of full Kelly.
- Limit/maker-style execution as a later stage.
- Dashboard/replay discipline.

Polymeteo mapping:

- We keep the 8pp concept as a default shadow threshold in ladder/no-avoid v2.
- We use capped fractional Kelly for replay sizing.
- Execution is deliberately excluded from this phase.

## yangyuan-zhen/PolyWeather

Main idea: Dynamic Error Balancing by city/model family. Recent local accuracy controls source weight.

Useful concepts:

- Collapse duplicate model families before blending.
- Weight sources by inverse recent MAE.
- Keep market as comparison, not as weather truth.
- Build city-specific confidence instead of global trust.

Polymeteo mapping:

- Added `forecast/ensemble_deb_engine.py`.
- It deduplicates model families and builds inverse-error weights.
- This is a weather/research layer, not an execution layer.

## Coldmath-style Tail Case

The reliable input we have is the observed profile screenshot and the Taipei 24C position pattern: very cheap YES tail exposure that later resolved in the tail.

Useful concept:

- Big upside often comes from rare bucket/tail repricing, not from obvious 90-99% markets.
- Tail trades need strict filters because most tails are cheap for a reason.

Polymeteo mapping:

- NO/avoid v2 labels overpriced tails and anti-bad-YES cases.
- Ladder sizing can show whether distribution is narrow/centered/wide.
- Tail logic remains shadow-only until replay proves it.
