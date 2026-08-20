from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_service_path_timer_are_event_driven_paper_only_and_bounded():
    service = (ROOT / "deploy/systemd/weather-causal-transaction-orchestrator-v1.service").read_text()
    path = (ROOT / "deploy/systemd/weather-causal-transaction-orchestrator-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-causal-transaction-orchestrator-v1.timer").read_text()
    assert "build_causal_transaction_orchestrator_v1.py" in service
    assert "PrivateNetwork=true" in service and "MemoryMax=192M" in service and "CPUQuota=10%" in service
    assert "/opt/polymeteo_executor/.env" in service
    assert "fast_causal_heating_v1/journal.jsonl" in path
    assert "station_max_jump_forward_cohort_v1/observations_2026-08-18.jsonl" not in path
    assert "station_max_jump_forward_cohort_v1/state.json" in path
    assert "atomic_probability_passport/latest.json" in path
    assert "pair_market_settlement_cache.json" in path
    assert "OnUnitInactiveSec=5min" in timer


def test_tmpfiles_scope_is_unique():
    value = (ROOT / "deploy/tmpfiles/weather-causal-transaction-orchestrator-v1.conf").read_text().strip()
    assert value == "d /opt/weather-hunt/new-chat/outputs/causal_transaction_orchestrator_v1 0755 root root -"


def test_worker_cli_help_starts_without_argument_conflicts():
    result = subprocess.run(
        [sys.executable, str(ROOT / "work/build_causal_transaction_orchestrator_v1.py"), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0].count("--contract") == 1


def test_worker_converts_jump_loader_mapping_to_rows_before_processing():
    source = (ROOT / "work/build_causal_transaction_orchestrator_v1.py").read_text()
    assert "def load_actionable_jump_rows" in source
    assert "processed_ids=terminal_ids" in source
    assert "rows = load_actionable_jump_rows" in source
