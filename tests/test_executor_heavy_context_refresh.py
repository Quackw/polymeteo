from __future__ import annotations

import json
from pathlib import Path

from work import refresh_executor_heavy_context as worker


def test_select_batch_is_bounded_and_rotates() -> None:
    stations = [f"T{i}" for i in range(12)]

    first, cursor = worker.select_batch(stations, 0, 99)
    second, next_cursor = worker.select_batch(stations, cursor, 4)

    assert first == stations[:8]
    assert cursor == 8
    assert second == ["T8", "T9", "T10", "T11"]
    assert next_cursor == 0


def test_run_cycle_preserves_previous_row_on_failed_refresh(tmp_path, monkeypatch) -> None:
    output = tmp_path / "heavy.json"
    previous = {
        "schema_version": worker.SCHEMA_VERSION,
        "cursor": 0,
        "rows": {"CYYZ": {"station": "CYYZ", "status": "PROVEN", "sentinel": 7}},
    }
    output.write_text(json.dumps(previous), encoding="utf-8")
    monkeypatch.setattr(worker.pm, "STATIONS", {"CYYZ": {}, "EDDM": {}})
    monkeypatch.setattr(
        worker,
        "refresh_station",
        lambda station: {
            "station": station,
            "status": "NO_EVIDENCE",
            "errors": ["network"],
            "refreshed_at_utc": "2026-08-09T12:00:00+00:00",
        },
    )

    payload = worker.run_cycle(output=output, limit=1, deadline_seconds=60)

    assert payload["rows"]["CYYZ"]["sentinel"] == 7
    assert payload["completed_stations"] == []
    assert json.loads(output.read_text(encoding="utf-8"))["rows"]["CYYZ"]["sentinel"] == 7


def test_run_cycle_replaces_only_proven_selected_row(tmp_path, monkeypatch) -> None:
    output = tmp_path / "heavy.json"
    monkeypatch.setattr(worker.pm, "STATIONS", {"CYYZ": {}, "EDDM": {}})
    monkeypatch.setattr(
        worker,
        "refresh_station",
        lambda station: {
            "station": station,
            "status": "PROVEN",
            "errors": [],
            "refreshed_at_utc": "2026-08-09T12:00:00+00:00",
            "model_max_avg": 27.0,
        },
    )

    payload = worker.run_cycle(output=output, limit=1, deadline_seconds=60)

    assert payload["selected_stations"] == ["CYYZ"]
    assert payload["completed_stations"] == ["CYYZ"]
    assert payload["rows"]["CYYZ"]["model_max_avg"] == 27.0


def test_systemd_worker_is_bounded_and_cannot_trade() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (root / "deploy/systemd/polymeteo-heavy-context-refresh.service").read_text()
    timer = (root / "deploy/systemd/polymeteo-heavy-context-refresh.timer").read_text()

    assert "--limit 4" in service
    assert "--deadline-seconds 420" in service
    assert "TimeoutStartSec=480" in service
    assert "MemoryMax=1400M" in service
    assert "POLYMETEO_LIVE_TRADING_ENABLED=false" in service
    assert "POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false" in service
    assert "OnUnitActiveSec=10min" in timer
