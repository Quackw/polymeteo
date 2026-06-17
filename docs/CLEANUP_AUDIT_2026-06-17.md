# Cleanup Audit 2026-06-17

Status: first inventory pass for full cleanup before paper-trade fixation.

This audit is read-only evidence. It does not approve deleting, moving, or
renaming active runtime files. It does not enable live trading, change risk,
place orders, or weaken Telegram/live gates.

## Scope

- Local workspace: `/Users/mac/Projects/polymeteo`
- Compatibility path: `/Users/mac/Documents/Погода`
- VPS executor: `root@174.138.0.113:/opt/polymeteo_executor`
- Branch: `codex/paper-brain-quality-frontier`
- Active runtime map: `docs/ACTIVE_RUNTIME_MAP.md`
- Governance: `docs/REPO_GOVERNANCE_CONTRACT.md`

## Current Local State

- Git state: clean.
- Branch state: synced with `origin/codex/paper-brain-quality-frontier`.
- Tracked files: `1928`.
- Total local files: `20192`.
- Local size: about `6.2G`.
- Main local size drivers:
  - `data/`: about `4.9G`
  - `reports/`: about `596M`
  - `logs/`: about `52M`
  - `.git/`: about `36M`
  - `runtime/`: about `21M`
- Python cache files: `1736`.
- `reports/analysis` files: `2106`.
- `data` files: `2603`.
- `logs` files: `34`.

## Current VPS State

- VPS branch: `codex/server-autopower-checkpoint-2026-05-28`.
- VPS head: `e6b0d96`.
- VPS working tree: not clean.
- VPS dirty status lines: `359`.
- VPS total files: `37356`.
- VPS Python cache files: `11583`.
- VPS `reports/analysis` files: `1752`.
- VPS `data` files: `1789`.
- VPS `logs` files: `56`.
- VPS size: about `13G`.

Important: the VPS checkout is an active runtime surface, not a clean clone.
Do not run destructive git cleanup there. Server changes must be audited,
classified, copied back or archived deliberately.

## Existing Guard Evidence

Commands run locally:

```bash
/Users/mac/miniforge3/bin/python3 scripts/project_structure_guard.py
/Users/mac/miniforge3/bin/python3 scripts/docs_inventory.py --no-write --fail-on-governance-gap
/Users/mac/miniforge3/bin/python3 scripts/script_catalog_inventory.py
```

Results:

- Structure guard:
  - `tracked_junk=0`
  - `unexpected_root_python=0`
  - `missing_runtime_contract_entries=0`
  - `missing_compatibility_wrapper_entries=0`
- Docs inventory:
  - `docs=101`
  - `governance_missing=[]`
- Script catalog:
  - tracked scripts: `737`
  - direct catalog: `353`
  - pattern catalog: `225`
  - runner managed: `159`
  - uncataloged: `0`
  - large script review rows: `9`
  - huge script review rows: `0`

## Known Catalog Debt

No tracked scripts are currently uncataloged.

Resolved in this batch:

- `scripts/weather_brain_intraday_replay.py` is cataloged as a read-only
  weather-brain diagnostic board.

## Large Files Requiring Retention Review

Local large files over `50M` include:

- `data/dry_run_feature_log.jsonl`
- `data/parallel_consensus_forecast_history.jsonl`
- `data/thermal_core_bucket_flip_quote_snapshots.jsonl`
- `data/backtest_snapshots/2026-05-15.jsonl`
- `reports/analysis/polymeteo_2_0_yes_lr_replay.json`
- `reports/analysis/qrf_feature_log_shadow.jsonl`
- `reports/analysis/archive/root/thermal_core_historical_backtest.json`
- archived runtime snapshot gz files under `archive/runtime_artifacts/`

These look like history, training, replay, or runtime evidence. They are not
safe delete targets until each has an owner, retention rule, and restore path.

VPS large files are mainly:

- archived runtime artifact gz files;
- quote snapshot journals;
- backtest snapshots;
- quote history journals;
- paper/trading decision journals;
- replay/lesson engine outputs.

These must be handled with retention tooling, not manual deletion.

## Safe-To-Clean Candidates

These are candidates for later dry-run cleanup, not immediate deletion:

- Python caches:
  - local `*.pyc`: `1736`
  - VPS `*.pyc`: `11583`
- local ignored execution caches:
  - `.pytest_cache/`
  - package `__pycache__/` folders
- generated reports already ignored by git, after retention rules are confirmed
- old local logs, after confirming they are not the only evidence for a run
- duplicated archived runtime snapshots, after `scripts/archive_runtime_artifacts.py`
  dry-run confirms retention coverage

## Do-Not-Touch Zones Without Separate Approval

- `.env` and secrets.
- Active VPS services and systemd paths.
- `scripts/thermal_core_live_micro_runner.sh`.
- `polymeteo_unified.py`.
- `data/`, `runtime/`, `monitoring/`, and `logs/` runtime state.
- Telegram watcher behavior.
- Live/risk/order code paths.
- Settlement/truth logic.
- Any server-only modified file until it is classified.

