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

The root Python guard is now split into two explicit manifests:

- `config/root_python_runtime_contracts.txt`
- `config/root_python_compatibility_wrappers.txt`

That split is deliberate: a root file is now either a real root runtime
contract or a compatibility alias whose canonical implementation already lives
elsewhere.

## Active Runtime / Operator Entry Surface

These files are operationally sensitive and should not be moved in cleanup
without wrappers, usage review, and smoke coverage.

| Path | Current role | Cleanup stance |
| --- | --- | --- |
| `polymeteo_unified.py` | Main bot/runtime entrypoint | Frozen in place until a formal migration plan exists |
| `bot_minute_runtime.py` | Minute runtime / health compatibility module alias | Treat as active runtime module |
| `runtime_preview_gate.py` | Runtime preview gate compatibility module alias | Active guard surface |
| `run_bot.sh` | Local/manual launcher compatibility wrapper | Root path stays stable; canonical shell lives under `scripts/bin/` |
| `check_health.sh` | Operator health probe compatibility wrapper | Root path stays stable; canonical shell lives under `scripts/bin/` |
| `auto_restart.sh` | Local restart compatibility wrapper | Root path stays stable; canonical shell lives under `scripts/bin/` |
| `restart_bot.sh` | Manual operator restart compatibility wrapper | Root path stays stable; canonical shell lives under `scripts/bin/` |
| `stop_bot.sh` | Manual operator stop compatibility wrapper | Root path stays stable; canonical shell lives under `scripts/bin/` |
| `bot_supervisor.sh` | Local supervisor compatibility wrapper | Root path stays stable; canonical shell lives under `scripts/bin/` |
| `night_runner.py` | Legacy/manual runner compatibility wrapper | Root path stays stable; canonical Python entry now lives under `legacy/` |

## Root Python Support Modules

These are not `project_*.py`, but they are still active code and part of the
 root cognitive load.

| Path | Role |
| --- | --- |
| `bot_route_maps.py` | Bot route wiring compatibility module alias |
| `bot_runtime_helpers.py` | Runtime helper compatibility module alias |
| `card_renderers.py` | Card rendering compatibility module alias |
| `city_reply_context.py` | City reply context compatibility module alias |
| `city_reply_detailed_presenter.py` | Detailed reply presenter compatibility module alias |
| `city_reply_payload.py` | Reply payload compatibility module alias |
| `city_reply_presenter.py` | Reply presenter compatibility module alias |
| `city_reply_semantic_adapter.py` | Reply semantic compatibility module alias |
| `edge_finder.py` | Legacy/manual analysis compatibility wrapper |
| `ltac_canonical_surface.py` | LTAC support compatibility wrapper |
| `ltac_provider.py` | LTAC provider compatibility wrapper |
| `ltac_status.py` | LTAC status compatibility wrapper |
| `telegram_weather_card.py` | Telegram weather card compatibility module alias |
| `text_formatters.py` | Shared formatting compatibility module alias |
| `backtest.py` | Root backtest/manual compatibility wrapper |
| `monitor_llbg.py` | Legacy/manual monitor compatibility wrapper |
| `monitor_ltac.py` | Legacy/manual monitor compatibility wrapper |
| `monitor_ltfm.py` | Legacy/manual monitor compatibility wrapper |
| `multi_monitor.py` | Legacy/manual monitor aggregator compatibility wrapper |

These are relocation candidates only after the root `project_*.py` story is
more mature. For now they are classified, not moved.

## Evidence-Based Remaining Root Support Boundary

The remaining non-`project_*.py` root Python surface is no longer an abstract
"maybe move later" bucket. Current evidence shows three distinct classes.

### 1. Direct live/runtime import contracts

These are imported by active runtime code today and should be treated as
root-stable until a dependency-aware shim migration exists:

- `polymeteo_unified.py` imports:
  `bot_route_maps.py`, `bot_runtime_helpers.py`, `bot_minute_runtime.py`,
  `card_renderers.py`, `city_reply_payload.py`, `ltac_provider.py`,
  `text_formatters.py`
- `project_trade_feed.py` imports `runtime_preview_gate.py`
- `card_renderers.py` imports `telegram_weather_card.py`,
  `city_reply_payload.py`, `text_formatters.py`
- `bot_minute_runtime.py` imports `ltac_provider.py`

Implication: these files are not docs-level cleanup candidates.

### 2. Test-coupled or helper-chain root support

These are not the main canonical runtime path, but they still have real helper
or test consumers and therefore also need a planned shim migration rather than
a blind move:

- `city_reply_context.py`
- `city_reply_detailed_presenter.py`
- `city_reply_presenter.py`
- `city_reply_semantic_adapter.py`
- `ltac_canonical_surface.py`
- `ltac_status.py`

Evidence:

- `city_reply_*` modules import each other directly and are covered by
  `tests/test_city_reply_*`
- `ltac_provider.py` and `scripts/ltac_publish_expected_outputs.py` still use
  `ltac_canonical_surface.py` / `ltac_status.py`
- `tests/test_ltac_provider.py` imports the LTAC root modules directly

Implication: these are support surfaces with real consumers, not free archive
targets.

Update after the current Phase 3 batch:

- `text_formatters.py`
- `card_renderers.py`

now keep the old root paths only as compatibility module aliases, with their
implementations relocated under `core/`.

