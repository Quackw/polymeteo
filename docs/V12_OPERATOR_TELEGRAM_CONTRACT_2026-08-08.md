# Telegram operator contract: model signals only

## Purpose

The primary project chat has exactly one scheduled writer. It may send only a
new, fully verified paper/shadow model-entry signal. Telegram is a display for a
manual decision; it is not an order route and cannot change strategy, risk, or
portfolio state.

The chat may be quiet for long periods. Silence means that no new candidate
passed every gate below. It does not mean that collection or research stopped.

## Never sent to the primary chat

- routine v12 observations and rejected candidates;
- technical health, evidence-state changes, or dead-man alerts;
- official outcomes, daily summaries, PnL, mark changes, or experimental closes;
- historical/backfill rows;
- activation tests;
- one-sided, stale, incomplete, or non-executable books;
- repeated station/date/side/bucket candidates.

These records remain in local journals and operator reports. The two dead-man
monitors remain active in `local_only` mode and cannot publish to the primary
chat. A separate operations route may be added later, but no such route is
assumed by this contract.

## Candidate gate

A Telegram signal is allowed only when all conditions are true:

1. The frozen v12 selection is new and no more than six minutes old.
2. The decision-evidence SHA is exact; the station, local market date, source,
   timing passport, and all four required roles belong to one generation.
3. Source and monetary integrity are `PROVEN`, all observations are retained,
   timing is causal, and the promotion gate is replay-ready.
4. The required v12 dependency services and their installed identities are
   `PROVEN`. A global `BROKEN` result still blocks the signal; unrelated global
   `NO_EVIDENCE` does not override an otherwise exact signal-chain proof.
5. Immediately before delivery, the notifier finds the exact selected token in
   the newest complete atomic passport. That snapshot is no more than four
   minutes old, has the same station/date and unchanged running maximum, and
   contains a fully executable two-sided book.
   Case, frozen evidence, event, token, side, bucket, native unit, market slug,
   interval, generation, and causal timestamps must all agree exactly.
6. A $1 entry can be completely filled from the current asks and the resulting
   shares meet the exchange minimum and can be completely exited through
   explicit current bids. Best bid/ask, the $1 volume-weighted entry price,
   depth, spread, and quote time must all be present and internally consistent.
7. The probability remains above the current fee-adjusted break-even point.
   The frozen evidence must reproduce the canonical v12 5% fee contract, and
   expected settlement PnL is recomputed at the current executable ask using
   that fixed rate.
8. The recomputed edge stays positive after measured entry/exit fees, spread,
   a switching-cost reserve, and a mandatory safety margin. The bounded maximum
   profit must also cover that reserve. Thus a 99.9-cent side is suppressed by
   economics, not by an arbitrary hard price rule.

`НАБЛЮДЕНИЕ` and `ОТКЛОНЁН` are written only to the local evaluation journal.
Only `ПРОШЁЛ` can reach Telegram.

## Card shown to the operator

Every message starts with:

`БУМАЖНЫЙ СИГНАЛ МОДЕЛИ — НЕ РЕАЛЬНАЯ СДЕЛКА`

The card then shows:

- the model action, side, bucket, city/station, and market date;
- current executable ask and bid;
- exact quote time, age, and expiration;
- bid/ask depth and spread;
- $1 paper stake, model probability, current break-even, and conservative edge
  after all costs and reserves;
- source, observed running maximum, and source observation time;
- why the candidate passed, what invalidates it, and what will be watched next;
- a non-secret identifier and an explicit statement that any real entry is the
  user's own decision and risk.

The card never calls a candidate a good trade and never promises profit.

## Delivery and backlog safety

- Existing v12 cases are absorbed at activation and cannot be replayed.
- The signal timer is non-persistent and has no boot catch-up. A case that is
  still genuinely younger than six minutes may survive a brief restart; older
  or pre-activation rows cannot.
- Semantic dedupe is station/date/side/bucket/event, not a volatile generation
  hash.
- A durable pre-send guard is written before the HTTP attempt. If acceptance is
  ambiguous, the same candidate is not retried.
- The publisher checks at :05/:07/:09 after every :04 v12 score (and the same
  pattern each ten minutes), leaving two silent retries inside the six-minute
  validity window.
- The at-most-once boundary deliberately prefers a missed card to a duplicate:
  a process or host failure after the durable attempt record but before a
  provable HTTP result can suppress that one signal.
- Dry-run and preview modes never send or update candidate state.
- Test delivery is disabled for this route; the first future message must be a
  genuine newly passed signal.

## Current evidence boundary

This filter improves clarity and execution evidence; it does not prove that v12
is profitable. Research observations, paper positions, and official results
continue to be evaluated outside Telegram. Live trading, automatic orders, and
risk changes remain disabled and outside this notifier.
