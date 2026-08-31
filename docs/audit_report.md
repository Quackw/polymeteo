# Polymeteo Integrity Audit Report

Generated: 2026-05-11
Mode: safe audit and documentation only.

No trading logic, risk limits, settlement rules, or live BUY/WAIT/NO behavior were changed.

## Summary

The project is functional but heavy. The main risks are maintainability and schema drift, not one obvious broken runtime path.

Key findings:

- The worktree is very dirty with many existing modified/untracked files. This is expected after recent work, but it makes audits harder. Do not clean or revert without a separate task.
- `polymeteo_unified.py` is the main live monolith and is over 13k lines. It mixes runtime, rendering, market, weather, callbacks, reports, and alerting.
- `project_paths.py` exists and works, but many scripts still hard-code `data/` and `reports/analysis/`.
- Shadow data contracts are mostly readable, but naming is inconsistent across old and new rows.
- Many files use broad `except Exception` or bare `except`, including several silent `pass` blocks.
- Tests are broad and numerous, but there is no single clearly documented fast smoke command for the current production-critical chain.
- Local virtual environments live inside the repository folder. They are ignored by git, but still add visual and search noise.

## Files Added By This Audit

| File | Purpose |
|---|---|
| `docs/audit_project_map.md` | Current project map: modules, inputs, outputs, runtime directories, duplicated areas. |
| `docs/data_contracts_audit.md` | Runtime data contract review for key JSON/JSONL/CSV-like artifacts. |
| `docs/audit_report.md` | This report: code consistency, configs, logging, tests, TODO/dead-code, and priorities. |

At the initial audit pass, only documentation files were added. Follow-up cleanup below also added report-only helpers and tests.

## Safe Changes Applied

These changes are report/analytics-only. They do not change live trading, risk limits, settlement priority, or BUY/WAIT/NO strength.

| Area | Change | Result |
|---|---|---|
| Strategy row normalization | Added shared read-time helpers for old/new aliases: `timestamp`, `timestamp_utc`, `local_date`, `date_local`, `target_local_date`, `bucket_c`, `strike`, `market_strike`. | Replay/closeout scripts can join old and new shadow rows without rewriting historical data. |
| NO/avoid closeout quality | Added input/skipped/pending/missing counters to closeout and replay summaries. | Current closeout quality is explicit: no hidden eligible misses; current-day/future rows stay pending. |
| NO strategy T-window join | NO replay now attaches T-window/regime context even when Herbie scoreboard row is still `pending`, but only after the NO row has confirmed closeout fact. Model errors are recomputed against the closeout fact. | Closed NO replay now has `rows_without_t_window = 0`; all 4 closed Madrid NO rows have context. |
| NO strategy report | Added Window/Regime aggregation to `polymeteo_2_0_no_strategy_replay.md`. | We can see where NO worked: currently `T_minus_12h / past_peak` and `T_minus_6h / boundary_or_source_trap`. |
| NO/avoid regime repetition | Added a shadow report joining all closed NO/avoid rows to T-window/regime context. | Current sample: 65 closed rows with context, `rows_without_t_window = 0`; strongest repeated pattern is `T_minus_6h / boundary_or_source_trap` across 10 cities. |

## Code Consistency

### Finding 1: Main runtime monolith is too large

Evidence:

- `polymeteo_unified.py` contains bot runtime, rendering, market monitoring, weather logic, callbacks, alerting, and report hooks.
- Many audit hits for broad exception handling and direct report/data paths occur inside this file.

Risk:

- Any small change can accidentally affect live Telegram/cards/decision paths.
- Testing specific behavior becomes slow and brittle.

Recommendation:

- Keep live behavior frozen.
- Extract only no-behavior helpers first: formatting, path helpers, JSON/JSONL IO, time helpers.
- Do not extract decision logic until characterization tests cover the exact cards and callbacks.

### Finding 2: Duplicate helper functions are widespread

AST scan found many duplicate helper names:

| Function name | Approx count | Notes |
|---|---:|---|
| `main` | 196 | Normal for CLI scripts. |
| `_safe_float` | 96 | Should be centralized eventually. |
| `_write_csv` / `write_csv` | 94 total | Repeated IO helper pattern. |
| `safe_float` | 43 | Same concept as `_safe_float`. |
| `render_table` | 31 | Report formatting duplication. |
| `_read_csv_rows` | 27 | Repeated CSV loading. |
| `render_markdown` / `render_report` | 44 total | Repeated report rendering. |
| `write_json` / `read_json` / `write_jsonl` | 55 total | Repeated JSON IO. |
| `now_utc` / `utc_now` | 32 total | Repeated time utility. |
| `round_half_up` | 15 | Bucket rounding should be centralized. |

