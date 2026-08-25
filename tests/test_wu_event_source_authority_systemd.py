from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_settlement_source_identity_producer_is_persistent_and_bounded() -> None:
    service = (
        ROOT / "deploy/systemd/weather-settlement-source-identity-v1.service"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/weather-settlement-source-identity-v1.timer"
    ).read_text(encoding="utf-8")

    assert "--day-offsets=-1,0,1" in service
    assert "settlement_source_identity_runtime_v1/latest.json" in service
    assert "ProtectSystem=strict" in service
    assert "MemoryMax=256M" in service
    assert "OnUnitActiveSec=1h" in timer
    assert "Persistent=true" in timer


def test_wu_fast_runtime_reads_exact_event_source_artifact() -> None:
    dropin = (
        ROOT
        / "deploy/systemd/weather-wu-fast-current.service.d/90-event-source-authority.conf"
    ).read_text(encoding="utf-8")

    assert "ExecStart=" in dropin
    assert "capture_wu_fast_current.py" in dropin
    assert "--settlement-source-audit" in dropin
    assert "settlement_source_identity_runtime_v1/latest.json" in dropin
