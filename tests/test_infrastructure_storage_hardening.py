from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_journald_caps_preserve_space_and_avoid_duplicate_syslog() -> None:
    expected = {
        "server68": "SystemMaxUse=500M",
        "server174": "SystemMaxUse=300M",
    }
    for server, cap in expected.items():
        text = (
            ROOT
            / "deploy/systemd"
            / f"journald-polymeteo-storage-{server}.conf"
        ).read_text(encoding="utf-8")
        assert cap in text
        assert "SystemKeepFree=4G" in text
        assert "RuntimeMaxUse=100M" in text
        assert "MaxRetentionSec=14day" in text
        assert "ForwardToSyslog=no" in text

    identity = json.loads(
        (ROOT / "config/runtime_code_identity_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    installed = {
        entry.get("path"): entry.get("installed_path")
        for entry in identity["entries"]
    }
    assert installed["deploy/systemd/journald-polymeteo-storage-server68.conf"] == (
        "/etc/systemd/journald.conf.d/zz-polymeteo-storage.conf"
    )


def test_rsyslog_rotation_is_daily_compressed_and_bounded() -> None:
    text = (
        ROOT / "deploy/logrotate/rsyslog-polymeteo"
    ).read_text(encoding="utf-8")
    assert "\tdaily\n" in text
    assert "\trotate 7\n" in text
    assert "\tmaxsize 250M\n" in text
    assert "\tsu root adm\n" in text
    assert "\tcreate 0640 syslog adm\n" in text
    assert "\tcompress\n" in text
    assert "delaycompress" not in text
    assert "/usr/lib/rsyslog/rsyslog-rotate" in text


def test_ssh_hardening_preserves_key_route_and_bounds_one_source() -> None:
    text = (ROOT / "deploy/ssh/60-polymeteo-hardening.conf").read_text(
        encoding="utf-8"
    )
    assert "PasswordAuthentication no" in text
    assert "KbdInteractiveAuthentication no" in text
    assert "PubkeyAuthentication yes" in text
    assert "PermitRootLogin prohibit-password" in text
    assert "LoginGraceTime 20" in text
    assert "MaxAuthTries 3" in text
    assert "MaxStartups 20:30:60" in text
    assert "PerSourceMaxStartups 3" in text
    assert "AllowUsers" not in text
    assert "AllowGroups" not in text


def test_redundant_us_ladder_capture_is_bounded_below_primary_cadence() -> None:
    text = (
        ROOT / "deploy/systemd/weather-us-ladder-books.timer"
    ).read_text(encoding="utf-8")
    assert "*:03,13,23,33,43,53:00" in text
    assert "OnUnitActiveSec=2min" not in text
    assert "Unit=weather-us-ladder-books.service" in text


def test_noncritical_research_timers_are_staggered_and_not_subminute() -> None:
    expected = {
        "weather-strategy-arbiter.timer": "*:08,23,38,53:00",
        "weather-next-degree-limit-entry-shadow.timer": "*:39:00",
        "weather-compact-portfolio-execution-shadow.timer": "*:47:00",
        "weather-weatherbuck-early-paper.timer": "*:12,42:00",
    }
    for name, cadence in expected.items():
        text = (ROOT / "deploy/systemd" / name).read_text(encoding="utf-8")
        assert cadence in text
        assert "OnUnitActiveSec=30s" not in text
        assert "OnUnitActiveSec=1min" not in text
