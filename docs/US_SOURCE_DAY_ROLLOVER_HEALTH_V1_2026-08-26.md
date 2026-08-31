# US Source-Day Rollover Health V1

## Scope

This is a health-classification repair only. It does not change the weather
source contract, authoritative provider, reached temperature, Transition V2,
paper eligibility or trading state.

Boundary: `US_SOURCE_DAY_ROLLOVER_HEALTH_V1_20260826T042800Z`.

## Frozen defect evidence

Atomic generation `c6cfcb37-4182-4123-a7b5-736e2b83aaf6`, captured at
`2026-08-26T04:06:18Z`, retained these current-day rows:

- KATL: latest observation `2026-08-26T03:52:00Z` (23:52 local, August 25),
  observation age 13.617 minutes;
- KLGA: latest observation `2026-08-26T03:51:00Z` (23:51 local, August 25),
  observation age 14.617 minutes;
- KMIA: latest observation `2026-08-26T03:53:00Z` (23:53 local, August 25),
  observation age 12.617 minutes.

The market and capture local date was August 26. The existing rollover rule
required `observation_age_minutes is None`, so the valid immediately preceding
day observations were classified as current-day contradictions. KATL, KLGA
and KMIA became `BROKEN`; CYYZ, which had no observation and therefore no age,
correctly remained rollover `NO_EVIDENCE`.

## Repair contract

During the first 30 minutes of the station-local day, a source row may be
classified as `source_day_rollover_pending` only when:

1. the event and capture are for the current station-local date;
2. source status is `date_mismatch` or `source_missing`;
3. the retained observation is absent or belongs to exactly the immediately
   preceding station-local date;
4. all existing identity and timestamp checks remain in force.

The row remains `NO_EVIDENCE` and cannot authorize a decision. Observations
two or more local dates old, mismatches after 00:30 and invalid/future clocks
remain `BROKEN`.

## Tests and natural recovery

- Exact KATL midnight reproduction: `NO_EVIDENCE` rollover pending.
- Two-day-old negative control: `BROKEN`.
- Existing current-day mismatch and future-clock tests remain `BROKEN`.
- Focused health/identity suite: `98 passed`.
- Before deployment, natural new-day observations made the live health report
  recover from `BROKEN` to `NEEDS_EVIDENCE`; the next scheduled freshness guard
  completed successfully. No report timestamp or weather row was edited.

## Safety

Model, FULL/SIMPLIFIED, probabilities, thresholds, exact-next, sizing, TP,
owners, paper positions, official accounting, live, orders, risk and Telegram
are unchanged. Trading mutations: `0`.
