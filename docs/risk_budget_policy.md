# Risk Budget Policy

Module: `trading/kelly_sizer.py`

## Formula

For a binary contract with price `c` and model win probability `p`:

`full_kelly = (p - c) / (1 - c)`

If `p <= c`, stake is zero.

## Shadow Defaults

- Bankroll for replay: 1000 units.
- Kelly fraction: 0.25.
- Max bankroll fraction per leg: 0.03.
- Minimum stake: 1 unit.

## Why Conservative

Weather buckets have source drift, settlement delays, and city-specific bias. Full Kelly is too aggressive for a system still in shadow calibration.

## Live Boundary

This module only returns suggested sizing for paper/replay. Live sizing must stay disabled until a separate live-trading launch checklist is passed.
