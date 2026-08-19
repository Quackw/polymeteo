# Single Owner Dual-Generation Lineage — 2026-08-19

## Problem

The causal proposal producer and the settlement-authority producer create
independent capture generations. Requiring their UUID values to be identical
made every live proposal wait and expire even when station, local date, event,
authority and causal timing were valid.

## Frozen repair

- Preserve `proposal_capture_generation_id` for the weather-selected proposal
  and its causal proposal book.
- Preserve `authority_capture_generation_id` for the settlement-authority
  receipt.
- Join only exact `station + local_date + event_slug` identities.
- Select the earliest clean, positive-entry authority receipt captured no
  earlier than the weather observation and no later than the current
  evaluation time.
- Require the owner entry quote after the combined proposal-ready time. The
  quote remains token/side exact, fresh, two-sided and fully executable.
- Never join by approximate timestamp, city name, latest row, or price.
- Existing proposals at activation are baseline-only. There is no historical
  paper fill or PnL backfill. A proposal whose underlying weather observation
  predates the owner activation boundary remains ineligible even if authority
  arrives later.

## Safety and accounting

Settlement conflicts, wrong station/date/event/unit, missing authority,
pre-observation authority, stale owner quote, insufficient depth and duplicate
station-day capital remain fail-closed. Live trading, orders, risk automation
and Telegram remain disabled. Official settlement, realized paper TP and open
mark remain separate.

## Verification

- Production-shaped isolated replay changed the current server snapshot from
  `0/14` to `14/14 OWNER_PROPOSAL_READY` without mutating server state.
- The owner integration test uses different proposal and authority generation
  IDs and opens one paper position.
- Authority captured before the weather observation and a mismatched event do
  not reach the owner.
- Targeted owner/source suite: `64 passed`.
- Full repository suite: `6144 passed, 29 skipped, 0 failed`, plus `180
  subtests passed`.

This proves the repaired producer-consumer contract in local and isolated
production-shaped scope. A new server activation boundary and a fresh
post-boundary receipt are still required for runtime proof.
