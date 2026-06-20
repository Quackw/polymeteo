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

## Active File Parity

Read-only sha256 parity check against the local branch showed a split active
surface: some runtime files match exactly, while others are server-specific and
must be reviewed before sync or cleanup.

| Path | Parity | Local sha256 | VPS sha256 |
|---|---|---|---|
| `polymeteo_unified.py` | match | `28a0d9e59fc180aa0f8f90f962d2503464dff88f5f9499740b2349bdc8ab89e1` | `28a0d9e59fc180aa0f8f90f962d2503464dff88f5f9499740b2349bdc8ab89e1` |
| `project_auto_trading_bot.py` | differs | `07cdedd5c52623f78cc3d1feeb733933aa9cbed2142d26405ecdd00c30fae29a` | `ec72ea56c10d2b4796af19babf399864810161b56ed761ac01c89dcf99f09057` |
| `project_runtime.py` | differs | `d4c8a82f443151661cb86bd557502f185359dde974ec25e1ef4c56058a809641` | `4b53e6eae107924768d53539cf206f59f8d409556656603e53aba39e54ca3016` |
| `runtime_preview_gate.py` | differs | `beb4f68da5787e38ea4d9e33f4976b3fa4d818b6006a84152f169008a46878ac` | `470b69ad1a481d19f93843d1353a379000b2457ba7e04e1c2839dabbdac4353c` |
| `scripts/thermal_core_live_micro_runner.sh` | match | `89a0e7f9d5158c50eb5974f5e68968b0455fbd145184ab5b5a1311c675a61b3f` | `89a0e7f9d5158c50eb5974f5e68968b0455fbd145184ab5b5a1311c675a61b3f` |
| `scripts/vps_health_board.py` | differs | `80a64c892899856a0c18e92d1d7f32cb205f98a9e908054039b7428f987eeba9` | `5c5589db3f72e74e65e72994f85716931ccee7bc5e441494697eb9b5ac05bbd9` |
| `scripts/weather_brain_near_support_blocker_board.py` | match | `7edaab175359a0e00d6c17a37bbeb36a4e36cfe4856ab6c6dd99bb0abdefad42` | `7edaab175359a0e00d6c17a37bbeb36a4e36cfe4856ab6c6dd99bb0abdefad42` |
| `scripts/weather_brain_paper_outcome_watcher.py` | match | `61a1265361d4143016d094f7e20c5a52a2ba89f804c1d6bcfd0a04901ca36fc6` | `61a1265361d4143016d094f7e20c5a52a2ba89f804c1d6bcfd0a04901ca36fc6` |
| `scripts/weather_brain_paper_trade_simulator.py` | differs | `7c912ffa378ab9f4cb4f2eba18d771367b4c16077f339671c36a82f075ca721a` | `cd695cd9bca15f2238034195725dc6d16355a93145f822b9c8d264be0044b890` |
| `scripts/weather_brain_strict_paper_signal_board.py` | differs | `2595245b504e451482bc0ecdc86a1167d860a8be1ea1be7f26e71714f920fa41` | `ed2270b34678a29a9ef0ab4f121bfb64395b24400c704e6e72f1e9351e149dd5` |
| `scripts/weather_brain_strict_paper_telegram_watcher.py` | match | `4af9e07abd599e12e6a304dba69e2e5efb09f677d7afbf148459de2482c2a505` | `4af9e07abd599e12e6a304dba69e2e5efb09f677d7afbf148459de2482c2a505` |
| `scripts/weather_brain_strict_window_observer.py` | match | `d4ed86fce74dd818ea4c4be6f82d00b55d8e582caa10a31667a1b0ef3320de30` | `d4ed86fce74dd818ea4c4be6f82d00b55d8e582caa10a31667a1b0ef3320de30` |

Parity count:

- exact matches: `6`
- server-specific differences: `6`

## Differing Active File Classification

The six differing active files are not all the same kind of problem.

| Path | Classification | Cleanup handling |
|---|---|---|
| `project_auto_trading_bot.py` | migrated equivalent | VPS root file matches local `trading/project_auto_trading_bot.py` exactly. The local root file is a compatibility wrapper. Do not copy the local wrapper to VPS until imports/services are proven compatible with the package path. |
| `project_runtime.py` | migrated equivalent | VPS root file matches local `core/project_runtime.py` exactly. The local root file is a compatibility wrapper. Do not copy the local wrapper to VPS until imports/services are proven compatible with the package path. |
| `runtime_preview_gate.py` | server-specific monolith | VPS root file is larger than local `gates/project_runtime_preview_gate.py` (`1494` lines vs `577`) and has many extra blocks. Requires a separate migration review before sync. |
| `scripts/vps_health_board.py` | server-specific health board | VPS file keeps output rendering and live-status cycle merge locally while the local branch uses helper modules. Keep VPS version until helper parity is proven on server. |
| `scripts/weather_brain_paper_trade_simulator.py` | server-specific paper classification patch | VPS has a small but meaningful paper-classification delta around `post_window_repair_class`/`post_timing_primary_blocker_class`. Do not overwrite without checking paper reason output. |
| `scripts/weather_brain_strict_paper_signal_board.py` | server-specific strict board monolith | VPS file inlines support logic that local branch imports from helper modules. Keep VPS version until helper availability and output parity are proven on server. |

Current conclusion:

- No differing active file is safe to delete or overwrite as "trash" from this
  inventory alone.
- The next cleanup step is a read-only delta review for the four
  server-specific runtime files:
  `runtime_preview_gate.py`, `scripts/vps_health_board.py`,
  `scripts/weather_brain_paper_trade_simulator.py`, and
  `scripts/weather_brain_strict_paper_signal_board.py`.
- The two migrated-equivalent files can be handled later as a controlled import
  compatibility migration, not as cleanup.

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
