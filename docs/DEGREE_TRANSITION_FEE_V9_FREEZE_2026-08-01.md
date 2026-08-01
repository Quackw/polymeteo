# Degree-transition fee v9 prospective freeze — 2026-08-01

## Why v9 exists

The v8 entry-price and depth evidence was correct, but its four comparison
tracks retained quote age without retaining each alternative book's absolute
`captured_at_utc`. That is a direct evidence defect: the exact simultaneous
market time could not be reconstructed later from the frozen position alone.

No v8 position had officially settled when the defect was found. V8 remains an
untouched archive and is not relabelled or imported into v9.

## Frozen identity

- Prospective start: `2026-07-31T21:39:37+00:00`
- Adapter SHA-256: `e392f5d11abdfa3cda47f557b3a7170910de1791e52e67d939e9ef0b8b9c000d`
- Contract SHA-256: `4af42063a27b9e84e1d2dc9c9e374264b499942d3953fedfdbe3eb7a250a51b8`
- Prospective output: `outputs/degree_transition_fee_v9`
- Accounting output: `outputs/degree_transition_accounting_shadow_v7`
- Evidence gate: at least 20 new officially settled independent positions over
  at least 3 independent market dates.

The selection thresholds, ranking, fee rate, stake, depth rules and paper
permissions did not change. The only adapter/contract change adds the source
book timestamp to the immutable candidate and comparison evidence.

## First verified production pass

At `2026-07-31T21:47:05+00:00` server 68 recorded:

- 10 unique monetary city/date positions;
- 10 complete position passports and 11 selected-leg passports (one position
  is a two-leg transition pair);
- all four comparison roles for every position;
- 18 rejected decision snapshots retained as observations;
- one exact adapter/contract bundle and zero imported historical positions;
- no orders, Telegram messages, live flags or risk-limit changes.

The strengthened audit passed with no errors or warnings. It checked 50
absolute quote timestamps: 11 selected-leg timestamps and 39 captured
comparison timestamps. Missing and invalid timestamp counts were both zero.
The separate age audit checked 48 quotes between 15.46 and 78.48 seconds old,
with no stale executable entry.

Unavailable alternatives remained observations rather than invented trades:

- `KHOU current_no`: `missing_ask`;
- `KSFO current_no`: `missing_ask`;
- `ZGSZ higher_step_2_yes`: `missing_ask`.

Accounting v7 retained 2,178 observations (`993` executable, `1,185`
rejected) separately from selected-position PnL. Reconciliation completed at
`2026-07-31T21:51:14+00:00` with integrity `PASS` and status
`WAITING_FOR_FIRST_OFFICIAL_CLOSE`.

## Runtime readiness note

The first reconciliation timer fired before the brand-new accounting v7 report
existed and failed on that missing file. The accounting and reconciliation
units now have explicit `ConditionPathExists` readiness checks. The failed state
was reset and the complete chain then succeeded. These unit changes affect
startup orchestration only and do not alter the frozen adapter or contract.

## Local verification

- Targeted degree-transition tests: `103 passed`.
- Full suite: `4411 passed, 21 skipped, 178 subtests passed`.
- Python compilation, systemd unit verification and `git diff --check`: clean.

The statistical gate remains open at `0/20` officially settled positions and
`0/3` independent dates. Do not change v9 mechanics while collecting it.

The first subsequent automatic prospective run completed successfully at
`2026-07-31T21:52:17+00:00`. The cohort reached 11 unique positions, 12
complete selected-leg passports and 22 retained missed-entry observations.
The follow-up audit remained `PASS` and checked 55 timestamps (12 selected,
43 comparison), with zero missing or invalid timestamps.
