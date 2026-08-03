# Project Paper Accounting v1 — 2026-08-03

## Purpose

This repair makes paper results comparable without deleting observations or
pretending that parallel model versions form one additive portfolio. It does
not change strategy selection, live, Telegram, risk, or orders.

## Root accounting failure

The old Telegram closeout headline counted 36 depth-proven take-profit exits
and `+$219.823463`, while hundreds of executable entries without a TP exit
remained open. A separate server-side reconciliation existed but was not in
canonical Git or joined to the project summary.

Canonical replay against the frozen Polymarket resolution cache now reports:

- 482 signals retained;
- 456 executable paper entries;
- 434 causally counted TP or resolved positions;
- 36 wins / 398 losses;
- `-$1,585.250378` after the configured fee curve;
- 22 executable entries still open/unpriced;
- 26 entries classified as not executable.

This proves that the earlier `+$219.82` was winner-only accounting, not a
profitable strategy result.

## Canonical implementation

- `core/telegram_paper_reconciliation.py` scores a preserved TP only when the
  old report contains full depth proof; otherwise it uses a resolved token
  value from the frozen event cache. A current bid without a contemporaneous
  depth walk is not treated as a close.
- `work/reconcile_telegram_paper_portfolio.py` performs the offline atomic
  reconciliation.
- `core/project_paper_master_ledger.py` normalizes Telegram, full-passport, and
  degree-transition positions while retaining two identities:
  model position and exchange exposure.
- `work/build_project_paper_master_ledger.py` writes atomic JSON, CSV and
  Markdown reports with source hashes.

The master never adds cross-version PnL into a promotion claim. Exact exposure
overlaps are reported, and open positions never become zero-PnL rows.

## Fresh server-68 master

The first canary includes v4, v7, v9, v10, the Telegram reconciliation, and
the immutable full-passport snapshot imported read-only from server 174:

- 830 versioned positions;
- 708 closed, 122 open or unscored;
- 79 wins / 629 losses;
- 791 unique exchange exposures;
- 38 exposures observed by more than one version;
- diagnostic non-additive PnL `-$1,702.954070`;
- clean-evidence layer: 49 wins / 473 losses and `-$1,589.756086`;
- v10 is now 0 wins / 41 losses, `-$43.010370`, with 9 still active;
- three legacy HKO rows are retained but marked
  `hko_source_day_epoch_unconfirmed` and excluded from clean evidence.

The counts will change as official settlements arrive. Their purpose is to
show fresh accounting truth, not to establish a combined historical trading
portfolio.

## Verification and canary

- focused tests: 12 passed;
- full local suite: 4,507 passed, 21 skipped, 178 subtests passed;
- both canonical builders reproduce the server reconciliation from `/tmp`;
- the Telegram result matches the old server reconciler exactly;
- local/server SHA-256 hashes of all four code files match;
- server 68 service completed repeatedly in about 1.3 CPU seconds under a
  384 MiB cap and private network namespace;
- timer `weather-project-paper-accounting-v1.timer` is enabled and active;
- server 174 was not modified outside `/tmp`, and compatibility compilation
  passed;
- server-174 Telegram remains disabled and go/no-go remains
  `wait_supported_rows`, closed 0, PnL 0.

## Remaining work

The accounting repair is installed, but the stabilization goal is not done.
The next work is to let v11 run unchanged until at least 20 new officially
closed positions over three market dates, then compare it against every fixed
ladder role. The early-repricing lane remains research-only because its
settled tail is strongly negative.
