# Current NO admission repair v2 — 10 September 2026

## Result

The isolated `current_no_paper_v1` wallet now reports policy schema
`current_no_paper_v2` and revision `current_no_admission_repair_v2`.  The
service and state directory keep their old names so the original paper ledger,
activation time, positions, and settlement history remain continuous.

New paper entries fail closed unless every one of these facts is proven:

- the final-bucket probability and station/date timing conditioning are
  explicitly validated;
- the candidate NO bucket has not already been physically reached by the
  station-day running maximum;
- the station-local high-water timestamp belongs to the same local day;
- the entry ask is at least `0.005`;
- the proposed size has both full ask depth and full current bid depth;
- the current operator owner registry is fresh and has no open position for
  the same station/date;
- the atomic event has no retained active paper position from another owner.

The decision evidence now retains local decision time, remaining local-day
minutes, current temperature, running maximum, cooling from the maximum,
high-water time, and minutes since high water.  An uncalibrated probability can
still be observed by the non-monetary shadow, but cannot create a new position
or trigger a model-valued exit in this wallet.

## State migration and server proof

User-authorized migration `CURRENT_NO_ADMISSION_REPAIR_V2_20260910` accepts
only the exact previous runtime identity
`8d6f6cbe25445ac1539a5700af1b50fc7f8fcb45f90adb7ee826c1b4cf5a81d9`.
Any other identity change still fails closed.  The migrated identity is
`f07a3c3af2b5d971f1da5e5cde0edaee157324c2076fc2333bc2aef1bca67616`.

Before installation the paper database, report, and two replaced source files
were copied to:

`/opt/weather-hunt/state/server68/outputs/current_no_paper_v1/repair_backup_20260910T061130Z`

The repair was first run against a copy of the actual database under
`repair_canary_20260910T0618Z`.  Canary and production checks both reported
SQLite `integrity_check=ok`, the external owner registry `PROVEN`, and no
historical rewrite.  Production migration at `2026-09-10T06:22:22Z` preserved:

- six open positions;
- four closed positions;
- cash `$86.13901`;
- realized paper PnL `-$0.15933`;
- zero pending entries.

The fourth closed position was the existing Atlanta 90°F NO settlement win;
it offsets part of the three earlier losses and is not a result of this repair.
Two ordinary timer cycles after migration completed successfully, opened no
new position, and left accounting unchanged.  The timer is active.  Existing
six positions remain settlement-managed; their entry or historical PnL was not
rewritten.

Installed source hashes:

- `core/current_no_paper_v1.py`:
  `e6c20c5cdabb52ad7d1adfe019379738e28f021c7b2cd7501634497d65802a60`
- `work/run_current_no_paper_v1.py`:
  `0302732ba68fd67a8cef48a2cddb628e9afe974db0bf4ce169eb31302fcf0125`

Validation: 81 selected tests passed, including paper lifecycle, settlement,
current-NO admission, operator owner guards, and the shared reliable-entry
floor.  No live order, risk, Telegram, weather-source authority, city scope, or
main portfolio setting changed.

