from __future__ import annotations

import json
from pathlib import Path

import work.capture_temperature_ladder_source_fast_path_v1 as fast


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_source_fast_path_reuses_canonical_baseline_without_book_fetch_or_state_write(
    tmp_path: Path, monkeypatch,
) -> None:
    cache = tmp_path / "cache.json"
    state = tmp_path / "state.json"
    contract = tmp_path / "contract.json"
    out = tmp_path / "out"
    write_json(cache, {"rows": []})
    write_json(state, {
        "aviation_max_by_case": {
            "KSFO|2026-08-29": {
                "retained_station_day_high_water_c": 20.0,
            },
        },
    })
    write_json(contract, {"rows": []})
    state_before = state.read_bytes()
    seen = {}

    monkeypatch.setattr(
        fast,
        "declared_event_station_dates",
        lambda *_args, **_kwargs: {("KSFO", "2026-08-29")},
    )
    monkeypatch.setattr(
        fast.ladder,
        "load_targets",
        lambda *_args, **_kwargs: [{
            "icao": "KSFO", "local_date": "2026-08-29",
            "side": "YES", "token_id": "token-72",
            "bucket_c": 72.0, "bucket_label": "72",
            "market_unit": "F", "bucket_interval_c": {
                "low": 21.944444, "high": 22.5,
            },
        }],
    )
    monkeypatch.setattr(
        fast.ladder,
        "enrich_targets",
        lambda rows: [{
            **rows[0],
            "weather_facts": {"same_station_aviation_high_water_evidence": {}},
        }],
    )

    def project(rows, previous):
        seen["previous"] = previous
        rows[0]["weather_facts"][
            "same_station_aviation_high_water_evidence"
        ] = {
            "schema_version": "aviation_station_day_high_water_v1",
            "status": "PROVEN",
            "previous_station_day_high_water_c": 20.0,
            "retained_station_day_high_water_c": 21.0,
        }
        return {"KSFO|2026-08-29": {"retained_station_day_high_water_c": 21.0}}

    monkeypatch.setattr(fast.ladder, "enforce_monotonic_aviation_max", project)
    monkeypatch.setattr(fast.ladder, "code_sha256", lambda: "a" * 64)

    result = fast.project(
        cache=cache, canonical_state=state, source_contract=contract,
        out_dir=out,
    )

    assert seen["previous"]["KSFO|2026-08-29"][
        "retained_station_day_high_water_c"
    ] == 20.0
    assert state.read_bytes() == state_before
    assert result["canonical_state_modified"] is False
    assert result["clob_book_fetches"] == 0
    assert result["projected_station_days"] == 1
    weather = json.loads((out / "weather_latest.json").read_text())
    assert weather["schema_version"] == "temperature_ladder_weather_latest_v1"
    assert weather["rows"][0]["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]["retained_station_day_high_water_c"] == 21.0


def test_fast_bridge_and_full_bridge_share_one_lock_and_writer_paths() -> None:
    root = Path(__file__).resolve().parents[1]
    canonical = (
        root / "deploy/systemd/weather-station-max-jump-source-bridge-v1.service"
    ).read_text()
    fast_bridge = (
        root
        / "deploy/systemd/weather-station-max-jump-source-fast-bridge-v1.service"
    ).read_text()
    for required in (
        "/run/weather-station-max-jump-source-bridge-v1/run.lock",
        "outputs/station_max_jump_atomic_v1/requests.jsonl",
        "outputs/station_max_jump_source_bridge_v1/state.json",
    ):
        assert required in canonical
        assert required in fast_bridge
    assert (
        "/opt/weather-hunt/state/server68/outputs/"
        "temperature_ladder_source_fast_path_v1/weather_latest.json"
    ) in fast_bridge


def test_fast_path_is_chained_from_noaa_collector_and_has_no_live_surface() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (
        root / "deploy/systemd/weather-temperature-ladder-source-fast-path-v1.service"
    ).read_text()
    drop_in = (
        root / "deploy/systemd/weather-us-official-sources.service.d"
        / "75-temperature-ladder-source-fast-path-v1.conf"
    ).read_text()
    tmpfiles = (
        root
        / "deploy/tmpfiles/weather-temperature-ladder-source-fast-path-v1.conf"
    ).read_text()
    assert "OnSuccess=weather-temperature-ladder-source-fast-path-v1.service" in drop_in
    assert "capture_temperature_ladder_source_fast_path_v1.py" in service
    assert "temperature_ladder_books/state.json" in service
    assert "polymarket_connection_quote_cache.json" in service
    assert (
        "/opt/weather-hunt/state/server68/outputs/"
        "temperature_ladder_source_fast_path_v1"
    ) in tmpfiles
    assert "live_enabled" not in service
    assert "Telegram" not in service
    assert "orders" not in service.lower()
