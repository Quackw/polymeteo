from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANONICAL_MANIFEST = ROOT / "config/runtime_canonical_entrypoints_manifest.json"
IDENTITY_MANIFEST = ROOT / "config/runtime_code_identity_manifest.json"

SERVER68_CLOSURE = {
    "core/open_meteo_shared_cache.py",
    "core/atomic_probability_passport.py",
    "core/airport_degree_transition_shadow_v1.py",
    "core/city_weather_adaptation_shadow_v1.py",
    "core/degree_transition_shadow_contract.py",
    "core/early_tail_value_shadow_v1.py",
    "core/event_source_authority_v1.py",
    "core/operator_paper_portfolio_v1.py",
    "core/operational_edge_shadow_v1.py",
    "core/source_lead_shadow_v1.py",
    "core/temperature_market_settlement_v1.py",
    "core/source_lead_causal_model_v1.py",
    "core/paper_entry_normalization_v1.py",
    "core/transition_dataset_adapters_v2.py",
    "core/transition_canary_readiness_v2.py",
    "core/transition_historical_context_v2.py",
    "core/transition_pnext_feature_vector_v1.py",
    "core/transition_reached_advance_v1.py",
    "core/transition_shadow_model_registry_v1.py",
    "core/transition_shadow_observer_v1.py",
    "core/transition_shadow_probability_v1.py",
    "deploy/bin/run_b05_narrow_daily.py",
    "deploy/bin/weather_hunt_freshness_guard.py",
    "forecast/normal_bucket_probabilities.py",
    "scripts/build_atomic_probability_passport.py",
    "scripts/build_station_model_run_matched_calibration_v1.py",
    "scripts/prune_edge_lab_generations_v1.py",
    "scripts/prune_source_lead_generations_v1.py",
    "work/archive_closed_daily_journals.py",
    "work/build_asia_fast_flip_radar.py",
    "work/build_airport_degree_transition_shadow_v1.py",
    "work/build_b05_b06_contradiction_replay.py",
    "work/build_b05_prospective_scorecard.py",
    "work/build_city_station_day_health.py",
    "work/build_causal_candidate_journal.py",
    "work/build_confirmed_heating_cheap_next_degree.py",
    "work/build_degree_choice_shadow.py",
    "work/build_edge_lab.py",
    "work/build_exact_bucket_calibration.py",
    "work/build_fact_confirmed_pair_scorecard.py",
    "work/build_heating_ceiling_peak_radar.py",
    "work/build_heating_strength_remaining_gain_radar.py",
    "work/build_multi_degree_choice_shadow.py",
    "work/build_missed_opportunity_shadow_v1.py",
    "work/build_next_degree_remaining_gain_shadow.py",
    "work/build_overnight_profit_audit.py",
    "work/build_paper_evidence_health.py",
    "work/build_operator_paper_portfolio_v1.py",
    "work/build_priority_city_comparison.py",
    "work/build_strategy_ledger.py",
    "work/build_b06_legacy_receipt_v1.py",
    "work/report_b06_retired_v1.py",
    "work/build_settlement_source_alignment_audit.py",
    "work/build_us_range_flip_radar.py",
    "work/build_weather_dynamics_research.py",
    "work/build_weather_strategy_arbiter.py",
    "work/build_weather_strategy_arbiter_candidate.py",
    "work/build_weatherbuck_v2.py",
    "work/build_wmkk_city_passport.py",
    "work/build_wu_only_lag_shadow.py",
    "work/capture_temperature_ladder_books.py",
    "work/capture_station_max_jump_atomic_v1.py",
    "work/bridge_station_max_jump_source_v1.py",
    "work/build_station_max_jump_forward_cohort_v1.py",
    "work/build_station_jump_transition_lifecycle_v1.py",
    "work/build_reached_vs_next_calibration_shadow_v1.py",
    "work/build_weather_portfolio_repair_shadow_v1.py",
    "work/build_weather_architecture_repair_shadow_v1.py",
    "work/build_weather_source_authority_audit_v1.py",
    "work/build_weather_reprice_strategy_lab_v1.py",
    "work/build_weather_execution_entry_lab_v1.py",
    "work/capture_wu_fast_current.py",
    "work/capture_wu_intraday_station_observations.py",
    "work/fetch_hko_official_temperature.py",
    "work/build_adjacent_exclusion_pair_scorecard.py",
    "work/build_exit_strategy_simulator.py",
    "work/build_early_tail_value_shadow_v1.py",
    "work/build_source_lag_causal_journal.py",
    "work/build_transition_source_fleet_health_v1.py",
    "work/build_strategy_evidence_scorecard.py",
    "work/build_telegram_portfolio_reconciliation.py",
    "work/polymeteo_deadman_monitor.py",
    "work/publish_paper_operator_digest.py",
    "work/refresh_pair_market_settlements.py",
    "work/run_compact_portfolio_execution_shadow.py",
    "work/run_next_degree_limit_entry_shadow.py",
    "work/run_operational_edge_shadow_v1.py",
    "work/run_source_lead_shadow_v1.py",
    "work/run_source_lead_causal_model_v1.py",
    "work/run_transition_canary1_observer_v1.py",
}

