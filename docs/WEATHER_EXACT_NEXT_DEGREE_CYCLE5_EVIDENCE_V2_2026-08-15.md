# WEATHER_EXACT_NEXT_DEGREE Cycle 5 evidence v2

## Purpose

This is a new forward-only paper/shadow cohort. It preserves the Cycle 5 v1
entry selector (clean same-generation settlement high-water, exact next listed
bucket, `HEATING_CONTINUES`, allowed peak phase, causal executable book) and
repairs two evidence/accounting gaps without rewriting v1 opportunities.

Cycle 5 v1 remains closeout-only. Its existing opportunities, TP comparisons,
and official settlements stay in its own state and report.

## Causal pre-reprice proof

An entry is not counted as an executable pre-reprice window merely because the
market paper order filled. The v2 receipt becomes `PROVEN` only when a later
causal quote for the same token can sell the full entered position into visible
bid depth and produces at least 25% return after entry and exit fees.

The receipt freezes entry/reprice timestamps, elapsed seconds, both book hashes,
entry cost, executable exit receipt, and after-all-cost return. The review gate
counts unique economic opportunities, not market/limit alternatives.

## Split-position ledger

For each filled execution policy, v2 owns an alternative split ledger:

- 25% of shares at TP25;
- 25% at TP50;
- 25% at TP90;
- 25% retained for official settlement.

TP tranches remain disabled until settlement authority proves that the target
bucket was reached. Tranches consume one shared copy of visible bid depth in
ascending target order, so one level cannot fill several tranches twice.

The report separates realized paper TP, official residual PnL, and open
mark-to-market. The split ledger is not additive with full-position TP/hold
comparisons, market versus limit execution, Cycle 5 v1, or any other strategy.

## Review and safety

Review requires at least 20 independent official closes, 10 causally proven
pre-reprice windows, and positive official market-taker hold PnL excluding the
largest positive case. Model promotion is always false in this observer.

The service has no network, environment file, order, live, risk, decision, or
Telegram permission. It is capped at 4% CPU and 128 MiB RAM.