Risk:

- Different scripts can parse, round, or write slightly differently.
- Bucket rounding and timestamp handling are especially sensitive.

Recommendation:

- Add a future `core/io_utils.py`, `core/number_utils.py`, and `core/time_utils.py`.
- Start with analysis/report scripts, not live trading code.
- Migrate only when tests prove byte/behavior compatibility.

### Finding 3: Path handling is inconsistent

Evidence:

- `project_paths.py` provides `data_file`, `runtime_file`, `log_file`, and env overrides.
- Many modules still use direct paths like `Path("data/...")` and `Path("reports/analysis/...")`.
- High-volume offenders include `scripts/polymeteo_source_upgrade_package.py`, `project_paris_dual_readiness.py`, `scripts/ltac_contract_layer.py`, `project_paris_tmin_market.py`, and `polymeteo_unified.py`.

Risk:

- Env overrides like `POLYMETEO_DATA_DIR` will not fully work for older scripts.
- Tests can pass in default repo layout but fail in isolated workspaces.

Recommendation:

- New code must use `project_paths`.
- Add a lint-like smoke check that flags new direct `Path("data/")` and `Path("reports/analysis/")` in non-test files.
- Migrate scripts opportunistically when they are touched.

### Finding 4: Naming drift across domains

Same concepts are represented by multiple names:

| Concept | Current names | Canonical recommendation |
|---|---|---|
| UTC timestamp | `timestamp`, `timestamp_utc`, `ts`, `generated_at_utc`, `first_seen_at_utc` | `timestamp_utc` |
| Local market date | `local_date`, `date_local`, `target_local_date`, `trade_date` | `local_date` |
| Bucket/strike | `bucket_c`, `strike`, `market_strike`, `target_bucket`, `contract_label` | `bucket_c` numeric plus display label |
| Final truth | `day_max`, `final_temp_c`, `forecast_final_max_c`, `mean_true_tmax_c` | context-specific, but closeout rows should use `final_temp_c` |

Risk:

- Joins silently miss old rows.
- Replay can undercount or overcount candidates.

Recommendation:

- Add normalizer helpers for report/replay scripts.
- Do not rewrite old data; read old names as fallback.

## Configs & Flags

### Live config entry points

| File | Role | Audit status |
|---|---|---|
| `project_config.py` | Loads `.env` and core env flags | ok |
| `project_paths.py` | Central path helpers and env overrides | ok |
| `.env.example` | Public env template | ok/minor |
| `deploy/conda/environment.yml` | Conda-style environment | ok |
| `config/ltac_data_contracts.yaml` | LTAC contract config | specialized |
| `reports/operational/*.yaml` | Operational generated/config-like reports | should stay generated/operational |

### Active env flags observed

| Flag | Where | Meaning | Recommendation |
|---|---|---|---|
| `POLYMETEO_ENV_FILE` | `project_config.py` | Alternate env file path | keep |
| `POLYMETEO_DATA_DIR` | `project_paths.py` | Data dir override | keep; migrate old direct paths |
| `POLYMETEO_RUNTIME_DIR` | `project_paths.py` | Runtime dir override | keep |
| `POLYMETEO_LOG_DIR` | `project_paths.py` | Logs dir override | keep |
| `POLYMETEO_ENABLE_TELEGRAM_LISTENER` | `project_config.py`, `bot_minute_runtime.py`, `polymeteo_unified.py` | Telegram callback listener toggle | keep |
| `POLYMETEO_DRY_RUN_SIGNAL_AUDIT_ENABLED` | `project_config.py`, dry-run recorder | Enables signal audit rows | keep |
| `POLYMETEO_DRY_RUN_LEDGER_ENABLED` | `project_config.py`, dry-run recorder | Enables dry-run ledger rows | keep |
| `POLYMETEO_DRY_RUN_LEDGER_RECORD_BLOCKED_PREVIEW` | `project_config.py` | Records blocked preview decisions | keep |
| `POLYMETEO_DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE` | `project_config.py` | Audit edge threshold | keep |
| `POLYMETEO_DRY_RUN_LEDGER_MIN_ABS_EDGE` | `project_config.py` | Ledger edge threshold | keep |
| `POLYMETEO_DRY_RUN_FEATURE_LOG_ENABLED` | `project_config.py` | Feature logging toggle | keep |
| `POLYMETEO_DRY_RUN_OPERATOR_REPORT_ENABLED` | `project_config.py` | Operator report toggle | keep |
| `POLYMETEO_MORNING_SUMMARY_ENABLED` | `polymeteo_unified.py`, `.env.example` | Morning summary toggle | keep |
| `POLYMETEO_MORNING_CITY_BRIEFS_ENABLED` | `polymeteo_unified.py`, `.env.example` | Per-city morning briefs | keep |
| `POLYMETEO_MORNING_CITY_BRIEF_ICAOS` | `polymeteo_unified.py`, `.env.example` | Whitelist for city briefs | keep |

