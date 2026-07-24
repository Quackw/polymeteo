# Degree Transition Fee V4

Launch time: `2026-07-24T14:13:45Z`.

## Why a new prospective cohort was required

The previous `degree_transition_price_guard_v3` runtime used a linear
`fee_rate=0.01` approximation. Polymarket weather taker fees are
price-dependent:

`shares * fee_rate * price * (1 - price)`

The documented weather base rate is `0.05`. Settlement redemption is not a
taker trade and therefore does not receive an artificial exit fee.

The old cohort had no officially settled closes, so it was preserved as
diagnostic history and a clean prospective cohort was started at the current
book EOF. Historical rows and the old cost model are not copied into V4.

## Runtime

- Host: `68.183.9.4:/opt/weather-hunt/new-chat`
- Prospective state and report:
  `outputs/degree_transition_fee_v4`
- Accounting ledger:
  `outputs/degree_transition_accounting_shadow_v2`
- Stake: normalized paper `$1`
- Fee base rate: `0.05`
- Safety: paper/shadow only; no Telegram, orders, live flags, or risk changes.

## Reporting rules

- `pnl_after_costs` contains only officially settled closes.
- Replacement closes are reported separately as
  `provisional_replacement_pnl_after_costs`.
- The evidence gate requires at least 20 independent officially settled
  city-date cases across at least three days.
- USD 5 remains locked until the evidence gate, positive after-cost PnL,
  positive PnL without the largest winner, exact book evidence, and source
  checks all pass.

## Verification at launch

- Focused local tests: `82/82` before the fee correction.
- Fee/report regression suite: `49/49` after the fee correction.
- Server modules compiled successfully and local/server SHA-256 matched.
- Initial V4 cycle initialized at EOF with `0` entries and `0` closed cases.
- `systemctl --failed` was empty after the initialization correction.

