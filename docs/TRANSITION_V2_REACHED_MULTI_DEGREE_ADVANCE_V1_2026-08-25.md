# Transition V2 reached multi-degree advance v1

## Result

The observation chain now carries an explicit native-unit reached-advance
contract. If one valid observation advances a station maximum from `X` to
`X+N`, the single causal reached state is `X+N` and the only P(next) target is
`X+N+1`. No intermediate reached events are created.

Boundary:
`TRANSITION_V2_REACHED_MULTI_DEGREE_ADVANCE_V1_20260825T100114Z` at
`2026-08-25T10:01:14Z`.

## Root cause

The main request and dataset adapter already carried `new_max_native`, so the
archive did not show a loop that synthesized intermediate reached events.
The weak link was an implicit semantic assumption: downstream accepted the
role name `higher_step_1_yes` without independently proving that its native
market degree equalled the newly observed reached value plus one. Celsius
normalized bounds also could not by themselves prove Fahrenheit adjacency.

## Repair

- Added an auditable `transition_reached_advance_v1` diagnostic with previous
  reached, new reached, delta, native unit, observation clock, source,
  generation, skipped levels and exact-next target.
- WU and NOAA source bridges emit one direct request for a multi-degree
  observation and never emit intermediate requests.
- Atomic evidence carries the same diagnostic and the exact generation.
- Dataset freezes `bucket_native_value`; the adapter rejects a stale, far or
  absent target with `TRANSITION_EXACT_NEXT_MARKET_MISSING`.
- Native Fahrenheit values are compared in Fahrenheit before Celsius model
  bounds can be considered.
- Existing one-owner-per-station-day and exact-token lifecycle are unchanged.

## Archive audit

Read-only Server68 audit of `6,137` unique atomic request IDs found `346`
multi-degree advances:

- `+2`: `333`;
- `+3`: `12`;
- `+4 or more`: `1`;
- Celsius: `220`; Fahrenheit: `126`;
- peak timing: `192` before the expected window, `135` in the expected peak
  window, `3` after it, `16` without timing evidence.

All `346` correct targets differ from the stale `previous + 1` target. But
none of the current `40` paper positions originates from a multi-degree
request with a wrong target. Intersection with the existing `13` adjacency
proof exclusions is `0`; no new exclusion was applied. Profit or missed
opportunity remains `NEEDS_EVIDENCE` because request identity alone does not
prove an executable price or final result.

## Verification

- Targeted local suite: `94 passed` after manifest closure; the complete
  functional target set was `83 passed` before manifest checks.
- Full local suite: `6,153 passed`, `29 skipped`, `180` subtests, failures `0`.
- Server68 synthetic canary: `+2`, `+3`, stale-target rejection and native °F
  all `PROVEN`; economic mutations `0`.
- Runtime identity: `242/242 PROVEN`.
- Topology: `121/121` canonical entrypoints, shared write targets `0`.
  Overall topology remains `NO_EVIDENCE` only because the pre-existing
  `weather-hunt-healthcheck.service` alarm is still failed.
- Backup:
  `/opt/weather-hunt/backups/transition-v2-reached-multi-degree-advance-v1-20260825T100026Z`.
- Server archive report:
  `/opt/weather-hunt/state/server68/outputs/transition_v2_reached_multi_degree_advance_v1/archive_audit.json`.

Paper owners and positions stayed exactly `40/40`; their dictionaries were
byte-for-byte logically equal before and after deployment. One normal bridge
receipt was appended with `STATION_DAY_OWNER_ALREADY_EXISTS`, economic action
`NONE`. Existing positions, TP, marks, settlement and PnL were not changed.

## Forward acceptance

Natural post-boundary multi-degree cases: `1/2`.

The first independent case is `LLBG | 2026-08-25 | 31→33°C`:

- reached event/request:
  `b16c27e45642a46233fc41371a2c9b77c69bc5d8a4b6f64173ba1faac3392b7d`;
- one direct reached state at `33°C`; skipped level `32°C` was diagnostic only;
- exact-next target `YES 34°C`, token
  `75628100688842353889409503887558418208888220592651679548549534940439741539237`;
- capture generation `8068ff12-0c5f-4fe9-b0b3-631ca68f7aa0` and causal book
  hash `4c82ac8f52b10c55ddc85fdc7dbd0ded4430eada` remained identical through
  the Transition V2 evaluation;
- source event to atomic capture start: `142.709347s`; source event to edge
  record: approximately `169s`, below the `300s` limit;
- causal book `3¢ bid / 7¢ ask`; six shares were executable at `7¢`;
- FULL calibrated P(next) `0.3831005449`; SIMPLIFIED `0.3922334710`;
- canary card `PROVEN`, edge observation `ACCEPTED`, economic action `NONE`.

Historical cases and the synthetic canary do not count. Acceptance remains
open until one more independent natural station-day proves the exact
station/date/generation/token chain.

## Safety and verdict

FULL/SIMPLIFIED formulas, thresholds, sizing, TP, owner policy and active
positions were not changed. Server174 was not touched. Live trading, orders,
production risk and Telegram remain off.

Verdict: `PARTIAL — IMPLEMENTED_AND_DEPLOYED_FORWARD_1_OF_2`.