### Config issues

1. `.env.example` does not include all newer tooling/runtime flags used by Polymeteo 2.0 scripts, for example `HERBIE_CONFIG_PATH`, conda runner paths, some quant/market proxy vars.
2. Some script constants are config-like but hard-coded in scripts, for example Herbie/tooling paths in `scripts/polymeteo_2_0_tooling_readiness.py`.
3. Several shadow-mode constants are spread across files. The active shadow policy should be summarized in one doc and referenced by scripts.

Safe recommendation:

- Update `.env.example` in a separate low-risk docs/config task.
- Do not change default values in this audit.

## Runtime Data Contracts

See `docs/data_contracts_audit.md`.

Main conclusion:

- Active files are mostly readable.
- Old/new field aliases need normalizers.
- Herbie raw rows must keep explicit `status` / scoring filters because many raw rows are no-data/error by design.
- Large logs need retention/index strategy, not manual deletion.

## Errors & Logging

### Finding 1: Broad and silent exceptions are common

Examples found:

| File | Pattern | Risk |
|---|---|---|
| `polymeteo_unified.py` | many `except Exception` and several `pass` blocks | Live runtime can hide non-fatal but important failures. |
| `bot_minute_runtime.py` | silent `pass` around some runtime state reads | Health status can hide malformed runtime state. |
| `monitor_llbg.py`, `monitor_ltfm.py`, `monitor_ltac.py` | bare `except` / quiet network ignores | Legacy monitors can fail silently. |
| `project_trade_feed.py` | repeated silent parse fallback | Trade-feed data issues can be hidden. |
| `project_wu_history_confirm.py` | parse failure `pass` | Historical confirmation can silently skip malformed rows. |
| `evidence/project_source_qc.py` | silent fallback | Source-QC degradation may not be visible. |

Recommendation:

- Do not mass-edit live exception handling in this audit.
- Start with report/backfill scripts: replace silent `pass` with structured warning counters in output JSON.
- For live bot code, add tests first, then convert only the highest-risk blocks to `log_event("warning", ...)`.

### Finding 2: Logging is inconsistent

Current logging is a mix of:

- `print`;
- Telegram messages;
- JSON/JSONL audit rows;
- runtime health files;
- silent ignore.

Recommendation:

- Define a tiny `project_logging.py` wrapper later:
  - `info(event, **fields)`
  - `warning(event, **fields)`
  - `error(event, **fields)`
- Keep it file/JSONL based and non-invasive.
- Migrate nightly/report scripts first.

## Tests & Tooling

### Current test state

The `tests/` directory is broad and covers many important areas:

- runtime/health;
- station card consistency;
- source QC/reliability;
- Herbie model voice and Polymeteo 2.0 reports;
- strategy risk layer;
- operator lessons;
- weather core feature logging;
- market/trading integration.

### Tooling state

Known tooling support:

- `scripts/polymeteo_2_0_tooling_readiness.py` checks conda/mamba/Herbie/ecCodes/wgrib2/duckdb/pyarrow/etc.
- `deploy/conda/environment.yml` exists.
- `.gitignore` correctly ignores data/log/runtime/reports/external/venv artifacts.

### Gaps

1. There is no single documented fast smoke command for "safe before bot restart".
2. Full test suite may be too large for quick iteration.
3. Some tests may depend on local runtime/data availability.

Recommended smoke profile:

```bash
python3 -m pytest \
  tests/test_project_paths_overrides.py \
  tests/test_strategy_risk_layer.py \
  tests/test_city_trust_radar.py \
  tests/test_polymeteo_2_0_herbie_bucket_probabilities.py \
  tests/test_polymeteo_2_0_herbie_probability_scoreboard.py \
  tests/test_polymeteo_2_0_micro_live_replay.py
```

