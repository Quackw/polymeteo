# Polymeteo Project State Handoff

Last updated: 2026-05-05

## Current Goal

Polymeteo is a Telegram weather/Polymarket decision-support bot for Tmax bucket markets. It is in guarded dry-run/manual-review mode. The product goal is not auto-trading; it is to surface clean, actionable market situations with source checks, Quant Memory, Open-Meteo anchors, and operator lessons.

## Runtime Status

- Workspace: `/Users/mac/Documents/Погода`
- Main bot: `polymeteo_unified.py`
- Current expected bot process: one `python3 -u polymeteo_unified.py`
- Health command: `./check_health.sh`
- Latest health after restart was `Detailed health: OK`
- Important: do not start multiple bot copies. Check with `ps aux` before restart.

## Most Important Files

- `polymeteo_unified.py`: main live bot, station configs, live snapshot, target selection.
- `telegram_weather_card.py`: canonical Telegram card renderer.
- `scripts/signal_alerter.py`: proactive alert daemon / WATCH logic.
- `scripts/quant_memory_core.py`: historical probability / Forecast Error Memory fallback logic.
- `scripts/monte_carlo_lite.py`: lightweight scenario distribution layer.
- `scripts/audit_live_anchor_integrity.py`: checks that live cards do not use historical anchors as today's Open-Meteo anchor.
- `reports/analysis/operator_lesson_casebook.md`: human lessons converted into machine rules.
- `config/sniper_windows.json`: station-specific Sniper Window temporal gates.
- `data/day_state.json`: canonical live state file.
- `runtime/polytrade_signals.json`: current dry-run market/signal surface.

## Critical Invariants

- Weather Underground is the Polymarket judge/proxy. NOAA/METAR is the sanity check.
- No data = no trade. Missing WU/NOAA/Open-Meteo must fail closed or show safe fallback.
- Live Open-Meteo anchor must only come from today's live forecast or exact station/date `data/gamma_anchors.json`.
- Historical `*_forecast_error_memory.csv` files are only for analogue search, never today's anchor.
- Tmax markets are bucket markets. `21°C` is an exact settlement bucket, not automatically `≥21°C`.
- Target Strike in cards should be expected settlement bucket using `round_half_up(max(projected_tmax, observed_day_max))`, not `current + 1`.
- Manual city queries should render full telemetry even when gates block trading. Auto alerts can suppress blocked cards.
- Buttons under cards are dry-run/manual logging: `YES`, `NO`, `WAIT`.

## Latest Major Fixes

### Tokyo Operator Lesson, 2026-05-05

Problem: Tokyo May 5 `21°C` bucket was a good manual opportunity, but the system could miss it.

Root causes:

- Live card could confuse today's Open-Meteo anchor with historical forecast-error memory.
- Target logic could jump from already-touched `21°C` to `22°C`, even when model consensus pointed near `21°C`.
- Market implied probability was previously treated like a threshold in some contexts instead of exact bucket pricing.

Fixes applied:

- Added live anchor guard in `polymeteo_unified.py`.
- Added/updated exact bucket target policy in `polymeteo_unified.py`.
- Updated exact bucket market implied logic.
- Added `TOKYO_EXACT_BUCKET_ANCHOR_GUARD` to `reports/analysis/operator_lesson_casebook.md`.
- Added/updated tests in `tests/test_bot_characterization.py`.

Verification:

- `PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 -m py_compile polymeteo_unified.py scripts/signal_alerter.py telegram_weather_card.py scripts/audit_live_anchor_integrity.py`
- `PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 -m unittest tests.test_telegram_weather_card tests.test_signal_alerter`
- Targeted bucket/anchor/button tests passed.
- `PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 scripts/audit_live_anchor_integrity.py` showed all 13 cities `PASS` when run with network access.
- RJTT live Open-Meteo anchor for 2026-05-05 was `20.6°C`; historical `2026-05-04=26.9°C` is no longer eligible for live card anchor.

### Exact Bucket Opportunity WATCH, 2026-05-05

Goal: surface manual-review opportunities where the observed WU/METAR day has already entered the expected exact settlement bucket and the model/remaining-gain view does not support the next bucket.

Implemented:

- Added `EXACT_BUCKET_WATCH` to `scripts/signal_alerter.py`.
- Requires Sniper Window, active exact-bucket market label, clean source gate, station phase in morning/midday/afternoon, current/day max in target bucket, and expected peak still settling in that bucket.
- Blocks tail-style labels like `≥21°C`; this WATCH is for exact bucket markets only.
- Uses per-city cooldown and per-station/date/strike dedupe like the other WATCH alerts.
- Message explicitly tells the operator to verify WU/NOAA and price manually; no auto-trade path was added.

