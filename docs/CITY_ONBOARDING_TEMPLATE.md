# Universal City Onboarding Template

This is the standard playbook for preparing any new Polymarket weather city.
The goal is not just to add a city button. The goal is to make every city look
the same to the system: same evidence shape, same source checks, same shadow
journal, same readiness gates, and same decision about whether money can touch
it.

Use this template when adding a city like Busan, Wellington, Hong Kong, or any
new city from the Polymarket high-temperature board.

## Copy-Paste Request For Codex

```text
Подготовь город по универсальному city-onboarding playbook.

City:
- Human city name:
- Country/region:
- Polymarket city slug:
- Polymarket event URL:
- Polymarket series URL/slug if known:
- Local timezone:
- My trading timezone: Europe/Kiev

Suspected settlement source:
- Known source URL:
- Station/source ID:
- Is this airport, urban station, official daily extract, WU web, WU API, or unknown:
- Bucket rule if known: floor Celsius / round Celsius / Fahrenheit converted / unknown

Support/live source candidates:
- Main METAR/airport ICAO:
- Nearby/support stations:
- Official weather service:
- WU location:
- IEM/ASOS networks:

Task:
1. Do not enable real trading or alerts.
2. Add the city as shadow/analyze first.
3. Download settlement history as far back as reasonably available.
4. Download support hourly/daily history.
5. Refresh Polymarket market history.
6. Build source comparison.
7. Build nearby/QM wiring.
8. Build shadow journal.
9. Build readiness passport.
10. Run city trade-base audit and tests.
11. Tell me what is ready, what is missing, and what blocks money trading.
```

## Non-Negotiable Principle

Every city starts as `shadow/research only`.

No city is allowed into money trading because it has a market, a station, or a
few matching closeouts. A city needs all of these:

- Settlement source is identified and reproducible.
- Historical settlement truth is downloaded.
- Market history is joined to settlement truth.
- Live/support sources are wired, but not confused with settlement truth.
- Nearby/QM context exists.
- Forward forecast/live/market snapshots are collected.
- City readiness passport says manual trade review can start.
- `TELEGRAM_ALERT_ICAOS` remains gated until explicit promotion.

## Standard Data Contract

Every city should produce the same classes of artifacts.

### Settlement Truth

Required file:

```text
reports/analysis/{SETTLEMENT_ID}_daily_max_series.csv
```

Required columns:

```text
station,city,local_date,daily_max_c,settlement_bucket,source,source_url,data_status
```

Rules:

- `daily_max_c` is the source truth converted to Celsius.
- `settlement_bucket` must use the exact Polymarket closeout rule.
- The bucket rule must be documented: floor, round, threshold label, or special.
- If the settlement source is urban/official, airport data is support only.

### Support Hourly History

Required files when an airport or METAR support station exists:

```text
reports/analysis/{SUPPORT_ICAO}_hourly_archive.csv
reports/analysis/{SUPPORT_ICAO}_daily_max_series.csv
```

Use this for:

- Quant Memory.
- Intraday weather model features.
- Live/nearby context.
- Not settlement, unless proven to be the actual settlement source.

### Market History

Required files:

```text
reports/analysis/{city_slug}_market_history_refresh.csv
reports/analysis/{city_slug}_market_history_refresh.md
data/weather_city_days.jsonl
data/weather_city_day_research.jsonl
data/{city_slug}/raw/
```

Market history must include:

- Contract date.
- Winning bucket.
- Winning slug.
- Bucket labels.
- Source hints from event/market descriptions.
- Closed/open status.
- Enough raw snapshots to reproduce the parser.

### Source Comparison

Required files:

```text
reports/analysis/{city_slug}_source_audit.md
reports/analysis/{city_slug}_source_comparison.csv
```

Minimum checks:

- Settlement truth vs airport/support daily max.
- Settlement truth vs WU API if WU is present.
- Settlement truth vs WU web if WU-web is suspected.
- Bucket match rate, not just temperature delta.
- Largest divergence cases.
- Decision: settlement safe, support only, or conflict unresolved.

### Shadow Journal

Required files:

```text
data/{city_slug}/{city_slug}_shadow_journal.jsonl
reports/analysis/{city_slug}_shadow_journal.csv
reports/analysis/{city_slug}_shadow_journal.md
```

