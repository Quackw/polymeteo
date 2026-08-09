from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANONICAL_MANIFEST = ROOT / "config/runtime_canonical_entrypoints_manifest.json"
IDENTITY_MANIFEST = ROOT / "config/runtime_code_identity_manifest.json"

SERVER68_CLOSURE = {
    "core/airport_degree_transition_shadow_v1.py",
    "core/city_weather_adaptation_shadow_v1.py",
    "core/early_tail_value_shadow_v1.py",
    "core/operator_paper_portfolio_v1.py",
    "deploy/bin/run_b05_narrow_daily.py",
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
    "work/build_us_range_flip_radar.py",
    "work/build_weather_dynamics_research.py",
    "work/build_weather_strategy_arbiter.py",
    "work/build_weather_strategy_arbiter_candidate.py",
    "work/build_weatherbuck_v2.py",
    "work/build_wmkk_city_passport.py",
    "work/build_wu_only_lag_shadow.py",
    "work/capture_temperature_ladder_books.py",
    "work/capture_station_max_jump_atomic_v1.py",
    "work/capture_wu_fast_current.py",
    "work/capture_wu_intraday_station_observations.py",
    "work/fetch_hko_official_temperature.py",
    "work/build_adjacent_exclusion_pair_scorecard.py",
    "work/build_exit_strategy_simulator.py",
    "work/build_early_tail_value_shadow_v1.py",
    "work/build_source_lag_causal_journal.py",
    "work/build_strategy_evidence_scorecard.py",
    "work/build_telegram_portfolio_reconciliation.py",
    "work/polymeteo_deadman_monitor.py",
}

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

    assert SERVER68_CLOSURE <= canonical.keys()
    assert SERVER68_CLOSURE <= identity.keys()

    for relative_path in SERVER68_CLOSURE:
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