Verification:

- `PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 -m py_compile scripts/signal_alerter.py`
- `PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 -m unittest tests.test_signal_alerter`

### Source QC Forecast Coverage Fix, 2026-05-05

Problem: source QC showed `forecast_loaded: 5/13` even though live model ensembles were loaded for all cities. The field only counted full Open-Meteo forecast payloads and ignored already-loaded ensemble `model_maxes`.

Fixes applied:

- `evidence/project_source_qc.py` now treats forecast coverage as `primary_forecast_loaded OR ensemble_loaded`.
- QC contract exposes `primary_forecast_loaded`, `ensemble_loaded`, `model_count`, and `model_names`.
- Ensemble-only stations no longer get a false `forecast_age_unknown` penalty when valid model maxes are present.
- `polymeteo_unified.py` enriches `last_source_qc_info` before saving `data/day_state.json`.
- `data/day_state.json` is saved after model load, full forecast load, and PWS refresh, so status counters update after warmup instead of keeping the early startup snapshot.

Latest verified live counters after restart:

- `forecast_loaded`: 13/13
- `primary_forecast_loaded`: 13/13
- `ensemble_loaded`: 13/13
- `WU`: 10/13
- `TAF`: 13/13
- `PWS`: 2/13

Expected gaps:

- WU is missing for `LLBG`, `LTFM`, and `UUWW`; keep those fail-closed/manual-review unless proper WU source mapping is added.
- PWS is optional support and only fills where configured stations return live data.

### Dry-Run Recording Fix, 2026-05-05

Problem: `data/dry_run_ledger.jsonl` had no rows for 2026-05-04 because it was only a CLI/manual paper-trade ledger. The live bot was not connected to it, and `NO_TRADE`/blocked-but-interesting signals had no audit ledger.

Fixes applied:

- Added `project_dry_run_recorder.py`.
- Runtime now records changed interesting trade-feed signals to `data/dry_run_signal_audit.jsonl`.
- Runtime records executable paper trades to `data/dry_run_ledger.jsonl` when decision is `BUY`/`REDUCE`, odds are executable, and probabilities are present.
- Paper ledger remains no-execution only; it cannot place orders.
- `scripts/pnl_grader.py` now supports `contract_label` for exact/tail bucket resolution on new rows while preserving legacy threshold behavior when `contract_label` is absent.
- Env controls:
  - `POLYMETEO_DRY_RUN_SIGNAL_AUDIT_ENABLED`
  - `POLYMETEO_DRY_RUN_LEDGER_ENABLED`
  - `POLYMETEO_DRY_RUN_LEDGER_RECORD_BLOCKED_PREVIEW`
  - `POLYMETEO_DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE`
  - `POLYMETEO_DRY_RUN_LEDGER_MIN_ABS_EDGE`

### London Operator Lesson, 2026-05-04

Rule: London/EGLC high morning anchor can fail under BKN/OVC cloud cap. If forecast is far above day max and clouds cap heating, upper strikes are treated as a trap until live heating confirms.

Status: implemented as `LONDON_CLOUD_CAP_EARLY_PEAK`.

### London Operator Lesson Reinforcement, 2026-05-05

Source: https://polymarket.com/ru/event/highest-temperature-in-london-on-may-5-2026

Lesson: May 5 repeated the London/EGLC cloud-cap pattern. The market centered on `16°C`, with `17°C` secondary and `18°C+` near-tail pricing under WU London City Airport settlement rules. This reinforces the existing `LONDON_CLOUD_CAP_EARLY_PEAK` rule; no new live rule was added.

### Amsterdam Operator Lesson, 2026-05-05

Source: https://polymarket.com/ru/event/highest-temperature-in-amsterdam-on-may-5-2026/highest-temperature-in-amsterdam-on-may-5-2026-15c

Lesson: Amsterdam/EHAM May 5 was a WU-settled shower/cloud-cap boundary-confirmation case: winner `14°C`, failed upper neighbor `15°C`. The useful operator question is whether WU/METAR live heating has actually confirmed the next whole degree during the decisive 2-5 p.m. local window under overcast/showery northerly conditions. Added to `operator_lesson_casebook.md` as `AMSTERDAM_SHOWER_CAP_BORDERLINE_BUCKET_MAY5`; no live machine rule yet.