## Paper Chain Status After Latest Repairs

Current evidence from VPS reports:

- strict paper candidates: `0`
- entry-window rows in strict observer: `0`
- active `P0/P1`: none
- Telegram selected/sent/failed: `0/0/0`
- orders sent: `0`
- auto bot: skipped by runner
- live/risk flags: unchanged
- current honest blocker: waiting for the next entry window and quote coverage
  check in that window

The paper chain is currently honest, but not yet producing strict paper
candidates.

## Cleanup Queue

### Batch 1: Catalog And Inventory Closure

- Done for the current tracked script set.
- Re-run script catalog inventory in every cleanup batch.

### Batch 2: Cache Cleanup Dry Run

- Dry-run checkpoint: `docs/CACHE_CLEANUP_DRY_RUN_2026-06-17.md`.
- Local cache candidates:
  - `__pycache__/` directories: `22`
  - `*.pyc` files: `1736`
  - `.pytest_cache/`: `556K`
- VPS cache candidates:
  - `__pycache__/` directories: `1232`
  - `*.pyc` files: `11583`
  - `.pytest_cache/`: `84K`
- Confirmed tracked cache files: `0` locally and `0` on VPS.
- Clean locally first only after approval.
- Repeat on VPS only after confirming no process depends on paths.

### Batch 3: Runtime Artifact Retention Plan

- Run or extend retention inventory for:
  - `archive/runtime_artifacts/`
  - `data/backtest_snapshots/`
  - quote history journals
  - large replay outputs
- Mark each family as keep, rotate, compress, or archive.
- Do not delete raw evidence without a restore path.

### Batch 4: VPS Dirty Tree Reconciliation

- Reconciliation checkpoint:
  `docs/VPS_DIRTY_TREE_RECONCILIATION_2026-06-17.md`.
- Active runtime diff review checkpoint:
  `docs/VPS_ACTIVE_RUNTIME_DIFF_REVIEW_2026-06-17.md`.
- Exported grouped `git status --short` from VPS.
- Current VPS dirty rows: `360`.
- Split into:
  - `236` server-untracked paths that already match local tracked files;
  - `39` server-untracked paths that differ from local tracked files;
  - `66` modified server-tracked paths;
  - `17` server-only or locally untracked paths;
  - `2` deleted backup paths.
- Reviewed highest-risk active runtime/gate diffs:
  - `polymeteo_unified.py`
  - `project_auto_trading_bot.py`
  - `project_thermal_core.py`
  - `runtime_preview_gate.py`
  - `scripts/thermal_core_live_micro_runner.sh`
- Follow-up checkpoint:
  `docs/VPS_PREVIEW_GATE_COPYBACK_STATUS_2026-06-17.md`.
- Preview-gate copyback status: already present locally in
  `gates/project_runtime_preview_gate.py`; focused test passed.
- Follow-up checkpoint:
  `docs/VPS_THERMAL_CORE_COPYBACK_STATUS_2026-06-17.md`.
- Thermal-core copyback status: already present locally in
  `core/project_thermal_core.py`; focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_AUTO_BOT_COPYBACK_STATUS_2026-06-17.md`.
- Auto-bot copyback status: already present locally in
  `trading/project_auto_trading_bot.py`; focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_UNIFIED_RUNTIME_COPYBACK_STATUS_2026-06-17.md`.
- Unified runtime copyback status: local and VPS `polymeteo_unified.py` are
  byte-identical; no copy-back action remains for this file.
- Follow-up checkpoint:
  `docs/VPS_THERMAL_RUNNER_ROTATION_STATUS_2026-06-17.md`.
- Thermal runner/rotation status: local and VPS runner files are byte-identical;
  latest VPS rotation report was apply-mode but rotated `0` files with `0`
  errors.
- Follow-up checkpoint:
  `docs/VPS_SERVER_ONLY_RETENTION_STATUS_2026-06-17.md`.
- Server-only retention status: server `archive/` is evidence/retention storage;
  `polymeteo_unified.py.bak_20260616_startup_delay` differs from current
  runtime and must be kept for now; five misplaced root/script copies are
  now reclassified as misplaced divergent copies after a fresh reference scan.
- Follow-up checkpoint:
  `docs/VPS_WEATHER_BRAIN_7_PHASE_DOC_STATUS_2026-06-17.md`.
- Weather-brain 7-phase server doc status: already preserved locally as
  `docs/archive/WEATHER_BRAIN_7_PHASE_REPAIR_EXECUTION_2026-06-09.md` with a
  historical-snapshot warning; no active-doc copyback needed.
- Follow-up checkpoint:
  `docs/VPS_THERMAL_REQUIRED_FIX_AUDIT_STATUS_2026-06-17.md`.
