from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_v11_units_are_paper_only_and_resource_bounded() -> None:
    board = (ROOT / "deploy/systemd/weather-post-peak-upper-no-v11-shadow.service").read_text()
    forward = (ROOT / "deploy/systemd/weather-post-peak-upper-no-v11-forward.service").read_text()
    assert "build_post_peak_upper_no_v11_shadow.py" in board
    assert "peak_timing_shadow_v2/state.json" in board
    assert "PrivateNetwork=true" in board
    assert "MemoryMax=256M" in board
    assert "account_post_peak_upper_no_v11_forward.py" in forward
    assert "--new-position-mode open" in forward
    assert "PrivateNetwork=true" in forward
    assert "MemoryMax=192M" in forward
    for text in (board, forward):
        assert "notify_weather_ready_telegram" not in text
        assert "polymeteo-prod" not in text
        assert "orders.py" not in text
