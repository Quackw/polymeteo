# Weather Reprice Selector v2

## Why this cohort exists

The first completed laboratory date produced 78 unique exact-token official
outcomes and only 5 wins.  Mean frozen weather probability was 17.7%, while
the observed unique-token hit rate was 6.4%.  Paper HOLD was positive only
because one Tokyo longshot contributed about $141.8; without that case the
unique-token cohort was negative.

The v1 laboratory remains frozen as the comparison source.  v2 does not edit
its positions, exits, PnL or signal formulas.  It prospectively chooses a
small, deduplicated subset of new v1 entry groups.

## Causal calibration

For candidate local date D, calibration may use only exact-token
`HOLD_OFFICIAL` rows whose:

- market local date is strictly before D;
- official settlement was already PROVEN before candidate `entry_at_utc`;
- station/date/token identity is unique.

Probability bins and signal-family reliability are both required to have at
least 8 prior samples.  CORE uses the smaller one-sided Wilson lower bound of
the bin and family.  TAIL_FLIP uses the smaller Jeffreys posterior mean.  Raw
model probability is never treated as empirical truth.

## CORE and TAIL_FLIP

- CORE requires positive expected settlement PnL after frozen entry costs
  under the conservative probability lower bound.
- `EARLY_RUN_MATCHED`, `HEATING_MOMENTUM` and `STATION_JUMP_LAG` are
  quarantined from CORE after the first official cycle.
- TAIL_FLIP is a separate paper cohort for cheap possible reversals.  Ask is
  capped at 2 cents, raw probability must be at least 15%, posterior expected
  PnL must remain positive after entry costs, and only explicitly listed
  families are eligible.
- The same station/date/token can be selected only once even when several v1
  signal families discover it.

Every selected entry retains the five frozen v1 exit-policy position IDs.
Their later status is observed without changing v1.  The five policies remain
non-additive comparison ledgers.

## Safety and activation

Initialization seeds every existing v1 entry group as processed and sets an
activation boundary.  There is no backfill.  The contour is paper/shadow only,
has `decision_influence=false`, cannot access credentials or the network, and
does not send Telegram, change live/risk or place orders.