SERVER68_SCHEDULER_CLOSURE = {
    "config/b06_legacy_retirement_v1.json",
    "config/operational_edge_shadow_v1.json",
    "config/source_lead_shadow_v1.json",
    "config/station_model_calibration_run_matched_v1/manifest.json",
    "config/station_max_jump_forward_cohort_v1.json",
    "config/station_jump_transition_lifecycle_v1.json",
    "config/weather_reprice_strategy_lab_v1.json",
    "config/weather_execution_entry_lab_v1.json",
    "deploy/systemd/weather-station-max-jump-forward-cohort-v1.service",
    "deploy/systemd/weather-station-max-jump-forward-cohort-v1.path",
    "deploy/systemd/weather-station-max-jump-forward-cohort-v1.timer",
    "deploy/tmpfiles/weather-station-max-jump-forward-cohort-v1.conf",
    "deploy/systemd/weather-station-jump-transition-lifecycle-v1.service",
    "deploy/systemd/weather-station-jump-transition-lifecycle-v1.path",
    "deploy/systemd/weather-station-jump-transition-lifecycle-v1.timer",
    "deploy/tmpfiles/weather-station-jump-transition-lifecycle-v1.conf",
    "deploy/systemd/weather-architecture-repair-shadow-v1.service",
    "deploy/systemd/weather-architecture-repair-shadow-v1.path",
    "deploy/systemd/weather-architecture-repair-shadow-v1.timer",
    "deploy/tmpfiles/weather-architecture-repair-shadow-v1.conf",
    "deploy/systemd/weather-reached-vs-next-calibration-shadow-v1.service",
    "deploy/systemd/weather-reached-vs-next-calibration-shadow-v1.path",
    "deploy/systemd/weather-reached-vs-next-calibration-shadow-v1.timer",
    "deploy/tmpfiles/weather-reached-vs-next-calibration-shadow-v1.conf",
    "deploy/systemd/weather-portfolio-repair-shadow-v1.service",
    "deploy/systemd/weather-portfolio-repair-shadow-v1.path",
    "deploy/systemd/weather-portfolio-repair-shadow-v1.timer",
    "deploy/tmpfiles/weather-portfolio-repair-shadow-v1.conf",
    "deploy/systemd/weather-atomic-probability-passport.service",
    "deploy/systemd/weather-operational-edge-shadow-v1.service",
    "deploy/systemd/weather-operational-edge-shadow-v1.timer",
    "deploy/systemd/weather-source-lead-shadow-v1.service",
    "deploy/systemd/weather-source-lead-shadow-v1.timer",
    "deploy/systemd/weather-source-lead-causal-model-v1.service",
    "deploy/systemd/weather-source-lead-causal-model-v1.timer",
    "deploy/systemd/weather-source-authority-audit-v1.service",
    "deploy/systemd/weather-source-authority-audit-v1.path",
    "deploy/systemd/weather-source-authority-audit-v1.timer",
    "deploy/tmpfiles/weather-source-authority-audit-v1.conf",
    "deploy/systemd/weather-reprice-strategy-lab-v1.service",
    "deploy/systemd/weather-reprice-strategy-lab-v1.path",
    "deploy/systemd/weather-reprice-strategy-lab-v1.timer",
    "deploy/tmpfiles/weather-reprice-strategy-lab-v1.conf",
    "deploy/systemd/weather-execution-entry-lab-v1.service",
    "deploy/systemd/weather-execution-entry-lab-v1.path",
    "deploy/systemd/weather-execution-entry-lab-v1.timer",
    "deploy/tmpfiles/weather-execution-entry-lab-v1.conf",
    "deploy/systemd/weather-paper-operator-digest.service",
    "deploy/systemd/weather-paper-operator-digest.timer",
    "deploy/systemd/weather-peak-timing-shadow.service",
    "deploy/systemd/weather-weatherbuck-v2.timer",
    "deploy/systemd/weather-weatherbuck-early-paper.timer",
    "deploy/systemd/weather-compact-portfolio-execution-shadow.timer",
    "deploy/systemd/weather-next-degree-limit-entry-shadow.timer",
    "deploy/systemd/weather-b06-source-lag-shadow.timer",
    "deploy/systemd/weather-source-aligned-v12-forward-score.timer",
    "deploy/systemd/weather-temperature-ladder-books.service.d/80-cpu-priority.conf",
    "deploy/systemd/weather-temperature-ladder-books.service.d/75-station-max-jump-source-bridge.conf",
    "deploy/systemd/weather-station-max-jump-source-bridge-v1.service",
    "work/capture_temperature_ladder_source_fast_path_v1.py",
    "deploy/systemd/weather-temperature-ladder-source-fast-path-v1.service",
    "deploy/systemd/weather-station-max-jump-source-fast-bridge-v1.service",
    "deploy/systemd/weather-us-official-sources.service.d/75-temperature-ladder-source-fast-path-v1.conf",
    "deploy/tmpfiles/weather-temperature-ladder-source-fast-path-v1.conf",
    "deploy/bin/pull_source_high_water_receipt.py",
    "deploy/systemd/weather-source-high-water-receipt-pull.service",
    "deploy/systemd/weather-source-high-water-receipt-pull.service.d/60-trigger.conf",
    "deploy/systemd/weather-source-high-water-receipt-pull.timer",
    "deploy/systemd/weather-source-high-water-receipt-trigger-v1.service",
    "deploy/systemd/weather-transition-source-fleet-health-v1.service",
    "deploy/systemd/weather-transition-source-fleet-health-v1.timer",
    "deploy/systemd/polymeteo-deadman-68.service",
    "deploy/systemd/weather-hunt-healthcheck.service.d/70-paper-evidence-warning-only.conf",
    "deploy/systemd/weather-edge-lab.timer",
    "deploy/systemd/weather-edge-lab-generation-retention-v1.service",
    "deploy/systemd/weather-edge-lab-generation-retention-v1.timer",
    "deploy/systemd/weather-source-lead-generation-retention-observer-v1.service",
    "deploy/systemd/weather-source-lead-generation-retention-observer-v1.timer",
    "deploy/bin/run_serialized_weather_analysis.py",
}


