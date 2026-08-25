# Transition V2 OWNER_BLOCKED_SHADOW v1

## Result

The owner rule remains unchanged: one station-day has exactly one economic
owner. A new shadow-only observer now records a later Transition V2 candidate
only when the main paper bridge rejected the same proven card solely with
`STATION_DAY_OWNER_ALREADY_EXISTS`.

Activation boundary:
`TRANSITION_V2_OWNER_BLOCKED_SHADOW_V1_20260825T102500Z` at
`2026-08-25T10:25:00Z`.

## Creation contract

A shadow position requires all of the following:

- the ordinary bridge receipt is `REJECTED` with the sole reason
  `STATION_DAY_OWNER_ALREADY_EXISTS` and economic action `NONE`;
- the exact same card still passes the ordinary FULL_CONTROL card projection;
- reached, exact-next adjacency, token, generation, causal book, execution,
  fee and value stages are all proven;
- the main state contains exactly one matching owner position;
- the card's causal book is strictly after the new boundary.

Other rejections never create this shadow. The position freezes the actual
owner link, blocked rank, reached/target, exact token, entry execution,
FULL_CONTROL and SIMPLIFIED_SHADOW observations.

## Lifecycle and accounting

The observer polls only the frozen exact token and reuses the existing TP25
execution contract. A mark or TP requires real bids deep enough for every
share; neighbor tokens, mid/last prices and partial depth are rejected.

The state keeps separate fields for executable shadow TP, open executable
mark, NEXT_REACHED and official exact-bucket settlement. The report
`OWNER_RULE_OPPORTUNITY_COST` separates the actual owner, blocked #1 and
blocked #2+. Overlapping alternatives are explicitly excluded from strategy
profit proof.

## Historical audit

Read-only Server68 review found `217` old owner-blocked receipts. `187` old
cards still revalidate causally at entry and `30` fail the repaired exact-next
adjacency rule. No historical shadow position was inserted. Historical TP/PnL
remains `INSUFFICIENT_CAUSAL_EVIDENCE_UNDER_NEW_FORWARD_BOUNDARY` because the
new forward lifecycle must not be reconstructed from later books.

## Verification

- Required A-G behavior and neighboring bridge/lifecycle tests: `86 passed`.
- Runtime/manifest focused tests after the bounded-start repair: `18 passed`.
- Full suite: `6,162 passed`, `29 skipped`, `180` subtests, failures `0`.
- Server68 runtime identity: `250/250 PROVEN`.
- Main owners and positions are logically identical to the pre-deploy backup:
  `40/40`.
- Backup:
  `/opt/weather-hunt/backups/transition-v2-owner-blocked-shadow-v1-20260825T102500Z`.

The first activation run initially scanned the complete bridge journal. It
was stopped before state publication and bounded to post-boundary owner-only
receipts. The installed run then completed normally.

## Current forward state

```text
main paper positions: 40, unchanged
main owners: 40, unchanged
owner-blocked shadow: ACTIVE
forward shadow positions: 0
live/orders/risk/Telegram: OFF
```

No conclusion about whether later entries outperform the first owner is yet
available. The layer is installed and waiting for natural post-boundary
owner-only rejections.

Verdict: `PROVEN_IMPLEMENTATION — FORWARD_RESULT_NEEDS_EVIDENCE`.
