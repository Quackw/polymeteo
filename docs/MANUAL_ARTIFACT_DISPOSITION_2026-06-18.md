# Manual Artifact Disposition - 2026-06-18

Read-only cleanup decision note for the remaining manual artifact layer before
paper-trade fixation. This note did not remove files, compress files, move
files, enable live trading, change risk limits, place orders, or weaken
Telegram/live gates.

## Verified State

- Fresh VPS check at `2026-06-18T09:25:19Z`:
  - `vps_health_board status=ok`;
  - `source_quality_execution_board rows=0`, `still_blocked=0`, `ready=0`;
  - `weather_brain_strict_paper_signal_board rows=163`, `candidates=0`;
  - `weather_brain_go_no_go_control_board stage=collecting_supported_rows`,
    `verdict=wait_supported_rows`, `closed=0`, `pnl=0`;
  - strict Telegram watcher stayed closed:
    `selected=0`, `sent=0`, `failed=0`, `enabled=False`.
- Local checks:
  - working tree was clean before this note;
  - `repo_hygiene_audit issues=0`;
  - `docs_inventory large_doc_review_rows=0`, `governance_missing=[]`;
  - safe artifact archive dry-run had `candidates=0`.

## Remaining Manual Layer

`runtime_artifact_cleanup_plan` still reports `44` manual rows
(`669263076` bytes / `638.3 MB`):

- `compress_or_cold_archive`: `22` rows, `503483217` bytes.
  These are mostly old `data/backtest_snapshots/*.jsonl` files plus two old
  `data/live/archive` files. They can support replay or audit work, so they
  should be compressed or moved to a cold archive only after an explicit
  retention decision.
- `generated_report_archive_review`: `20` rows, `165779855` bytes.
  These are old generated report archives under `reports/analysis`. They
  should be pruned or compressed only after confirming the reports are
  reproducible or have been cold-archived.
- `manual_lock_review`: `2` rows, `4` bytes:
  - `runtime/polymeteo.lock`;
  - `runtime/polymarket_connection_refresh_loop.lock`.

## Lock Review

Both old local lock files were checked with `lsof` on 2026-06-18. No process
was shown as holding either file open.

This makes them plausible manual-removal candidates, but they are still not
removed automatically. Before deletion, confirm the local bot and connection
refresh loop are intentionally stopped, then remove only these two lock files.

## Operator Decision

Recommended order:

1. Keep all `data/backtest_snapshots` and `data/live/archive` rows until a
   cold-archive target is chosen.
2. Keep all generated `reports/analysis/*_archive*` rows until reproducibility
   or cold archive coverage is confirmed.
3. Treat the two stale lock files as safe-to-remove-by-hand candidates only
   after a final local process check.

No automatic cleanup remains. The project is clean enough to wait for the next
paper-chain update, with the manual artifact layer now explicitly classified
instead of hidden as ambiguous clutter.
