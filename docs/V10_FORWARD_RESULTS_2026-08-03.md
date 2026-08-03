# V10 forward results — 2026-08-03

## Fresh server evidence

Checked server 68 at 2026-08-03 05:00 UTC.

- v10 positions: 47 total, 28 exchange-resolved, 19 active.
- Complete entry passports: 44; partial: 3.
- Frozen-evidence eligible closes: 25 over one independent market day.
- Selected portfolio: 0 wins, 25 losses, hold PnL after configured entry
  costs `-$26.229150`.
- Evidence gate: 25/20 cases but only 1/3 independent days; not met.
- Capture generations: 220; version mismatches: 0.
- All v10 safety flags remained paper-only with no live, order, Telegram, or
  risk changes.

## Four-way comparison

| Entry role | Settled/executable | Winning tokens | Hold PnL |
|---|---:|---:|---:|
| current NO | 15 | 5 | -$8.891678 |
| current YES | 21 | 6 | -$14.361809 |
| +1 YES | 24 | 7 | -$13.497178 |
| +2 YES | 25 | 3 | -$17.514290 |

No fixed role was profitable. The selected v10 role was worse: it won none of
the 25 complete cases. The settlement mapping is internally consistent: 17 of
25 cases had a winning token among the four frozen alternatives, including the
previously identified anomaly cases.

Examples:

- Karachi: current 30°C YES won; v10 selected +2 / 32°C.
- Milan: +2 / 34°C YES won; v10 selected current 32°C.
- Shenzhen: +1 / 30°C YES won; v10 selected current 29°C.
- Manila: +1 / 30°C YES won; v10 selected current 29°C.
- HKO: current 28°C NO won; v10 selected +1 / 29°C.

The selection formula maximizes calculated expected PnL using a probability
blend that the position passport itself labels
`unfitted_shadow_requires_replay`. Very cheap 0.1-cent asks therefore dominate
the expected-PnL ranking even when the chosen degree is wrong. This is now a
confirmed forward failure mode, not merely a theoretical concern.

## HKO official result

HKO Daily Extract for August 2026 reports:

- 1 August Absolute Daily Max: 28.9°C;
- 2 August Absolute Daily Max: 26.8°C.

The 2 August market therefore resolves to 26°C under
`one_decimal_floor`. The operational HKO source retained 28.9°C during 2
August, while the final source published 26.8°C. This confirms a material
provisional/final source divergence. It does not by itself prove whether the
cause was an HKO provisional revision or a collector defect; the raw source
snapshot/revision chain must be replayed before code is changed.

## New 3 August positions

- HKO current 25°C YES, complete passport, average ask about 0.78%.
- Wellington current 15°C YES, complete passport, average ask 0.1%.

They remain active and do not yet contribute official PnL.

## Runtime status

- The v10 capture, board, and forward-accounting timers on server 68 are
  active and fresh.
- `weather-city-learning-board.service` is failed from an OOM kill.
- The legacy flip observer was consuming about 1.2 GB RAM and 1.1 GB swap
  during the check; server load was elevated. This is separate from v10 but
  threatens complete legacy observation retention.
- Server 174 unified runtime remains alive and its minute runtime reports
  healthy, but the legacy detailed health check remains critical because its
  heartbeat owner and trading snapshot are stale.

## Decision

Do not promote v10 or infer profitability. Preserve all observations. The next
repair should first establish the HKO provisional/final revision chain and
make the legacy flip/city-learning readers memory-bounded. Any degree-formula
change requires an explicit model-change decision; live, Telegram, risk, and
orders remain out of scope.
