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

## Conda Herbie Runtime

On 2026-05-09, the Herbie track also got a conda/mamba runtime:

- conda: `/Users/mac/miniforge3/bin/conda`
- mamba: `/Users/mac/miniforge3/bin/mamba`
- environment: `/Users/mac/miniforge3/envs/herbie`
- Herbie: `2026.3.0`
- xarray: `2026.4.0`
- cfgrib: `0.9.15.1`
- MetPy: `1.7.1`

Use the project runner instead of relying on shell activation:

```bash
scripts/run_polymeteo2_conda_herbie.sh scripts/polymeteo_2_0_herbie_tmax_shadow.py ...
```

The runner sets `HERBIE_CONFIG_PATH` and `MPLCONFIGDIR` under `/private/tmp` so
GRIB decoding and matplotlib caches stay away from the iCloud/Cyrillic project
path.

First conda Herbie/xarray probe:

- model: GFS `pgrb2.0p25`
- city: Ankara `LTAC`
- cycle: `2026-05-09T00:00:00+00:00`
- leads: F0, F6, F12
- result: 3 point-temperature rows and 1 Tmax summary
- Ankara shadow Tmax candidate: `18.2C` around local 15:00

This proves the conda route can download, decode, and extract point
temperatures when network access is allowed. The next conda step is a stability
run over F0-F72 for one city, then a small multi-city/multi-model expansion.

The first conda GFS F0-F72 stability run also passed:

- model: GFS `pgrb2.0p25`
- cycle: `2026-05-09T00:00:00+00:00`
- horizons: F0-F72 every 3 hours
- one-city check: Ankara produced 25 lead rows, 4 local-date Tmax summaries,
  and no metadata failures
- all-city extraction: 14 cities produced 350 lead rows and 56 local-date Tmax
  summaries without increasing the cache size
- cache after the run: about `745 MB`

Outputs:

- `reports/analysis/polymeteo_2_0_herbie_tmax_shadow_conda_fxx72_ltac.md`
- `reports/analysis/polymeteo_2_0_herbie_tmax_shadow_conda_fxx72_allcities.md`
- `reports/analysis/polymeteo_2_0_herbie_bucket_probabilities_conda_gfs_fxx72_allcities.md`
- `reports/analysis/polymeteo_2_0_herbie_probability_scoreboard_conda_gfs_fxx72_allcities.md`

The conda GFS all-city scoreboard is still weak on confirmed proof:

- rows: 56
- confirmed/provisional/pending: 3 / 8 / 45
- confirmed top-bucket hit rate: 0.0
- mean absolute bucket error on confirmed rows: 1.33 buckets

This is useful infrastructure, not a trade signal. The next useful step is to
compare this GFS voice with GEFS members and then score both by city/regime
after more closeout facts arrive.

## GFS vs GEFS6 F0-F72 Compare

On 2026-05-09, the first larger current-model comparison was completed:

- GFS `pgrb2.0p25`, F0-F72 every 3 hours, all 14 cities
- GEFS 6 members (`c00`, `p01`...`p05`), F0-F72 every 3 hours, all 14 cities
- GEFS lead rows: 2,072
- GEFS member Tmax summaries: 336
- GEFS ensemble Tmax summaries: 56
- cache after the run: about `814 MB`

Outputs:

- `reports/analysis/polymeteo_2_0_herbie_tmax_shadow_conda_gefs6_fxx72_allcities.md`
- `reports/analysis/polymeteo_2_0_herbie_bucket_probabilities_conda_gefs6_fxx72_allcities.md`
- `reports/analysis/polymeteo_2_0_herbie_probability_scoreboard_conda_gefs6_fxx72_allcities.md`
- `reports/analysis/polymeteo_2_0_herbie_model_compare_gfs_vs_gefs6_fxx72_allcities.md`

Key finding: the model voices often disagree, so model conflict must become a
shadow caution flag before any Herbie influence is shown in cards.

Current GFS vs GEFS6 compare:

- rows: 56
- confirmed rows: 3
- agree: 11
- soft disagreement: 17
- hard disagreement: 17
- major disagreement: 11
- hard/major disagreements: 28
- confirmed exact rate: GFS 0.667, GEFS6 0.333

This is not enough proof to rank GFS above GEFS. It only means today's small
confirmed slice favored GFS. The more important result is operational: when
GFS and GEFS6 disagree by 2+ buckets, Polymeteo 2.0 should keep the Herbie
voice as `model_conflict_shadow_only` and avoid confidence upgrades.

