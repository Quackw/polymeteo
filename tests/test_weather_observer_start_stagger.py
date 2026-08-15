from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_shared_architecture_consumers_have_unique_bounded_start_delays():
    expected = {
        "weather-exact-next-degree-cycle5.service": 5,
        "weather-pre-reached-next-degree-flip-shadow-v1.service": 10,
        "weather-terminal-reached-receiver-shadow-v1.service": 15,
        "weather-terminal-reached-receiver-shadow-v2.service": 20,
        "weather-post-lock-upper-reentry-guard-shadow-v1.service": 25,
        "weather-early-inertia-causal-shadow-v1.service": 30,
    }
    delays = []
    for name, delay in expected.items():
        text = (ROOT / "deploy/systemd" / name).read_text()
        assert f"ExecStartPre=/usr/bin/sleep {delay}" in text
        assert "TimeoutStartSec=120" in text
        delays.append(delay)
    assert len(delays) == len(set(delays))
    assert max(delays) <= 30
