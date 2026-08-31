# Polymeteo earning-readiness checkpoint — 2026-08-29

## Verdict

`PAPER EDGE CANDIDATE — LIVE NOT AUTHORIZED`.

The strict Transition V2 paper cohort is positive and the previously agreed
evidence-volume gates have been exceeded.  Profit with real money is not yet
proved because the strict cohort has no official settlement rows and the
current fleet health still fails the five-minute causal latency SLA.

## Strict paper evidence

- stabilization sample: 48 independent station-days, 45 decision-ready days,
  40 strict entries, 9 freeze-qualified completed TP trades, delivery gaps 0;
- freeze-qualified TP economics: $14.89316 entry capital, +$5.99760636
  realized paper TP, 40.27% paper ROI;
- without the largest freeze-qualified winner: +$4.70212636;
- evidence-classification view: 13 `STRICT_POST_BOUNDARY` TP closures,
  $22.71111 entry capital, +$9.54068525 realized paper TP, +$8.24463525
  without the largest winner;
- official settlements for these strict TP positions: 0;
- strict open mark: 0 because all 13 classified strict positions had already
  closed by executable TP.

The 9-trade stabilization view and 13-trade evidence-classification view are
different frozen cohorts and must not be silently substituted for one another.
Legacy, pre-$1, experimental and shadow results are not added to either view.

## Source Lead remote compute

The canonical Source Lead shadow workload now follows:

`Server68 immutable request -> Server174 compute -> Server68 verified publish`.

A natural scheduled request/compute/pull cycle completed with matching request,
generation and file hashes.  Server68 remains the sole canonical writer.  The
old local heavy timer is disabled.  The shadow has 13 signals, 12 shadow paper
entries, one executable TP (+$3.95475) and two official settlements (-$2.09602).
These numbers are shadow-only and are not main Transition V2 PnL.

## Health closure performed in this checkpoint

The two new Server68 Source Lead request/pull units were missing an explicit
topology role.  They are now registered as shadow observers.  After deployment:

- runtime topology: `PROVEN`, 123/123 units, shared writers 0;
- runtime code identity: `PROVEN`, 490/490 files;
- paper evidence health: `NEEDS_EVIDENCE`, BROKEN checks 0;
- `systemctl --failed`: 0 on Server68 and Server174;
- Server174 executor: active, `NRestarts=0`;
- full local suite: 6456 passed, 29 skipped, 182 subtests.

## Remaining hard blocker

Fleet health remains `RED/BROKEN` only for
`transition_causal_latency_sla_breached`: 9 of 22 measured cards after the
current latency boundary exceeded 300 seconds.  Delivery gaps are 0, source
identity is proved, topology is proved and runtime identity is proved.

Fresh stage evidence shows two latency components: waiting from
`source_first_seen` to transition request, and in a smaller number of cases
waiting from request to full ladder/book completion.  The repair must be a
narrow exact-event/exact-token causal capture or an equivalent measured queue
repair.  Increasing all timer frequencies or weakening the five-minute SLA is
not acceptable.

## Safety

No model probability, value threshold, exact-next rule, sizing, fee, TP,
owner, position or historical PnL was changed.  Live trading, orders, risk and
Telegram remain disabled.
