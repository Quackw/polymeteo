# Opportunity Lifecycle v1 — 2026-08-17

## Outcome

`opportunity_lifecycle_v1` is a read-only paper/shadow consumer that connects
the existing Cycle 6 transition, Cycle 6 rotation, and pre-rotation lag
receiver states into one human-auditable lifecycle card. It is not Cycle 7,
does not select a bucket, and has no decision path back into any strategy.

Each card preserves:

- station/date/event/token and economic-risk identity;
- settlement-authorized station maximum and chosen target bucket;
- signal time, capture generation, authority receipt, rotation/lag proof;
- market and limit entry policies as alternatives, including no-entry reasons;
- realized paper TP, executable open mark, and official settlement as separate
  outcome lines;
- source-state SHA256 so the card can be traced to its exact frozen input.

The report groups equal `station|local_date|token_id` identities but refuses to
produce combined cross-strategy PnL. Full-position, split-position, market,
limit, TP, mark, and settlement results remain non-additive.

## First server68 snapshot

- lifecycle cards: 8;
- unique economic risks: 8;
- cross-strategy overlap groups: 0;
- officially settled: 3 (`KDAL YES104`, `EFHK YES20`, `ZGSZ YES32`);
- open executable mark: 1 (`LTFM YES25`, pre-rotation lag receiver);
- selected but no market entry: 4 (`LLBG YES29`, `CYYZ YES24`, `FACT YES18`,
  `LLBG YES31`), all with `market_average_price_outside_band` retained as the
  source strategy's reason.

These counts are descriptive, not proof of profit. The report does not add the
three strategies and does not reinterpret an official settlement as TP or an
open mark.

## Verification

- The first systemd canary failed before execution because the sandbox write
  target did not yet exist. The output directory was added to tmpfiles, a
  regression test was added, and the repeated canary exited 0.
- A fresh canary compared SHA256 of all three source state files before and
  after the service. They were byte-identical (`SOURCE_STATES_UNCHANGED=true`).
- The service is `PrivateNetwork=true`, resource-bounded, and can write only to
  `outputs/opportunity_lifecycle_v1`.
- Runtime identity: `PROVEN 259/259`.
- Runtime topology: 85 `PROVEN`, one unrelated pre-existing
  `polymeteo-cloudflare-status-68` `NO_EVIDENCE`, no hash mismatch, no shared
  writer, no failed last run, and no retired unit reactivation.
- Final local suite: `5915 passed, 29 skipped, 180 subtests passed`, 0 failed.
- Pre-deploy backup:
  `/opt/weather-hunt/backups/opportunity-lifecycle-v1-pre-20260817/`.

## Safety and profit meaning

The layer is paper/shadow-only. Live trading, orders, risk, Telegram, formulas,
activation boundaries, and existing positions were not changed. It adds no
entry by itself. Its value is diagnostic: every future case can now distinguish
wrong bucket selection, a strategy price-band rejection, missing execution
proof, an open executable mark, realized paper TP, and official settlement
without mixing them into one attractive but invalid PnL number.