## Model Voice / Trust / Avoid Layer

On 2026-05-09, the first card-facing Herbie voice layer was added in
shadow-only mode:

- cards can receive `herbie_model_voice`
- the line is rendered as:
  `Модельный голос: GFS 22C / GEFS6 20C — конфликт, уверенность не повышать`
- status can be `ok`, `watch`, or `conflict`
- recommendation can be `confidence_flat` or `confidence_down`
- this does not affect BUY/WAIT/NO, sizing, or execution

Trust table was extended with explicit `trust_level` and `main_issue` fields:

- `trust_level`: high / medium / low
- `main_issue`: over / under / stable / volatile / bucket_unstable /
  too_few_confirmed_facts

Current trust-table snapshot:

- historical city-days reconstructed: 354
- city-days with Herbie: 154
- confirmed Herbie scored: 31
- Istanbul: medium trust, Herbie currently under-forecasts by about 1.6C
- Moscow: low trust, volatile/cold bias, Herbie under-forecasts by about 2.6C
- Tel Aviv: medium trust but still small sample, Herbie under-forecasts by about 0.6C

The strategy replay also got an explicit NO/avoid section. Current snapshot:

- avoid candidates: 154
- settled avoid checks: 154
- saved bad YES: 140
- missed YES winners: 14
- confirmed save rate: about 91%

This supports the current product direction: the first useful trading shape is
probably not aggressive YES buying, but avoiding or buying against dying,
overpriced, physically unlikely buckets.

Backfill progress on 2026-05-09:

- three small historical backfill passes succeeded
- each pass used 2 batches: GEFS6 and GFS for the missing city set
- added 21 covered city-days, from 161 to 182 covered city-date pairs
- each pass added 637 lead rows and 28 ensemble rows
- processed missing rows for 2026-05-05, 2026-05-04, and 2026-05-03
- all changes remain shadow-only

Backfill safety and T-window progress on 2026-05-10:

- historical backfill now tracks coverage by `city + local_date + cycle_hour + model_group`
- this prevents one 00z run from blocking later 06z/12z/18z windows
- network preflight was added for NOAA archive hosts before real Herbie calls
- network failures are recorded as `network_blocked`, not as no-data
- future/too-fresh cycles are skipped with `min_cycle_age_hours`
- successful GFS batches added 2026-05-09 06z and 12z window data
- latest replay: 368 city-days, 168 with Herbie, 34 confirmed scored
- latest trust rows: 16, with emerging T-18/T-12/T-6 detail
- GEFS host had intermittent DNS failure; GFS remained usable

## 2026-05-10 Calibration Progress

Current Polymeteo 2.0 stage: **model memory and calibration**.

The Herbie connection is no longer the main question. The current question is:
when does the model voice deserve weight, and when should it reduce confidence?

Implemented today in shadow-only mode:

- `scripts/polymeteo_2_0_herbie_bias_correction.py`
  - scores raw Herbie vs bias-corrected Herbie on confirmed facts
  - uses leave-one-out rules, so a row never trains on itself
  - exports JSON/CSV/Markdown reports
  - adds a city-level gate: a correction becomes a BMA candidate only if exact,
    +/-1, and MAE all improve together
- `scripts/polymeteo_2_0_bma_lite_weights.py`
  - now reads the bias-correction gate
  - caps Herbie weight to observe-only when the correction gate fails
  - keeps all weights shadow-only
- `scripts/polymeteo_2_0_herbie_t_window_scoreboard.py`
  - preserves multiple model cycles per city-day
  - scores T-30/T-18/T-12/T-6 windows separately
  - gives the real lead-window learning table needed before strategy upgrades

GFS-only backfill also became the practical stable route for daytime work:

- GEFS DNS/metadata can still hang or fail, so large GEFS batches should stay
  overnight-only and small-batch
- GFS-only small batches completed for Moscow/Istanbul/Tel Aviv around
  2026-05-06 to 2026-05-08
- added 116 lead rows and 18 ensemble-summary rows during the daytime pass

Latest T-window scoreboard:

- Herbie cycle rows: 558
- confirmed scored cycle rows: 432 after joining finalized
  `source_closeout_audit` facts
- overall exact / +/-1: 11.8% / 35.6%
- overall bias: -2.08C, meaning the Herbie/GFS/GEFS stack is currently too cold
- best current window by exact rate is T-18, but sample size is still smaller;
  T-6 is still the practical near-entry window to watch
