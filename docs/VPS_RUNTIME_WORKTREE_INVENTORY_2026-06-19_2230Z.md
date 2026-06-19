# VPS Runtime Worktree Inventory 2026-06-19 22:30Z

This is a read-only inventory of the active VPS runtime tree:
`root@174.138.0.113:/opt/polymeteo_executor`.

It does not enable live trading, change risk limits, send Telegram messages,
place orders, restart services, or change runtime files.

## Summary

The VPS runtime tree is operational, but it is not a clean mirror of the local
development branch.

Latest read-only check:

- total git status rows: `377`
- modified tracked files: `66`
- deleted tracked files: `2`
- untracked paths: `309`

Top areas:

| Area | Rows |
|---|---:|
| `scripts` | 278 |
| `tests` | 61 |
| repository root | 14 |
| `forecast` | 7 |
| `core` | 6 |
| `docs` | 3 |
| `legacy` | 2 |
| `archive` | 1 |
| `db` | 1 |
| `evidence` | 1 |
| `market` | 1 |
| `monitoring` | 1 |
| `trading` | 1 |

## Active Runtime Files In The Diff

These files are active or adjacent to active paper/runtime reporting and are in
the VPS worktree diff. Do not delete, reset, or overwrite them during cleanup
without a separate deploy/migration plan.

| Status | Path |
|---|---|
| modified | `polymeteo_unified.py` |
| modified | `project_auto_trading_bot.py` |
| modified | `project_runtime.py` |
| modified | `runtime_preview_gate.py` |
| modified | `scripts/thermal_core_live_micro_runner.sh` |
| untracked | `scripts/vps_health_board.py` |
| untracked | `scripts/weather_brain_near_support_blocker_board.py` |
| untracked | `scripts/weather_brain_paper_outcome_watcher.py` |
| untracked | `scripts/weather_brain_paper_trade_simulator.py` |
| untracked | `scripts/weather_brain_strict_paper_signal_board.py` |
| untracked | `scripts/weather_brain_strict_paper_telegram_watcher.py` |
| untracked | `scripts/weather_brain_strict_window_observer.py` |

## Current Safe Handling Rule

Use narrow file sync plus immediate verification for active VPS runtime changes.
Do not run broad `git pull`, reset, mass delete, or server-wide cleanup against
`/opt/polymeteo_executor` while this worktree is the active executor tree.

Any cleanup should be staged in this order:

1. classify runtime-critical files;
2. classify report-only boards and tests;
3. identify backup files that are provably superseded;
4. move or remove only non-runtime artifacts after a fresh health check;
5. rerun paper, health, Telegram-gate, and runner-safety checks.

## Latest Runtime Safety Read

At the same check:

- paper watcher had no newer pass after `2026-06-19T22:23:23+00:00`;
- strict window observer was safe at
  `generated_at_utc=2026-06-19T22:26:42+00:00`;
- `entry_window_rows=0`, `active_entry_rows=0`,
  `strict_paper_signal_candidates=0`;
- `orders_sent=0`, `telegram_sent=0`, `live_flags_changed=false`,
  `risk_limits_changed=false`;
- VPS health stayed `overall_status=ok`.

