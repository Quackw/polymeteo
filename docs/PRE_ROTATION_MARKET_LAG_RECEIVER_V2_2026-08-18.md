# Pre-rotation market-lag receiver v2

## Purpose

V2 is an independent forward-only paper/shadow cohort. It keeps the v1 weather
premise — exactly the settlement-authorized reached bucket — but requires a
two-sided causal market move before entry. V1 remains responsible only for
closeout of its existing positions.

## Frozen entry delta from v1

- the previous market leader must still lead and its executable bid must fall
  by at least 1 cent between aligned causal books;
- the target executable bid must improve by at least 0.1 cent;
- the target ask may not increase by more than 1 cent or 25% from the prior
  causal book;
- clean settlement authority, aligned generation, continuing heat, $10 VWAP,
  depth, minimum order and the existing 1–20 cent price lane remain required.

These gates are conjunctive. They are not a claim that the thresholds are
profitable; they define the new forward experiment and prevent the exact late
entry failure observed in the 17 August United States cases.

## Development evidence

- New York 76F: the early station-jump line entered near 1.6 cents and proved
  TP25, while lag v1 entered the same economic target near 12.4 cents and lost
  officially. At the lag entry the old leader bid increased from 48 to 51
  cents, so v2 rejects the row as `old_leader_not_weakening_enough`.
- Dallas: the old leader bid increased from 65 to 67 cents; v2 rejects it for
  the same reason.
- Seattle: the old leader bid increased from 36 to 37 cents; v2 rejects it for
  the same reason.

These cases are development evidence only. They cannot count toward v2 profit,
which starts at the server activation boundary and requires new independent
official closes.

## Accounting and safety

V2 is a separate optional source in the lifecycle and economic-dedup reports.
It is explicitly non-additive with v1, station-jump, Cycle 6 transition and
Cycle 6 rotation. Official settlement, realized paper TP and open mark remain
separate. Live trading, orders, risk, Telegram and decision influence remain
disabled.

## Local proof before deployment

- focused integration: 48 passed;
- full suite: 5973 passed, 29 skipped, 180 subtests passed, 0 failed;
- exact negative-path tests cover strengthening old leader, absent target bid
  uptake and late target repricing;
- v1 systemd execution is asserted `--closeout-only`.

Runtime activation and fresh forward receipts are intentionally not claimed by
this document until the server canary completes.