Recommended compile smoke:

```bash
PYTHONPYCACHEPREFIX=/private/tmp/polymeteo_pycache python3 -m py_compile \
  project_config.py project_paths.py project_micro_live_entries.py \
  scripts/polymeteo_2_0_strategy_risk_nightly.py \
  scripts/polymeteo_2_0_micro_live_replay.py
```

## TODO/FIXME & Dead Code

### Legacy candidates

| Candidate | Why it looks legacy | Recommendation |
|---|---|---|
| `monitor_llbg.py`, `monitor_ltfm.py`, `monitor_ltac.py`, `multi_monitor.py` | Standalone monitor scripts duplicate pieces of unified bot behavior | Keep but mark as legacy/manual. |
| `legacy/polytrade_bot.py` | Already under legacy | Keep frozen. |
| Old Paris/Tmin one-off scripts | Many are research-specific and write fixed report paths | Keep as research artifacts unless still in nightly runner. |
| `scripts/polymeteo_source_upgrade_package.py` | Very broad package-style script with many fixed output paths | Keep as generator/archive; avoid extending it further. |

### TODO/dead-code sweep result

The most actionable issue is not literal `TODO`, but accumulated one-off scripts and duplicated helpers.

Recommended classification:

- urgent: silent live exceptions around source fetch/settlement/card callbacks;
- medium: direct path literals in active scripts;
- medium: old/new schema aliases without central normalizer;
- nice-to-have: helper consolidation;
- obsolete candidates: old standalone monitors if unified bot fully replaces them.

No code was deleted.

## Safe Cleanup Applied

Applied in this audit:

- Added `docs/audit_project_map.md`.
- Added `docs/data_contracts_audit.md`.
- Added `docs/audit_report.md`.

Not applied:

- No code refactor.
- No data deletion.
- No config default changes.
- No trading/risk/decision changes.

## Verification

Executed after adding the audit docs:

```bash
/Users/mac/.venvs/polymeteo2/bin/python -m pytest \
  tests/test_project_paths_overrides.py \
  tests/test_strategy_risk_layer.py \
  tests/test_city_trust_radar.py \
  tests/test_polymeteo_2_0_tooling_readiness.py \
  tests/test_polymeteo_2_0_strategy_branch_report.py
```

Result: `33 passed` in the current verification subset.

Note: an initial smoke attempt referenced a non-existing test file name,
`tests/test_polymeteo_2_0_micro_live_replay.py`. That was a smoke-command
selection issue, not a project failure; the corrected existing test subset
passed.

## Follow-Up Cleanup Applied

Applied after the initial audit, still shadow/report-only:

| File | Change | Behavior risk |
|---|---|---|
| `core/strategy_row_normalization.py` | Added read-side normalizers for timestamp, local date, ICAO, bucket, and contract keys. | Low; used only by shadow reports/replay. |
| `scripts/polymeteo_2_0_no_avoid_closeout.py` | Uses normalized date/ICAO/bucket fields for joins and settlement checks. | Low; improves old/new schema compatibility. |
| `scripts/polymeteo_2_0_no_avoid_replay.py` | Uses normalized contract keys for dedupe/summary. | Low. |
| `scripts/polymeteo_2_0_no_avoid_candidate_history.py` | Uses normalized candidate keys and bootstrap fields. | Low. |
| `scripts/polymeteo_2_0_no_strategy_replay.py` | Uses normalized ICAO/date fields for T-window joins. | Low. |
| `tests/test_strategy_risk_layer.py` | Added coverage for old/new field aliases. | Test-only. |

Additional verification:

```bash
PYTHONPYCACHEPREFIX=/private/tmp/polymeteo_pycache python3 -m py_compile \
  core/strategy_row_normalization.py \
  scripts/polymeteo_2_0_no_avoid_closeout.py \
  scripts/polymeteo_2_0_no_avoid_replay.py \
  scripts/polymeteo_2_0_no_avoid_candidate_history.py \
  scripts/polymeteo_2_0_no_strategy_replay.py \
  tests/test_strategy_risk_layer.py
```

Result: compile passed.

```bash
/Users/mac/.venvs/polymeteo2/bin/python -m pytest tests/test_strategy_risk_layer.py
```

Result: `22 passed`.

Refreshed derived shadow reports:

- `polymeteo_2_0_no_avoid_closeout`: `rows=129`, `closed=65`, `coverage=0.5118`, `eligible_coverage=1.0`.
- `polymeteo_2_0_no_avoid_replay`: `rows=129`, `no_candidates=13`, `confirmed_no=4`.
- `polymeteo_2_0_no_strategy_replay`: `signals=4`, `pnl=182.45` per risk=100 snapshot model.

## Follow-Up Cleanup Applied: Report Quality Counters

Applied after the normalizer step, still shadow/report-only:

| File | Change |
|---|---|
| `scripts/polymeteo_2_0_no_avoid_closeout.py` | Adds `summary.quality`: input rows read, skipped non-NO/avoid actions, source closeout rows/final rows, pending rows, missing eligible rows, not-due rows, missing contract fields. |
| `scripts/polymeteo_2_0_no_avoid_replay.py` | Adds `summary.quality`: confirmed vs pending/unconfirmed rows, NO rows missing price, confirmed rows missing PnL, incomplete contract keys. |
| `scripts/polymeteo_2_0_no_strategy_replay.py` | Adds `summary.quality`: closeout rows, NO candidates, closed candidates, skipped rows, T-window rows, rows without T-window/PnL, plus pending T-window context attached through confirmed closeout facts. |
| `scripts/polymeteo_2_0_micro_live_replay.py` | Adds `summary.quality`: input entries, unique entries, duplicates removed, pending/missing closeout, invalid price/stake, missing fields. |
| `scripts/polymeteo_2_0_today_desk_replay.py` | Adds `summary.quality`: raw/normalized today rows, skipped rows, history before/after merge, eligible/closed/missing, NO rows without price. |
| `tests/test_strategy_risk_layer.py` | Adds coverage for closeout quality counters. |

Refreshed report quality snapshots:

- `no_avoid_closeout`: input `196`, output `129`, skipped non-NO/avoid `67`, pending `64`, missing eligible `0`, not due `64`.
- `no_avoid_replay`: confirmed `65`, pending/unconfirmed `64`, NO rows missing price `0`, incomplete keys `0`.
- `no_strategy_replay`: NO candidates `13`, closed `4`, skipped missing closeout `9`, rows without T-window `0`, pending T-window context attached through closeout fact `4`.
- `micro_live_replay`: input entries `0`, closed `0`.
- `today_desk_replay`: raw/normalized today rows `9/9`, pending/not due `9`.

Verification:

```bash
/Users/mac/.venvs/polymeteo2/bin/python -m pytest \
  tests/test_project_paths_overrides.py \
  tests/test_strategy_risk_layer.py \
  tests/test_city_trust_radar.py \
  tests/test_polymeteo_2_0_tooling_readiness.py \
  tests/test_polymeteo_2_0_strategy_branch_report.py
```

Result: `33 passed`.

## Recommended Next Patches

These are safe candidates for future tasks, ordered by risk/reward.

### Patch 1: Add field normalizers for reports only

Add a module used by reports/replay scripts:

- `normalize_timestamp(row)`
- `normalize_local_date(row)`
- `normalize_bucket_c(row)`

Use it first in Polymeteo 2.0 reports, not live bot decisions.

### Patch 2: Add report warning counters

For nightly/replay/report scripts, collect:

- malformed rows skipped;
- rows missing final fact;
- no-data Herbie rows ignored;
- provisional rows not scored.

Write counters into the output JSON summary.

### Patch 3: Document and enforce fast smoke command

Add `scripts/smoke_polymeteo_2_0.sh` or a Make target that runs the recommended test subset.

### Patch 4: Runtime artifact manifest

Create one canonical doc/table for active runtime files:

- writer script/module;
- reader scripts/modules;
- retention expectation;
- canonical fields.

### Patch 5: Gradual path helper migration

When touching scripts, replace direct `Path("data/...")` and `Path("reports/analysis/...")` with `project_paths` helpers or explicit constants derived from `BASE_DIR`.

## Final Risk Assessment

Current state:

- Operationally usable.
- Shadow analytics are growing in the right direction.
- Technical debt is manageable if we stop adding one-off schema variants.

Biggest risks:

1. Schema drift between old/manual/shadow/live rows.
2. Silent failures in live or semi-live fetch/report paths.
3. Monolith edits in `polymeteo_unified.py` without characterization tests.
4. Large append-only files becoming slow to replay.

Best next move:

Do one small cleanup sprint focused on normalizers + report warning counters + smoke command. That gives stability without touching trading behavior.