- weakest windows are T-30 and post-peak; both are materially cold and should
  be treated as risk/avoid context, not as a direct YES trigger

Latest city read:

- Amsterdam: 34 confirmed cycle rows, +/-1 58.8%, bias -0.76C
- Madrid: 26 confirmed cycle rows, +/-1 57.7%, bias -1.16C
- Tel Aviv: 37 confirmed cycle rows, +/-1 75.7%, bias -0.76C
- Paris: 26 confirmed cycle rows, +/-1 50.0%, bias -0.02C
- Shanghai, Seoul, Helsinki, Ankara, Moscow remain high-risk because Herbie is
  strongly cold-biased there

Latest BMA-lite conclusion:

- no Herbie weighted voice is allowed yet
- trust is now calculated by `city + window + regime` from the T-window
  scoreboard, not only from compact replay rows
- rows without a bias-correction gate are capped to low/caution weights
- the bias gate now also works at exact `city + window + regime` level, so a
  good city is not blindly trusted in a bad window
- city-level BMA candidates: Munich, Helsinki, London, Warsaw, Ankara,
  Istanbul, Seoul, Moscow, Shanghai
- city-level observe-only: Amsterdam, Madrid, Paris, Tel Aviv, Tokyo
- London is useful overall, but its T-6 boundary rows remain observe-only
- Istanbul is useful in T-6 boundary rows, but T-6 past-peak remains
  observe-only
- Shanghai is useful in T-6 boundary rows, but T-6 past-peak remains
  observe-only
- Tokyo remains observe-only because the correction improves +/-1 sometimes
  but hurts exact bucket accuracy

Latest T-window bias-gate result:

- source: T-window scoreboard with finalized closeout facts
- confirmed rows scored: 432
- raw exact / corrected exact: 12.7% / 20.8%
- raw +/-1 / corrected +/-1: 35.6% / 61.1%
- raw bucket MAE / corrected bucket MAE: 2.41 / 1.40
- raw Tmax MAE / corrected Tmax MAE: 2.38C / 1.41C
- improved / worse / same rows: 268 / 90 / 74

This means the simple bias correction is useful as a shadow calibration layer,
but only behind a gate. It should not be used as a universal temperature shift.
The practical rule is:

- if exact, +/-1, and MAE improve together: allow a small shadow BMA weight
- if one of those gets worse: keep Herbie observe-only
- if sample size is tiny: keep it reference-only even when the small sample
  looks good

This confirms the product direction: Herbie is useful as a model voice and
avoidance filter, but not yet as a direct YES trigger.

Latest strategy replay with raw vs corrected Herbie:

- raw Herbie bucket YES: 19 signals, 7 confirmed, 0 confirmed wins
- corrected Herbie bucket YES: 43 signals, 12 confirmed, 0 confirmed wins
- corrected-switch YES: 38 signals, 10 confirmed, 0 confirmed wins
- NO against raw bucket when correction moved away: 14 signals, 5 confirmed,
  5 confirmed wins
- this replay is cycle-level and still fantasy-PnL only; it is not executable
  sizing

The important interpretation is not the dollar number. The important
interpretation is directional: raw and corrected Herbie are still poor direct
YES triggers, while correction disagreements are useful as a warning that the
raw bucket may be dead or overpriced. This reinforces the near-term trading
path: use Herbie first as an avoid/NO risk filter, then later as a small BMA
weather voice after more confirmed rows.

Latest Herbie risk-filter layer:

- added `polymeteo_2_0_herbie_risk_filter`
- report marks risky market buckets as `avoid_yes`, `NO_candidate_shadow`, or
  `watch_only`
- current report rows: 112
- high / medium / low: 15 / 13 / 84
- action split: 82 avoid-YES, 2 NO-candidate-shadow, 28 watch-only
- the line is now available in cards as `Herbie-риск ...`
- this still does not change BUY/WAIT/NO; it is a trading-risk explanation and
  future strategy input

Latest NO/avoid replay and city radar:

- added `polymeteo_2_0_no_avoid_replay`
- the replay separates `avoid_yes`, `NO_candidate_shadow`, and `watch_only`
- current replay rows: 112
- confirmed unique buckets: 21
- `NO_candidate_shadow`: 2 rows, both still pending closeout confirmation
- `avoid_yes`: 82 rows; among confirmed buckets it saved 13 bad YES ideas and
  missed 0 YES winners in the current sample
