# Product Integration Audit - 2026-05-27

Branch under audit: `codex/product-integration`

Baseline: `main`

Checkpoint commit: `9060f0c Checkpoint current product cleanup state`

## Executive Summary

`codex/product-integration` is not a small feature branch. It is a new product
assembly branch and should be treated as the staging lane before `main`.

Current comparison against `main`:

- Ahead/behind: `0 / 128` using `git rev-list --left-right --count main...codex/product-integration`
- Changed files: 627
- Diff size: about 163k additions and 1.9k deletions
- Working tree after checkpoint: clean
- Quick quality gate: passed with `POLYMETEO_PYTHON_BIN=python3.13 scripts/project_quality_gate.sh quick`

The immediate conclusion: keep `codex/product-integration` as the product
integration lever, but do not fast-forward `main` until the live-readiness
blockers, branch policy, and full test pass are recorded.

## Gate Result

Quick gate passed when run with Python 3.13:

```text
compiled_python_files=878
tracked_files=1060
tracked_junk=0
root_python_files=80
unexpected_root_python=0
missing_allowlist_entries=0
deploy smoke: 134 passed
quality-gate: OK
```

The same gate fails with default `python3` because the local PATH resolves it to
Python 3.14 without `pytest`. This is an environment hygiene issue, not a code
failure.

Required local gate command for now:

```bash
POLYMETEO_PYTHON_BIN=python3.13 scripts/project_quality_gate.sh quick
```

## Live Readiness

The deploy smoke reported:

```text
live_readiness status=not_ready blockers=5
```

Current blockers are missing live Polymarket credentials:

- `POLYMETEO_POLYMARKET_PRIVATE_KEY`
- `POLYMETEO_POLYMARKET_API_KEY`
- `POLYMETEO_POLYMARKET_API_SECRET`
- `POLYMETEO_POLYMARKET_API_PASSPHRASE`
- `POLYMETEO_POLYMARKET_FUNDER_ADDRESS`

This is acceptable for guarded paper/manual mode. It is not acceptable for
claiming production live trading readiness.

## Keep

These areas look product-relevant and should stay in the integration branch:

- Main runtime/card surface: `polymeteo_unified.py`, `telegram_weather_card.py`,
  `card_renderers.py`, `project_runtime.py`, `bot_route_maps.py`
- Safety and paper/manual trading layer: `project_auto_paper_executor.py`,
  `project_auto_trading_bot.py`, `project_polymarket_live_executor.py`,
  `project_trade_tickets.py`, `project_dry_run_recorder.py`,
  `project_product_control_layer.py`
- Forecast/source reliability layer: `forecast/`, `evidence/`,
  `forecast/source_passports.py`, `evidence/project_source_qc.py`
- Thermal core and upper-NO research/runtime lane:
  `project_thermal_core.py`, `scripts/thermal_core_*`,
  `tests/test_thermal_core_*`
- City onboarding and settlement reliability lane:
  `scripts/build_*_readiness.py`, `scripts/refresh_*_market_history.py`,
  `scripts/probe_*_wu_web_settlement.py`, city readiness tests
- Operator documentation and guardrails: `PROJECT_STATE.md`,
  `docs/WORKSPACE_ORDER.md`, `docs/LIVE_SYSTEM_CONTRACT.md`,
  `docs/PROJECT_STRUCTURE_MAP.md`, `docs/PROJECT_REVIEW_READINESS.md`

## Check First

These are high-impact or messy enough to review before `main` moves:

- `polymeteo_unified.py`: very large runtime delta; verify no accidental live
  execution path was opened.
- `project_auto_trading_bot.py` and `project_polymarket_live_executor.py`:
  verify live execution remains credential-gated and flag-gated.
- `scripts/thermal_core_live_micro_runner.sh` and related loop scripts: verify
  they cannot spawn duplicate long-running processes unintentionally.
- `check_health.sh`, `scripts/restart_bot.sh`, `scripts/run_polymeteo_unified.sh`:
  verify process handling matches the one-bot invariant.
- `.env.example`, `requirements*.txt`, `environment.yml`: verify dependency and
  env expectations are consistent with Python 3.13.
- Deleted files: `backtest_results.json`, `com.polymeteo.monitor.plist`; confirm
  both deletions are intentional.
- Renamed file: `polytrade_bot.py` to `legacy/polytrade_bot.py`; verify no
  runtime/import path still expects the root filename.

## Possibly Move Out Later

Do not delete these yet. Put them in a later cleanup lane after product gates
pass:

- Large one-off research/audit scripts under `scripts/` that are not runtime or
  reviewer-facing.
- Historical reports under `reports/audit/` if they are generated artifacts
  rather than durable docs.
- Old analysis helpers under `analysis/` that only produce one-time reports.
- Any city-specific onboarding scripts that become templates after the first
  stable city batch.

## Test Order

Use this order to avoid chasing noise:

1. Environment sanity:
   `python3.13 --version` and `python3.13 -m pytest --version`
2. Quick product gate:
   `POLYMETEO_PYTHON_BIN=python3.13 scripts/project_quality_gate.sh quick`
3. Runtime/card safety tests:
   `python3.13 -m pytest tests/test_bot_characterization.py tests/test_telegram_weather_card.py tests/test_signal_alerter.py`
4. Trading safety tests:
   `python3.13 -m pytest tests/test_auto_trading_bot.py tests/test_auto_paper_executor.py tests/test_polymarket_live_executor.py tests/test_trade_tickets.py tests/test_strategy_risk_layer.py`
5. Thermal core tests:
   `python3.13 -m pytest tests/test_thermal_core.py tests/test_thermal_core_live_corridor.py tests/test_thermal_core_upper_no_micro_live_corridor.py tests/test_thermal_core_yes_lp_exit_monitor.py tests/test_thermal_core_yes_lp_repricing_simulator.py`
6. Source/city reliability tests:
   `python3.13 -m pytest tests/test_source_qc.py tests/test_source_passports.py tests/test_source_response_integrity_audit.py tests/test_city_status_board.py tests/test_city_health_repair_audit.py`
7. Full suite:
   `POLYMETEO_PYTHON_BIN=python3.13 scripts/project_quality_gate.sh full`

## Branch Policy From Here

Use this branch model:

```text
topic branches -> codex/product-integration -> main
```

Rules:

- `main` is the product truth.
- `codex/product-integration` is the staging lever.
- New work starts from `main` for isolated features or from
  `codex/product-integration` when it is part of the active stabilization pass.
- No direct jump from random topic branches to `main`.
- `main` moves only after quick gate, targeted tests, and a recorded decision.

## Immediate Next Actions

1. Fix local default Python/PATH expectation or document `POLYMETEO_PYTHON_BIN=python3.13`
   as mandatory.
2. Run targeted runtime/card and trading safety tests.
3. Review deleted/renamed files.
4. Review live execution gates.
5. Run full gate.
6. If clean, fast-forward `main` to `codex/product-integration`.
