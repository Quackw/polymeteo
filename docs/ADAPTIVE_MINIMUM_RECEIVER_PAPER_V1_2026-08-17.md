# Adaptive minimum receiver paper v1

## Outcome

The existing `ADAPTIVE_MINIMUM_RECEIVER` observer is now connected to a new,
independent forward-only paper portfolio.  The old fixed `$1` cohorts and
their results are not rewritten.

Entry sizing is deterministic:

- keep the base `$1` fill when it already meets the exchange minimum;
- otherwise buy exactly the exchange minimum share count from visible asks;
- include the existing taker-fee approximation;
- reject incomplete depth, total cost above `$5.25`, non-positive after-cost
  edge, dirty settlement authority, identity/generation mismatch, or a
  pre-activation observation.

The `$5.25` ceiling is not a fitted profit threshold.  Five YES shares can
cost at most `$5` before the fee approximation, so it is a safety bound around
the exchange minimum rather than permission to scale a paper position.

## Independent accounting

The cohort has its own activation boundary and state.  Official settlement,
realized paper TP25/50/90, and open executable marks remain separate.  Its
station/date/token risk is registered in the canonical economic-dedup report,
so overlapping strategies cannot be added together.

## No-entry forensic context

Fresh server68 history for August 15-17 contained 15 unique station-days where
the fixed `$1` control failed the five-share minimum while the exact-minimum
receipt was independently PROVEN.  This proves that the blocker was not merely
theoretical.  It does not prove that the new cohort is profitable; only future
post-activation paper entries and official closes can do that.

Current Cycle 6 diagnostics also show that order minimum is not the dominant
global blocker.  The repeated blockers are weather/timing confirmation and
frozen price lanes.  Those gates are not loosened by this repair.

## Safety

Paper/shadow only.  Live, orders, risk, Telegram, credentials, and monetary
permission remain disabled.  The systemd service has no network and uses a
bounded CPU/memory envelope.
