# Script Catalog

## Foundation consolidation — 2026-09-08

| Script | Role | Scope |
| --- | --- | --- |
| `work/build_foundation_inventory_v1.py` | Manual read-only asset/schema/source index | Bounded file walk and static parsing; no model imports, checkpoint deserialization, secret values or runtime changes. |
| `work/assemble_foundation_registry_v1.py` | Manual foundation registry builder | Joins frozen inventories, versions and feature declarations; writes an isolated research directory, never grants training/trading permission. |

This catalog defines safe script classes. It is intentionally conservative:
active runner paths stay where they are until wrappers and tests prove a move is
safe.

`scripts/script_catalog_inventory.py` also reports script LOC, total script
size, and the largest tracked scripts. These fields are bloat-planning signals
only; large scripts still need owner/API review and smoke coverage before any
split, relocation, or deletion.

| Script path | Status | Owner | Safe to run? | Invoked by cron/systemd? | Notes |
| --- | --- | --- | --- | --- | --- |
| `scripts/thermal_core_live_micro_runner.sh` | active_entrypoint | ops | yes, operator/server only | yes | Main VPS runner; do not relocate in Phase 1. |
| `scripts/bin/check_health.sh` | active_runtime_helper | ops | yes | no | Canonical local/runtime health-check implementation; root `./check_health.sh` is a compatibility wrapper. |
| `scripts/bin/run_bot.sh` | operator_control | ops | no, operator only | no | Canonical local manual launcher; root `./run_bot.sh` is a compatibility wrapper. |
| `scripts/bin/stop_bot.sh` | operator_control | ops | no, operator only | no | Canonical local stop helper; root `./stop_bot.sh` is a compatibility wrapper. |
| `scripts/bin/restart_bot.sh` | operator_control | ops | no, operator only | no | Canonical local restart helper; root `./restart_bot.sh` is a compatibility wrapper. |
| `scripts/bin/bot_supervisor.sh` | legacy_manual_entrypoint | ops | no, operator only | no | Canonical local supervisor loop; root `./bot_supervisor.sh` is a compatibility wrapper. |
| `scripts/bin/auto_restart.sh` | legacy_manual_entrypoint | ops | no, operator only | no | Canonical local auto-restart wrapper over the supervisor loop; root `./auto_restart.sh` is a compatibility wrapper. |
| `scripts/money_weather_brain_smoke.sh` | active_entrypoint | ops/test | yes | no | Canonical weather-brain smoke. |
| `scripts/runner_safety_smoke.sh` | active_entrypoint | ops/test | yes | no | Telegram/runner safety smoke. |
| `scripts/repo_hygiene_audit.py` | active_audit | ops/hygiene | yes | no | Read-only global repo hygiene audit. |
| `scripts/repo_hygiene_status_board.py` | active_audit | ops/hygiene | yes | no | Read-only aggregate hygiene status across repo, scripts, docs, tests, reports, packages, and root wrappers. |
| `scripts/root_module_dependency_migration_plan.py` | active_audit | ops/hygiene | yes | no | Dry-run dependency migration planner for root `project_*.py` relocation blockers. |
| `scripts/root_module_graph_migration_plan.py` | active_audit | ops/hygiene | yes | no | Dry-run graph/blast-radius planner for Phase 3 root module migrations. |
| `scripts/root_module_usage_audit.py` | active_audit | ops/hygiene | yes | no | Read-only usage/reachability audit for root `project_*.py` modules. |
| `scripts/root_module_relocation_plan.py` | active_audit | ops/hygiene | yes | no | Dry-run relocation planner for non-active root `project_*.py`; never moves files. |
| `scripts/root_module_wrapper_lifecycle_plan.py` | active_audit | ops/hygiene | yes | no | Dry-run lifecycle planner for root compatibility wrappers; never deletes wrappers. |
| `scripts/root_doc_stub_reference_audit.py` | active_audit | ops/hygiene | yes | no | Read-only reference audit for root markdown compatibility stubs; identifies `retire_review_candidate` stubs only when no non-doc in-repo consumers remain. |
| `scripts/docs_inventory.py` | active_audit | ops/hygiene | yes | no | Read-only docs inventory for governance, stale-doc and documentation bloat review. |
| `scripts/tests_inventory.py` | active_audit | ops/hygiene | yes | no | Read-only tests inventory for governance coverage and test-suite bloat review. |
| `scripts/reports_analysis_inventory.py` | active_audit | ops/hygiene | yes | no | Read-only reports/analysis inventory and retention classifier. |
| `scripts/reports_analysis_archive_plan.py` | active_audit | ops/hygiene | yes | no | Dry-run reports/analysis archive planner; never moves or deletes files. |
| `scripts/reports_analysis_consumer_reference_review.py` | active_audit | ops/hygiene | yes | no | Dry-run review planner for report paths with tracked consumer references; never moves or deletes files. |
| `scripts/reports_analysis_script_consumer_review.py` | active_audit | ops/hygiene | yes | no | Dry-run review planner joining report consumer references with script catalog coverage; never moves or deletes files. |
| `scripts/reports_analysis_archive_apply.py` | retention_helper | ops/hygiene | dry-run yes; execute manual only | no | Controlled reports/analysis archiver; moves only move-ready rows with explicit `--execute`. |
| `scripts/script_catalog_inventory.py` | active_audit | ops/hygiene | yes | no | Read-only inventory of tracked scripts and catalog coverage. |
| `scripts/script_bloat_review_plan.py` | active_audit | ops/hygiene | yes | no | Dry-run review queue for large/huge scripts; never moves, splits, or deletes files. |
| `scripts/script_split_review.py` | active_audit | ops/hygiene | yes | no | Read-only API/split review for one large script; parses AST and writes diagnostics only. |
| `scripts/package_module_inventory.py` | active_audit | ops/hygiene | yes | no | Read-only package module bloat/reachability inventory. |
| `scripts/package_cleanup_review_plan.py` | active_audit | ops/hygiene | yes | no | Dry-run review plan for package bloat/orphan cleanup candidates. |
| `scripts/package_module_api_review.py` | active_audit | ops/hygiene | yes | no | Read-only public API map for one package cleanup candidate. |
| `scripts/package_module_split_map.py` | active_audit | ops/hygiene | yes | no | Read-only owner/split map for large package cleanup candidates. |
| `scripts/aerosol_context_shadow.py` | shadow_observer | weather-sources/research | yes, shadow-only | yes | CAMS aerosol/dust context collector; writes observation evidence only. |
| `scripts/aviation_weather_enrichment.py` | shadow_enrichment | weather-sources/research | yes, shadow-only | yes | Cutoff-safe aviation enrichment; does not alter trade paths. |
| `scripts/aviation_weather_shadow.py` | shadow_observer | weather-sources/research | yes, paper-only | yes | Incremental aviation fifth-layer observer used by shadow services. |
| `scripts/city_market_movement_profile.py` | analysis_report | market/research | yes, read-only | no | Builds per-city quote movement profiles without selecting trades. |
| `scripts/degree_transition_shadow_adapter.py` | shadow_adapter | weather-core/research | yes, paper-only | yes | Large prospective adapter over temperature ladder JSONL; keep path stable until split review. |
| `scripts/himawari_cloud_shadow.py` | shadow_observer | weather-sources/research | yes, shadow-only | yes | Himawari cloud-change collector for Asian stations; no trade permission. |
| `scripts/marine_context_shadow.py` | shadow_observer | weather-sources/research | yes, shadow-only | yes | SST, tide, and sea-breeze context collector. |
| `scripts/paper_lifecycle_counterfactual_shadow.py` | simulation_paper | paper/research | yes, paper-only | no | Joins causal paper lifecycle and grouped counterfactual evidence. |
| `scripts/paper_signal_accountant.py` | paper_accounting | paper/ops | yes, paper-only | yes | Three-contour accountant for observed weather-market signals. |
| `scripts/paper_signal_settlement_reconciler.py` | paper_closeout | paper/ops | yes, paper-only | yes | Appends official settlement outcomes to the paper ledger. |
| `scripts/parallel_paper_portfolios.py` | simulation_paper | paper/research | yes, paper-only | no | Compares alternative paper portfolios without touching live systems. |
| `scripts/replay_aviation_weather_control_cases.py` | simulation_replay | weather-sources/research | yes, read-only | no | Deterministic aviation-weather control-case replay. |
| `scripts/replay_compact_portfolio_causal.py` | simulation_replay | paper/research | yes, read-only | no | Causal execution replay over immutable captured books. |
| `scripts/replay_degree_transition_control_cases.py` | simulation_replay | weather-core/research | yes, read-only | no | Deterministic degree-transition control-case replay. |
| `scripts/replay_july24_five_city_forensics.py` | simulation_replay | weather-core/research | yes, read-only | no | Historical five-city forensic replay; output is generated evidence. |
| `scripts/replay_july28_safe_exit_cases.py` | simulation_replay | weather-core/research | yes, read-only | no | Deterministic safe-exit control-case replay. |
| `scripts/shadow_quote_cache_relay.py` | shadow_validation | market/ops | yes, shadow-only | no | Validates staged quote caches and never replaces the working cache. |
| `scripts/validate_market_control_cases.py` | validation_guard | ops/hygiene | yes | no | Validates durable market control-case schema and evidence fields. |
| `scripts/validate_official_loss_learning_cases.py` | validation_guard | ops/hygiene | yes | no | Validates permanent official-loss learning cases. |
| `scripts/verify_runtime_orientation.py` | runtime_guard | ops/deploy | yes, read-only | no | Verifies the intended runtime host and repository target. |
| `scripts/verify_temperature_ladder_capture.py` | runtime_guard | weather-sources/ops | yes, read-only | yes | Structural health check used by ladder-capture services. |
| `scripts/weather_city_variable_coverage.py` | analysis_report | weather-sources/research | yes, read-only | no | Builds an honest per-city variable coverage matrix. |
| `scripts/weather_event_shadow.py` | shadow_observer | weather-sources/ops | yes, shadow-only | yes | Fast market-free weather-event observer. |
| `scripts/weather_market_inertia_pre_signal_radar.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Pre-signal quote radar; records evidence without promotion or orders. |
| `scripts/weather_storm_context_pull.py` | shadow_sync | weather-sources/ops | yes, read-only pull | yes | Pulls restricted storm-context JSON from the compute host. |
| `scripts/weather_storm_context_shadow.py` | shadow_observer | weather-sources/research | yes, shadow-only | yes | Radar and lightning context collector; no trading permission. |
| `scripts/world_cloud_shadow.py` | shadow_observer | weather-sources/research | yes, shadow-only | yes | GOES/EUMETView cloud-change collector outside Himawari coverage. |
| `scripts/weather_brain_decision_board.py` | active_board | weather-brain | yes | yes | Active board path used by runner. |
| `scripts/weather_brain_strategy_alignment_board.py` | active_board | weather-brain | yes | yes | Active board path used by runner. |
| `scripts/weather_brain_pre_flip_alert_board.py` | active_board | weather-brain | yes | yes | Active board path used by runner. |
| `scripts/weather_brain_paper_trade_simulator.py` | active_board | weather-brain | yes | yes | Active paper simulator. |
| `scripts/weather_brain_no_entry_pnl_frontier_board.py` | active_board | weather-brain/ops | yes, read-only | no | Daily no-entry/PnL frontier board; explains why current paper movement is missing or blocked without changing Telegram, live, risk, orders, or paper permissions. |
| `scripts/weather_brain_no_paper_conveyor_board.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only NO-only paper conveyor board; explains current collection, next-window, late, after-fact, price, and brain states without changing Telegram, live, risk, orders, or paper permissions. |
| `scripts/weather_brain_paper_outcome_watcher.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only watcher for paper simulator outcomes and go/no-go wait state; reports newly closed paper rows and never sends Telegram, places orders, changes risk, or toggles live flags. |
| `scripts/weather_brain_near_support_blocker_board.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only near-support blocker board for zero-supported paper states; ranks nearly supported rows, reports trial rows separately from true support, and never sends Telegram, places orders, changes risk, toggles live flags, or changes paper permissions. |
| `scripts/weather_brain_paper_trade_permissions.py` | board_helper | weather-brain | yes, library/helper | no | Pure paper-simulator permission and diagnostic policy helpers; no runner, TG, live, or output side effects. |
| `scripts/weather_brain_paper_trade_summary.py` | board_helper | weather-brain | yes, library/helper | no | Pure paper-simulator aggregate summary helper; no runner, TG, live, or output side effects. |
| `scripts/weather_brain_missed_opportunity_closeout_board.py` | active_board | weather-brain | yes | yes | Diagnostic-only missed-opportunity closeout. |
| `scripts/weather_brain_supported_closeout_diagnostic_board.py` | active_board | weather-brain | yes | yes | Strict/soft supported closeout board. |
| `scripts/weather_brain_parallel_hardening_support.py` | board_helper | weather-brain | yes, library/helper | no | Pure row-building helper layer for the parallel hardening board; no runner, Telegram, live, risk, or order side effects. |
| `scripts/weather_brain_soft_support_control_board.py` | active_board | weather-brain | yes | yes | Soft evidence governance; not TG/live promotion. |
| `scripts/weather_brain_soft_support_helpers.py` | board_helper | weather-brain | yes, library/helper | no | Pure soft-support board helper/render layer; preserves the active control-board path while keeping money-lane shaping and markdown rendering side-effect free. |
| `scripts/weather_brain_quality_repair_action_board.py` | active_board | weather-brain | yes | yes | Read-only weather-brain repair-priority board. |
| `scripts/weather_brain_quality_repair_action_support.py` | board_helper | weather-brain | yes, library/helper | no | Pure helper layer for quality-repair action priority shaping, probability-context downgrades, operator-focus compaction, and markdown field definitions; preserves the active board path while moving read-only action assembly out of the entry script. |
| `scripts/weather_brain_quality_repair_helpers.py` | board_helper | weather-brain | yes, library/helper | no | Pure helper layer for quality-repair action shaping; keeps the active repair board path stable while splitting read-only source/calibration/probability helper logic out of the entry script. |
| `scripts/source_runtime_repair_worklist_support.py` | board_helper | source-repair | yes, library/helper | no | Pure helper layer for runtime source-repair lane classification, clearance filtering, summary assembly, and markdown/CSV rendering; preserves the active worklist path while moving read-only source-tail logic out of the runner-managed script. |
| `scripts/weather_brain_source_reliability_drilldown_support.py` | board_helper | weather-brain | yes, library/helper | no | Pure helper layer for source-reliability drilldown payload assembly, runtime/source clearance shaping, replay priority wiring, and row serialization; preserves the active board path while moving heavy read-only source-tail orchestration out of the runner-managed board script. |
| `scripts/weather_brain_go_no_go_control_board.py` | active_board | weather-brain | yes | yes | Read-only go/no-go board. |
| `scripts/weather_brain_go_no_go_basics.py` | board_helper | weather-brain | yes, library/helper | no | Pure utility layer for go/no-go board JSON loading, row grouping, numeric coercion, and money-lane scope helpers; preserves the active board path while shrinking review surface without changing runner behavior. |
| `scripts/weather_brain_go_no_go_helpers.py` | board_helper | weather-brain | yes, library/helper | no | Pure helper layer for go/no-go board watchlist, stage, counter-share, and timing-suppressed quality-repair shaping; no runner, Telegram, or output side effects. |
| `scripts/weather_brain_go_no_go_watch_focus_detail.py` | board_helper | weather-brain | yes, library/helper | no | Pure watch-focus classifier for go/no-go current/post-timing blocker interpretation; preserves board behavior while moving the large decision tree out of the shared helper module. |
| `scripts/weather_brain_go_no_go_quality_state.py` | board_helper | weather-brain | yes, library/helper | no | Pure quality/source-state classifier for the go/no-go board; isolates source downgrades, timing-suppressed repairs, and background-vs-active repair shaping without changing the active board path. |
| `scripts/weather_brain_go_no_go_summary_payload.py` | board_helper | weather-brain | yes, library/helper | no | Pure summary/compatibility-payload builder for the go/no-go board; keeps the active board path stable while moving large read-only output assembly out of the entry script. |
| `scripts/weather_brain_go_no_go_watch_summary.py` | board_helper | weather-brain | yes, library/helper | no | Pure watchlist-summary helper for current money-lane, model-quality-only, and post-timing go/no-go counters; keeps the active board path stable while shrinking review surface. |
| `scripts/weather_brain_go_no_go_watch_focus_post_timing.py` | board_helper | weather-brain | yes, library/helper | no | Pure post-timing watch-focus decision tree for go/no-go current watchlist rows; preserves the active watch-focus helper path while moving the largest post-window blocker classification logic out of the shared module. |
| `scripts/weather_brain_intraday_replay.py` | diagnostic_board | weather-brain | yes, read-only | no | Reconstructs weather-brain intraday decisions from existing journals; writes replay diagnostics only and never sends Telegram, places orders, changes risk, or toggles live flags. |
| `scripts/weather_brain_strict_paper_signal_board.py` | active_board | weather-brain | yes | yes | Strict signal diagnostic board. |
| `scripts/weather_brain_strict_window_observer.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only strict paper window observer; summarizes existing strict/go-no-go reports and never sends Telegram, places orders, changes risk, or toggles live flags. |
| `scripts/weather_brain_strict_window_blocker_board.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only strict-window blocker board; explains why open strict windows still produce zero candidates and never sends Telegram, places orders, changes risk, toggles live flags, or changes paper permissions. |
| `scripts/weather_brain_strict_evidence_quality_board.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only evidence-quality board for blocked strict paper rows; joins brain/source/market/strategy/pre-flip evidence and never sends Telegram, places orders, changes risk, toggles live flags, changes gates, or changes paper permissions. |
| `scripts/weather_brain_strict_source_freshness_worklist.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only source/freshness worklist for strict evidence blockers; narrows source warning rows to concrete repair lanes and never sends Telegram, places orders, changes risk, toggles live flags, changes gates, or changes paper permissions. |
| `scripts/weather_brain_strict_probability_surface_worklist.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only probability-surface worklist for strict evidence blockers; joins fallback/Herbie probability, market, and observed-trace context and never sends Telegram, places orders, changes risk, toggles live flags, changes gates, or changes paper permissions. |
| `scripts/weather_brain_strict_strategy_signal_worklist.py` | active_board | weather-brain/ops | yes, read-only | no | Read-only strategy/pre-signal worklist for strict evidence blockers; explains strategy bucket, weather-brain, observed-trace, and pre-flip conflicts and never sends Telegram, places orders, changes risk, toggles live flags, changes gates, or changes paper permissions. |
| `scripts/weather_brain_strict_signal_board_support.py` | board_helper | weather-brain | yes, library/helper | no | Pure helper layer for strict paper signal board watch-focus and timing summary shaping; no runner, Telegram, live, risk, or order side effects. |
| `scripts/weather_brain_strict_signal_payload.py` | board_helper | weather-brain | yes, library/helper | no | Pure payload/blocker assembly helper for strict paper signal rows; keeps the active board path stable while moving Telegram-watch candidate shaping out of the entry script. |
| `scripts/weather_brain_strict_signal_candidate_helpers.py` | board_helper | weather-brain | yes, library/helper | no | Pure helper layer for strict signal candidate blocker subclassing, next-action shaping, and bucket delta passthrough; no runner, Telegram, live, or output side effects. |
| `scripts/weather_brain_strict_paper_telegram_watcher.py` | active_entrypoint | weather-brain/ops | yes, with policy | yes | Strict paper Telegram watcher; do not relocate in Phase 1. |
| `scripts/weather_brain_telegram_gate_audit.py` | active_board | weather-brain/ops | yes | yes | Telegram gate audit. |
| `scripts/vps_health_board.py` | active_board | ops | yes | yes | VPS health board. |
| `scripts/pnl_collection_readiness_board.py` | active_board | ops/weather-brain | yes, read-only | no | Read-only lightweight PnL collection readiness board; separates active paper/passport collection blockers from stale legacy diagnostics without changing live flags, risk, Telegram gates, or orders. |
| `scripts/vps_health_outputs.py` | board_helper | ops | yes, library/helper | no | Pure output and board-snapshot helper layer for VPS health; no service restarts, live flags, risk, or order side effects. |
| `scripts/vps_process_pressure.py` | board_helper | ops | yes, library/helper | no | Read-only process pressure classification helper for VPS health; groups top CPU/memory processes by runtime role without changing services, live flags, risk, or order side effects. |
| `scripts/bot_runner.sh` | legacy_manual_entrypoint | ops | no, operator only | no | Legacy unified bot launcher; defaults Telegram listener/outbound off and mute on. |
| `scripts/bot_safe_current_runner.sh` | retired_entrypoint | ops | yes, no-op | no | Hard-stop supervisor shim; exits after logging disabled status. |
| `scripts/restart_bot.sh` | operator_control | ops | no, operator only | no | Terminates local `polymeteo_unified.py` processes; do not run as cleanup. |
| `scripts/thermal_core_upper_no_critical_runner.sh` | active_report_runner | thermal-core/ops | yes, report-only operator/server | case-by-case | Dedicated upper-NO report refresh loop; forces live/money flags off. |
| `scripts/ltac_run_with_venv.sh` | active_runtime_helper | ltac/ops | yes, systemd only | yes | LTAC venv launcher referenced by LTAC systemd units. |
| `scripts/ltac_tmax_models.py` | analysis_helper | ltac/research | yes, library/helper | no | LTAC Tmax model/rule evaluation helpers re-exported by `ltac_tmax_analysis.py`. |
| `scripts/ltac_tmax_daily_features.py` | analysis_helper | ltac/research | yes, library/helper | no | Pure LTAC local-day aggregation, correlation, seasonality, and data-quality helpers used by `ltac_tmax_analysis.py`; no network, model-fit, or runtime side effects. |
| `scripts/ltac_today_nowcast_models.py` | policy_helper | ltac/ops | yes, library/helper | no | LTAC today-nowcast history/model/metric helpers re-exported by `ltac_today_nowcast.py`; no live ingest or output side effects. |
| `scripts/ltac_today_nowcast_operational_helpers.py` | policy_helper | ltac/ops | yes, library/helper | no | Pure LTAC current-day observation, checkpoint-row, scenario, and live-adjustment helpers used by `ltac_today_nowcast.py`; no model-fit or publish-output side effects. |
| `scripts/ltac_operational_nowcast_helpers.py` | analysis_helper | ltac/research | yes, library/helper | no | Pure LTAC operational feature enrichment, descriptive summaries, and report/output helpers used by `ltac_operational_nowcast.py`; no raw-source fetch, model-fit orchestration, or runtime side effects. |
| `scripts/ltac_quality_improvement_reporting.py` | analysis_helper | ltac/research | yes, library/helper | no | Pure LTAC quality-pass summary, peak-rule, metric, and report/output helpers used by `ltac_quality_improvement_pass.py`; preserves legacy forecast-quality import contract by leaving `fit_predict_checkpoint` in the main script. |
| `scripts/ltac_contract_support.py` | policy_helper | ltac/ops | yes, library/helper | no | Pure LTAC contract coverage/date/mask helper layer used by `ltac_contract_layer.py`; no canonical-path writes, publish side effects, or live model orchestration. |
| `scripts/ltac_postnoon_modeling.py` | analysis_helper | ltac/research | yes, library/helper | no | Pure LTAC 14:00 checkpoint feature engineering, artifact fitting/prediction, feature ranking, and rolling dataset/model helpers used by `ltac_postnoon_rolling.py` and related LTAC analysis/publish scripts; no live current-day orchestration or output side effects. |
| `scripts/ltac_postnoon_operational_helpers.py` | policy_helper | ltac/ops | yes, library/helper | no | Pure post-noon LTAC checkpoint/rolling/adjustment helpers used by `ltac_postnoon_rolling.py`; no live ingest or output side effects. |
| `scripts/ltac_forecast_quality_outputs.py` | analysis_helper | ltac/research | yes, library/helper | no | Pure LTAC forecast-quality report/output helpers used by `ltac_forecast_quality_upgrade.py`; no dataset-building, model-fit, or summary-selection side effects. |
| `scripts/polymeteo_deploy_smoke.sh` | active_deploy_helper | ops/deploy | yes | yes, deploy docs | Deployment smoke gate; compiles core paths and runs live-executor safety tests. |
| `scripts/polymeteo_run_foreground.sh` | active_entrypoint | ops/live-runtime | yes, service/operator only | yes | Canonical foreground launcher referenced by polymeteo systemd units. |
| `scripts/polymeteo_server_parity_sync.sh` | deploy_helper | ops/deploy | no, operator only | no | Manual remote parity sync; may install packages/restart services on remote host. |
| `scripts/project_quality_gate.sh` | active_quality_gate | ops/test | yes | no | Reviewer-facing local/staging quality gate; calls deploy smoke. |
| `scripts/moscow_archive_readiness_outputs.py` | analysis_helper | source-repair | yes, library/helper | no | Pure Moscow archive coverage/readiness/render helper layer used by archive readiness scripts; no downloads, source merges, or runtime write orchestration side effects. |
| `scripts/run_polymeteo2_conda_herbie.sh` | runtime_helper | weather-core/research | yes, wrapper only | no | Herbie/xarray conda runner with cache paths outside repo. |
| `scripts/run_polymeteo2_python.sh` | runtime_helper | weather-core/research | yes, wrapper only | no | Polymeteo 2.0 Python venv runner. |
| `scripts/run_polymeteo_unified.sh` | legacy_manual_entrypoint | ops | no, operator only | docs/manual | Legacy unified bot launcher; defaults Telegram listener/outbound off and mute on. |
| `scripts/start_alerter.sh` | legacy_alert_entrypoint | ops/alerts | no, operator only | no | Starts legacy signal alerter loop unless runtime kill switches are present. |
| `scripts/thermal_core_upper_no_watch_only_loop.sh` | watch_only_runner | thermal-core/research | yes, report-only operator | no | Watch-only upper-NO loop; sets early alerts off and never enables live money. |
| `scripts/build_taipei_repair_state.py` | repair_report | ops/repair | yes | no | Read-only Taipei repair state report. |
| `scripts/build_thin_base_forward_snapshot_repair.py` | repair_report | ops/repair | yes | no | Read-only thin-base forward snapshot repair report. |
| `scripts/iem_asos_backfill_audit.py` | repair_backfill_audit | ops/repair | yes, read-only | no | Builds safe IEM ASOS archive/backfill plan. |
| `scripts/iem_asos_backfill_fetcher.py` | repair_backfill_fetcher | ops/repair | dry-run yes; execute manual only | no | Controlled IEM ASOS fetcher; `--execute` only for small manual batches. |
| `scripts/open_meteo_previous_runs_backfill.py` | repair_backfill | ops/repair | dry-run/report yes; merge manual only | no | Builds Forecast Error Memory anchors; mutates daily archive only with explicit merge flag. |
| `scripts/polymeteo_2_0_herbie_historical_backfill.py` | research_backfill | weather-core/research | no, operator only | no | Incremental Herbie historical shadow backfill with network/cache side effects. |
| `scripts/run_city_health_repair_audit.py` | repair_audit | ops/repair | yes | no | Read-only all-city health matrix and repair plan. |
| `scripts/run_red_city_repair_batch.py` | repair_batch | ops/repair | no, operator only | no | Runs conservative red-city research refresh commands; no live permission changes. |
| `scripts/run_thin_base_history_source_backfill.py` | repair_backfill_orchestrator | ops/repair | no, operator only | no | Orchestrates thin-base history/source evidence backfill; may perform network reads. |
| `scripts/thermal_core_upper_no_early_backfill.py` | evidence_backfill | thermal-core/repair | yes | no | Backfills legacy upper-NO paper rows into separate evidence journal, not native executor history. |
| `scripts/all_city_no_probe_scanner.py` | data_probe | quant-intel/research | no, operator only | no | Controlled all-city NO probe scanner; may fetch live market quotes and writes diagnostics only. |
| `scripts/asian_history_scraper.py` | data_backfill | quant-memory/research | no, operator only | no | Slow resumable hourly-history backfill; decoupled from live bot. |
| `scripts/export_operator_lessons.py` | data_export | ops/research | yes | no | Shadow-only export of operator lesson casebook to structured JSON. |
| `scripts/fetch_ecmwf_ai_shadow_cache.py` | data_fetcher | weather-core/research | no, operator only | no | ECMWF AI shadow-cache fetcher; network/cache side effects only. |
| `scripts/fetch_ltfm_iem_slow.py` | data_fetcher | quant-memory/research | no, operator only | no | Slow LTFM IEM raw fetcher; writes raw data/status files. |
| `scripts/polymeteo_2_0_herbie_probe.py` | data_probe | weather-core/research | no, operator only | no | Shadow-only Herbie metadata/download probe. |
| `scripts/probe_austin_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for KAUS; writes diagnostics/raw samples. |
| `scripts/probe_busan_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for RKPK; writes diagnostics/raw samples. |
| `scripts/probe_dallas_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for KDAL; writes diagnostics/raw samples. |
| `scripts/probe_los_angeles_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for KLAX; writes diagnostics/raw samples. |
| `scripts/probe_milan_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for LIMC; writes diagnostics/raw samples. |
| `scripts/probe_nyc_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for KLGA; writes diagnostics/raw samples. |
| `scripts/probe_seattle_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for KSEA; writes diagnostics/raw samples. |
| `scripts/probe_shenzhen_wu_source_conflict.py` | source_probe | source-repair | yes | no | Local closeout evidence summary for Shenzhen WU source conflicts. |
| `scripts/probe_shenzhen_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for ZGSZ; writes diagnostics/raw samples. |
| `scripts/probe_taipei_cwa_46692_endpoint.py` | source_probe | source-repair | no, operator only | no | Read-only public CWA endpoint probe for Taipei source work. |
| `scripts/probe_taipei_cwa_historyapi_connector.py` | source_probe | source-repair | no, operator only | no | Read-only CWA open-data connector probe for Taipei source work. |
| `scripts/probe_thin_base_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | Evidence-only WU settlement probe for thin-base cities. |
| `scripts/probe_wellington_wu_web_settlement.py` | settlement_probe | source-repair | no, operator only | no | WU-web settlement probe for NZWN; writes diagnostics/raw samples. |
| `scripts/backtest_engine.py` | simulation_backtest | research | yes | no | Read-only historical replay backtest for physical Polymeteo risk filters. |
| `scripts/fast_warm_repricing_backtest.py` | simulation_backtest | thermal-core/research | yes | no | Read-only fast-warm repricing/ladder replay. |
| `scripts/polymeteo_2_0_historical_replay.py` | simulation_replay | weather-core/research | yes | no | Shadow-only historical city-day replay; no live signal changes. |
| `scripts/polymeteo_2_0_micro_live_replay.py` | simulation_replay | weather-core/research | yes | no | Analytics-only replay of logged micro-live entries. |
| `scripts/polymeteo_2_0_no_avoid_replay.py` | simulation_replay | weather-core/research | yes | no | Shadow replay for NO/avoid opportunities. |
| `scripts/polymeteo_2_0_no_strategy_replay.py` | simulation_replay | weather-core/research | yes | no | Risk-unit replay for closed shadow NO candidates. |
| `scripts/polymeteo_2_0_today_desk_replay.py` | simulation_replay | weather-core/research | yes | no | Append-only closeout/replay for Today Strategy Desk rows. |
| `scripts/polymeteo_2_0_yes_lr_replay.py` | simulation_replay | weather-core/research | yes | no | Shadow-only YES ladder closeout/replay scoreboard. |
| `scripts/polymeteo_2_0_historical_replay.py` | simulation_replay | weather-core/research | yes | no | Shadow-only historical city-day replay joining snapshots, Herbie surfaces, and operator lesson casebook. |
| `scripts/polymeteo_2_0_historical_replay_outputs.py` | simulation_helper | weather-core/research | yes, library/helper | no | Pure JSON/CSV/markdown/jsonl output helpers used by historical replay; no snapshot joins, scoring, or truth/casebook orchestration side effects. |
| `scripts/polymeteo_backtest_post_analysis.py` | simulation_analysis | research | yes | no | Post-analysis for historical backtest outputs. |
| `scripts/polymeteo_backtest_post_analysis_semantics.py` | simulation_helper | research | yes, library/helper | no | Pure semantic/numeric helper layer for post-analysis reports; keeps legacy imports re-exported by `polymeteo_backtest_post_analysis.py`. |
| `scripts/polymeteo_backtest_post_analysis_outputs.py` | simulation_helper | research | yes, library/helper | no | Pure markdown/CSV/report output helpers used by backtest post-analysis; no dataset-join or trading-logic side effects. |
| `scripts/polymeteo_city_decision_grade.py` | analysis_report | research | yes | no | City-level decision-grade analysis over closeout quality, stability, confidence, and promotion-readiness metrics. |
| `scripts/polymeteo_city_decision_grade_outputs.py` | analysis_helper | research | yes, library/helper | no | Pure markdown/table/CI-output helpers used by city decision-grade analysis; no intraday data loading, ranking, or runtime write orchestration side effects. |
| `scripts/polymeteo_discrepancy_resolution_helpers.py` | report_helper | research | yes, library/helper | no | Pure ranking, conflict, floor-forensics, and markdown report helpers used by `polymeteo_discrepancy_resolution_audit.py`; no runtime, network, or trading side effects. |
| `scripts/polymeteo_discrepancy_resolution_policy.py` | report_helper | research | yes, library/helper | no | Pure discrepancy-resolution conflict metadata, gate rows, anti-circumvention, and replay-policy tables used by discrepancy resolution helpers; no runtime, network, or trading side effects. |
| `scripts/polymeteo_hardened_floor_policy_outputs.py` | report_helper | research | yes, library/helper | no | Pure markdown/report output helpers used by hardened floor-policy resolution; no CSV loading, policy-row derivation, or artifact write orchestration side effects. |
| `scripts/full_project_audit_scanners.py` | audit_helper | ops/hygiene | yes, library/helper | no | Pure file classification, import/env scan, requirements, and config freshness/validation helpers used by `full_project_audit.py`; no git mutation, runtime writes, or production-path side effects. |
| `scripts/full_project_audit_outputs.py` | audit_helper | ops/hygiene | yes, library/helper | no | Pure markdown/README render helpers used by `full_project_audit.py`; no git inspection, scanner orchestration, or runtime write side effects. |
| `scripts/polymeteo_floor_policy_only_replay.py` | simulation_replay | research | yes | no | Floor-policy-only replay using calibration/backtest helpers. |
| `scripts/polymeteo_hardened_floor_policy_tables.py` | report_helper | research | yes, library/helper | no | Static policy table/rule builders used by hardened floor-policy resolution report; no IO/runtime side effects. |
| `scripts/polymeteo_temperature_calibration_backtest.py` | simulation_backtest | research | yes | no | Temperature calibration backtest. |
| `scripts/polymeteo_temperature_calibration_backtest_outputs.py` | report_helper | research | yes | no | Markdown/report helpers for temperature calibration backtest outputs. |
| `scripts/polymeteo_temperature_shadow_replay.py` | simulation_replay | research | yes | no | Temperature shadow replay analysis. |
| `scripts/polymeteo_temperature_targeted_backtest.py` | simulation_backtest | research | yes | no | Targeted temperature backtest. |
| `scripts/polymeteo_temperature_targeted_reporting.py` | simulation_helper | research | yes, library/helper | no | Pure targeted temperature backtest reporting, signal-root-cause, and intervention table helpers used by `polymeteo_temperature_targeted_backtest.py`; no walk-forward mutation, runtime, or trading side effects. |
| `scripts/polymeteo_temperature_targeted_metrics.py` | simulation_helper | research | yes, library/helper | no | Pure metric/segment helpers used by targeted temperature backtest; no IO/runtime side effects. |
| `scripts/ltac_signal_enrichment_helpers.py` | analysis_helper | ltac/research | yes, library/helper | no | Pure LTAC signal-enrichment feature engineering, baseline predictor, analog-blend, interval, and interaction helpers used by `ltac_signal_enrichment_study.py`; no report writing, current-day orchestration, or runtime side effects. |
| `scripts/thermal_core_historical_backtest.py` | simulation_backtest | thermal-core/research | yes | no | Read-only historical physics replay for thermal-core signal classes. |
| `scripts/weather_brain_backtest_v0.py` | simulation_backtest | weather-brain/research | yes | no | Model-only weather-brain backtest against settled truth rows. |
| `scripts/weather_brain_runner_gap_threshold_audit.py` | analysis_report | weather-brain/research | yes, read-only | no | Offline truth-audit review of primary-vs-runner gap thresholds; writes diagnostics only and never changes model logic, paper permissions, Telegram, live flags, risk, or orders. |
| `scripts/weather_core_paper_first_simulator.py` | simulation_paper | weather-core/research | yes | no | Paper-first helicopter watch simulator; no live/risk/order changes. |
| `scripts/weather_core_pre_signal_evidence_journal.py` | active_board | weather-core/ops | yes | yes | Read-only proof journal for first pre-helicopter signals versus later quote path; runner-refreshed evidence layer, no live/risk/order changes. |
| `scripts/live_trade_autopsy.py` | account_learning_report | ops/review | yes | no | Read-only autopsy of live/micro outcomes into no-go lessons. |
| `scripts/market_scanner.py` | market_data_scanner | research | no, operator only | no | Shadow-only Polymarket anomaly scanner; fetches market data, never orders. |
| `scripts/weather_market_inertia_blocker_drilldown_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only drilldown for blocked market-inertia would-win rows; classifies safety blocks, timing artifacts, and future paper-research candidates without promoting rows, sending Telegram, placing orders, changing risk, or toggling live flags. |
| `scripts/weather_market_inertia_fast_quote_radar.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only fast quote radar for fresh upper-NO market-inertia targets; captures current NO ask, token, and depth without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_expensive_seed_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only expensive-seed board for market-inertia upper-NO rows rejected before radar polling; explains whether NO is already expensive due to timing, market repricing, or bucket selection without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_late_reprice_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only late/reprice board for one-bucket upper-NO rows caught after market repricing; groups repair timing by capture lane and timezone without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_early_focus_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only early-focus board for late/reprice market-inertia NO rows; ranks timezone groups for earlier bounded fast_quote observation without changing schedules, promotion, Telegram/live eligibility, risk, or orders. |
| `scripts/weather_market_inertia_quote_capture_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only raw quote-capture board for fresh cheap upper-NO market-inertia shapes; surfaces after-fact/late/cancelled quote evidence without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_early_watch_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only early-watch board for fresh market-inertia upper-NO candidates; filters the existing candidate board and never promotes rows, sends Telegram, places orders, changes risk, or toggles live flags. |
| `scripts/weather_market_inertia_raw_watch_closeout_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only closeout scoreboard for raw after-fact watch rows; preserves diagnostic observations, joins truth, and computes paper-only PnL while staying separate from strict, Telegram, live, risk, and order paths. |
| `scripts/weather_market_inertia_capture_timing_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only timing board for raw upper-NO market-inertia capture; explains whether rows are early, late, or after-fact and suggests earlier capture windows without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_micro_price_liquidity_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only liquidity reality check for raw upper-NO micro-price paper PnL; treats unverified cheap-entry PnL as non-promotable until token/order-book depth exists, without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_realistic_fill_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only realistic-fill board for market-inertia raw NO observations; joins quote-capture and closeout rows to separate proven direction plus fill, fill-plausible rows waiting truth, and direction wins with unproven book depth without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_deal_passport_journal.py` | diagnostic_journal | weather-brain/research | yes, read-only append-only | no | Read-only append-only journal for future market-inertia deal passports; preserves point-in-time signal, quote, token, depth, bucket, and later closeout evidence so complete entry snapshots are not lost, without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_bucket_hold_passport_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only progress board for the narrow bucket-hold upper-NO proof lane; counts complete and main-ready deal passports toward 10/20 evidence rows without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_self_deception_guard_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only anti-self-deception guard for market-inertia paper results; separates raw research PnL, book-proven paper PnL, and full deal-passport paper PnL so after-fact/cancelled/incomplete rows cannot be counted as trusted trading evidence, without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_frozen_forward_test_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only frozen forward-test contract for market-inertia rules; snapshots rule files, dirty worktree state, freeze time, and future evaluation window so later results must be judged only from rows first observed after the freeze, without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_early_capture_gap_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only capture-gap board for market-inertia rows; explains whether evidence is after-fact, late, cancelled, misaligned, or too wide without promoting rows, sending Telegram, placing orders, changing risk, or toggling live flags. |
| `scripts/weather_market_inertia_evening_summary_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only compact evening summary for market-inertia boards; summarizes fresh watch, recoverable, and late-evidence states without promotion, Telegram/live eligibility, risk changes, or orders. |
| `scripts/weather_market_inertia_daytime_runner.py` | diagnostic_runner | weather-brain/research | yes, read-only | no | One-shot read-only runner for market-inertia diagnostic boards; writes aggregate reports only and does not schedule itself, promote rows, send Telegram, place orders, change risk, or toggle live flags. |
| `scripts/weather_market_inertia_preopen_readiness_board.py` | diagnostic_board | weather-brain/research | yes, read-only | no | Read-only readiness board for the Asian pre-open market-inertia capture profile; calculates next Kyiv start/window and prints dry-run/run commands without starting loops, installing schedules, promoting rows, sending Telegram, changing risk/live flags, or placing orders. |
| `scripts/weather_market_inertia_daytime_trigger.sh` | operator_trigger | weather-brain/research | no, operator/server only | no | Manual/server trigger wrapper for the read-only market-inertia daytime runner; not installed as cron/systemd here and does not enable live, Telegram, risk, orders, or threshold changes. |
| `scripts/weather_market_inertia_early_capture_loop.sh` | watch_only_runner | weather-brain/research | yes, read-only operator/server | no | Bounded read-only loop for running the market-inertia daytime trigger earlier and repeatedly with a load guard; includes an explicit operator-only `asian_preopen` profile, dry-run check, and enforced pre-open readiness guard for real runs before pre-02:00 Kyiv fast-quote capture, with no cron/systemd install, no promotion, no Telegram/live eligibility, no risk changes, and no orders. |
| `scripts/micro_live_closeout_resolver.py` | closeout_diagnostic | ops/review | yes | no | Read-only resolver for micro-live pending/missing closeouts from local weather facts. |
| `scripts/operator_daily_market_report.py` | operator_report | ops/review | yes | no | Daily operator casebook/report builder from snapshots. |
| `scripts/pnl_grader.py` | paper_pnl_grader | ops/review | no, operator only | no | End-of-day virtual PnL grader; may fetch WU history. |
| `scripts/polymarket_connection_refresh_loop.py` | market_data_refresh_loop | market-data/ops | no, operator/server only | case-by-case | Read-only topology/quote/cache refresh loop; never orders or enables live flags. |
| `scripts/polymarket_derive_api_credentials.py` | credential_helper | ops/deploy | no, operator only | no | Derives/writes Polymarket CLOB credentials from `.env`; sensitive server-side helper. |
| `scripts/polymarket_position_signal_join.py` | account_learning_report | ops/review | yes | no | Joins account positions to Polymeteo signals; read-only for exchange, writes lesson ledger. |
| `scripts/polymeteo_2_0_auto_paper_executor.py` | paper_executor | ops/paper | no, operator only | no | Shadow-only auto paper executor; can append paper micro entries unless `--no-append`. |
| `scripts/polymeteo_2_0_intraday_auto_live.py` | live_capable_entrypoint | ops/live-runtime | no, operator only | no | Explicit intraday live automatic-bot run; do not run during cleanup. |
| `scripts/polymeteo_2_0_intraday_auto_live_loop.py` | live_capable_loop | ops/live-runtime | no, operator only | no | Live automatic-bot loop wrapper; do not run during cleanup. |
| `scripts/polymeteo_2_0_intraday_auto_paper.py` | paper_loop_entrypoint | ops/paper | no, operator only | no | Guarded intraday shadow auto-paper run; no real orders. |
| `scripts/polymeteo_2_0_intraday_auto_paper_loop.py` | paper_loop_entrypoint | ops/paper | no, operator only | no | Local loop for intraday shadow auto-paper runs. |
| `scripts/polymeteo_bias_decomposition.py` | analysis_report | research | yes | no | Bias decomposition report over calibration/backtest rows. |
| `scripts/polymeteo_source_live_pipeline_debug.py` | diagnostic_report | source-repair | yes | no | Source live pipeline path/debug report; read-only diagnostics. |
| `scripts/polymeteo_source_upgrade_package_helpers.py` | policy_helper | source-repair | yes, library/helper | no | Pure helper/render layer used by polymeteo_source_upgrade_package; no package orchestration side effects. |
| `scripts/polymeteo_source_upgrade_package_cli.py` | cli_helper | source-repair | yes, library/helper | no | CLI result-path printing helper used by polymeteo_source_upgrade_package; no package orchestration/report side effects. |
| `scripts/polymeteo_source_upgrade_package_inputs.py` | policy_helper | source-repair | yes, library/helper | no | Input/backfill helpers used by polymeteo_source_upgrade_package; no package orchestration side effects. |
| `scripts/polymeteo_source_upgrade_package_paths.py` | policy_helper | source-repair | yes, library/helper | no | Path and output-contract constants for polymeteo_source_upgrade_package; no package orchestration side effects. |
| `scripts/polymeteo_source_upgrade_package_outputs.py` | policy_helper | source-repair | yes, library/helper | no | Pure write-surface helper for source upgrade package CSV/markdown/integrity outputs; no package row-building or analysis-block orchestration side effects. |
| `scripts/polymeteo_source_upgrade_package_reports.py` | policy_helper | source-repair | yes, library/helper | no | Pure report row/markdown builders used by polymeteo_source_upgrade_package; no package orchestration side effects. |
| `scripts/polymeteo_source_upgrade_package_artifacts.py` | policy_helper | source-repair | yes, library/helper | no | Artifact-map builder for source upgrade nightly integrity checks; no package orchestration/report side effects. |
| `scripts/polymeteo_us_trading_passport.py` | readiness_passport | ops/review | yes | no | US trading passport builder; does not enable trading by itself. |
| `scripts/quant_memory_profiles.py` | probability_helper | quant-memory | yes, library/helper | no | Station profile registry used by `quant_memory_core`; keeps old imports re-exported by core. |
| `scripts/quant_memory_similarity_helpers.py` | probability_helper | quant-memory | yes, library/helper | no | Pure Quant Memory similarity/regime parsing helpers used by `quant_memory_core`; no execution wiring or station-profile mutation side effects. |
| `scripts/quant_intel/liquidity_universe.py` | policy_helper | market-data/research | yes, library/helper | no | Pure tracked-city/timezone group and quote snapshot dataclasses used by liquidity profiler; no network/cache/runtime side effects. |
| `scripts/quant_intel/liquidity_market_quotes.py` | network_helper | market-data/research | yes, library/helper | no | Read-only Gamma/CLOB quote fetch, cache, and poller helpers used by quant-intel liquidity tools; no trading side effects. |
| `scripts/quant_intel/liquidity_http.py` | network_helper | market-data/research | yes, library/helper | no | Pure Polymarket HTTP/backoff/proxy/parsing helpers used by quant-intel liquidity quote tools; no cache mutation, poller loop, or trading side effects. |
| `scripts/printed_bucket_v2_micro_live_rehearsal_gate.py` | rehearsal_gate | weather-core/review | yes | no | Read-only micro-live rehearsal gate, not a live order gate. |
| `scripts/send_weather_brain_test_signal.py` | telegram_test_helper | ops/test | dry-run yes; send manual only | no | Manual weather-brain Telegram delivery test; `--send` actually calls watcher route. |
| `scripts/signal_alerter.py` | legacy_alert_sender | ops/alerts | no, operator only | manual/legacy | Shadow signal transition alerter that can send Telegram when outbound is enabled. |
| `scripts/signal_alerter_event_gates.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure cooldown/weather event-gate predicates used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_formatting.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure formatting helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_market_context.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure market context helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_memory.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure memory-state normalization helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_message_outputs.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure alert message formatting helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_observations.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure METAR/observation parsing helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_runtime_config.py` | policy_helper | ops/alerts | yes, library/helper | no | Runtime constants and default paths used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_state_io.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure JSON/state/context merge helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_source_gate_diagnostics.py` | diagnostic_helper | ops/alerts | yes, library/helper | no | Read-only source-gate diagnostic row/count builders used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_source_gate_runtime.py` | diagnostic_helper | ops/alerts | yes, library/helper | no | Read-only source-gate report assembly helpers used by signal_alerter; no Telegram/state/publication side effects. |
| `scripts/signal_alerter_runtime_wrappers.py` | policy_helper | ops/alerts | yes, library/helper | no | Compatibility/runtime wrapper layer for `signal_alerter.py`; centralizes thin Telegram, state-IO, thermal-watch, source-gate, and alert-message adapters without changing the legacy entrypoint contract. |
| `scripts/signal_alerter_source_sanity.py` | policy_helper | ops/alerts | yes, library/helper | no | Source sanity/QC helpers used by signal_alerter; no Telegram/runtime state or alert publication side effects. |
| `scripts/signal_alerter_source_gate_outputs.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure source-gate diagnostic renderer used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_watch_events.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure thermal/watch event evaluators used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/quant_intel/liquidity_snapshot_io.py` | io_helper | research | yes, library/helper | no | Pure snapshot schema and JSONL append/write helpers for quant_intel liquidity profiler; no fetch/trading side effects. |
| `scripts/signal_alerter_station_state.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure station state/phase/peak helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_temperature_steps.py` | policy_helper | ops/alerts | yes, library/helper | no | Pure temperature-step event and suppression policy helpers used by signal_alerter; no Telegram/runtime side effects. |
| `scripts/signal_alerter_telegram.py` | telegram_helper | ops/alerts | dry-run yes; send gated | no | Telegram credential and send helper used by signal_alerter; preserves project alert/outbound gates and legacy spam suppression. |
| `scripts/thermal_core_trade_verdict.py` | trade_verdict_helper | thermal-core | yes, library/helper | no | Pure helper combining weather-core state and price into verdict blockers. |
| `scripts/trade_ledger.py` | paper_trade_ledger | ops/paper | no, operator only | no | Virtual dry-run trade ledger; records paper trades only. |
| `scripts/analyze_taipei_mismatch_rca.py` | source_rca_report | source-repair | yes | no | Taipei market vs WU-Web mismatch evidence report; no runtime permission changes. |
| `scripts/archive_runtime_artifacts.py` | retention_helper | ops/hygiene | dry-run yes; apply manual only | no | Conservative runtime artifact archiver; does not delete files. |
| `scripts/bucket_shape_guard.py` | strategy_helper | thermal-core | yes, library/helper | no | Shared bucket-ladder shape guard helpers. |
| `scripts/calculate_weights.py` | model_weight_job | weather-core/research | no, operator/nightly only | no | Dynamic ensemble weight calculator; writes `data/model_weights.json`. |
| `scripts/capture_taipei_forward_readiness_snapshot.py` | evidence_capture | source-repair | no, operator only | no | Taipei shadow forward snapshot capture; writes runtime-compatible evidence only. |
| `scripts/capture_thin_base_forward_snapshots.py` | evidence_capture | source-repair | no, operator only | no | Thin-base shadow forward snapshot capture; writes runtime-compatible evidence only. |
| `scripts/check_freshness.py` | diagnostic_helper | ops | yes | no | Read-only freshness diagnostic for persisted day-state cache. |
| `scripts/check_goroda_env.py` | guardrail | ops/hygiene | yes | no | Read-only branch/worktree guard for city-only work. |
| `scripts/daily_operator_lesson_draft.py` | operator_report | ops/review | yes | no | Drafts daily operator lessons from local logs/artifacts. |
| `scripts/data_retention_job.py` | retention_helper | ops/hygiene | dry-run yes; delete manual only | no | Conservative external-data retention job. |
| `scripts/gamma_anchor.py` | forecast_anchor_job | quant-memory | no, operator only | no | Morning forecast anchor job; writes gamma anchor cache and fails closed. |
| `scripts/monte_carlo_lite.py` | probability_helper | quant-memory | yes, decision-support only | no | Read-only Monte Carlo probability layer; no orders or gate bypass. |
| `scripts/nightly_model_weight_refresh.py` | model_weight_job | weather-core/research | no, operator/nightly only | no | Recalibrates model weights and audits runtime coverage. |
| `scripts/no_candidate_feed_watchdog.py` | diagnostic_report | ops/review | yes | no | Read-only explanation layer for missing NO candidates. |
| `scripts/polymarket_weather_topology_io.py` | io_helper | polymarket/ops | yes, library/helper | no | Pure JSON parsing/count helpers used by weather topology watchdog; no fetch/discovery/live/order side effects. |
| `scripts/polymarket_weather_topology_fallbacks.py` | policy_helper | polymarket/ops | yes, library/helper | no | Last-good topology/quote-cache fallback helpers used by weather topology watchdog; no fetch/live/order side effects. |
| `scripts/polymeteo_autonomous_status.py` | status_report | ops/review | yes | no | Operator-facing autonomous status report; never places orders. |
| `scripts/polymeteo_exact_bucket_reliability.py` | analysis_report | research | yes | no | Exact-bucket reliability diagnostics from QRF feature logs. |
| `scripts/polymeteo_hard_negative_analysis.py` | analysis_report | research | yes | no | Hard-negative analysis report. |
| `scripts/polymeteo_hardened_floor_policy_resolution.py` | analysis_report | research | yes | no | Hardened floor-policy resolution report. |
| `scripts/polymeteo_minute_runtime_check.py` | runtime_diagnostic | ops | yes | no | Runtime minute-state diagnostic/check. |
| `scripts/polymeteo_2_0_daily_shortlist_io.py` | io_helper | strategy/ops | yes, library/helper | no | Pure JSON/current-local-day helpers used by daily shortlist; no shortlist ranking/live/order side effects. |
| `scripts/polymeteo_2_0_daily_shortlist_outputs.py` | output_helper | strategy/ops | yes, library/helper | no | Pure Markdown/JSON output helpers used by daily shortlist; no shortlist ranking/live/order side effects. |
| `scripts/polymeteo_2_0_daily_shortlist_rules.py` | policy_helper | strategy/ops | yes, library/helper | no | Pure row classification/watchlist helpers used by daily shortlist; no runner path/live/order side effects. |
| `scripts/polymeteo_promotion_decision_review.py` | promotion_review | ops/review | yes | no | Promotion decision review report; does not change gates by itself. |
| `scripts/polymeteo_shadow_learning_firehose.py` | shadow_learning_report | research | no, operator only | no | Shadow learning/firehose report helper. |
| `scripts/polymeteo_source_action_plan.py` | source_repair_report | source-repair | yes | no | Source action plan report. |
| `scripts/polymeteo_source_reliability_diagnostics.py` | source_diagnostic_report | source-repair | yes | no | Source reliability diagnostics. |
| `scripts/polymeteo_stability_over_time.py` | analysis_report | research | yes | no | Stability-over-time analysis report. |
| `scripts/post_mortem.py` | postmortem_report | ops/review | yes | no | Local post-mortem report builder. |
| `scripts/post_peak_upper_no_strict_readiness.py` | readiness_report | thermal-core/review | yes | no | Post-peak upper-NO strict readiness report. |
| `scripts/post_peak_upper_no_timing_price_v1.py` | diagnostic_journal | airport-transition/research | yes, observer-only incremental | yes | Tails atomic airport-transition journals and measures executable +1 NO price decay before/after causal post-peak cooling confirmation; writes isolated evidence state/report only, with no positions, PnL, promotion, Telegram, live, risk, or orders. |
| `scripts/project_structure_guard.py` | guardrail | ops/hygiene | yes | no | Read-only project structure guard and clutter report. |
| `scripts/qrf_feature_logger.py` | feature_logger | research | no, operator only | no | Builds QRF feature log rows from snapshots for training/audit. |
| `scripts/quant_memory_core.py` | probability_helper | quant-memory | yes, library/helper | no | Quant Memory probability profiler; no execution wiring. |
| `scripts/recalibrate_weights.py` | model_weight_job | weather-core/research | no, operator only | no | Shadow recalibration job for dynamic model-family weights. |
| `scripts/rotate_polymeteo_runtime_artifacts.py` | retention_helper | ops/hygiene | dry-run yes; apply manual only | no | Conservative runtime artifact rotation. |
| `scripts/runtime_artifact_cleanup_plan.py` | retention_helper | ops/hygiene | dry-run yes | no | Dry-run plan for remaining artifact cleanup after safe runtime/log archiving; requires separate operator approval before compression, pruning, or lock removal. |
| `scripts/run_city_a_class_program.py` | repair_program_report | ops/repair | yes | no | Read-only A-class upgrade program builder. |
| `scripts/run_hard_source_external_proof.py` | source_proof_report | source-repair | no, operator only | no | External source-proof report; may fetch/collate settlement evidence. |
| `scripts/run_source_closeout_rca_batch.py` | source_rca_report | source-repair | yes | no | Read-only source/closeout RCA batch verdict builder. |
| `scripts/source_brain_policy.py` | policy_helper | weather-brain | yes, library/helper | no | Shared source-brain policy helpers. |
| `scripts/source_response_classification_constants.py` | policy_helper | source-integrity | yes, library/helper | no | Pure source-response classification flag constants used by source response integrity audit; no source/gate/TG side effects. |
| `scripts/source_response_integrity_classification.py` | policy_helper | source-integrity | yes, library/helper | no | Pure source conflict/advisory classification helpers used by source response integrity audit; no source/gate/TG/live side effects. |
| `scripts/source_response_integrity_advisories.py` | policy_helper | source-integrity | yes, library/helper | no | Pure advisory predicate helpers used by source response integrity classification; no source/gate/TG/live side effects. |
| `scripts/source_response_integrity_freshness.py` | policy_helper | source-integrity | yes, library/helper | no | Pure freshness/time/status helpers used by source response integrity audit; no source/gate/TG side effects. |
| `scripts/source_response_integrity_io.py` | io_helper | source-integrity | yes, library/helper | no | Narrow JSON/CSV IO helpers used by source response integrity audit; no source/gate/TG side effects. |
| `scripts/source_response_preview_policy.py` | policy_helper | source-integrity | yes, library/helper | no | Pure preview/maturity fallback helper used by source response integrity audit; no source/gate/TG side effects. |
| `scripts/source_response_scan_state.py` | policy_helper | source-integrity | yes, library/helper | no | Pure scan/freshness state helpers used by source response integrity audit; no source/gate/TG side effects. |
| `scripts/source_response_integrity_outputs.py` | policy_helper | source-integrity | yes, library/helper | no | Pure CSV/Markdown output helpers used by source response integrity audit; no source/gate/TG side effects. |
| `scripts/thermal_core_candidate_io.py` | io_helper | thermal-core | yes, library/helper | no | Pure feature-log IO and current local-date grouping helpers used by thermal core candidate generator; no candidate/gate/live/order side effects. |
| `scripts/thermal_core_candidate_outputs.py` | policy_helper | thermal-core | yes, library/helper | no | Pure output helper used by thermal core candidate generator; no candidate/gate/live/order side effects. |
| `scripts/thermal_core_candidate_predicates.py` | policy_helper | thermal-core | yes, library/helper | no | Pure snapshot predicate helpers used by thermal core candidate generator; no candidate/gate/live/order side effects. |
| `scripts/thermal_core_yes_lp_repricing_io.py` | io_helper | thermal-core | yes, library/helper | no | Pure JSON/JSONL/CSV IO helpers used by YES-LP repricing simulator; no repricing permission/live/order side effects. |
| `scripts/thermal_core_yes_lp_repricing_outputs.py` | output_helper | thermal-core | yes, library/helper | no | Pure Markdown/CSV field helpers used by YES-LP repricing simulator; no repricing permission/live/order side effects. |
| `scripts/thermal_core_live_corridor_io.py` | io_helper | thermal-core | yes, library/helper | no | Pure JSON/time helpers used by thermal core live corridor; no corridor classification/live/order side effects. |
| `scripts/thermal_core_live_corridor_outputs.py` | policy_helper | thermal-core | yes, library/helper | no | Pure output renderer/writer used by thermal core live corridor; no corridor classification/live/order side effects. |
| `scripts/thermal_core_live_corridor_primitives.py` | policy_helper | thermal-core | yes, library/helper | no | Pure value/price/bucket parsing helpers used by thermal core live corridor; no corridor classification/live/order side effects. |
| `scripts/thermal_core_live_corridor_model_context.py` | policy_helper | thermal-core | yes, library/helper | no | Pure model-spread context helpers used by thermal core live corridor; no corridor permission/live/order side effects. |
| `scripts/thermal_core_live_corridor_timing.py` | policy_helper | thermal-core | yes, library/helper | no | Pure timing/window/price-cap helpers used by thermal core live corridor; no live/order/risk side effects. |
| `scripts/thermal_core_candidate_market.py` | policy_helper | thermal-core | yes, library/helper | no | Pure market-label/quote parsing helper used by thermal core candidate generator; no candidate/gate/live/order side effects. |
| `scripts/thermal_core_yes_lp_exit_monitor.py` | active_board | thermal-core | yes | yes | Read-only paper YES-LP exit monitor; tracks target/stop/timeout outcomes without live/order side effects. |
| `scripts/thermal_core_yes_lp_exit_outputs.py` | output_helper | thermal-core | yes, library/helper | no | Pure summary/markdown/CSV output helper for the YES-LP exit monitor; keeps the active monitor path stable while moving report assembly out of the entry script. |
| `scripts/weather_brain_decision_io.py` | io_helper | weather-brain | yes, library/helper | no | Pure IO and index-normalization helpers used by weather brain decision board; no verdict/rulebook/TG/live side effects. |
| `scripts/weather_brain_decision_outputs.py` | io_helper | weather-brain | yes, library/helper | no | Output renderer/writer used by weather brain decision board; no brain verdict/scoring/TG/live side effects. |
| `scripts/weather_brain_current_flow_block.py` | policy_helper | weather-brain | yes, library/helper | no | Pure current-flow block classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_hard_source_diagnostic.py` | policy_helper | weather-brain | yes, library/helper | no | Pure hard-source diagnostic classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_nowcast_repair.py` | policy_helper | weather-brain | yes, library/helper | no | Pure nowcast repair classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_context_repairs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source context repair-detail classifiers used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_detail.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source detail assembler used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_lane_exposure.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source lane-exposure classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_policy_context.py` | policy_helper | weather-brain | yes, library/helper | no | Pure policy artifact and settlement context helpers used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_replay_priority.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source replay queue and priority helper used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_replay_detail.py` | policy_helper | weather-brain | yes, library/helper | no | Pure replay evidence/operator detail helper used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_reliability_candidates.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source-candidate collection and runtime-next-action helpers used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_reliability_io.py` | io_helper | weather-brain | yes, library/helper | no | Pure IO and small normalization helpers used by source reliability drilldown; no source/gate/TG/live side effects. |
| `scripts/weather_brain_source_reliability_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure Markdown output helper used by source reliability drilldown; no source/paper/TG side effects. |
| `scripts/weather_brain_source_reliability_summary.py` | policy_helper | weather-brain | yes, library/helper | no | Pure summary aggregation helper used by source reliability drilldown; no source/paper/TG side effects. |
| `scripts/weather_brain_source_resolution.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source resolution classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_root_cause.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source root-cause classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_split_durability.py` | policy_helper | weather-brain | yes, library/helper | no | Pure durable observed-source split evidence classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_split_detail.py` | policy_helper | weather-brain | yes, library/helper | no | Pure observed-source split classifier used by source reliability drilldown; no file/runtime side effects. |
| `scripts/weather_brain_source_split_journal.py` | policy_helper | weather-brain | yes, library/helper | no | Observed-source split journal/backfill evidence helpers used by source reliability drilldown; no source/paper/TG/live side effects. |
| `scripts/weather_brain_gap_repair_context.py` | policy_helper | weather-brain | yes, library/helper | no | Pure context predicate helpers used by gap repair board; no gap scoring/output/TG/live side effects. |
| `scripts/weather_brain_gap_repair_io.py` | io_helper | weather-brain | yes, library/helper | no | Pure IO and index-normalization helpers used by gap repair board; no gap classification/TG/live side effects. |
| `scripts/weather_brain_gap_repair_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure output renderer/writer used by gap repair board; no gap classification/TG/live side effects. |
| `scripts/weather_brain_gap_repair_primitives.py` | policy_helper | weather-brain | yes, library/helper | no | Pure value/bucket visibility helpers used by gap repair board; no gap classification/TG/live side effects. |
| `scripts/weather_brain_go_no_go_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure output renderer/writer used by go/no-go control board; no go/no-go/TG/live side effects. |
| `scripts/weather_brain_go_no_go_reconciliation.py` | policy_helper | weather-brain | yes, library/helper | no | Pure counter reconciliation helpers used by go/no-go control board; no verdict/TG/live side effects. |
| `scripts/weather_brain_lesson_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure output renderer/writer used by lesson engine and rulebook; no lesson scoring/model/TG/live side effects. |
| `scripts/weather_brain_lesson_rulebook.py` | policy_helper | weather-brain | yes, library/helper | no | Pure rulebook mapping helpers used by lesson engine; no lesson scoring/model/TG/live side effects. |
| `scripts/weather_brain_pre_flip_telegram_outputs.py` | output_helper | weather-brain/ops | yes, library/helper | no | Pure Markdown/JSON output helpers used by pre-flip Telegram watcher; no selection/send/TG/live side effects. |
| `scripts/weather_core_pre_helicopter_outputs.py` | output_helper | weather-core | yes, library/helper | no | Pure Markdown/CSV/JSON output helpers used by pre-helicopter detector; no detector classification/live/order side effects. |
| `scripts/weather_brain_calibration_source_scoring_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure output renderer/writer used by calibration/source scoring board; no scoring/TG/live side effects. |
| `scripts/weather_brain_calibration_source_scoring_rules.py` | policy_helper | weather-brain | yes, library/helper | no | Pure policy text/rule helpers used by calibration/source scoring board; no scoring/TG/live side effects. |
| `scripts/weather_brain_paper_trade_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure Markdown output helper used by paper trade simulator; no paper/TG/live side effects. |
| `scripts/weather_brain_paper_trade_dedupe.py` | policy_helper | weather-brain | yes, library/helper | no | Pure canonical paper-case dedupe helpers used by paper simulator; no permission/scoring/TG/live side effects. |
| `scripts/weather_brain_paper_trade_price_context.py` | policy_helper | weather-brain | yes, library/helper | no | Pure price and pre-flip bucket-link helpers used by paper trade simulator; no paper/TG/live side effects. |
| `scripts/weather_brain_paper_trade_policy.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source/gate predicates used by paper trade simulator; no permission/scoring/TG/live side effects. |
| `scripts/weather_brain_paper_trade_scoring.py` | policy_helper | weather-brain | yes, library/helper | no | Pure paper outcome/PnL scoring helpers used after permission assignment; no gate/TG/live side effects. |
| `scripts/weather_brain_paper_trade_history.py` | policy_helper | weather-brain | yes, library/helper | no | Persistent paper history helper used by paper trade simulator; no permission/gate/TG/live side effects. |
| `scripts/weather_brain_paper_trade_io.py` | io_helper | weather-brain | yes, library/helper | no | Pure IO and index-normalization helpers used by paper simulator; no paper permission/TG/live side effects. |
| `scripts/weather_brain_paper_trade_lineage.py` | policy_helper | weather-brain | yes, library/helper | no | Pure lineage integrity helpers used by paper simulator; no paper permission/TG/live side effects. |
| `scripts/weather_brain_pre_flip_bucket_linkage.py` | policy_helper | weather-brain | yes, library/helper | no | Pure pre-flip bucket-linkage provenance helpers; no paper/TG/live side effects. |
| `scripts/weather_brain_pre_flip_io.py` | policy_helper | weather-brain | yes, library/helper | no | Pure IO and row-normalization helpers used by pre-flip alert board; no scoring/gate/TG/live side effects. |
| `scripts/weather_brain_pre_flip_market_context.py` | policy_helper | weather-brain | yes, library/helper | no | Pure market lookup/classification helper used by pre-flip alert board; no scoring/gate/TG/live side effects. |
| `scripts/weather_brain_pre_flip_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure output renderer/writer used by pre-flip alert board; no scoring/gate/TG/live side effects. |
| `scripts/weather_brain_pre_flip_status.py` | policy_helper | weather-brain | yes, library/helper | no | Pure status/blocker helpers used by pre-flip alert board; no IO/scoring/gate/TG/live side effects. |
| `scripts/weather_brain_strict_flow_repair_worklist.py` | policy_helper | weather-brain | yes, library/helper | no | Pure strict-flow operator worklist helper used by strict paper signal board; no file/runtime side effects. |
| `scripts/weather_brain_strict_price_context.py` | policy_helper | weather-brain | yes, library/helper | no | Pure price and bucket-link diagnostic helpers used by strict paper signal board; no file/runtime side effects. |
| `scripts/weather_brain_strict_price_operator_detail.py` | policy_helper | weather-brain | yes, library/helper | no | Pure price/bucket operator detail helper used by strict paper signal board; no paper/TG/live side effects. |
| `scripts/weather_brain_strict_repair_classes.py` | policy_helper | weather-brain | yes, library/helper | no | Pure repair-class classifiers used by strict paper signal board; no file/runtime side effects. |
| `scripts/weather_brain_strict_review_backlog.py` | policy_helper | weather-brain | yes, library/helper | no | Pure strict-review backlog diagnostics used by strict paper signal board; no strict/TG/live side effects. |
| `scripts/weather_brain_strict_signal_context.py` | policy_helper | weather-brain | yes, library/helper | no | Pure source/local-time context helpers used by strict paper signal board; no paper/TG/live side effects. |
| `scripts/weather_brain_strict_signal_io.py` | io_helper | weather-brain | yes, library/helper | no | Pure IO and small normalization helpers used by strict paper signal board; no strict/TG/live side effects. |
| `scripts/weather_brain_strict_signal_outputs.py` | policy_helper | weather-brain | yes, library/helper | no | Pure Markdown output helper used by strict paper signal board; no paper/TG/live side effects. |
| `scripts/weather_brain_strict_timing_diagnostics.py` | policy_helper | weather-brain | yes, library/helper | no | Pure timing-open diagnostic detail helpers used by strict paper signal board; no strict/TG eligibility side effects. |
| `scripts/sync_shadow_forward_snapshots.py` | evidence_sync | ops/repair | no, operator only | no | Syncs runtime snapshots into closeout shadow journals without changing permissions. |
| `scripts/verify_data_flow.py` | data_flow_probe | ops/diagnostic | no, operator only | no | Live WU current-observation flow validator; performs network/API reads. |
| `scripts/weather_brain_historical_station_prior.py` | weather_brain_memory | weather-brain/research | yes | no | Read-only historical station prior for weather brain. |
| `scripts/weather_brain_telegram_freshness_board.py` | telegram_diagnostic_board | weather-brain/ops | yes | no | Read-only freshness audit for the weather-brain Telegram chain; does not send Telegram or change gates. |
| `scripts/weather_core_bias_corrections.py` | weather_core_analysis | weather-core/research | yes | no | Shadow-only city/regime bias correction report. |
| `scripts/weather_core_calibration_report.py` | weather_core_analysis | weather-core/research | yes | no | Weather-core probability calibration diagnostics. |
| `scripts/weather_core_feature_logger.py` | feature_logger | weather-core/research | no, operator only | no | Builds market-free weather-core feature log rows. |
| `scripts/audit_city_trade_bases.py` | diagnostic_audit | ops/review | yes, read-only | no | Audits city trading-base/source/alert wiring; does not change permissions or trading gates. |
| `scripts/audit_live_anchor_integrity.py` | diagnostic_audit | ops/review | yes, read-only; network fetch possible | no | Audits live-card anchor integrity; may fetch Open-Meteo for comparison but does not change runtime state. |
| `scripts/build_moscow_live_archive_status.py` | status_report | ops/review | yes | no | Builds Moscow live-archive status reports from existing legacy archive data. |
| `scripts/build_trading_console.py` | console_builder | ops/review | yes | no | Builds trading-console report artifacts; does not place orders or alter live flags. |
| `scripts/conditional_live_promotion_audit.py` | promotion_audit | ops/review | yes, read-only | no | Audits conditional live-promotion corridors; does not edit city policy, live flags, kill switches, or size. |
| `scripts/live_corridor_audit.py` | diagnostic_audit | ops/review | yes, read-only | no | Audits whether shortlist rows would pass a narrow live corridor; no orders or live flag edits. |
| `scripts/quant_intel/liquidity_event_matching.py` | policy_helper | market-data/research | yes, library/helper | no | Pure Gamma weather event/date matching helpers used by liquidity profiler; no network/cache/runtime side effects. |
| `scripts/ltac_live_contract_monitor.py` | ltac_live_monitor | ltac/ops | yes, systemd/operator only | case-by-case | Monitors LTAC live data contracts and appends runtime health/alert logs; keep path stable. |
| `scripts/ltac_live_ingest_canonical.py` | transform_helper | ltac/ops | yes, library/helper | no | Pure provider-to-canonical observation transforms used by LTAC live ingest; no network/runtime/live-order side effects. |
| `scripts/ltac_live_ingest.py` | ltac_live_ingest | ltac/ops | no, systemd/operator only | case-by-case | Refreshes LTAC live observation files and archives; network/runtime side effects, no trading actions. |
| `scripts/ltac_live_ingest_merge.py` | transform_helper | ltac/ops | yes, library/helper | no | Pure canonical observation merge/window/delay helpers used by LTAC live ingest; no network/runtime/write side effects. |
| `scripts/ltac_live_ingest_today.py` | validation_helper | ltac/ops | yes, library/helper | no | Pure current-local-day LTAC observation validation helpers; no publish/quarantine/network/runtime side effects. |
| `scripts/ltac_publish_paths.py` | policy_helper | ltac/ops | yes, library/helper | no | Path contracts and file helpers used by LTAC expected-output publishing; no publish/runtime side effects. |
| `scripts/ltac_publish_expected_outputs_tables.py` | transform_helper | ltac/ops | yes, library/helper | no | Pure dataframe/table-preparation helpers used by LTAC expected-output publisher; no publish/runtime side effects. |
| `scripts/ltac_publish_expected_outputs_models.py` | model_artifact_helper | ltac/ops | yes, library/helper | no | LTAC checkpoint model-artifact serialization helper used by expected-output publisher; writes only when called by publisher. |
| `scripts/ltac_publish_expected_outputs_status.py` | transform_helper | ltac/ops | yes, library/helper | no | Pure status-only payload and markdown helpers used by LTAC expected-output publisher; no publish/runtime side effects. |
| `scripts/ltac_publish_expected_outputs_surface.py` | io_helper | ltac/ops | yes, library/helper | no | LTAC canonical-surface, publish-history, and status-only output helpers used by expected-output publisher; writes only when called by publisher. |
| `scripts/ltac_publish_expected_outputs_reports.py` | report_helper | ltac/ops | yes, library/helper | no | Pure report/YAML text rendering helpers used by LTAC expected-output publisher; no publish/runtime side effects. |
| `scripts/ltac_publish_expected_outputs_writers.py` | io_helper | ltac/ops | yes, library/helper | no | LTAC report/schema file-writer helpers used by expected-output publisher; writes only when called by publisher. |
| `scripts/ltac_signal_enrichment_reports.py` | io_helper | ltac/research | yes, library/helper | no | LTAC enrichment keep/drop and markdown report helpers used by `ltac_signal_enrichment_study.py`; no model-training/runtime side effects. |
| `scripts/ltac_postnoon_snapshots.py` | transform_helper | ltac/ops | yes, library/helper | no | Pure LTAC post-noon observation snapshot helpers used by rolling updater; no model, publish, or Telegram side effects. |
| `scripts/ltac_today_nowcast_features.py` | policy_helper | ltac/ops | yes, library/helper | no | Pure LTAC nowcast feature-set definitions; no live ingest, model inference, or output side effects. |
| `scripts/ltac_tmax_model_features.py` | policy_helper | ltac/research | yes, library/helper | no | Pure model feature-column contract for LTAC historical Tmax analysis; no download, model training, or output side effects. |
| `scripts/ltac_tmax_parsing.py` | policy_helper | ltac/research | yes, library/helper | no | Pure parsing/unit helpers used by LTAC Tmax research analysis; no download, runtime, or live side effects. |
| `scripts/ltac_tmax_report.py` | report_helper | ltac/research | yes, library/helper | no | Pure markdown report rendering helpers used by LTAC Tmax analysis; no download, model, runtime, or live side effects. |
| `scripts/polymeteo_2_0_weatherbot_integration.py` | shadow_integration_report | weather-core/research | yes | no | Shadow-only integration pass for weather-bot ideas; does not trade. |
| `scripts/polymeteo_2_0_weatherbot_integration_closeout.py` | shadow_closeout_report | weather-core/research | yes | no | Closes weatherbot shadow rows against facts; report-only, no live decision changes. |
| `scripts/promotion_matrix_live_gate_audit.py` | promotion_audit | ops/review | yes, read-only | no | Audits promotion matrix and live gate blockers; does not place orders or touch kill switches. |
| `scripts/thermal_core_post_peak_upper_no_live_readiness_audit.py` | readiness_audit | thermal-core/review | yes, read-only | no | Audits post-peak upper-NO live-readiness; not an executor and does not enable live review. |
| `scripts/thermal_core_yes_lp_subtype_policy.py` | policy_helper | thermal-core/review | yes, library/helper | no | Pure YES-LP subtype classification and confirmed-lag policy helpers used by `thermal_core_yes_lp_subtype_audit.py`; no live ingest, execution, or output side effects. |
| `scripts/weather_brain_priority_truth_backfill.py` | wrapper | ops/repair | dry-run yes; execute manual only | no | Compatibility wrapper for canonical backfill path. |
| `scripts/backfill/weather_brain_priority_truth_backfill.py` | repair_backfill | ops/repair | dry-run yes; execute manual only | no | Scoped IEM truth backfill for missed-opportunity diagnostics. |
| `scripts/backfill/README.md` | governance | ops | n/a | no | Backfill safety rules. |

## Directory Status Rules

| Directory | Default status | Safe to run? | Notes |
| --- | --- | --- | --- |
| `scripts/backfill/` | repair_backfill | dry-run by default | Backfills must not alter TG/live/risk/orders. |
| `scripts/repair/` | one_off_repair | only with operator intent | Future home for repair tools. |
| `scripts/research/` | research | case-by-case | Not production unless promoted. |
| `scripts/deploy/` | deploy_helper | case-by-case | Must document host/service target. |
| `scripts/boards/` | future_active_board_home | n/a | Do not move active boards here until runner/docs/tests support it. |

## Runner-Managed Paths

`scripts/thermal_core_live_micro_runner.sh` is the production runner manifest.
Scripts invoked from it via `run_py scripts/...` inherit status
`active_runner_stage` for Phase 1 cleanup. Do not relocate those paths until
the runner line, docs, tests, and VPS service are migrated together.

## Pattern-Managed Paths

These patterns are inventory classes, not deletion signals:

- `scripts/build_*.py`, `scripts/refresh_*.py`, and
  `scripts/*_package.py`: `pattern_build_or_refresh_tool`, safe to run only
  case-by-case after reading the header and output paths.
- `scripts/update_*_shadow_journal.py`: `pattern_shadow_journal_update`,
  evidence/journal maintenance tools; run only case-by-case.
- `scripts/ltac_*.py`: `pattern_ltac_operational_tool`, LTAC-specific
  operational/research tooling; systemd-referenced LTAC paths must not move
  without updating `ops/ltac/systemd/`.
- `scripts/polymeteo_2_0_*.py`: `pattern_polymeteo2_shadow_or_research`,
  Polymeteo 2.0 research/shadow tooling by default; direct catalog rows mark
  live/paper entrypoints and take precedence.
- `scripts/polymeteo_city_*.py`: `pattern_city_quality_analysis`, city quality
  and rollout analysis helpers.
- `scripts/polymeteo_temperature_*.py`: `pattern_temperature_analysis`,
  temperature calibration/forensics helpers.
- `scripts/thermal_core_*.py`: `pattern_thermal_core_research_tool`,
  thermal-core research/monitoring helpers unless runner-managed or directly
  cataloged.
- `scripts/iem_asos_*.py`: `pattern_iem_asos_maintenance`, IEM ASOS archive
  maintenance tools; execute network/merge actions only manually.
- `scripts/edge_radar_*.py`: `pattern_edge_radar_research`, edge-radar
  research and closeout helpers.
- `scripts/*/*.py`: `pattern_script_package_module`, importable helper modules
  under script subpackages; do not relocate without import-usage audit.
- `scripts/*audit*.py`, `scripts/*board*.py`, `scripts/*worklist*.py`,
  `scripts/*drilldown*.py`: `pattern_diagnostic_board_or_audit`, safe to run
  only case-by-case unless the script is directly cataloged or runner-managed.

Direct catalog rows and runner-managed paths take precedence over pattern
classification.

## Migration Rules

- If a script path appears in `scripts/thermal_core_live_micro_runner.sh`, keep
  the old path until the runner is migrated and smoke-tested.
- If a script path appears in docs/tests, either update the reference or keep a
  compatibility wrapper.
- New one-off scripts must not be added directly under `scripts/`; use
  `scripts/backfill/`, `scripts/repair/`, or `scripts/research/`.

### Satellite evidence archive (2026-09-07)

- `scripts/repair/archive_satellite_patches_v1.py`: server68-only maintenance for
  `world_cloud_shadow/patches` and `himawari_cloud_shadow/patches`. Default is a
  bounded dry run. Keeps at least seven complete UTC days; archives older PNGs
  with SHA-256 verification before removing originals. `--restore` recovers
  original relative paths, timestamps and permissions. Does not read or change
  trade, settlement, live, risk or Telegram state.
  Installed maintenance units: `deploy/systemd/weather-satellite-evidence-archive-v1.service`
  and `.timer`; operational contract and restore procedure in
  `docs/SOURCE_LAYER_SIMPLIFICATION_2026-09-07.md`.

### Source value review and bounded physics reader (2026-09-07)

- `core/bounded_ladder_journal_reader_v2.py`: verified, disk-spooled decoding of
  committed `temperature_ladder_context_journal_v1` generations. Used by
  `scripts/aviation_weather_shadow.py`; validates hashes before emitting rows,
  preserves safe resume cursors and bounds individual records. Installed on
  server68 after exact 1,731-row compatibility proof and an 80 MiB canary.
  Optional physics services remain paused; this is not model promotion.
- `scripts/research/measure_forecast_source_value_v2.py`,
  `measure_legacy_source_value_v2.py`, `measure_hrrr_remaining_day_v2.py`,
  `measure_physics_source_value_v2.py`, and `probe_source_apis_v2.py`: temporary,
  manual Stage 2 diagnostics. Frozen evidence and limitations are documented in
  `docs/SOURCE_VALUE_STAGE2_REVIEW_2026-09-07.md`. No scheduler references.

### Free source core block 1 (2026-09-07)

- `work/capture_free_forecasts_v1.py`: direct NOAA GFS / DWD ICON and ICON-EU,
  bounded field downloads and station curves. Owner: source-layer review;
  status: shadow canary, no production decision influence. Compute host 174,
  existing `/srv/weather-compute/run/model.lock`; no heavy work on 68.
- `forecast/free_source_fields_v1.py`: shared bounded GRIB download/identity/grid
  mapping helpers for the above entrypoint.
- `work/build_free_station_baseline_v1.py`: isolated IFS/AIFS station-correction
  candidates by truth family; not promoted because retrospective improvement
  over the prior bias reference is unproven.
- `core/free_station_model_v1.py`: causal correction and diagnostic uncertainty;
  no order, strategy or production probability imports.
- `scripts/research/evaluate_free_station_model_v1.py`: frozen retrospective
  evaluation only, no runner/systemd references.

Free source block 1 deployment update: the collector now runs on 174 through
`weather-compute-free-forecast-v1.service/.timer`, sharing the existing model lock
and fixed CPU/memory limits. The existing compute manifest/pull bridge transfers
only its validated latest snapshot to 68. Station calibration stays unpromoted.
Details and rollback: `docs/FREE_CORE_BLOCK1_IMPLEMENTATION_2026-09-07.md`.

### Free-source forward measurement (2026-09-07)

- `work/score_free_sources_forward_v1.py`: owner source-quality research; deployed
  server68 shadow-only. Records conservative local first-seen forecasts and
  finalized provider truth into a 60-day SQLite journal, separates truth families,
  scores 00/06/12 local cutoffs and paired equal-weight source additions. Reads
  existing exports only, no network/fitting/trade writes. Hourly at :55 UTC via
  `deploy/systemd/weather-free-source-forward-v1.{service,timer}`; 25% CPU,
  256 MiB RAM, 180s wall time, output-only filesystem write access. Output:
  `outputs/free_source_forward_v1/{evidence.sqlite,latest.json}`.
  Method and rollback: `docs/FREE_SOURCE_FORWARD_MEASUREMENT_2026-09-07.md`.

### Aligned free-model comparison (2026-09-07)

- `work/capture_aligned_free_forecasts_v1.py`: owner source-quality research;
  installed on174, shadow only. Reuses cached direct GFS/ICON/ICON-EU fields,
  downloads only IFS/AIFS 2m-temperature fields using exact byte ranges from ECMWF
  (public AWS mirror fallback), same cycle/station scope, common UTC6h sample
  times. Since the atomic-pair repair on2026-09-08, runs in the separate bounded
  `weather-compute-free-aligned-v1.service`, hourly around :35 UTC under the
  shared compute lock. Partial attempts cannot replace a complete product.
  Outputs `outputs/free_forecast_aligned_v1/` and `outputs/free_forecast_pair_v1/`.
- `work/score_free_sources_forward_v1.py`: aligned cohort now evaluated separately
  from operational exports; aligned paired comparisons require identical cycle
  and sample timestamps. Existing evidence epoch and rows preserved.
- Deployment/method proof: `docs/FREE_SOURCE_ALIGNMENT_2026-09-07.md`.

### Free market model v2 (2026-09-08)

- `work/run_free_market_model_v2.py`: owner free-source model research; installed
  on68, triggered by the atomic market passport. Uses one verified forecast pair
  containing direct and aligned exports plus that passport. Stores immutable first
  probabilities, compressed inputs, five family/sampling variants and station/
  time-stratified settlement scores. No network/trading/fitting.
- `core/free_market_model_v2.py`, `config/free_market_model_v2.json`: equal-family
  Gaussian mixture with explicitly uncalibrated sigma and sampling adjustment.
  Native Fahrenheit-boundary normalization fixes mixed-precision tail gaps.
- Initial build validation: `docs/FREE_MARKET_MODEL_V2_2026-09-08.md`.
  Current deployed version: `docs/FREE_FORECAST_ATOMIC_PAIR_REPAIR_2026-09-08.md`.
  New epoch22:46:27UTC; 49 events /1,078first cases, no resolved scores yet.

Initial free market v2 deployment (2026-09-08, superseded output epoch): installed on server68 after
registry provenance repair. `weather-free-market-model-v2.service` is an
OnSuccess child of the atomic passport, with no extra timer. Local database
not transferred; server epoch21:43:45UTC. Natural repeat proven21:46:34–43UTC.
Registered in both manifests; auditor explicitly includes the chained observer.
Output `/opt/weather-hunt/state/server68/outputs/free_market_model_v2/`; bounded
CPU25%,RAM256MiB,90s; network disabled, no trade writes. Current proof and rollback:
`docs/FREE_MARKET_MODEL_V2_DEPLOYMENT_2026-09-08.md`.

### Atomic free forecast pair repair (2026-09-08)

- `core/free_forecast_pair_v1.py`: one envelope preserving exact direct/aligned
  bytes, hashes, common cycle/scope and24h age limit. Used on174 by the aligned
  collector/publisher and on68 by the v2 consumer. No probability/trading math.
- `deploy/bin/pull_compute_worker_outputs.py`: verified staged paths retain their
  directories to prevent two latest.json products overwriting each other.
- Current model output: `/opt/weather-hunt/state/server68/outputs/free_market_model_v2_pair_v1/`.
  Former `free_market_model_v2/` journal is frozen, not the current health source.
  Same passport-success hook, CPU25%,RAM256MiB,90s, no network/orders.
- 70 relevant tests passed, cached bootstrap and actual404 retention proven,
  cross-server checksums match, first natural model run22:46:25–36UTC passed.
  Next complete-cycle turnover remains to be observed. Proof/rollback:
  `docs/FREE_FORECAST_ATOMIC_PAIR_REPAIR_2026-09-08.md`.

### Causal weather dataset and intraday baseline (2026-09-08)

- `work/build_causal_weather_dataset_v1.py`, `core/causal_weather_cases_v1.py`:
  bounded offline archive sampling, first station/day/phase case, forty explicit
  features, source clocks and later official labels. Supports both HKO final
  schemas while preserving station/day/identity gates. No orders or API calls.
- `config/causal_weather_dataset_v1.json`: frozen research age, sampling, resource
  and historical fit boundaries; does not change trading freshness rules.
- `work/evaluate_causal_intraday_baseline_v1.py`: chronological weighted ridge
  comparison; training-only preprocessing, validation-only recipe selection,
  one holdout evaluation. NumPy required. Legacy IFS/AIFS cohort only.
- `config/causal_intraday_experiment_v1.json`: twelve fixed candidate recipes,
  no economic promotion. Holdout has been consumed; do not retune on it.
- `work/verify_causal_intraday_evidence_v1.py`: local replay of preserved archive
  hashes, immutable cases, source/fit clocks, all 1,248 predictions and reference
  metrics. No fitting or runtime mutation. Reports means below WU high water;
  this alone is not a support violation for a NOAA target. The point predictor
  still is not a calibrated market probability model.
- Evidence: `docs/CAUSAL_WEATHER_DATASET_AND_INTRADAY_BASELINE_2026-09-08.md`;
  `outputs/profit_causal_dataset_v1_2026-09-08/reproducibility_receipt.json`.

### Free model paper strategies v1 (2026-09-08)

- `core/free_paper_strategies_v1.py`: separate Exact YES and adjacent-basket
  candidates for direct free v2/current model, primary source and token binding,
  market fee curve, minimum quantity/tick, later-book FOK scenarios and partial
  baskets, final per-token cashflows. Public-depth simulation, no actual orders.
- `work/run_free_paper_strategies_v1.py`: frozen SQLite evidence, durable intent
  before public GET requests, bounded workers, four alternative paper portfolios.
  Installed on68 after v2 through an OnSuccess drop-in. No new timer.
- `config/free_paper_strategies_v1.json`: research selection and resource limits;
  no live risk changes. First model identity83ea0ea8, epoch23:36:31UTC.
- Server audit is newer than local: deployment patches that exact version to
  retain supervisor checks. Do not replace it with the older local module.
- Proof and remaining limits: `docs/FREE_PAPER_STRATEGIES_V1_2026-09-08.md`.

### Free model paper strategies v2 (2026-09-08)

- `core/free_paper_strategies_v2.py`: HKO Daily Extract description adapter,
  complete canonical ladder binding, all finite Exact YES market intervals and
  adjacent baskets. Old v1 code remains immutable for reproduction.
- `core/bounded_public_market_reads_v1.py`: fixed public GET endpoints, shared
  reservation before read, observed/charged/reserved body bytes, bounded errors,
  no automatic redirects. Application-body budget excludes protocol overhead.
- `core/free_paper_legacy_closeout_v1.py`: read-only frozen v1 origin and separate
  closeout overlay; rejects changed source hashes, never creates new v1 entries.
- `work/run_free_paper_strategies_v2.py`: new prospective journal plus legacy
  accounting. Installed on68 through the existing v2-model OnSuccess chain;
  replaces v1 entries without a duplicate timer. `--local-canary-without-legacy`
  is only for isolated local trials and is not used by the installed service.
- `config/free_paper_strategies_v2.json`: policy19304889, runtime identity510a9b3a,
  epoch23:56:45UTC. Paper budgets and fee/timestamp conservatism retained.
- Proof: `docs/FREE_PAPER_STRATEGIES_V2_REPAIR_2026-09-08.md`;
  `outputs/free_paper_v2_install_2026-09-08/`. No profit or live-execution claim.

### Source-specific intraday analog diagnostic (2026-09-08, local only)

- `core/intraday_source_analog_v1.py`: 13 observation fields, same-source
  station-day analogs, explicit signed NOAA-minus-WU residuals and WU-only
  experimental support floor. Pure standard library; no NWP values in fitting.
- `work/build_intraday_source_analog_v1.py`: bounded, SHA-pinned local dataset
  to immutable model artifact. The reviewed artifact contains 6,765 rows.
- `core/intraday_source_analog_snapshot_v1.py`,
  `work/predict_intraday_source_analog_v1.py`: exact native/passport/rule join,
  primary-source routing, full interval probabilities, separate baseline and
  fixed-blend variants. One-shot local output; no installed journal or trading.
- `work/evaluate_intraday_source_analog_v1.py`: retrospective chronological
  diagnostic, one first case per local six-hour station-day phase, at most500.
  Previously inspected dates; conditional weather family, not market-rule proof.
- `work/verify_intraday_source_analog_v1.py`: rebuild exact artifact, replay1,500
  predictions, check60,000 neighbor occurrences, independently reduce42 metric
  groups and reproduce the original experiment's source-family split.
- `config/intraday_source_analog_v1.json`: fixed diagnostic recipe, model/data
  identity and local input bounds. Not an authorization to install or promote.
- 54 targeted tests; candidate1.334655°C MAE versus saved baseline0.970483°C.
  Evening observed-max baseline also wins. Do not promote the analog/blend or
  globally remove METAR from this one diagnostic. Evidence and source-floor
  correction: `docs/INTRADAY_SOURCE_ANALOG_REVIEW_2026-09-08.md`.

### Native intraday input collection (2026-09-08, installed on68)

- `core/native_intraday_inputs_v1.py`: exact native/passport/pair join,
  observation projection, complete remaining grids distinct from full local
  days, no extrapolation, primary-rule/token binding. Produces inputs only.
- `work/collect_native_intraday_inputs_v1.py`: first event/day/three-hour-phase
  records, SHA-deduplicated raw inputs, read-only paper metadata reuse, at most
  four public Gamma GET, immutable cases, explicit pending/rejected inputs.
  Separate256MiB-capped journal; no automatic deletion or outcome attachment.
- `work/replay_native_intraday_inputs_v1.py`: local bounded read-only case
  reproduction from stored raw inputs, pinned code and per-case rule receipts.
- `config/native_intraday_collection_v1.json`: policyb2bf5d56, collector identity
  b6ffd993, epoch00:56:48UTC. Installed after paper-v2 via OnSuccess, no timer.
- `core/weather_primary_rule_v3.py`: **local only**; strict missing-field NOAA
  descriptions for reviewed LLBG/LTFM/UUWW.34/34 archived responses recognized,
  existing31roles identical;10tests. Not wired into frozen runtime identities.
- Proof: `docs/NATIVE_INTRADAY_INPUT_COLLECTION_2026-09-08.md`;57server cases
  replayed, first31unchanged,65collector/dependency tests,595/595registry.
  No prediction-quality, final outcome, or profit claim.