def test_run_matched_station_files_are_transitively_hash_frozen() -> None:
    directory = ROOT / "config/station_model_calibration_run_matched_v1"
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "station_model_run_matched_calibration_v1"
    assert manifest["station_count"] == 48
    assert manifest["row_count"] >= 8 * 48
    assert manifest["safety"] == {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "telegram_sent": False,
        "orders_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }
    assert len(manifest["station_files"]) == 48
    for station, entry in manifest["station_files"].items():
        path = directory / entry["path"]
        assert entry["path"] == f"{station}_forecast_error_memory.csv"
        assert path.is_file()
        assert entry["sha256"] == _sha256(path)

FORBIDDEN_CALLS = {
    "os.system",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
    "subprocess.Popen",
    "subprocess.run",
    "requests.delete",
    "requests.patch",
    "requests.post",
    "requests.put",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest_entries(path: Path) -> dict[str, dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {entry["path"]: entry for entry in payload["entries"]}


def _call_name(node: ast.Call) -> str | None:
    value = node.func
    parts: list[str] = []
    while isinstance(value, ast.Attribute):
        parts.append(value.attr)
        value = value.value
    if isinstance(value, ast.Name):
        parts.append(value.id)
        return ".".join(reversed(parts))
    return None


def test_server68_runtime_dependency_closure_is_owned_and_hash_frozen() -> None:
    canonical = _manifest_entries(CANONICAL_MANIFEST)
    identity = _manifest_entries(IDENTITY_MANIFEST)

    frozen_paths = SERVER68_CLOSURE | SERVER68_SCHEDULER_CLOSURE
    assert frozen_paths <= canonical.keys()
    assert frozen_paths <= identity.keys()

    for relative_path in frozen_paths:
        source_path = ROOT / relative_path
        assert source_path.is_file()
        digest = _sha256(source_path)
        assert canonical[relative_path]["sha256"] == digest
        assert identity[relative_path]["sha256"] == digest


def test_server68_runtime_dependency_closure_has_no_external_write_calls() -> None:
    found: list[tuple[str, int, str]] = []
    for relative_path in sorted(SERVER68_CLOSURE):
        tree = ast.parse((ROOT / relative_path).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            if name in FORBIDDEN_CALLS:
                found.append((relative_path, node.lineno, name))

    assert found == []


def test_canonical_manifest_hash_is_frozen_by_identity_manifest() -> None:
    identity = _manifest_entries(IDENTITY_MANIFEST)
    entry = identity["config/runtime_canonical_entrypoints_manifest.json"]
    assert entry["sha256"] == _sha256(CANONICAL_MANIFEST)


def test_overlapping_runtime_manifests_freeze_the_same_file_identity() -> None:
    canonical = _manifest_entries(CANONICAL_MANIFEST)
    identity = _manifest_entries(IDENTITY_MANIFEST)

    mismatches = {
        relative_path: {
            "canonical": canonical[relative_path]["sha256"],
            "identity": identity[relative_path]["sha256"],
        }
        for relative_path in sorted(canonical.keys() & identity.keys())
        if canonical[relative_path]["sha256"]
        != identity[relative_path]["sha256"]
    }

    assert mismatches == {}
