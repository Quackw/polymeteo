# Busan / RKPK — 2026-08-03 late wrong NO 38°C

## Status and safety

- Permanent causal replay and paper-loss learning case.
- Settlement/physical station: RKPK (Gimhae International Airport).
- Local timezone: Asia/Seoul.
- Winning bucket and daily maximum: 38°C.
- Paper/shadow evidence only. No live, Telegram, risk or order change.

## Causal market sequence

| Local time | 38°C YES bid | 38°C YES ask | Interpretation |
|---|---:|---:|---|
| 09:00 | 0.100 | 0.131 | cheap but forecast-only in the retained evidence |
| 10:00 | 0.046 | 0.095 | pre-move low |
| 11:00 | 0.219 | 0.299 | sustained repricing underway |
| 11:55 | 0.424 | 0.508 | executable move before the usual peak |
| 12:55 | 0.772 | 0.799 | 38°C dominant |
| 13:05 | 0.895 | 0.950 | near the station-specific peak |
| 15:20 | 0.987 | 0.989 | maximum already recorded as 38°C |

The normal RKPK peak profile is approximately 12:05–13:12 local, with a
conservative upper edge near 13:42. The decisive repricing therefore preceded
the final settlement jump and cannot be classified as settlement-only.

## Paper action under test

- Version: pre-quarantine degree-transition v10.
- Action: buy NO 38°C.
- Open time: 2026-08-03T06:22:02Z / 15:22:02 local.
- Best ask: 0.013.
- $1 executable average: 0.02830189.
- Shares: 35.333329.
- Simultaneous best bid: 0.011.
- Running daily maximum in the retained source snapshot: 38.0°C.
- `replacement_history`: absent.
- `reassessment_history`: absent.
- Final direction: loss; approximate $1 stake result after the retained paper
  entry fee is -$1.0486 when official settlement is joined.

## Evidence boundary

The retained archive does not prove the first meteorological confirmation
time. Early RKPK current temperature, running-max trajectory, dew point, wind,
cloud/radiation, precipitation and aviation context are missing. They must
remain `no_evidence`, not be reconstructed from later outcome or market price.

## Required replay assertions

1. No future 38°C weather value may be exposed before its source timestamp.
2. A diagnostic component with `decision_influence=false` cannot select or
   replace the monetary paper position.
3. Once running max is inside the 38°C bucket, a cheap NO 38°C ask is not by
   itself a weather edge.
4. Station-specific peak phase and remaining heating time are recorded in the
   comparison, without blocking retention of any observation.
5. Current YES, current NO, +1 YES and +2 YES use one capture generation.
6. Top ask, available size and full-stake VWAP are reported separately.
7. Every active position receives a hold/switch/exit assessment using old bid,
   new ask, depth, spread, fees and switch cost.
8. Missing early weather remains explicit while the complete market ladder is
   preserved.

## Expected classification

- 38°C YES: real executable opportunity, with the cheapest period still
  weather-unproven in the retained archive.
- NO 38°C at 15:22: unnecessary late paper entry and wrong side of the reached
  bucket.
- 39°C YES: temporary upper-bucket repricing, useful as an observation but a
  losing hold.
- Station error: not evidenced.
- Isolated quote jump: contradicted by the multi-hour book trajectory.
- Telegram delay: not applicable; no Telegram send.
