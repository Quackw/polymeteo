# Model Context 12-event audit — 2026-08-29

## Verdict

`READ_ONLY / EXPECTED_COLD_START_CONTINUES`

The `12 missing` value is not twelve lost transition cards.  It is the fleet
readiness cross-product of six stations and two market dates, 2026-08-29 and
2026-08-30.  The health builder marks a supported market row
`NEEDS_COVERAGE / NO_PRIOR_CAUSAL_STATION_DAYS` when the station is absent from
the immutable frozen history profile.

The frozen profile was sealed at `2026-08-21T10:09:42Z` from 3,591 labelled
rows, 503 daily profiles and 45 stations.  The six stations below are not among
those 45.  Consequently their three station-history features cannot be
causally reconstructed for the current model version:

- `historical_plateau_context.rate`;
- `historical_reheat_context.rate`;
- `historical_reversal_context.rate`.

This is not missing ensemble output and not a lost atomic/book delivery.  It is
an explicit cold-start limitation of the frozen shadow model.  The strict
FULL/SIMPLIFIED shadow scorer fails closed; any cold-start estimate remains
research-only and cannot select a basket, create an owner or open paper.

## Boundaries

- Frozen model/history boundary:
  `2026-08-21T10:09:42Z`.
- Current research-readiness boundary:
  `POLYMETEO_TOMORROW_RESEARCH_READINESS_V1_20260827T190000Z` at
  `2026-08-27T19:00:00Z`.
- Current stabilization boundary:
  `POLYMETEO_STABILIZATION_FREEZE_V1_20260827T120000Z` at
  `2026-08-27T12:00:00Z`.

All twelve current fleet rows are after all three boundaries.

## Twelve fleet rows

The time column describes natural evidence available as of the fleet report
generated at `2026-08-29T10:25:00Z`.  `Awaiting` means the market-day row is a
preflight readiness check, not a transition that has already happened.

| event | station | natural time / chain | boundary | missing component | root cause | classification |
|---|---|---|---|---|---|---|
| Hong Kong 2026-08-29 | HKO | 31->32 card 02:51Z; 32->33 card 04:06Z; exact tokens/books present | POST | frozen prior-day rates; current HKO rows also lack heating/wind/cloud/precipitation features | HKO was added after the 45-station freeze | EXPECTED_MISSING |
| Hong Kong 2026-08-30 | HKO | Awaiting natural observation/transition | POST | frozen prior-day rates | HKO absent from frozen profiles | EXPECTED_MISSING |
| Istanbul 2026-08-29 | LTFM | 23->24; observation 04:20Z, first seen 04:25Z, request 04:31Z, exact book/card 04:31Z | POST | frozen prior-day rates; first transition also lacks heating acceleration | first causal LTFM data appeared after model freeze | EXPECTED_MISSING |
| Istanbul 2026-08-30 | LTFM | Awaiting natural observation/transition | POST | frozen prior-day rates | LTFM absent from frozen profiles | EXPECTED_MISSING |
| Jinan 2026-08-29 | ZSJN | ten 22->27 requests; atomic validation never became PROVEN, so model stage was not reached | POST | frozen prior-day rates at fleet preflight; current chain stops earlier | new WU route after freeze; separate `atomic_event_source_incomplete` evidence gap | EXPECTED_MISSING for model context |
| Jinan 2026-08-30 | ZSJN | Awaiting natural observation/transition | POST | frozen prior-day rates | ZSJN absent from frozen profiles | EXPECTED_MISSING |
| Moscow 2026-08-29 | UUWW | eight 14->15 through 21->22 transitions; exact books/cards 06:12Z-09:36Z | POST | frozen prior-day rates; 14->15 also lacks heating acceleration | first causal UUWW days appeared after model freeze | EXPECTED_MISSING |
| Moscow 2026-08-30 | UUWW | Awaiting natural observation/transition | POST | frozen prior-day rates | UUWW absent from frozen profiles | EXPECTED_MISSING |
| Panama City 2026-08-29 | MPMG | No 2026-08-29 reached request yet | POST | frozen prior-day rates | older-looking rows were received/backfilled after the freeze and were not causally known at the boundary | EXPECTED_MISSING |
| Panama City 2026-08-30 | MPMG | Awaiting natural observation/transition | POST | frozen prior-day rates | MPMG absent from frozen profiles | EXPECTED_MISSING |
| Zhengzhou 2026-08-29 | ZHCC | No reached request yet | POST | frozen prior-day rates | no causal ZHCC station-day existed in the frozen set | EXPECTED_MISSING |
| Zhengzhou 2026-08-30 | ZHCC | Awaiting natural observation/transition | POST | frozen prior-day rates | ZHCC absent from frozen profiles | EXPECTED_MISSING |

