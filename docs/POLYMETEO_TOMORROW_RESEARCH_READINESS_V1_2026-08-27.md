# Polymeteo Tomorrow Research Readiness V1 — 2026-08-27

## Outcome

This repair keeps the frozen Transition V2 strategy unchanged and makes its
research readiness explicit for every current market-day.

New forward boundary:

`POLYMETEO_TOMORROW_RESEARCH_READINESS_V1_20260827T190000Z`

Only natural events after `2026-08-27T19:00:00Z` count toward new proof. Older
cards, positions and PnL are not replayed or rewritten.

## What was actually wrong

1. Event-source delivery had already been repaired before this boundary. The
   fresh Server68 trace was `51 atomic -> 51 requests -> 51 cards`, with zero
   delivery gaps.
2. Four Celsius/NOAA stations in the current fleet have no frozen prior
   station history: `UUWW`, `LTFM`, `MPMG`, and `ZHCC`. Their strict FULL and
   SIMPLIFIED cards correctly fail closed because exactly three historical
   rates are absent. This explains the Moscow `14->15`, `15->16`, `16->17`
   no-score sequence; it is not a lost atomic event or a missing order book.
3. Fleet health proved source identity and route coverage but did not expose
   model-context readiness. A green source route could therefore be mistaken
   for a fully scoreable model route.
4. Canary reports did not summarize causal observation-to-book and
   observation-to-decision latency against the five-minute research target.
5. Several transitive scoring dependencies were used by runtime but were not
   all present in both canonical hash manifests.

## Repair

- Fleet health now joins supported source routes with the frozen historical
  profile registry and reports `model_context_supported` and
  `model_context_missing` per market.
- Canary cards record source observation, first-seen, request, book and
  decision clocks plus the five-minute SLA result.
- A separate cold-start **research-only** output is emitted only when the
  three historical rates are the sole missing inputs. It uses each frozen
  model's frozen training means, which contribute zero after standardization.
- The strict receipt remains `REJECTED`, strict `P(next)` and value remain
  `NO_EVIDENCE`, and the cold-start output has no decision, economic, paper,
  owner, order, risk or live permission.
- The complete observer/history/feature-vector/registry/scoring/canary/health
  dependency chain is now part of Git and runtime hash closure.

## Current fleet interpretation

- `37` Celsius NOAA/WRH markets per day have the supported transition route.
- `33/37` have frozen prior-station history and can reach strict scoring when
  their causal evidence is complete.
- `4/37` are visible as strict context gaps and simultaneously produce a
  clearly separated research-only cold-start estimate.
- `11` US Fahrenheit range markets per day remain explicit unsupported scope;
  they are not silently treated as Celsius exact-next markets.
- WU and HKO remain separate observation/shadow sources and do not overwrite
  authoritative reached.

## Safety contract

- Transition V2 formula, model weights, calibration, thresholds, exact-next,
  sizing, fees, TP, owners and lifecycle are unchanged.
- No historical case is promoted across the new boundary.
- No historical PnL or paper state is rewritten.
- Live trading, real orders, production risk and Telegram influence remain
  disabled.
- Additional internet weather sources are not added at this boundary. The
  existing AviationWeather/NOAA-WRH authoritative path plus WU and Synoptic
  shadows already provide enough independent observation; the immediate need
  is exact identity and evidence collection, not source proliferation.

## Evidence target

The frozen conclusion rule remains:

- `3` minimum and preferably `5` fully strict completed trades;
- `30` independent post-boundary station-days;
- zero delivery gaps.

Until then the correct status is `ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE`.

## Installation proof

- Local full suite after the final boundary-isolation repair:
  `6337 passed, 29 skipped, 182 subtests passed`.
- Server68 runtime identity: `451/451 PROVEN`.
- Runtime topology: `131/131` canonical entrypoints, `121/121` active units
  PROVEN, shared writers `0`, failed-last-run units `0`.
- The first pre-boundary canary correctly reports `0` current cards,
  `0` proven cards, `0` delivery gaps and `WAITING_NATURAL_EVENT`; old cards
  remain in the immutable journal but are excluded from the new proof.
- Fleet health checks two dates and reports `66` model-context-ready plus `8`
  missing-context market-days, exactly two copies of the four stations listed
  above. Source identity is `102/102`; route delivery gaps are `0`.
- All four paper-state hashes are byte-identical before and after install.
- The three affected observer/health timers are active; failed units are `0`.
- Narrow backup:
  `/opt/weather-hunt/backups/tomorrow-research-readiness-v1-20260827T182600Z`.
