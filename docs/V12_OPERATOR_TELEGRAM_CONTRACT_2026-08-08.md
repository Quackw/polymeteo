# v12 Operator Telegram Contract — 2026-08-08

## What Telegram is for

Telegram is an operator display for paper/shadow evidence. It is not an order
route and never grants a strategy permission to trade.

Only these messages are allowed:

1. a newly observed critical service, source, or integrity contradiction;
2. a rare v12 paper/shadow candidate that passes every operator gate below;
3. a newly published official station/date result;
4. a material change in the top-level evidence status.

Routine v12 observations, one-sided or stale books, non-executable candidates,
position mark churn, and unchanged daily health/PnL are not delivered. They stay
in the evidence journals. There is no unconditional daily message.

The publisher sends at most one aggregated message per cycle. Existing rows are
seeded into state before activation, so enabling it cannot release a backlog.
Identical state is not resent.

## Telegram candidate gate

The card status is one of `ПРОШЁЛ`, `НАБЛЮДЕНИЕ`, or `ОТКЛОНЁН`. Only
`ПРОШЁЛ` can be sent. Every fresh case is recorded in the local evaluation
journal, including suppression reasons.

A candidate passes only when all of the following are true:

- it is no more than six minutes old and its book was no more than five
  minutes old at the frozen selection;
- the decision-evidence SHA is exact, all observations are retained, and the
  weather, timing passport, and all four required roles are present in one
  capture generation;
- source and monetary integrity are `PROVEN`, the source age is inside its own
  declared maximum, and timing is causal;
- the current promotion gate is `replay_ready` with no reasons;
- the selected role has a fresh, fully executable two-sided book, complete
  $1 entry depth and complete immediate exit depth;
- bid, ask, bid/ask depth, spread, shares, entry fee, and exit fee are known;
- weather probability exceeds the fee-adjusted break-even probability;
- the current formula's expected paper PnL after entry costs is positive and
  matches the frozen selection;
- a second conservative presentation reserve also remains positive after the
  measured exit fee, spread cost, one observed round-trip switching reserve,
  and a mandatory margin equal to the larger measured fee or spread cost;
- the maximum possible win also covers that entire reserve;
- runtime topology and code identity are `PROVEN`, with no global `BROKEN`
  paper-integrity check.

This is not a new trading formula. It is a stricter presentation gate deciding
whether a frozen paper observation is useful enough for the operator channel.
It cannot create a position or change the underlying selection.

The previous broad notifier routed ordinary `single_monetary_shadow_selection`
rows directly to Telegram. That is why a 99.9-cent paper observation could look
like a candidate. It was not a real trade; it was a routing/presentation error.
Under this contract 99.9 cents is not rejected by an arbitrary price ceiling.
It is rejected because its bounded maximum profit does not cover the measured
fees, spread, switching reserve, and mandatory margin.

## Compact operator card

The sent card contains only: the exact `БУМАЖНЫЙ КАНДИДАТ — НЕ РЕАЛЬНАЯ
СДЕЛКА` header, `ПРОШЁЛ`, station/date/side/bucket, executable bid/ask and
freshness, weather source/max/source time, probability and break-even,
conservative edge after every reserve, depth/spread, pass reason, risks, what
will be monitored next, and a non-secret station/date/generation identifier.
It never calls a candidate a good trade and never promises profit.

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