## Natural post-boundary coverage

The denominator below includes unique natural receipts that reached the model
context stage.  Adapter/atomic failures that never reached that stage are kept
separate rather than mislabelled as model-context failures.

- Since model freeze (`2026-08-21T10:09:42Z`):
  `1890 / 2877` full frozen-history context (`65.69%`), `987` cold-start missing.
- Since current research-readiness boundary (`2026-08-27T19:00:00Z`):
  `149 / 169` full frozen-history context (`88.17%`), `20` cold-start missing.
- The 20 current-boundary misses are exactly:
  `UUWW 16`, `MPMG 1`, `HKO 2`, `LTFM 1`.

Therefore the issue continues on new natural events, but as a deterministic
cold-start rejection, not as lost evidence.  There are no
`RECOVERABLE_EVIDENCE` or `TRUE_COVERAGE_GAP` cases in the twelve-row model
context set.

## Causal chain findings

- HKO, LTFM and UUWW proved observation -> request -> atomic -> exact token ->
  exact book -> visible rejected shadow card.
- Strict probabilities were not emitted because the required context was
  incomplete.  This is fail-closed.
- Moscow produced two-output cold-start research estimates on seven later
  transitions.  They remained `economic_eligible=false` and did not become
  ordinary Transition V2 probabilities.
- Basket selection is not performed by this shadow observer.  Exact-next is
  selected upstream from the reached step, then independently proven by the
  atomic book.  The observer is explicitly `bucket_selection_allowed=false`.
- ZSJN is a separate upstream problem: requests exist, but atomic evidence
  remains `atomic_event_source_incomplete`.  That does not explain the fleet's
  twelve model-context rows, but it requires a separate narrow audit.

## Classification totals

- `PRE_BOUNDARY`: 0
- `EXPECTED_MISSING`: 12
- `RECOVERABLE_EVIDENCE`: 0
- `TRUE_COVERAGE_GAP`: 0
- `UNKNOWN`: 0

## Recommended action

Do not backfill or mutate the current frozen profiles.  No immediate runtime
repair is justified for the twelve model-context rows.

If strict scoring is desired for these six stations, the legitimate path is a
separate, versioned model-history refresh after enough forward causal
station-days have accumulated, with a new activation boundary and unchanged
historical receipts.  Independently, audit ZSJN's
`atomic_event_source_incomplete` path.  Fleet health may later split
`EXPECTED_COLD_START` from an actual lost context so that an honest cold start
is not confused with a delivery defect.

## Evidence paths

- `/opt/weather-hunt/state/server68/outputs/transition_source_fleet_health_v1/latest.json`
- `/opt/weather-hunt/new-chat/config/transition_trading_v2_frozen_history_profiles_v1.json`
- `/opt/weather-hunt/new-chat/config/transition_trading_v2_shadow_model_registry_v1.json`
- `/opt/weather-hunt/state/server68/outputs/station_max_jump_atomic_v1/requests.jsonl`
- `/opt/weather-hunt/state/server68/outputs/station_max_jump_atomic_v1/results.jsonl`
- `/opt/weather-hunt/state/server68/outputs/transition_v2_shadow_observer_v1/journal.jsonl`

No runtime, model, boundary, paper, owner, PnL, live, order, risk or Telegram
state was changed by this audit.
