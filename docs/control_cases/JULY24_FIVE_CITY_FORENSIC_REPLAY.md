# July 24 Five-City Forensic Replay

Curated historical control-case note. This is durable evidence, not a generated
`reports/analysis` runtime artifact.

This is a historical, paper-only reconstruction. The winning buckets came from
user-provided Polymarket screenshots and are **not** used as official financial
settlement. Official settlement must still come from the market token outcome.

| City | Visual winner | WU API max | Internal max | Winning ask series | Main finding |
|---|---:|---:|---:|---:|---|
| Qingdao | 30C | 30C | 31C | 29.0c -> 99.9c | Internal/METAR truth was one degree too high for the market source. |
| Shenzhen | 35C | 33C | 34C | 20.0c -> 99.9c | Three truth lanes disagree; this cannot be repaired by heating physics. |
| Kuala Lumpur | 32C | 32C | 32C | 41.0c -> 99.9c | Direction was physically reachable, but light rain/convection logic stayed conservative. |
| Tokyo | 34C | 34C | 34C | 20.0c -> 99.9c | Winning temperature was seen, but 20.1-minute age crossed a hard 20-minute freshness cliff. |
| Chengdu | 39C | 39C | 39C | 35.0c -> 99.9c | At 38C the system had +1C/h, FEW and +0.7C gain, but an hourly observation was called stale at 40 minutes. |

## Repeated errors

1. **Truth provenance was mixed.** A provisional WU/weather bucket was written
   as `final_bucket` and could make the replay label a real winner as a loser.
2. **Freshness ignored station cadence.** The same 20-minute cliff was applied
   to 30-minute Tokyo reports and hourly Chinese reports.
3. **Energy recovery was not represented as a change.** Cloud and radiation
   existed only as current levels, so future rapid clearing could not be
   identified explicitly.

## Implemented shadow corrections

- Provisional weather outcomes remain `latest_observed_bucket`; only an
  official settlement can populate `final_bucket`.
- Freshness grace is derived from observed station cadence with a small
  five-minute allowance. It lowers confidence but does not hard-block a normal
  reporting interval.
- The fifth layer now records 30-minute cloud-cover and shortwave changes and
  recognizes rapid clearing/radiation recovery.

## Before/after

- Tokyo: two `UNCERTAIN` snapshots become zero; the winning 34C observation is
  retained as limited evidence rather than discarded as stale.
- Chengdu: `HEATING_CONTINUES` increases from one to two snapshots; the 38C
  observation remains valid under its hourly cadence and supports the move to
  39C.
- Qingdao and Shenzhen do not improve from physics changes, correctly: their
  blocker is source/settlement identity, not insufficient heating logic.
- Kuala Lumpur remains conservative. The replay does not justify weakening the
  precipitation/convection rule from this single case; collect the new energy
  transition fields prospectively first.

## Safety and interpretation

- No orders, Telegram messages, live flags, or risk limits are touched.
- Screenshot outcomes are lesson labels only, never PnL truth.
- The replay proves a timing correction for Tokyo/Chengdu and a truth-label
  correction for the whole cohort. It does not yet prove a new profitable entry
  rule for Kuala Lumpur, Qingdao, or Shenzhen.
