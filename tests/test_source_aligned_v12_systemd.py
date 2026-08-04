from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_v12_shadow_unit_has_no_paper_or_live_writer() -> None:
    service = (ROOT / "deploy/systemd/weather-source-aligned-v12-shadow.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-source-aligned-v12-shadow.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-source-aligned-v12-shadow.conf").read_text()

    assert "build_source_aligned_v12_shadow.py" in service
    assert "atomic_probability_passport/latest.json" in service
    assert "peak_timing_shadow_v2/state.json" in service
    assert "PrivateNetwork=true" in service
    assert "MemoryMax=192M" in service
    assert "account_" not in service
    assert "telegram" not in service.lower()
    assert "orders.py" not in service
    assert "Unit=weather-source-aligned-v12-shadow.service" in timer
    assert "source_aligned_v12_shadow" in tmpfiles
    assert "--journal-dir" in service
    assert "--journal-state" in service
