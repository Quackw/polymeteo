from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from core.noaa_direct_intake_v1 import project_awc_metar
from work.run_noaa_direct_intake_v1 import build_receipt, run_cycle


NOW = datetime(2026, 8, 30, 8, 31, 43, tzinfo=timezone.utc)


def awc_row(station: str = "OPKC", temp: float = 30.0) -> dict:
    return {
        "icaoId": station,
        "reportTime": "2026-08-30T08:30:00Z",
        "receiptTime": "2026-08-30T08:30:12Z",
        "temp": temp,
        "dewp": 22.0,
        "rawOb": f"{station} 300830Z 24022KT 4000 HZ SCT020 BKN030 30/22 Q1004",
    }


def source_contract() -> dict:
    return {
        "schema_version": 1,
        "publication_status": "PUBLISHED",
        "rows": [{
            "icao": "OPKC",
            "local_date": "2026-08-30",
            "settlement_identity_status": "MATCH",
            "settlement_identity_ready": True,
            "source_match_status": "match",
            "polymarket_resolution_family": "NOAA_WRH",
            "declared_station_code": "OPKC",
            "polymarket_station_hint": "OPKC",
            "event_found": True,
            "market_unit": "C",
            "passport_bucket_rule": "reported_whole_degree",
            "event_slug": "highest-temperature-in-karachi-on-august-30-2026",
            "resolution_source_url": "https://www.weather.gov/wrh/timeseries?site=opkc",
            "resolution_table_or_field": "Temp",
            "contract_hash": "a" * 64,
        }]
    }


def ladder(maximum: float = 29.0) -> dict:
    return {
        "aviation_max_by_case": {
            "OPKC|2026-08-30": {
                "retained_station_day_high_water_c": maximum,
            }
        }
    }


def test_projection_matches_executor_semantics() -> None:
    projected = project_awc_metar("OPKC", awc_row(), received_at_utc=NOW)
    assert projected is not None
    assert projected["raw"].startswith("OPKC 300830Z")
    assert projected["obs_dt"] == "2026-08-30T08:30:00+00:00"
    assert projected["temp_c"] == 30
    assert projected["temp_c_precise"] == 30.0
    assert projected["source"] == "AviationWeather batch / NOAA"


def test_raw_bulletin_clock_precedes_future_projected_report_time() -> None:
    row = awc_row()
    row["reportTime"] = "2026-08-30T09:00:00Z"
    projected = project_awc_metar("OPKC", row, received_at_utc=NOW)
    assert projected is not None
    assert projected["obs_dt"] == "2026-08-30T08:30:00+00:00"


def test_shadow_cycle_writes_no_trading_mutation(tmp_path: Path) -> None:
    report = run_cycle(
        rows=[awc_row()], source_contract=source_contract(), state={},
        ladder_state=ladder(), executor_control={}, output_root=tmp_path,
        mode="shadow", now_utc=NOW,
    )
    assert report["new_receipt_count"] == 1
    assert report["safety"]["trading_mutations"] == 0
    batch = json.loads((tmp_path / "batch.json").read_text())
    assert batch["shadow_only"] is True
    receipt = json.loads((tmp_path / "latest.json").read_text())
    assert receipt["previous_max_c"] == 29.0
    assert receipt["new_max_c"] == 30.0
    assert receipt["intake_mode"] == "shadow"


def test_repeated_observation_is_deduplicated(tmp_path: Path) -> None:
    run_cycle(
        rows=[awc_row()], source_contract=source_contract(), state={},
        ladder_state=ladder(), executor_control={}, output_root=tmp_path,
        mode="shadow", now_utc=NOW,
    )
    state = json.loads((tmp_path / "state.json").read_text())
    report = run_cycle(
        rows=[awc_row()], source_contract=source_contract(), state=state,
        ladder_state=ladder(), executor_control={}, output_root=tmp_path,
        mode="shadow", now_utc=NOW,
    )
    assert report["new_receipt_count"] == 0
    assert len(list((tmp_path / "receipts").glob("*.json"))) == 1


def test_missing_baseline_seeds_without_transition(tmp_path: Path) -> None:
    report = run_cycle(
        rows=[awc_row()], source_contract=source_contract(), state={},
        ladder_state={}, executor_control={}, output_root=tmp_path,
        mode="active", now_utc=NOW,
    )
    assert report["new_receipt_count"] == 0
    assert not (tmp_path / "latest.json").exists()


