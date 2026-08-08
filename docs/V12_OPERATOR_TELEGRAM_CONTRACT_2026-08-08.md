# v12 Operator Telegram Contract — 2026-08-08

## What Telegram is for

Telegram is an operator display for paper/shadow evidence. It is not an order
route and never grants a strategy permission to trade.

Only these messages are allowed:

1. broken services, source failures, and integrity contradictions;
2. a new v12 paper/shadow observation, always labelled **НЕ СДЕЛКА**;
3. opening, changing, replacing, exiting, or closing a paper position;
4. a newly published official station/date result;
5. one short daily health and paper-PnL digest.

The publisher sends at most one aggregated message per cycle. Existing rows are
seeded into state before activation, so enabling it cannot release a backlog.
Identical state is not resent.

## v12 operator chain

1. The exact market settlement station and local date are frozen.
2. Weather is captured with observation time, receipt time, running station-day
   maximum, source status, and station/date alignment.
3. One atomic generation contains current YES, current NO, +1 YES, and +2 YES.
4. v12 first chooses the degree from a normalized weather probability surface.
5. A row remains an observation unless its decision evidence and executable
   receipt are `PROVEN`. A Telegram card never changes this status.
6. One paper monetary position per station/date can be frozen. Every alternative
   remains in the journal.
7. Replacement compares the real exit bid of the incumbent with the real ask of
   the candidate, including depth, spread, fee, quote freshness, and switching
   cost. Missing bid is retained as `NO_EVIDENCE`, never invented.
8. Exit evidence is tracked independently for quick exit, partial exit, stake
   recovery, hold, and replacement. Telegram reports evidence but does not act.
9. The official station/date maximum and exchange settlement close the paper
   position and feed the master ledger.

## Current evidence limit

The latest forward v12 score is not proof of profit. At activation it had 35
officially scored cases over two local dates, 14 wins and 21 losses, total PnL
`+$19.62`, but PnL excluding the best case was `-$12.67`. The result is therefore
single-case dominated and `profit_proven=false`.

## Next decision gate

- Keep collecting without changing the frozen formula.
- Reach at least 20 official closures across at least three independent dates.
- Require positive PnL after costs and positive PnL excluding the largest win.
- Compare against current YES, current NO, +1, +2, and the market favourite on
  the same station/date sample.
- Review early entries, missing exit bids, source conflicts, and replacements.
- Only after those checks may a new paper version be discussed. Live trading,
  orders, and risk remain outside this notifier.
