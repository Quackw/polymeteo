# Terminal reached receiver shadow v2 — 2026-08-15

## Why this is a new cohort

Cycle 4 and terminal receiver v1 are frozen.  Their forward closes showed that
an already reached degree is not automatically the final degree: Cycle 4
`PRICE_RECHECK_REACHED` closed 0/8 on the first review, while receiver v1
closed 0/4.  Version 2 therefore starts at a new activation boundary and does
not import or rewrite either cohort.

## Localized defect

The first 44 official Cycle 4 HOLD closes split into 19 selected buckets below
the final maximum, 21 above it, and only 4 exact winners.  For
`PERSISTENT_VALUE_TOP2`, 23/31 entries selected probability rank 2 rather than
the modal bucket.  The equal IFS/AIFS surface was also imperfect, but a causal
historical comparison did not justify switching the project to IFS: inverse
error weighting improved historical MAE only from about 1.089C to 1.072C, and
IFS-only was worse across the complete history.  Model replacement on the
single Cycle 4 day would therefore be hindsight fitting.

The repair targets the stronger repeated fact: the trading selector treated
`reached` as `terminal` too early and bought neighboring cheap probability
mass without enough physical evidence that heating had ended.

## Frozen v2 entry contract

One exact reached YES bucket may become a fixed-$1 shadow entry only when all
of the following are causal in one aligned atomic generation:

- the settlement-authority receipt is clean and owns bucket identity;
- peak phase is exactly `AFTER_EXPECTED_WINDOW`;
- the fifth-layer verdict is exactly `COOLING_STARTED`;
- the settlement high-water has not just advanced and has been known for at
  least 30 minutes;
- the settlement high-water receipt itself is `PROVEN`, has no rejection
  reason, and belongs to the same atomic generation as the architecture row;
- a fresh aviation observation is at least 1.0C below that authorized high;
- the aviation temperature is used only to prove cooling direction, never to
  choose or replace the settlement bucket;
- the exact reached token has a proven fixed-$1 execution receipt, minimum
  order, depth, fees, and positive after-cost edge;
- no earlier v2 position exists for the station/day.

Missing evidence is a local rejection, not a global project stop.  Generation
mismatch is a wait state and never consumes an opportunity.

## Accounting and acceptance

- Official settlement HOLD is the only monetary truth.
- Open marks and TP lines are not created by this observer.
- It is not additive with Cycle 4, receiver v1, pre-reached next-degree flip,
  or early inertia.
- Review requires at least 20 independent official closes, positive official
  PnL, and positive PnL without the largest winner.
- `profit_proven` remains false by construction until an external promotion
  decision is made from forward evidence.

## Safety

The observer is offline, paper/shadow-only, has no monetary permission, and
cannot change live, orders, risk, or Telegram.  Its systemd unit writes only
to `outputs/terminal_reached_receiver_shadow_v2` and is capped at 3% CPU and
96 MiB RAM.

## Deployment proof

- Server activation boundary: `2026-08-15T05:41:14.668671+00:00`.
- Initialization baselined generation
  `50457b7a-761f-4b1f-959e-7034d43523ce` with no backfill.
- The active path then processed the first new aligned generation
  `9bf6b458-6dd0-46e1-b7a7-d31ae81910a8` automatically.  It saw 80 reached
  rows and opened 0 positions: 78 rows were not proven by the upstream
  reached receiver and 2 were still before the strict terminal phase.
- The path and timer are enabled and active; the oneshot exited successfully.
  Runtime identity is `PROVEN 210/210`.
- Rollback artifacts are stored at
  `/opt/weather-hunt/backups/terminal-reached-receiver-v2-20260815T0542Z/`.
- Final local suite: `5810 passed, 29 skipped, 180 subtests passed`, zero
  failures.

This proves deployment, causal forward activation, automatic processing, and
fail-closed safety.  It does not prove profitable selection: entries, official
closes, invested capital, and official PnL are all still zero.