- added `polymeteo_2_0_city_trust_radar`
- current radar cities: 14
- default side split: 1 city in `NO/WAIT`, 13 cities in `WAIT`
- current NO focus: Madrid `LEMD`
- current YES-watch list: empty; Herbie is still not a direct YES trigger
- station cards now include a short battle line:
  `Деньги: YES / NO / WAIT`
- this line is display-only and follows the risk/decision context; it does not
  place orders or strengthen live BUY/WAIT/NO

Latest Strategy & Risk closeout layer:

- added `polymeteo_2_0_no_avoid_closeout`
- added `polymeteo_2_0_no_strategy_replay`
- added `polymeteo_2_0_anti_bad_yes_performance`
- added `polymeteo_2_0_herbie_bias_matrix`
- added `polymeteo_2_0_morning_strategy_risk_report`
- current NO/avoid closeout coverage: 78 of 84 unique candidates, about 93%
- current NO outcomes: 2 `NO_win_real`, both from Madrid `LEMD`
- current realistic NO replay with risk=100: 2 closed signals, total PnL
  about +83.46 using snapshot NO prices; liquidity is still marked unknown
- current avoid_yes performance: 45 saved / 10 wrong / 21 neutral, saved rate
  about 59%
- current city radar: Madrid is `search_no`; no city is `search_yes`; 4 cities
  are `herbie_dangerous`; the rest are `wait`
- current Herbie bias matrix: 78 rows; 4 `full`, 23
  `use_with_bias_correction`, 51 `reference_only`
- Madrid pattern: T-12 boundary rows are near OK, but T-30/T-18 tend to
  under-forecast; T-6 sample remains too small
- Istanbul and Moscow pattern: Herbie mostly under-forecasts and should be used
  with correction or only as reference depending on window/regime

Strategic note: the system is not biased toward YES. The goal is to stand
where there is edge. If the money is in NO against an overpriced or physically
dying bucket, the strategy layer should be allowed to study that branch first.

## First Herbie Probe

On 2026-05-08, the first Herbie probe succeeded in shadow mode:

- model: GEFS control member, `atmos.25`
- cycle: `2026-05-08T06:00:00+00:00`
- lead: F6, valid `2026-05-08T12:00:00+00:00`
- field: `TMP:2 m above ground`
- source: AWS GRIB/IDX
- tiny subset size: about 427 KB
- extracted cities: London, Amsterdam, Shanghai

This is not yet a Tmax forecast. It proves that Herbie/xarray/cfgrib can find,
download, decode, and extract a gridded temperature value for our pilot cities.
The next step is to expand lead times/members in shadow mode and convert those
rows into daily Tmax candidates before scoring.

The first control-member lead sweep also succeeded:

- cycle: `2026-05-08T06:00:00+00:00`
- leads: F0 to F36 every 3 hours
- rows: 39 city/lead temperature rows
- cache size: about 5.7 MB
- summary is grouped by **city local date**, not by the whole F0-F36 window

First GEFS control-member Tmax candidates:

- London 2026-05-08: 17.95C at 13:00 local
- Amsterdam 2026-05-08: 18.05C at 14:00 local
- Shanghai 2026-05-08: 18.09C at 14:00 local
- London 2026-05-09: 18.54C at 16:00 local
- Amsterdam 2026-05-09: 21.15C at 14:00 local
- Shanghai 2026-05-09: 20.05C at 14:00 local

These values are still shadow-only and represent one GEFS control member, not a
calibrated probability distribution.

## First GEFS Ensemble Slice

On 2026-05-08, the Herbie Tmax shadow run was expanded from one control member
to a small GEFS ensemble slice:

- members: `c00`, `p01`, `p02`, `p03`, `p04`, `p05`
- cycle: `2026-05-08T06:00:00+00:00`
- leads: F0 to F36 every 3 hours
- rows: 234 city/lead temperature rows
- member Tmax summaries: 42
- ensemble Tmax summaries: 7
- cache size: about 34 MB
- metadata retry protection is enabled for transient network resets

The report now keeps member-level Tmax values separate and then builds a
shadow ensemble summary by city and local date. The rounded bucket votes are
not calibrated probabilities yet; they are a first visibility layer for
ensemble spread.

First 6-member GEFS shadow bucket votes:

