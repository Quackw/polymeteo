# Reached-vs-next selector economics replay v1 — 2026-08-16

## Decision

Do **not** launch a new forward strategy from the reached-bucket calibration
alone.  The calibrated probabilities improve forecast scoring, but the causal
economics do not survive winner-concentration and chronological holdout checks.

Cycle 5 and Cycle 6 are unchanged.  Live trading, orders, risk and Telegram
remain disabled.

## Evidence contract

The replay uses the 58 already-frozen and officially resolved station-days from
`reached_vs_next_calibration_shadow_v1`.  Every entry requires the immutable
atomic book from the sample's own `capture_generation_id`, a fully executable
fixed-$1 YES fill, minimum-order compliance and the versioned 5% paper fee.

TP25/50/90 require a strictly later, pre-resolution atomic book and full
visible bid depth for the complete frozen position.  If a TP is not reached,
that alternative policy falls back to the sample's official settlement.  HOLD
and TP policies are alternatives and are never added together.

## Result

All 58 resolved samples had a matching immutable atomic generation.  The
calibrated entry gate produced 27 causal executable entries.

| Policy | Closed / entries | PnL | Largest winner | PnL without largest |
|---|---:|---:|---:|---:|
| Official HOLD | 27 / 27 | -$1.2015 | +$20.4367 | -$21.6382 |
| TP25 or official fallback | 27 / 27 (6 TP) | +$16.2573 | +$20.3916 | -$4.1343 |
| TP50 or official fallback | 27 / 27 (6 TP) | +$16.4869 | +$20.3916 | -$3.9047 |
| TP90 or official fallback | 27 / 27 (5 TP) | +$14.8992 | +$20.3916 | -$5.4924 |

The largest case is Wellington/NZWN on 2026-08-14.  Removing it makes every
policy negative.

## Chronological falsification

The earlier dates 2026-08-13 and 2026-08-14 look positive, but the untouched
later date slice 2026-08-15 and 2026-08-16 is negative for every inspected
minimum-price floor from 0.5c through 15c.

Examples for TP25 with official fallback on the later slice:

| Minimum entry price | Entries | TP hits | PnL | PnL without largest |
|---|---:|---:|---:|---:|
| 0.5c | 10 | 1 | -$8.2842 | -$9.4166 |
| 2.5c | 6 | 1 | -$4.0869 | -$5.2193 |
| 5c | 5 | 1 | -$3.0386 | -$4.1710 |
| 10c | 4 | 1 | -$1.9920 | -$3.1244 |

Choosing a 2.5c or 5c floor from the full sample would be post-hoc fitting: the
same thresholds fail on the later chronological slice.

The existing physical verdicts do not rescue the holdout either.  All ten
holdout entries are in the expected peak window: `COOLING_STARTED` is 0/3 TP25
hits and -$3.1308, `HEATING_CONTINUES` is 0/3 and -$3.1408, and
`HEATING_LIMITED` is 1/4 and -$2.0126.  Therefore selecting a familiar physics
label after seeing the winners would also be post-hoc fitting.

## Interpretation

- **PROVEN:** reached-bucket probability calibration improves Brier/log-loss.
- **PROVEN:** the calibrated reached YES HOLD policy is negative without its
  largest winner.
- **PROVEN:** adding causal TP25/50/90 does not remove winner concentration.
- **CONTRADICTED:** the current evidence does not support launching the proposed
  reached/next selector as a positive-expectation strategy today.
- **UNPROVEN:** a different early-transition feature set could still have an
  edge, but it is not established by this calibration replay.

## Reproduction

Implementation:
`work/replay_reached_vs_next_selector_economics_v1.py`

Focused verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest -q \
  tests/test_replay_reached_vs_next_selector_economics_v1.py \
  tests/test_reached_vs_next_calibration_shadow_v1.py
```

Validated diagnostic artifact (ignored runtime output):
`outputs/research/reached_vs_next_selector_economics_replay_v1_20260816.json`