- Thermal required-fix audit status: server-only script is superseded locally by
  `thermal_core_trade_blocker_action_audit`, `quality_closure_action_plan`, and
  `release_31_readiness_audit`; do not copy back, but keep the VPS copy until
  the server's modified upper-NO critical runner is reconciled.
- Follow-up checkpoint:
  `docs/VPS_THERMAL_CITY_DATA_COMPLETENESS_STATUS_2026-06-17.md`.
- Thermal city-data completeness status: server-only script is superseded
  locally by `city_passport_matrix` and downstream city repair/readiness boards;
  do not copy back.
- Follow-up checkpoint:
  `docs/VPS_SOURCE_RUNTIME_REPAIR_WORKLIST_TEST_STATUS_2026-06-17.md`.
- Source runtime repair worklist server-only test status: superseded locally by
  the split source-runtime repair test suite; focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_WEATHER_BRAIN_QUALITY_REPAIR_TEST_STATUS_2026-06-17.md`.
- Weather-brain quality repair server-only test status: superseded locally by
  the split quality-repair action-board test suite; focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_STRICT_PAPER_DIAGNOSTICS_TEST_STATUS_2026-06-17.md`.
- Strict paper diagnostics server-only test status: superseded locally by the
  split strict-paper diagnostic test suite; focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_TELEGRAM_BLOCKER_TEST_STATUS_2026-06-17.md`.
- Telegram blocker server-only test status: superseded locally by the split
  Telegram blocker-board test suite; focused tests passed. The server-only test
  queue from `docs/VPS_SERVER_ONLY_RETENTION_STATUS_2026-06-17.md` is now fully
  classified.
- Follow-up checkpoint:
  `docs/VPS_MISPLACED_COPY_REFERENCE_SCAN_2026-06-17.md`.
- Misplaced copy reference scan status: no active tracked repo, systemd, or cron
  references were found for the five misplaced paths, but fresh hashes show
  they are divergent from canonical counterparts, so they are not immediate
  delete candidates.
- Follow-up checkpoint:
  `docs/VPS_TEMPERATURE_CORE_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- Temperature core misplaced copy review: root `temperature_core_audit_board.py`
  is a stale misplaced copy; canonical `scripts/temperature_core_audit_board.py`
  is active-runner referenced and has newer source conflict resolution
  hardening. Focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_STRICT_PAPER_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- Strict paper misplaced copy review: root
  `weather_brain_strict_paper_signal_board.py` is a stale monolithic misplaced
  copy; canonical `scripts/weather_brain_strict_paper_signal_board.py` is
  active-runner referenced and has the current split diagnostic surface.
  Focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_STRICT_PAPER_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- Strict paper misplaced root test review:
  `test_weather_brain_strict_paper_signal_board.py` is a stale monolithic
  misplaced test copy; current local strict-paper coverage is split and broader.
  Focused tests passed.
- Follow-up checkpoint:
  `docs/VPS_GO_NO_GO_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- Go/no-go misplaced test review:
  `scripts/test_weather_brain_go_no_go_control_board.py` is a stale misplaced
  test copy; current local go/no-go coverage is split and broader. Focused
  tests passed.
- Follow-up checkpoint:
  `docs/VPS_PAPER_TRADE_SIMULATOR_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- Paper trade simulator misplaced test review:
  `scripts/test_weather_brain_paper_trade_simulator.py` is a stale misplaced
  test copy; current local paper simulator coverage is split and broader. A
  local post-window diagnostic-label mismatch was repaired. Focused tests
  passed.
- Follow-up checkpoint:
  `docs/VPS_RUNTIME_TRUTH_CHECK_2026-06-17_1426Z.md`.
- VPS runtime truth after misplaced-copy review: VPS health is ok, strict paper
  candidates remain 0, strict Telegram selected/sent/failed remains 0/0/0, and
  go/no-go remains `wait_supported_rows`. Source-quality now has one controlled
  P2 SBGR clean-sample lane at 5/6, so the next action is wait for the next
  source refresh rather than code repair.
- Current classification: these server diffs are not casual cleanup targets;
  most reviewed changes look like protective runtime hardening, but they need
  focused copy-back/tests before local adoption.
- Copy back or document any server-only active code before any cleanup.

### Batch 5: Final Verification

- `git status --short`
- `/Users/mac/miniforge3/bin/python3 -m pytest <focused cleanup tests>`
- `bash scripts/runner_safety_smoke.sh`
- `bash scripts/money_weather_brain_smoke.sh`
- VPS health board
- strict window observer
- go/no-go board

## Current Verdict

Local git is clean and governed. The active paper chain is safe and honest.
The whole project is not yet perfectly clean because:

- the VPS checkout has substantial dirty state;
- runtime/history data is large and lacks a fully applied retention decision;
- cache cleanup has only been dry-run inventoried, not executed;
- generated report/data/log families need formal retention rules before
  deletion.
