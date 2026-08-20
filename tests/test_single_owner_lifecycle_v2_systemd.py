from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_p1_units_are_offline_bounded_and_separately_activated():
    proposal = (ROOT / "deploy/systemd/weather-single-owner-proposal-board-v2.service").read_text()
    owner = (ROOT / "deploy/systemd/weather-single-owner-lifecycle-v2.service").read_text()
    assert "PrivateNetwork=true" in proposal and "PrivateNetwork=true" in owner
    assert "MemoryMax=96M" in proposal and "MemoryMax=128M" in owner
    assert "PYTHONPATH=/opt/weather-hunt/new-chat" in proposal and "PYTHONPATH=/opt/weather-hunt/new-chat" in owner
    assert "/opt/weather-hunt/new-chat/work/build_single_owner_proposal_board_v2.py" in proposal
    assert "--reached-report /opt/weather-hunt/new-chat/outputs/weather_architecture_repair_shadow_v1/latest.json" in proposal
    assert "--reached-boundary /opt/weather-hunt/new-chat/outputs/single_owner_proposal_board_v2/reached_activation_boundary.json" in proposal
    assert "--causal-state /opt/weather-hunt/new-chat/outputs/causal_transaction_orchestrator_v1/proposal_hot_state.json" in proposal
    assert "--proposal-boundary /opt/weather-hunt/new-chat/outputs/single_owner_proposal_board_v2/proposal_activation_boundary.json" in proposal
    assert "/opt/weather-hunt/new-chat/work/build_single_owner_lifecycle_v2.py" in owner
    assert "--source-board /opt/weather-hunt/new-chat/outputs/single_owner_proposal_board_v2/latest.json" in owner
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/single_owner_lifecycle_v2/state.json" in owner
    assert "monetary" not in proposal.lower() and "telegram" not in owner.lower()
    retired = (ROOT / "deploy/systemd/weather-single-owner-replacement-v1.service").read_text()
    assert "--closeout-only" in retired


def test_p1_path_order_is_causal_producer_then_owner():
    proposal_path = (ROOT / "deploy/systemd/weather-single-owner-proposal-board-v2.path").read_text()
    owner_path = (ROOT / "deploy/systemd/weather-single-owner-lifecycle-v2.path").read_text()
    assert "outputs/causal_transaction_orchestrator_v1/state.json" in proposal_path
    assert "outputs/weather_source_authority_audit_v1/latest.json" in proposal_path
    assert "outputs/weather_architecture_repair_shadow_v1/latest.json" in proposal_path
    assert "outputs/single_owner_proposal_board_v2/latest.json" in owner_path
    assert "Unit=weather-single-owner-lifecycle-v2.service" in owner_path


def test_p1_runtime_directories_are_narrow():
    proposal = (ROOT / "deploy/systemd/weather-single-owner-proposal-board-v2.service").read_text()
    owner = (ROOT / "deploy/systemd/weather-single-owner-lifecycle-v2.service").read_text()
    assert "ExecStartPre=+/usr/bin/install -d -m 0755 /opt/weather-hunt/new-chat/outputs/single_owner_proposal_board_v2" in proposal
    assert "ExecStartPre=+/usr/bin/install -d -m 0755 /opt/weather-hunt/new-chat/outputs/single_owner_lifecycle_v2" in owner
    assert not (ROOT / "deploy/tmpfiles/weather-single-owner-lifecycle-v2.conf").exists()
