# PnL identity and freeze handoff repair V1 — 2026-08-27

## Outcome

The reporting/runtime handoff mismatch is repaired without changing Transition
V2, paper entries, sizing, fees, owner semantics, TP policy or paper state.

- Canonical freeze contract: `POLYMETEO_STABILIZATION_FREEZE_V1_20260827T120000Z`.
- Activation: `2026-08-27T12:00:00Z`.
- Git and Server68 freeze contract SHA-256:
  `cd9cdbab818cb11ef935f4438c7415e33f8646e64083ec1196a71d44ea0b490e`.
- Freeze integrity: `13/13 PROVEN`.
- Forward progress at the repair canary: `4` strict completed TP, `11/30`
  independent station-days, `delivery_gaps=0`.

## Root causes

1. `runtime_hosts.json` had been expanded for recursive runtime ownership but
   did not carry the older `daily_pnl` route/authority declaration. The
   installed PnL identity builder therefore stopped at `daily_pnl route
   missing`.
2. The runtime and Git freeze contract had already moved to the 27 August
   boundary during the event-source repair, while the first section of
   `HANDOFF_CURRENT.md` still described the superseded 26 August boundary.
3. The lifecycle `46/46 NEEDS_EVIDENCE` observation was not a delivery outage.
   The canary classified `39` exact-token HTTP 404 responses from historical or
   ended markets and `7` current books without enough full-position bid depth.
   The lifecycle correctly remained fail-closed. No lifecycle code was changed.

## Repair

- Restored a canonical `report_routes.daily_pnl` route to Server68 with
  `paper_strategy_state` authority.
- Explicitly marks Server174 as non-authoritative for paper strategy state,
  official settlement accounting and daily PnL.
- Brought `build_polymeteo_pnl_source_identity.py` under Git and runtime hash
  control.
- Added compatibility for the identity fields used by Cycle 4 while retaining
  strict Cycle 5/6 and aggregate checks.
- Restored `verify_runtime_orientation.py --surface daily_pnl` and made it
  require the declared target authority.
- Registered the changed files in canonical/runtime identity manifests.

## Proof

- Orientation: `target=server68`, `role=weather_hunt_runtime`,
  `authority=paper_strategy_state`, runtime `/opt/weather-hunt/new-chat`.
- PnL identity envelope: `PROVEN` for Cycle 4, Cycle 5, Cycle 6 and the
  separately labelled official-HOLD economic aggregate.
- Runtime identity after install: `448/448 PROVEN`.
- Paper state SHA-256 before/after lifecycle canary:
  `a2909c56338968105ef0297fbf7cf97229fa9f1673368098f91ee63dc301cc5d`.
- Failed units: `0`.
- Focused tests: `21 passed` after the final orientation change.
- Full suite: `6330 passed`, `29 skipped`, `182 subtests passed`.
- Backup:
  `/opt/weather-hunt/backups/pnl-identity-route-repair-v1-20260827T172213Z`.

## Safety

- Historical PnL rewritten: `false`.
- Paper position or owner mutations: `0`.
- Live trading, real orders, production risk and Telegram influence remain off.
