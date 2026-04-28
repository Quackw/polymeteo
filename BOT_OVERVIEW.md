# Weather Trading Bot Overview

## What It Is

This project is a Telegram bot for airport-based weather trading analysis.
It monitors Polymarket daily highest-temperature markets and compares live
airport weather with model forecasts, local weather factors, and market prices.

The bot is focused on airport resolution sources, because Polymarket weather
markets resolve from airport-based station sources rather than city-center
weather. Depending on the market, that may mean NOAA-style airport observations
or a finalized Weather Underground daily-history page for the airport station.

## What It Does

- Tracks live airport observations from METAR and related aviation weather feeds.
- Parses TAF data for aviation forecast context.
- Calculates the current daily maximum temperature for each tracked airport.
- Builds an intraday forecast for the final daily maximum.
- Uses multiple forecast models, including GFS, ECMWF, ICON, and regional sources where available.
- Adjusts the forecast using weather factors such as wind, sea breeze, precipitation, humidity, cloud cover, convection risk, and recent temperature trajectory.
- Detects forecast safety issues such as stale METAR, night maxima, post-peak rebounds, and model/observation contradictions.
- Pulls live Polymarket odds for weather markets.
- Compares market prices with the bot's forecast distribution.
- Highlights possible underpriced outcomes using the market distribution engine.
- Labels opportunity strength as `CORE`, `MODERATE`, or `AGGRESSIVE`.
- Stores forecast history and performance data for later post-analysis.

## Main User Flow

The user opens the Telegram bot and selects a city or airport.
The bot returns a compact weather card with:

- current airport temperature;
- observed daily max;
- forecasted final max;
- peak timing context;
- expert weather explanation;
- market odds and possible value spots;
- yesterday's forecast-vs-fact performance when available.

The `/pm` command returns a compact top-3 value scan across cities.
The `/pm full` command returns the extended Polymarket value scan.

## Key Product Goal

The product is designed to answer one practical question:

> Is the current Polymarket temperature market underpricing or overpricing the most likely airport temperature outcome?

It is not meant to blindly output buy/sell commands. Instead, it combines:

- weather forecast quality;
- live airport observations;
- forecast fragility;
- nearby/weather-context confirmation;
- market-implied probabilities;
- edge and tail-risk classification.

## Important Modules

- `polymeteo_unified.py` - main Telegram bot, station cards, polling, callbacks, and orchestration.
- `project_trading.py` - probability, edge, decision, and market opportunity logic.
- `project_forecast_engine.py` - forecast adjustments and intraday temperature logic.
- `project_forecast_safety.py` - safety checks against dangerous forecast contradictions.
- `project_explanations.py` - human-readable weather explanations.
- `project_nowcast.py` - short-term weather scenario risk.
- `project_station_consensus.py` - station agreement and local anomaly checks.
- `project_polymarket_client.py` - Polymarket event/market parsing helpers.
- `project_runtime.py` - shared network/runtime helpers.
- `tests/` - regression tests for trading, parsing, runtime, card consistency, and market logic.

## Operational Notes

- Secrets must stay in `.env`, not in source code.
- Runtime files, logs, and local chat IDs are ignored by git.
- Polymarket access may require VPN/proxy depending on the network.
- The bot should be tested before pushing changes:

```bash
python3 -m unittest discover -s tests
```

## Current Strategy Direction

The current strategy direction is to combine:

- airport-only weather truth;
- robust intraday maximum forecast;
- safety filters for fragile scenarios;
- Polymarket market distribution analysis;
- post-analysis of forecast and decision quality.

The most important future improvement is better calibration:

- track every forecast and signal;
- compare forecast vs final airport max;
- classify failures by weather pattern;
- tune the market distribution engine from real outcomes.