- London 2026-05-08: P50 17.75C, range 17.35C to 18.23C, rounded buckets
  17C 33% / 18C 67%
- London 2026-05-09: P50 18.40C, range 16.86C to 19.86C, rounded buckets
  17C 17% / 18C 33% / 19C 33% / 20C 17%
- Amsterdam 2026-05-08: P50 17.66C, range 17.01C to 18.05C, rounded buckets
  17C 33% / 18C 67%
- Amsterdam 2026-05-09: P50 20.56C, range 18.76C to 22.29C, rounded buckets
  19C 17% / 20C 33% / 21C 33% / 22C 17%
- Shanghai 2026-05-08: P50 17.91C, range 17.66C to 18.15C, rounded bucket
  18C 100%
- Shanghai 2026-05-09: P50 19.98C, range 19.60C to 20.44C, rounded bucket
  20C 100%

Next step: convert these member votes into calibrated bucket probabilities by
adding historical model-error spread and scoring them against WU/METAR closeout
before showing them in live cards.

## Herbie Bucket Probability Bridge

The next shadow layer is now implemented:

- input: latest Herbie/GEFS Tmax ensemble report
- calibration: historical forecast-error memory by station/month
- output: calibrated exact-bucket probability surfaces
- mode: shadow-only, no live BUY/WAIT/NO influence

Output files:

- `reports/analysis/polymeteo_2_0_herbie_bucket_probabilities_latest.md`
- `reports/analysis/polymeteo_2_0_herbie_bucket_probabilities_latest.json`
- `reports/analysis/polymeteo_2_0_herbie_bucket_probabilities_latest.csv`
- `data/polymeteo2_herbie_bucket_probabilities.jsonl`

First bridge output from the 6-member GEFS slice:

- London 2026-05-08: best calibrated bucket 18C, about 26%
- London 2026-05-09: best calibrated bucket 19C, about 25%
- Amsterdam 2026-05-08: best calibrated bucket 18C, about 25%
- Amsterdam 2026-05-09: best calibrated bucket 21C, about 23%
- Shanghai 2026-05-08: best calibrated bucket 19C, about 25%
- Shanghai 2026-05-09: best calibrated bucket 21C, about 25%

Important caveat: this is not pure Herbie/GEFS calibration yet. The historical
error memory currently comes from the existing forecast-error archives, so this
is a bridge for study and scoring. It must be scored before it can become a live
decision feature.

## Herbie Probability Scoreboard

A separate scoreboard now compares the Herbie probability surfaces with
available WU/METAR truth:

- `reports/analysis/polymeteo_2_0_herbie_probability_scoreboard.md`
- `reports/analysis/polymeteo_2_0_herbie_probability_scoreboard.json`
- `reports/analysis/polymeteo_2_0_herbie_probability_scoreboard.csv`
- `data/polymeteo2_herbie_probability_scoreboard.jsonl`

The scoreboard only counts `confirmed` rows as real score. Pending/provisional
rows are shown as monitoring hints and must not be treated as model quality.
The first run had no confirmed rows yet because the 2026-05-08 markets were
still open/provisional in the current snapshot.

## Herbie Closeout Hook

The Herbie probability scoreboard is now attached to the nightly closeout
maintenance path in `night_runner.py`.

Closeout order:

1. rebuild calibrated Herbie bucket probability surfaces
2. score them against the latest WU/METAR snapshot
3. write markdown/json/csv latest scoreboard reports
4. append row-level scoring records to the scoreboard jsonl history

This block is fail-open and shadow-only. If Herbie scoring fails, the night
runner logs the problem and continues with the rest of the maintenance sequence.
It does not affect live BUY/WAIT/NO decisions.

Manual verification on 2026-05-08:

- probability surfaces: 7
- scoreboard rows: 7
- confirmed rows: 0
- confirmed hit rate: n/a until closeout facts arrive

## Next Herbie Pilot Expansion

The default Herbie shadow pilot has been expanded from 3 to 7 cities:

- London `EGLC`
- Amsterdam `EHAM`
- Shanghai `ZSPD`
- Tokyo `RJTT`
- Seoul `RKSI`
- Istanbul `LTFM`
- Warsaw `EPWA`

This does not increase the number of downloaded GRIB files for the same model
cycle/member/lead set. It only extracts more city grid points from each file.
The expansion remains shadow-only and must be monitored for runtime, cache size,
metadata failures, and closeout score quality before adding the remaining live
city list.