Required concepts:

- `trade_permission=shadow_only`
- `settlement_source`
- market winning bucket
- settlement max and bucket
- support max and bucket when available
- market-vs-settlement match
- source-vs-source match
- closeout status
- forecast snapshot status
- live snapshot status
- market snapshot status
- manual review status

Forward snapshot fields may be empty at first, but then the city is blocked.

### Readiness Passport

Required file:

```text
reports/analysis/{city_slug}_readiness_passport.md
```

Passport must answer:

- Is config present?
- Is the city in active shadow collection?
- Are alerts gated?
- Settlement history range and row count.
- Support/QM history range and row count.
- Market history range and row count.
- Source comparison bucket match rate.
- Shadow journal status.
- Forward snapshot count.
- Missing artifacts.
- Final readiness status.
- Next action before money trading.

### City Trade-Base Audit

Required files:

```text
reports/analysis/city_trade_base_audit.csv
reports/analysis/city_trade_base_audit.md
```

The city should land in one of these states:

- `SHADOW_BASE_NEEDS_CLOSEOUT_PROOF`
- `SHADOW_BASE_OK_FORWARD_REQUIRED`
- `BLOCKED_SHADOW_FORWARD_COLLECTION`
- `READY_FOR_MANUAL_TRADE_REVIEW`
- `TRADE_ALERT_BASE_OK`

Only the last state can be allowed into trade alerts, and even then only after a
separate explicit promotion task.

## Code Wiring Checklist

For every new city, check these files or their current equivalents:

- `polymeteo_unified.py`
  - Add `STATIONS[{ICAO_OR_SETTLEMENT_ID}]`.
  - Set `polymarket_city`.
  - Set `timezone`.
  - Set `shadow_mode=True`.
  - Add support source fields when needed: `settlement_daily_id`, `support_hourly_icao`, `wu_location`.
  - Add to active shadow collection only when we want local/server collection.
  - Do not add to `TELEGRAM_ALERT_ICAOS` during onboarding.
- `bot_route_maps.py`
  - Add command aliases.
- `core/time_oracle.py`
  - Add timezone mapping.
- `db/nearby_stations.py`
  - Add primary and nearby/support stations.
- `db/stations_db.py`
  - Add source metadata and resolution source.
- `scripts/quant_memory_core.py`
  - Add station profile with daily and hourly paths.
- `scripts/audit_city_trade_bases.py`
  - Teach audit how to classify the city and its closeout journal.
- Tests
  - Bot config characterization.
  - Nearby/station DB.
  - History parser.
  - Market refresh parser.
  - Readiness summary.
  - Trade-base audit classification.

## City-Specific Scripts

Preferred script shape:

```text
scripts/refresh_{city_slug}_history.py
scripts/refresh_{city_slug}_market_history.py
scripts/update_{city_slug}_shadow_journal.py
scripts/build_{city_slug}_readiness.py
scripts/refresh_{city_slug}_shadow_pack.py
```

The `shadow_pack` script should be the local daily collector:

- Refresh recent settlement history.
- Refresh current-month support hourly history.
- Refresh market history.
- Update shadow journal.
- Rebuild readiness passport.
- Rebuild city trade-base audit.
- Never enable alerts.
- Never place trades.
- Never deploy to server.

## Readiness Gates For Money Trading

Use this sequence:

1. `DISCOVERY`
   - Polymarket market exists, but source unknown.
2. `SOURCE_IDENTIFIED`
   - Settlement source found, parser drafted.
3. `HISTORY_BACKFILLED`
   - Settlement truth and support history downloaded.
4. `CLOSEOUT_SEEDED`
   - Settled markets join to settlement truth.
5. `SHADOW_FORWARD_COLLECTION`
   - Daily forward forecast/live/market snapshots are being collected.
6. `MANUAL_TRADE_REVIEW`
   - Enough forward evidence exists. Human reviews source stability and model behavior.
7. `PAPER_OR_MICRO_LIVE`
   - Only with explicit permission and strict risk limits.
8. `TRADE_ALERT_BASE_OK`
   - Alerts can exist. Execution is still separately gated.

Minimum promotion floor:

- Settlement-vs-market closeout sample: at least 30 aligned resolved days.
- Match rate: at least 95 percent, or a documented reason for every mismatch.
- Forward evidence: at least 20 clean forward days, preferably 50.
- Forecast error memory: at least 30 rows.
- Critical audit issues: zero.
- Source conflict: no unresolved settlement/source conflict.

## 24h Trading Coverage Design

The portfolio should be built by local-time windows in `Europe/Kiev`, not by
city popularity.

Goal: always have at least one useful weather market in an active decision
window, without forcing trades when the city is weak.

### Window Buckets

```text
Asia-Pacific window: 04:00-11:00 Kyiv
Europe/Middle East window: 10:00-20:00 Kyiv
Americas window: 18:00-03:00 Kyiv
```

The exact useful window depends on each city's local peak, market liquidity, and
closeout source. A city is useful when there is still enough time before the
local daily high or when the market has a late closeout/confirmation edge.

### Coverage Roles

Every city should have one portfolio role:

- `primary_trade_candidate`
  - Source clean, forward evidence mature, high market liquidity.
- `shadow_candidate`
  - Source mostly solved, still collecting forward evidence.
- `support_only`
  - Useful weather data, but market/source/history is not trade-ready.
- `reject_or_pause`
  - Source too ambiguous, thin market, missing history, or broken parser.

### Time-Zone Portfolio Target

To avoid dead hours, aim for this shape:

```text
Asia-Pacific:
- Tokyo, Seoul, Busan, Hong Kong, Wellington
- Purpose: morning Kyiv activity and early-day heat regimes.

Europe/Middle East:
- London, Paris, Munich, Amsterdam, Warsaw, Madrid, Helsinki, Ankara, Istanbul, Tel Aviv
- Purpose: core daytime/evening Kyiv activity.

Americas:
- New York, Chicago, Austin/Dallas, Los Angeles, Mexico City, Sao Paulo if markets exist and sources are clean
- Purpose: evening/night Kyiv coverage, where the current system has the biggest gap.
```

Do not add a city only to fill time. Add it only if it can be made source-clean.

### Daily Operating Rhythm

```text
04:00-07:00 Kyiv:
- Asia-Pacific pre-peak and early heat checks.
- Update HKO/NZWN/RKPK style shadow journals when local days close.

07:00-11:00 Kyiv:
- Asia live window.
- Watch markets where local peak is approaching or already constrained.

10:00-16:00 Kyiv:
- Europe/Middle East model-vs-live setup.
- Good for first candidates, no rushed trades.

16:00-20:00 Kyiv:
- Europe/Middle East peak and post-peak confirmation.
- This is often the strongest trade decision window.

18:00-03:00 Kyiv:
- Americas window if onboarded.
- Needed to prevent the system from being idle at night.

After local closeout:
- Write closeout truth.
- Compare forecast/live/market snapshots.
- Update error memory and readiness.
```

## What Codex Should Do When Given A New City

When the user gives a new city or market URL, Codex should execute in this
order:

1. Parse the market and identify series/event slug.
2. Find or infer settlement source.
3. Refuse to promote the city directly to trading.
4. Add shadow config and routing.
5. Backfill settlement truth.
6. Backfill support hourly history.
7. Build nearby/QM support.
8. Refresh market history.
9. Join markets to settlement truth.
10. Build source audit.
11. Build shadow journal.
12. Build readiness passport.
13. Run tests and city trade-base audit.
14. Summarize:
    - what exists;
    - what is missing;
    - whether the city is shadow-ready;
    - whether it can ever be a money candidate;
    - exact next step.

## Final Answer Format For A New City

```text
Город: {city} / {station}
Статус: {DISCOVERY | HISTORY_BACKFILLED | SHADOW_BASE_OK_FORWARD_REQUIRED | READY_FOR_MANUAL_TRADE_REVIEW}

Что собрано:
- Settlement history:
- Support/QM history:
- Market history:
- Nearby:
- Source comparison:
- Shadow journal:
- Readiness passport:

Что не хватает:
- ...

Деньги/торговля:
- Alerts:
- Execution:
- Main blocker:

Следующий шаг:
- ...
```

## Server Rule

Local first. Server later.

For every new city:

- Build and test locally.
- Keep alerts off.
- Let shadow collection run locally.
- Commit and push only after local artifacts and tests are stable.
- Deploy to server only after the city is useful for runtime collection.
- Promote to alerts only after a separate trade-permission review.