### Istanbul Operator Lesson, 2026-05-05

Source: https://polymarket.com/ru/event/highest-temperature-in-istanbul-on-may-5-2026

Lesson: Istanbul/LTFM May 5 was a NOAA-settled cold-pool boundary-confirmation case: winner `15°C`, failed upper neighbor `16°C`. The key operator discipline is source contract first: this market resolves from NOAA Istanbul Airport / LTFM time-series `Temp`, not WU. The market held `16°C` as a live possibility until the late heating window failed, then flipped hard into `15°C`. Added to `operator_lesson_casebook.md` as `ISTANBUL_NOAA_COLD_POOL_BORDERLINE_BUCKET_MAY5`; no live machine rule yet.

### Moscow Operator Lesson, 2026-05-05

Source: https://polymarket.com/ru/event/highest-temperature-in-moscow-on-may-5-2026

Lesson: Moscow/UUWW May 5 was a NOAA-settled warm-anomaly boundary-confirmation case: winner `24°C`, failed upper neighbor `25°C`, with `26°C` only a transient upside spike. Unlike London/Amsterdam downside cloud-cap cases, this lesson is about radiative heating persistence and afternoon cloud timing. Added to `operator_lesson_casebook.md` as `MOSCOW_NOAA_RADIATIVE_BOUNDARY_BUCKET_MAY5`; no live machine rule yet.

### Warsaw Operator Lesson, 2026-05-05

Source: https://polymarket.com/ru/event/highest-temperature-in-warsaw-on-may-5-2026

Lesson: Warsaw/EPWA May 5 was a WU-settled warm-ridge boundary-confirmation case: winner `28°C`, failed lower neighbor `27°C`, with `29°C` as smaller upside risk. This is a strong-insolation / southerly-flow peak-timing case where the operator needs to know whether WU EPWA has already escaped the lower bucket and whether enough heating runway remains for the next one. Added to `operator_lesson_casebook.md` as `WARSAW_WU_RADIATIVE_RIDGE_BOUNDARY_BUCKET_MAY5`; no live machine rule yet.

### Helsinki Operator Lesson, 2026-05-05

Source: https://polymarket.com/ru/event/highest-temperature-in-helsinki-on-may-5-2026

Lesson: Helsinki/EFHK May 5 was a WU-settled low-amplitude spring boundary case around `12°C`/`13°C`. The useful signal is not broad direction, but whether partial cloud cover allows enough afternoon insolation for the station to cross the next whole-degree bucket. Added to `operator_lesson_casebook.md` as `HELSINKI_WU_SPRING_BOUNDARY_BUCKET_MAY5`; no live machine rule yet.

### Madrid Operator Lesson, 2026-05-05

Source: https://polymarket.com/ru/event/highest-temperature-in-madrid-on-may-5-2026

Lesson: Madrid/LEMD May 5 was a WU-settled subdued-insolation boundary-confirmation case: winner `19°C`, failed upper neighbor `20°C`, with `21°C` as smaller upside risk. The station is Adolfo Suarez Madrid-Barajas / LEMD. The market held `20°C` as a live competitor for much of the day, then flipped hard into `19°C` when live heating failed to confirm the next whole-degree bucket. Added to `operator_lesson_casebook.md` as `MADRID_WU_SUBDUED_INSOLATION_BOUNDARY_BUCKET_MAY5`; no live machine rule.

### Operator Button Timing, 2026-05-05

Manual Telegram shadow buttons (`YES`, `NO`, `WAIT`) now record button-press timing and market context in `data/operator_shadow_trades.jsonl`.

New top-level fields on new rows:

- `button_pressed_at_utc`
- `button_pressed_at_local`
- `station_timezone`
- `station_utc_offset_hours`
- `market_price_at_press`
- `market_yes_price_at_press`
- `market_no_price_at_press`
- `market_contract_label_at_press`
- `odds_updated_at_utc`

This remains shadow-only and no-execution. `NO` button display now uses the complement of the cached YES quote, so the operator sees the NO-side price instead of a repeated YES price.

### Monte Carlo Card Wording, 2026-05-05

Telegram weather cards now label Monte Carlo ranges as:

- `P50 типичный финал`
- `P80 тёплый сценарий`
- `P95 редкий верх, не основной прогноз`

The line also repeats the base forecast when available, so a card can be read as base forecast plus upside tail instead of two conflicting forecasts.

### Morning Brief Spam Guard, 2026-05-05

