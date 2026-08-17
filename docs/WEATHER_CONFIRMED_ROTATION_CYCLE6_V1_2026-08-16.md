# Cycle 6 confirmed market rotation v1

Status: forward-only paper/shadow development cohort. It is a sibling of the
existing Cycle 6 exact-next line, not a rewrite and not evidence that Cycle 6
or this line is profitable.

## Why this cohort exists

The August 16 PSF pass showed that several eventual winners traded cheaply,
but the broad rule "buy cheap +1/+2" remains strongly negative. The useful
question is narrower: can the system detect a *causal transfer of market
leadership* while the settlement-authorized station is still heating, select
the best finite +1/+2/+3 terminal bucket, and obtain a real $10 fill before the
large move?

## Frozen entry contract

- New activation boundary; no prior Cycle 4/5/6 opportunities are imported.
- Clean settlement-authority receipt and generation-aligned atomic snapshot.
- Phase is `BEFORE_EXPECTED_WINDOW` or `EXPECTED_PEAK_WINDOW`.
- Fifth-layer verdict is `HEATING_CONTINUES` and continuation probability is
  at least 0.80.
- Candidate set is exactly the finite listed +1, +2 and +3 buckets after the
  authorized running maximum.
- The probability input is the conditioned **final daily Tmax** surface. It is
  not called a next-station-print distribution.
- Two distinct chronological book generations are mandatory.
- The target's current bid must reach or exceed its previous ask.
- The previous market leader's bid must weaken by at least its tick.
- A complete $10 ask-side VWAP, order minimum and positive after-cost expected
  value are required.
- Core price band is 8–20 cents. A qualifying 1–5 cent case is recorded only
  in a non-monetary shadow lane and creates no paper position or PnL.
- At most one economic opportunity per station/local-date is opened. Among
  eligible +1/+2/+3 candidates, the highest after-cost expected return wins.

## Exit and accounting contract

- Market and limit entry policies are alternative paper executions.
- TP25/TP50/TP90 full-position comparisons are alternatives.
- The split ledger uses 25% at each TP and a 25% official residual.
- Every TP requires a later causal book with sufficient executable bid depth.
- Official settlement, realized paper TP and open mark remain separate.
- Bottom observations and overlapping strategies are excluded from PnL.
- Economic dedup uses station/local-date/token and reports this strategy as a
  separate optional source.

## Review gate

No profitability claim is allowed before all of the following hold:

- at least 20 independent official closes;
- at least 10 causal executable pre-reprice proofs;
- positive official-hold PnL after costs;
- positive official-hold PnL after removing the largest winner;
- no identity, settlement-authority, generation or execution-integrity break.

Even after the gate, the report status is `REVIEWABLE_NOT_PROMOTED`. Live
trading, orders, risk changes and Telegram remain disabled.

## Practical meaning

This layer deliberately gives up many spectacular 1–5 cent jackpots. Its job
is to determine whether the more repeatable middle of the move can produce a
positive independent distribution. If it cannot, the failure remains local
and does not contaminate Cycle 6 or legacy closeouts.
