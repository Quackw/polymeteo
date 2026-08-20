from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_edge_service_is_passive_bounded_and_fail_open():
    service = (ROOT / "deploy/systemd/weather-edge-receipt-v1.service").read_text()
    path = (ROOT / "deploy/systemd/weather-edge-receipt-v1.path").read_text()
    owner_service = (ROOT / "deploy/systemd/weather-single-owner-lifecycle-v2.service").read_text()
    owner_code = (ROOT / "work/build_single_owner_lifecycle_v2.py").read_text()
    assert "After=weather-single-owner-lifecycle-v2.service" in service
    assert "Requires=weather-single-owner-lifecycle-v2.service" not in service
    assert "PrivateNetwork=true" in service and "MemoryMax=96M" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/edge_receipt_v1" in service
    assert "ReadOnlyPaths=/opt/weather-hunt/new-chat/outputs/hko_official_temperature_archive" in service
    assert "single_owner_lifecycle_v2/state.json" in path
    assert "atomic_probability_passport/latest.json" in path
    assert "edge_receipt_v1" not in owner_service
    assert "edge_receipt_v1" not in owner_code


def test_edge_contract_forbids_decision_influence_and_filters():
    contract = (ROOT / "config/edge_receipt_v1.json").read_text()
    assert '"decision_influence": false' in contract
    assert '"fail_open_for_paper_entry": true' in contract
    assert "minimum_probability" not in contract
    assert "minimum_price" not in contract
    assert "maximum_price" not in contract
    assert "entry_filter" not in contract


def test_tmpfiles_scope_is_separate_from_owner_state():
    value = (ROOT / "deploy/tmpfiles/weather-edge-receipt-v1.conf").read_text().strip()
    assert value == "d /opt/weather-hunt/new-chat/outputs/edge_receipt_v1 0755 root root -"
