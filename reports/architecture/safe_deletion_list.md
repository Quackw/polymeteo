# Safe Deletion List

Generated: 2026-04-28

## Approved For Immediate Cleanup

Only cache/bytecode artifacts are approved:

- `.pycache/`
- `.pycache_tmp/`
- `.pycache_local/`
- any `__pycache__/`
- `*.pyc`
- `*.pyo`

Why safe:

- Python recreates these automatically.
- They are ignored by `.gitignore`.
- They are not source data, settlement evidence, runtime state, or trading history.

## Not Approved For Deletion

Do not delete without a separate approval:

- `external/`
- `trader/`
- `data/backtest_snapshots/`
- raw archives under `data/*/raw`
- `data/source_verification.jsonl`
- `data/parallel_consensus_forecast_history.jsonl`
- `data/alignment_metrics_*.jsonl`
- `data/trading_decisions_log.jsonl`
- `runtime/`
- `logs/runtime.log`
- old `reports/`

## Cleanup Result

Cache cleanup may be performed as Horizon A. Any additional deletion must first appear in this file with evidence and rollback notes.
