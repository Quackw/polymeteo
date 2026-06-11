# Root Surface Status

Evidence-based inventory of the repository root after the 2026-06-11 hygiene
baseline. This document focuses on **non-`project_*.py`** root files so the
next cleanup batches can distinguish active surfaces from local clutter without
guessing.

This is an inventory and governance map, not a migration order.

## Verified Baseline

Measured from the current worktree:

- root tracked Python files reported by `scripts/project_structure_guard.py`:
  `80`
- root `project_*.py` files: `57`
- therefore root tracked Python files outside `project_*.py`: `23`
- tracked junk candidates in git: `0`
- unexpected root Python vs allowlist: `0`

## Active Runtime / Operator Entry Surface

These files are operationally sensitive and should not be moved in cleanup
without wrappers, usage review, and smoke coverage.

| Path | Current role | Cleanup stance |
| --- | --- | --- |
| `polymeteo_unified.py` | Main bot/runtime entrypoint | Frozen in place until a formal migration plan exists |
| `bot_minute_runtime.py` | Minute runtime / health surface | Treat as active runtime module |
| `runtime_preview_gate.py` | Runtime preview gate | Active guard surface |
| `run_bot.sh` | Local/manual launcher | Keep stable until entrypoint migration is explicit |
| `check_health.sh` | Operator health probe | Keep stable |
| `auto_restart.sh` | Local restart helper | Keep stable until runtime flow is simplified |
| `restart_bot.sh` | Manual operator restart helper | Keep stable |
| `stop_bot.sh` | Manual operator stop helper | Keep stable |
| `bot_supervisor.sh` | Local supervisor helper | Keep stable |
| `night_runner.py` | Legacy/manual runner surface | Do not delete from root without a retirement pass |

## Root Python Support Modules

These are not `project_*.py`, but they are still active code and part of the
 root cognitive load.

| Path | Role |
| --- | --- |
| `bot_route_maps.py` | Bot route wiring/support |
| `bot_runtime_helpers.py` | Runtime helper layer |
| `card_renderers.py` | Card rendering layer |
| `city_reply_context.py` | City reply context helper |
| `city_reply_detailed_presenter.py` | Detailed reply presenter |
| `city_reply_payload.py` | Reply payload builder |
| `city_reply_presenter.py` | Reply presenter |
| `city_reply_semantic_adapter.py` | Reply semantic adapter |
| `edge_finder.py` | Analysis/helper surface |
| `ltac_canonical_surface.py` | LTAC support module |
| `ltac_provider.py` | LTAC provider module |
| `ltac_status.py` | LTAC status module |
| `telegram_weather_card.py` | Canonical Telegram weather card renderer |
| `text_formatters.py` | Shared formatting helper |
| `backtest.py` | Root backtest/manual surface |
| `monitor_llbg.py` | Legacy/manual monitor |
| `monitor_ltac.py` | Legacy/manual monitor |
| `monitor_ltfm.py` | Legacy/manual monitor |
| `multi_monitor.py` | Legacy/manual monitor aggregator |

These are relocation candidates only after the root `project_*.py` story is
more mature. For now they are classified, not moved.

## Root Tracked Documentation / Contracts

The root still carries a large amount of durable documentation and design
material. This is not junk, but it is part of the root clutter footprint.

Confirmed tracked root docs/contracts include:

- `README.md`
- `BOT_OVERVIEW.md`
- `CITY_ENV.md`
- `CONTOURS.md`
- `OPERATIONS.md`
- `POLYMARKET_GUIDE.md`
- `PROJECT_STATE.md`
- `TELEGRAM_OUTPUT.md`
- `TRADE_SURFACES.md`
- `agent_control_plane.md`
- `card_pipeline_diagram.md`
- `contour_status_report.md`
- `integration_status_matrix.csv`
- `integration_status_report.md`
- `model_champion_config.md`
- `monitoring_plan.md`
- `phase3_status_report.md`
- `trading_strategy.md`

This is a **documentation placement** issue, not a deletion issue. The next
cleanup phase should decide which of these belong in `docs/`, which are active
root contracts, and which are historical snapshots.

## Root Tracked Support / Config Artifacts

These are tracked and root-level, but they are support/config rather than live
runtime state:

- `.env.example`
- `.gitignore`
- `environment.yml`
- `pytest.ini`
- `requirements.txt`
- `requirements-live-trading.txt`
- `requirements-polymeteo2.txt`
- `stations_db.json`

These are valid root residents unless and until a config-layout migration is
planned.

## Root Local Ignored Noise (Observed On Disk)

The following files were observed on disk at the root during inventory, but are
not tracked in git and should be treated as local/generated noise until proven
otherwise:

- `day_state.json`
- `day_state_floor.json`
- `forecast_history.json`
- `nearby_stations_result.json`
- `bot_restart.log`
- `screenlog.0`
- `20`
- `ГОРОДА.rtf`
- `Главные логики.rtf`
- `ТЗ на аномалию .rtf`
- `Явки пароли.rtf`

Important: ignored local files are not auto-delete targets. They first need a
classification:

- generated runtime state
- local operator scratch/reference
- obsolete residue

Only after that can they be moved, archived, or deleted.

## Current Root Verdict

The root is still **operationally overloaded but governed**:

- there is no tracked junk in git;
- the allowlisted root Python surface is internally consistent;
- the main structural debt is breadth and mixed responsibility, not random
  tracked garbage.

## Next Safe Cleanup Action

The next safe root cleanup batch should be:

1. classify tracked root docs into:
   - active root contracts
   - docs that can move under `docs/`
   - historical snapshots that need archive policy
2. classify ignored root local files into:
   - generated runtime state
   - local operator scratch
   - obsolete residue
3. only then plan a small relocation batch with wrappers or no-op moves for
   non-runtime material.