Live source: `polymeteo_unified.py::morning_briefing`.

Findings:

- General 07:00 UTC morning summary sends one `build_full_summary()` message.
- The same thread also sent separate 09:00-local city morning cards for every UI city.
- With 13 UI cities this creates multiple Telegram messages across time zones; Europe also clusters around 07:00 UTC with the general summary.
- Legacy `night_runner.py` has its own morning brief path, but it is tagged legacy and is not the current live process.

Change:

- `POLYMETEO_MORNING_SUMMARY_ENABLED=true` keeps the one general morning summary by default.
- `POLYMETEO_MORNING_CITY_BRIEFS_ENABLED=false` disables automatic per-city 09:00 local cards by default.
- `POLYMETEO_MORNING_CITY_BRIEF_ICAOS=EGLC,EHAM` can re-enable only selected city cards when city-level morning checks are wanted.

### Morning Brief One-Card Weather View, 2026-05-05

Change:

- The automatic 07:00 UTC morning briefing now sends `build_morning_briefing_card()` instead of the long trading/system `build_full_summary()`.
- The card is weather-first: current temperature, expected daily max, sky/cloud/sun state, precipitation, thunderstorm/convection risk, and notable wind per UI city.
- It adds a compact "what may change the day" section for rain, low cloud, storm risk, wind, and data gaps.
- It also flags source gaps in one line, especially missing WU/METAR/forecast data, without sending separate city cards.
- The 07:00 UTC sender now has a 15-minute send window and waits for enough live weather data, so a restart exactly at briefing time does not emit an empty `?→?` card.
- Manual access was added through the `🌅 Брифинг` reply/inline button and `/brief`, `/morning`, `/брифинг`, `/утро`.

### Trading Window Schedule Card, 2026-05-05

Goal: show the operator when each city becomes worth watching by user-local time.

Change:

- Added `build_trading_window_schedule_card()` in `polymeteo_unified.py`.
- Manual access: `⏱ Окна` reply/inline button and `/windows`, `/trading_windows`, `/окна`, `/торги`.
- The card is intentionally compact: one line per city, `start active session -> end`, sorted by user-local start time.
- The morning briefing now includes a compact `⏱ Окна` line with current/next active cities.
- For Asia, this makes the operator-visible timing explicit: Tokyo main degree window starts around `05:45` user time; Shanghai around `06:15` user time on the current UTC+3 setup.

## Alert Policy

- Old spammy temperature-step alerts should stay suppressed.
- `THERMAL_BREAKOUT_WATCH` is Level 2 only, rare, and requires:
  - Sniper Window open.
  - Active market.
  - Strike still live.
  - Positive EDGE >= 15%.
  - Clean sources.
  - One alert per city/strike/day.
  - 90-minute city cooldown.
- `BUY_THE_DIP_WATCH` uses source disagreement as manual-review signal, not auto-trade.

## Commands To Keep Handy

```bash
cd /Users/mac/Documents/Погода
./check_health.sh
PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 -m py_compile polymeteo_unified.py telegram_weather_card.py scripts/signal_alerter.py
PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 -m unittest tests.test_telegram_weather_card tests.test_signal_alerter
PYTHONPYCACHEPREFIX=/private/tmp/pycache python3 scripts/audit_live_anchor_integrity.py
python3 scripts/post_mortem.py
```

Restart bot safely:

```bash
pkill -f polymeteo_unified.py
/bin/zsh -lc "nohup python3 -u polymeteo_unified.py > logs/bot_manual.log 2>&1 &"
sleep 1
./check_health.sh
```

## Known System Performance Note

The current long Codex thread heavily loads `Codex.app` and renderer. The live bot itself was not the bottleneck:

- `polymeteo_unified.py`: near `0% CPU`, small memory.
- `Codex.app`/renderer: hundreds of percent CPU during heavy context/tool output.

Recommended workflow: open a fresh Codex thread and reference this file instead of continuing the overloaded thread.

## Do Not Touch Without Explicit Operator Approval

- Do not enable live trading/autobuy.
- Do not retune core forecast math aggressively during live market hours.
- Do not delete historical CSV archives.
- Do not replace Weather Underground as settlement source.
- Do not change Telegram routing or tokens casually.
- Do not start duplicate bot loops.

## Next Suggested Work

- Continue accumulating Open-Meteo forecast-error history per station/date.
- Keep Operator Lessons flowing into `operator_lesson_casebook.md`, then promote only repeated patterns into machine rules.
