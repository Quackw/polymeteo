# Legacy runtime lifecycle freeze — 2026-08-17

## Outcome

The server-68 paper runtime was reduced without deleting evidence or changing
Cycle 6, source authority, settlement, live, risk, orders, or Telegram.

- `15` terminal/superseded timer families were disabled.
- `5` associated path triggers were disabled.
- enabled weather timers changed from `94` to `79` before the two retained
  closeout timers were re-enabled.
- WeatherBuck market-first (`85` open at pre-state) and WeatherBuck v2 (`33`
  open at pre-state) remain scheduled, but new paper entries are blocked by an
  explicit `--closeout-only` runtime contract.
- market-first cadence changed from four runs per hour to one run per hour;
  WeatherBuck v2 remains hourly.

## Retired schedules

The exact retired unit list and frozen-state hashes are recorded in
`config/runtime_retired_units_manifest.json`. The families are WeatherBuck
base and market-hybrid, v10, v11, v12, v11-v12 comparison, early-tail,
terminal reached receiver v1/v2, pre-reached flip, and the two old Cycle 5
exact-next observers.

This is a lifecycle change, not a claim that historical files never existed.
Frozen outputs remain readable by accounting and forensic tools. They must not
be treated as fresh active-cohort evidence.

## Server backup and rollback

The narrow backup is:

`/opt/weather-hunt/new-chat/backups/20260817T0800Z_legacy_lifecycle_freeze`

It contains the pre-change unit files, original WeatherBuck scripts, pre-state
unit status, SHA-256 hashes of canonical state/report/latest files, and unit
hashes. Rollback is performed by restoring those files, running
`systemctl daemon-reload`, and enabling only the exact units listed in the
pre-state file.

## Acceptance contract

The change is accepted only if all of the following remain true:

1. no retired timer or path becomes enabled again;
2. retained WeatherBuck canaries open zero new entries while updating old
   cases and official settlements;
3. Cycle 6 transition and rotation timers remain active and fresh;
4. official settlement and source-authority outputs stay fresh;
5. failed systemd units remain zero;
6. server68 identity stays authoritative for paper/PnL and server174 stays
   authoritative only for executor state;
7. live, risk, orders, and Telegram remain unchanged/off.

## Verified storage phase

After the lifecycle freeze, the archive configuration gained one target for
the now-terminal daily v12 decision journals. A dry-run selected 13 closed
files dated 2026-08-04 through 2026-08-16 (3,731,100,434 source bytes) and did
not select the current day.

The apply run completed with `13` archived, `0` errors, `0` pending outbox
transactions, and `0` retryable files. Every archive passed the built-in
decompression/hash/line-count restore verification before its hot source was
removed. Verified saved bytes: `3,276,073,817`. Server disk changed from 75%
used (20 GB free) to 71% used (23 GB free). The remaining 2026-08-17 journal
stays hot.
