from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_ladder_runtime_reads_exact_event_source_contract_fail_closed() -> None:
    dropin = (
        ROOT
        / "deploy/systemd/weather-temperature-ladder-books.service.d/95-event-source-contract.conf"
    ).read_text(encoding="utf-8")
    assert "WEATHER_SETTLEMENT_SOURCE_CONTRACT_PATH=" in dropin
    assert "settlement_source_identity_runtime_v1/latest.json" in dropin
    assert "ReadOnlyPaths=" in dropin
