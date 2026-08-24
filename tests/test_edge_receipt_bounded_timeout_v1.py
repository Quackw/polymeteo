from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_edge_receipt_timeout_matches_low_cpu_quota_without_raising_resources():
    dropin = (
        ROOT / "deploy/systemd/weather-edge-receipt-v1.service.d"
        / "90-bounded-timeout.conf"
    ).read_text(encoding="utf-8")
    assert "TimeoutStartSec=90" in dropin
    directives = [line for line in dropin.splitlines() if line and not line.startswith(("#", "["))]
    assert all(not line.startswith("CPUQuota=") for line in directives)
    assert all(not line.startswith("MemoryMax=") for line in directives)
