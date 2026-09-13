# Current NO: source authority and latency repair v5

Date: 2026-09-10 UTC  
Runtime: server68, `/opt/weather-hunt/new-chat`

## Result

The isolated current-bucket NO paper wallet now retains two pieces of evidence
for every evaluated candidate that reaches the model/price evaluation stage:

1. the exact settlement-source authority for the event;
2. the observation, receipt, book and decision clocks.

US Fahrenheit markets require an exact event contract with `NOAA_WRH`, native
unit `F`, matching event slug and contract hash. Operational METAR and MADIS
OMO temperatures are not promoted to settlement values by C/F conversion.

Money simulation remains blocked when final-bucket calibration or local-time
conditioning is not validated. Existing positions, historical PnL, live order
permissions, risk settings and Telegram were not changed.

## Installed files

- `core/atomic_probability_passport.py`: publishes the immutable event-level
  settlement-source authority record.
- `core/current_no_paper_v1.py`: enforces native US source authority and keeps
  source/latency diagnostics on rejected candidates.
- `work/run_current_no_paper_v1.py`: reads the fresh exact-station OMO report
  as measurement-only evidence and records code migrations.
- `deploy/systemd/weather-current-no-paper-v1.service`: read-only access to the
  OMO report, with the existing CPU and memory limits preserved.

## Production proof

- Policy revision: `current_no_admission_repair_v5`.
- Code identity:
  `1c304c68137307671978b7002185c73b84e6894c410b9c57fa2f7784a173f9ef`.
- Atomic snapshot at `2026-09-10T07:46:27Z` contained 15 US event rows with
  exact `NOAA_WRH` / native `F` authority.
- Current-NO report at `2026-09-10T07:46:42Z` retained authority and latency
  evidence for Austin, Houston, Chicago and Seattle candidates.
- Four subsequent automatic minute runs (07:47–07:50 UTC) completed
  successfully with the same code identity and `OMO=PROVEN`.
- Each run used about one CPU-second. The service remained an inactive
  one-shot between timer executions.
- `actual_orders_sent=false`; `main_portfolio_influence=false`.
- Historical paper PnL remained `-$1.01025` with seven closed positions.

## Observed delivery latency

In the verified sample, the ordinary temperature path had a 1,440-second
observation-to-receipt delay for the four evaluated US stations. OMO delivered
the 07:35 UTC observation at 07:43:45 UTC: 525 seconds after observation and
15 minutes newer than the ordinary observation available to the candidate.

The OMO timer runs every minute, but the measured upstream publication delay
was about 8 minutes 45 seconds. More polling cannot remove that provider-side
delay. OMO remains measurement-only until its value for final-maximum
prediction is validated on future station-days.

## Validation status

Installation, code identity, timer operation, event-level source authority and
diagnostic delivery are proven. Trading quality is still forward-pending. The
next evidence target is a station-day cohort comparing YES and NO decisions at
the same timestamps, with available depth, fees, final NOAA/WU outcome and
source arrival clocks.

## Current YES versus NO evidence

The operator paper portfolio snapshot at `2026-09-10T07:47:41Z` is an
experimental, non-promotable comparison rather than a clean randomized test.
Within that snapshot, however, the payoff asymmetry is clear:

| Side | Officially closed | Winners | Losers | Realized paper PnL |
|---|---:|---:|---:|---:|
| YES | 389 | 58 | 331 | +$21.60185 |
| NO | 104 | 79 | 25 | -$4.89932 |

The NO side won often but lost money because a smaller number of failures
overwhelmed many small wins. The YES side won less often but its cheap-entry
payoff was convex. This supports using calibrated YES as the primary research
lane and restricting NO to late, source-authorized exclusion cases. It does
not by itself prove future profitability because cohorts, strategies and dates
are mixed in the experimental portfolio.

Backup and canary receipt:
`/opt/weather-hunt/state/server68/outputs/current_no_source_authority_repair_20260910/20260910T074630Z`

## Strategy hierarchy amendment v6

The decision was made executable in
`config/yes_no_strategy_policy_v1.json`. Calibrated current/next-bucket YES is
the primary lane. Post-peak upper-bucket NO is the secondary lane and remains
shadow-only until calibrated. Current-bucket NO is diagnostic-only and cannot
create new paper entries; its existing positions remain closeout-only.
