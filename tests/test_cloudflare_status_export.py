from datetime import datetime, timezone

from deploy.bin import cloudflare_status_export as mod


def test_snapshot_is_explicitly_legacy_and_cannot_control_orders(monkeypatch):
    monkeypatch.setattr(mod, "read_object", lambda path: {})
    monkeypatch.setattr(mod, "unit_active", lambda name: False)
    monkeypatch.setattr(mod.os, "getloadavg", lambda: (0.1, 0.2, 0.3))
    monkeypatch.setattr(mod.os, "cpu_count", lambda: 1)
    monkeypatch.setattr(mod.os, "statvfs", lambda path: type("S", (), {"f_blocks": 10, "f_frsize": 1, "f_bavail": 5})())
    monkeypatch.setattr(mod, "cpu_percent", lambda: 1.0)
    monkeypatch.setattr(mod, "memory", lambda: {"used_mib": 1})
    value = mod.build_snapshot(now=datetime(2026, 8, 17, tzinfo=timezone.utc))
    assert value["surface_role"] == "legacy_infrastructure_health_only"
    assert value["product_api"] is False
    assert value["safety"]["live_trading_allowed"] is False
    assert value["safety"]["order_controls_exposed"] is False
