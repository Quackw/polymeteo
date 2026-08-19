from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_single_owner_runtime_is_bounded_and_offline():
    service = (ROOT / "deploy/systemd/weather-single-owner-replacement-v1.service").read_text()
    path = (ROOT / "deploy/systemd/weather-single-owner-replacement-v1.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-single-owner-replacement-v1.timer").read_text()
    assert "PrivateNetwork=true" in service
    assert "MemoryMax=128M" in service
    assert "CPUQuota=5%" in service
    assert "build_single_owner_replacement_v1.py" in service
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/opportunity_lifecycle_v1/latest.json" in path
    assert "OnUnitActiveSec=5min" in timer


def test_all_retired_entry_producers_are_closeout_only():
    units = [
        "weather-adaptive-minimum-receiver-paper-v1.service",
        "weather-confirmed-transition-cycle6-v1.service",
        "weather-confirmed-rotation-cycle6-v1.service",
        "weather-pre-rotation-market-lag-receiver-v2.service",
        "weather-station-jump-transition-lifecycle-v1.service",
        "weather-weather-first-adaptive-bridge-v1.service",
        "weather-fast-causal-heating-forward-v1.service",
        "weather-hko-transition-replacement-paper-v1.service",
        "weather-exact-bucket-boundary-remaining-heat-v1.service",
        "weather-early-double-boundary-heat-shadow-v1.service",
        "weather-generic-invalidated-target-reopen-v1.service",
        "weather-unified-opportunity-lifecycle-v2.service",
    ]
    for name in units:
        text = (ROOT / "deploy/systemd" / name).read_text()
        assert "--closeout-only" in text, name
    causal = (ROOT / "deploy/systemd/weather-causal-transaction-orchestrator-v1.service").read_text()
    assert "--closeout-only" not in causal