def test_receipt_identity_changes_with_direct_first_seen() -> None:
    observation = project_awc_metar("OPKC", awc_row(), received_at_utc=NOW)
    assert observation is not None
    receipt = build_receipt(
        station="OPKC", local_date="2026-08-30", old_max=29.0,
        new_max=30.0, observation=observation, observation_id="b" * 64,
        first_seen_at=NOW.isoformat(timespec="seconds"),
        persisted_at=NOW.isoformat(timespec="seconds"), mode="shadow",
    )
    assert len(receipt["receipt_id"]) == 64
    assert receipt["intake_publisher"] == "server68_noaa_direct_intake_v1"


def test_newer_direct_observation_is_not_false_divergence(tmp_path: Path) -> None:
    control_row = awc_row()
    control_row["reportTime"] = "2026-08-30T08:00:00Z"
    control_row["rawOb"] = "OPKC 300800Z 24010KT 9999 SCT020 29/22 Q1004"
    from core.noaa_direct_intake_v1 import project_awc_metar
    from core.source_first_seen_clock_v1 import metar_observation_identity
    control_observation = project_awc_metar(
        "OPKC", control_row, received_at_utc=NOW,
    )
    assert control_observation is not None
    report = run_cycle(
        rows=[awc_row()], source_contract=source_contract(), state={},
        ladder_state=ladder(), executor_control={
            "OPKC": {
                "last_good_metar": control_observation,
                "last_good_metar_observation_id": metar_observation_identity(
                    control_observation
                ),
            }
        }, output_root=tmp_path, mode="shadow", now_utc=NOW,
    )
    comparison = report["control_comparison"]
    assert comparison["direct_ahead_count"] == 1
    assert comparison["mismatch_count"] == 0


def test_unit_defaults_to_shadow_without_trigger() -> None:
    root = Path(__file__).resolve().parents[1]
    unit = (root / "deploy/systemd/weather-noaa-direct-intake-v1.service").read_text()
    assert "POLYMETEO_NOAA_DIRECT_INTAKE_MODE=shadow" in unit
    assert "OnSuccess=" not in unit
    assert "orders" not in unit.lower()


def test_active_boundary_has_one_direct_trigger_and_legacy_control_only() -> None:
    root = Path(__file__).resolve().parents[1]
    active = (
        root
        / "deploy/systemd/weather-noaa-direct-intake-v1.service.d/60-active-trigger.conf"
    ).read_text()
    legacy = (
        root
        / "deploy/systemd/weather-source-high-water-receipt-pull.service.d/60-trigger.conf"
    ).read_text()
    bridge = (
        root / "deploy/systemd/weather-station-max-jump-source-bridge-v1.service"
    ).read_text()
    assert "POLYMETEO_NOAA_DIRECT_INTAKE_MODE=active" in active
    assert "OnSuccess=weather-noaa-direct-intake-trigger-v1.service" in active
    assert "OnSuccess=\n" in legacy
    assert "weather-source-high-water-receipt-trigger-v1.service" not in legacy
    assert "noaa_direct_intake_v1/latest.json" in bridge
    assert "source_high_water_receipt_v1/latest.json" not in bridge


def test_direct_intake_runtime_closure_is_manifested() -> None:
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads(
        (root / "config/runtime_code_identity_manifest.json").read_text()
    )
    paths = {str(row.get("path") or "") for row in manifest["entries"]}
    assert {
        "core/all_city_source_fast_check_v1.py",
        "core/noaa_direct_intake_v1.py",
        "core/event_source_authority_v1.py",
        "core/peak_timing_advisory.py",
        "core/source_first_seen_clock_v1.py",
        "work/run_noaa_direct_intake_v1.py",
        "deploy/systemd/weather-noaa-direct-intake-v1.service",
        "deploy/systemd/weather-noaa-direct-intake-v1.service.d/60-active-trigger.conf",
        "deploy/systemd/weather-noaa-direct-intake-v1.timer",
        "deploy/systemd/weather-noaa-direct-intake-trigger-v1.service",
    } <= paths
