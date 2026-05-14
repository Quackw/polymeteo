from __future__ import annotations

from pathlib import Path

from scripts.audit_codex_automations import collect_automations


def test_collect_automations_classifies_known_and_unknown(tmp_path: Path):
    known = tmp_path / "polymeteo-morning-report"
    known.mkdir()
    (known / "automation.toml").write_text(
        '\n'.join(
            [
                "version = 1",
                'id = "polymeteo-morning-report"',
                'kind = "cron"',
                'name = "Morning"',
                'status = "ACTIVE"',
                'rrule = "FREQ=DAILY"',
            ]
        ),
        encoding="utf-8",
    )
    unknown = tmp_path / "new-job"
    unknown.mkdir()
    (unknown / "automation.toml").write_text(
        '\n'.join(
            [
                "version = 1",
                'id = "new-job"',
                'kind = "cron"',
                'name = "New"',
                'status = "PAUSED"',
                'rrule = "FREQ=WEEKLY"',
            ]
        ),
        encoding="utf-8",
    )

    rows = collect_automations(tmp_path)
    by_id = {row["id"]: row for row in rows}

    assert by_id["polymeteo-morning-report"]["recommendation"] == "keep"
    assert by_id["new-job"]["recommendation"] == "review"


def test_collect_automations_classifies_unified_city_shadow_refresh(tmp_path: Path):
    path = tmp_path / "polymeteo-city-shadow-refresh"
    path.mkdir()
    (path / "automation.toml").write_text(
        '\n'.join(
            [
                "version = 1",
                'id = "polymeteo-city-shadow-refresh"',
                'kind = "cron"',
                'name = "City Shadow Refresh"',
                'status = "ACTIVE"',
                'rrule = "FREQ=DAILY"',
            ]
        ),
        encoding="utf-8",
    )

    rows = collect_automations(tmp_path)

    assert rows[0]["group"] == "city_shadow_refresh"
    assert rows[0]["recommendation"] == "keep"
