# Backfill Scripts

This directory is for scoped repair/backfill tools that write diagnostic or
source-history inputs. These scripts are not production entrypoints.

## Safety Rules

- Default mode must be dry-run unless a script explicitly documents otherwise.
- `--execute` must be a manual operator action.
- Backfills must not enable live, change risk limits, send Telegram alerts, or
  place orders.
- If an old path is referenced by docs, tests, systemd, or operator habit, keep a
  wrapper at the old path until the reference is retired.

## Current Tools

| Script | Status | Safe to run | Notes |
| --- | --- | --- | --- |
| `weather_brain_priority_truth_backfill.py` | repair/backfill | dry-run yes; execute manual only | Scoped IEM daily truth backfill for missed-opportunity diagnostics. |