- `city_reply_context.py`
- `city_reply_payload.py`
- `city_reply_semantic_adapter.py`
- `city_reply_presenter.py`
- `city_reply_detailed_presenter.py`

now keep the old root paths only as compatibility module aliases, with their
implementations relocated under `core/`.

- `ltac_status.py`
- `ltac_provider.py`
- `ltac_canonical_surface.py`

now keep the old root paths only as compatibility module aliases, with their
implementations relocated under `core/`.

### 3. Legacy/manual root entry or analysis surfaces

These are less coupled to the canonical runtime, but they still have explicit
entrypoint or workflow evidence and should be retired only through a controlled
legacy pass:

- `backtest.py`
- `edge_finder.py`
- `monitor_llbg.py`
- `monitor_ltac.py`
- `monitor_ltfm.py`
- `multi_monitor.py`

Evidence:

- `night_runner.py` still calls `backtest.py` and `edge_finder.py`
- `tests/test_weather_parsing.py` imports `monitor_ltfm.py`
- governance/runbook docs still describe the monitor scripts as
  legacy/manual operator surfaces, not deleted residue

Implication: these are candidates for a future legacy-entrypoint pass, not for
the current docs/support cleanup lane.

Update after the current Phase 3 batch:

- `monitor_llbg.py`
- `monitor_ltac.py`
- `monitor_ltfm.py`
- `multi_monitor.py`

now keep the old root paths only as compatibility wrappers, with their
implementations relocated under `legacy/`.

Additional update after the current Phase 3 batch:

- `backtest.py`
- `edge_finder.py`

also now keep the old root paths only as compatibility wrappers, with their
implementations relocated under `legacy/`.

## Root Tracked Documentation / Contracts

The root documentation surface is now narrow and explicit.

Current tracked root docs/contracts are:

- `README.md`
- `CLAUDE.md`
- `integration_status_matrix.csv`

Follow-up verification after the latest Phase 3 batch:

- `scripts/build_server_safe_package.py` no longer hard-codes
  `PROJECT_STATE.md`, `POLYMARKET_GUIDE.md`, `trading_strategy.md`, or
  `model_champion_config.md` as exclusion rules;
- `tests/test_server_safe_package.py` now asserts that the collector bundle
  contains no root markdown docs other than its own generated manifest;
- therefore these root markdown stubs are no longer part of a hidden tooling
  contract and currently survive only as compatibility files plus governance-doc
  references.

The new read-only retirement audit confirmed the pre-removal in-repo state:

- `scripts/root_doc_stub_reference_audit.py`
- `reports/analysis/root_doc_stub_reference_audit.{md,csv,json}`

Pre-removal result: all `18` root markdown compatibility stubs were
`retire_review_candidate`, meaning:

- canonical targets exist;
- no non-doc in-repo consumers remain;
- only docs/governance references are left.

That audit then supported the retirement batch: the root markdown compatibility
stubs were removed after link/path review because no non-doc in-repo consumers
remained.

`integration_status_matrix.csv` is intentionally still root-resident for now:

- no tracked consumer currently references it by path outside governance docs;
- but unlike markdown, CSV compatibility stubs are not safely self-describing
  without changing the data contract;
- therefore it should move only in a dedicated contract decision, not as part
  of a markdown-style relocation batch.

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

## Root Shell Operator Surface

The shell/operator layer is now split into:

- stable operator-facing root entrypoints:
  `./run_bot.sh`, `./check_health.sh`, `./restart_bot.sh`, `./stop_bot.sh`,
  `./bot_supervisor.sh`, `./auto_restart.sh`
- canonical implementations under `scripts/bin/`

This keeps operator commands stable while removing the shell implementation
logic from the root surface itself.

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

Classification is now explicit in
`reports/analysis/project_structure_guard.{json,md}`:

- `generated_runtime_state`:
  `day_state.json`, `day_state_floor.json`, `forecast_history.json`,
  `nearby_stations_result.json`
- `local_operator_log`:
  `bot_restart.log`, `screenlog.0`
- `local_scratch_reference`:
  `20`
- `local_secret_config`:
  `.env`
- root ignored directories are reported separately from file artifacts, so
  `data/`, `runtime/`, `.venv-*`, `archive/`, `backups/`, and similar paths no
  longer blur the file-level classification

Important: these classes are still not auto-delete instructions. They are now
governed enough to support a later local-runtime cleanup pass without guessing.

## Current Root Verdict

The root is still **operationally overloaded but governed**:

- there is no tracked junk in git;
- the allowlisted root Python surface is internally consistent;
- the markdown root compatibility layer has now been retired, leaving only the
  true root docs/contracts (`README.md`, `CLAUDE.md`, `integration_status_matrix.csv`);
- the main structural debt is breadth and mixed responsibility, not random
  tracked garbage.

## Next Safe Cleanup Action

The next safe root cleanup batch should be:

1. review the remaining root contracts and decide which must stay at `/`
   (`README.md`, `CLAUDE.md`, selected support artifacts) versus which can still
   move into a different contract layout later
2. use the new root-noise classes from `project_structure_guard` to decide
   whether any local-only cleanup should move into `local_artifacts/`, be left
   as runtime fallback state, or be archived outside the repo
3. only then plan a small relocation batch with wrappers or no-op moves for
   non-runtime material.
