# Telegram Operator Shadow Repair — 2026-08-04

## Scope

This repair changes only the Telegram notifier in paper/shadow mode.

- Live trading: unchanged.
- Risk: unchanged.
- Orders: unchanged.
- Real Telegram delivery: disabled.
- Server 174: unchanged.
- Every signal and rejected observation remains available in the internal evidence outputs.

## Why the repair was required

The previous notifier treated repeated WeatherBuck model revisions as new
cancellations. In the inspected 24-hour window it produced 174 Telegram actions:
155 cancellations and 19 creates. Collapsing revision-dependent cancellation
keys left only 25 distinct signal/card identities, so 149 actions were repeat
noise.

The service environment declared Telegram outbound disabled, but the notifier
did not enforce that declaration before calling the Telegram API.

## Implemented contract

1. `POLYMETEO_TELEGRAM_OPERATOR_MODE` defaults to `shadow`.
2. A real send is possible only when both conditions are true:
   - `POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=true`;
   - `POLYMETEO_TELEGRAM_OPERATOR_MODE=live`.
3. Direct calls to the sender fail closed before credentials are read.
4. Shadow actions are written to
   `outputs/telegram_operator_console/shadow_journal.jsonl` with
   `real_send=false`.
5. Real delivered keys and shadow-observed keys are stored separately.
6. WeatherBuck cancellation identity is stable across model revisions.
7. Successful sends and successful cancellations can be reconstructed from the
   append-only proof journal after loss or staleness of the state file.
8. Shadow deduplication can be reconstructed from the shadow journal without
   converting a dry-run observation into proof of a real delivery.
9. The shadow journal retains the safe rendered card and the available
   station/date/bucket/price/depth/age/model evidence needed for later review.

## Operator routing under observation

- `CONFIRMED_FACT_LAG_YES` → `IMMEDIATE_MANUAL_REVIEW`.
- degree transition, reheat, pre-hit and post-peak upper NO →
  `OPERATOR_WATCH_EXPERIMENTAL`.
- WeatherBuck, Paper Edge and all unclassified strategies →
  `DIGEST_EXPERIMENTAL`.

Routing changes Telegram presentation only. It does not add a blocking filter
to the weather model or remove an observation.

## Verification evidence

- Notifier-specific tests: passed.
- Broader Telegram tests: passed.
- Full local test suite: exit code 0.
- Server 68 notifier SHA-256 after deployment:
  `f76f0395e1c2247af12e04f6774ab077f06acf5cb279cc14551578e195d7355c`
  for the first fail-closed repair revision, then
  `dd0a5085d0295254bfde5d034c45b46472dcc40af5c36762d95ba05b52f9bc9d`
  after adding proof/shadow recovery and reviewable shadow evidence.
- Server 68 `weather-hunt.service`: active, running, zero restarts at verification.
- Manual canary: `sent=0`, `would_send=1`, `real_send_allowed=false`.
- A later normal service cycle wrote another shadow record while the real-send
  proof journal timestamp remained unchanged.
- The recovery revision canary wrote the safe rendered test card with
  `real_send=false`; the real-send proof journal remained at Unix mtime
  `1785874295`.
- Full local suite after the recovery revision: 4677 passed, 21 skipped,
  178 subtests passed; no failures.

## Evidence threshold before designing real delivery

Do not enable real Telegram delivery by elapsed time alone. First collect at
least 20 unique card state changes across multiple stations. Review:

- usefulness and urgency of each route;
- duplicate and cancellation rate;
- official station/date/source alignment;
- weather observation age versus fetch age;
- current YES, current NO, +1 and +2 books;
- executable ask, exit bid, depth, spread, fees and quote age;
- entry, replacement, fast exit, partial exit and official settlement outcome;
- `PROVEN`, `NO_EVIDENCE` and `BROKEN` distribution.

## Known pre-live gates

These items are intentionally not claimed complete:

1. No real Telegram delivery has been tested or enabled.
2. Card update/edit-in-place behavior is not implemented or proven.
3. Activation must define how current shadow cards are handled so enabling live
   cannot release a backlog.
4. A digest cadence and maximum messages per interval are not yet selected.
5. No Telegram strategy is proven profitable on new, causally comparable
   official closures.

Until those gates are separately approved and proven, the correct state is
shadow-only observation.
