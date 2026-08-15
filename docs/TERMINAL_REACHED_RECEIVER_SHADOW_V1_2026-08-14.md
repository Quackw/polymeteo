# Terminal reached receiver shadow v1

This is a new forward-only paper/shadow cohort created after the Cycle 4
adjacent-bucket diagnosis. It does not change or replay Cycle 4.

The observer reads only generation-bound `REACHED_BUCKET_RECEIVER` evidence.
It freezes at most one exact reached-bucket entry per station/day when:

- the station/date/event and settlement authority are exact and GREEN;
- the expected peak window has started;
- `HEATING_CONTINUES` is not present;
- the fixed $1 taker book is causal, fully filled, meets the exchange minimum,
  includes fees, and retains positive expected official-hold edge.

The paired next-or-hotter observation is retained as
`SUPPRESSED_UPPER_DIAGNOSTIC`. It receives no core entry and cannot affect the
existing laboratory. Every frozen position waits for an aligned, finalized
official settlement. Reports keep official PnL, capital, pending positions,
largest winner, and PnL without the largest winner separate from all TP and
mark-to-market ledgers.

Initialization creates a sealed activation boundary and excludes every prior
observation. Review requires at least 20 independent official closes. Even then
the observer permits review only; it cannot promote a model or enable live,
orders, risk, or Telegram.
