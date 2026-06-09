import json
from pathlib import Path

from scripts import weather_brain_historical_prior_coverage_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, prior_rows: list[dict], brain_rows=None) -> dict:
    prior_p = tmp_path / "prior.json"
    brain_p = tmp_path / "brain.json"
    write_json(prior_p, {"rows": prior_rows})
    write_json(brain_p, {"rows": brain_rows or []})
    return audit.build_payload(
        prior_json=prior_p,
        brain_json=brain_p,
        generated_at_utc="2026-06-05T10:00:00+00:00",
    )


def prior_row(**overrides: object) -> dict:
    row = {
        "icao": "KORD",
        "city": "Chicago",
        "local_date": "2026-06-05",
        "primary_bucket": 89,
        "prior_verdict": "neutral_history",
        "source_scope": "station_season",
        "sample_n": 35,
    }
    row.update(overrides)
    return row


def test_station_season_with_depth_is_usable() -> None:
    payload = build(Path('/tmp/coverage-audit-test-a'), [prior_row()])
    row = payload["rows"][0]
    assert row["coverage_status"] == "station_prior_strong"
    assert row["severity"] == "clean"
    assert row["repair_method"] == "observe"


def test_existing_shadow_pack_is_high_priority_repair() -> None:
    payload = build(Path('/tmp/coverage-audit-test-b'), [prior_row(icao="KAUS", source_scope="city_all_dates_fallback", sample_n=21)])
    row = payload["rows"][0]
    assert row["coverage_status"] == "city_all_dates_context_only"
    assert row["severity"] == "clean"
    assert row["repair_method"] == "run_existing_shadow_pack"


def test_insufficient_history_needs_connector_when_no_workflow_exists() -> None:
    payload = build(Path('/tmp/coverage-audit-test-c'), [prior_row(icao="OEJN", source_scope="city_all_dates_fallback", sample_n=3, prior_verdict="insufficient_history")])
    row = payload["rows"][0]
    assert row["coverage_status"] == "missing_station_prior"
    assert row["severity"] == "P1"
    assert row["repair_method"] == "needs_new_source_connector"
    assert row["fill_priority"] == "high"


def test_city_season_fallback_is_p1_until_station_history_exists() -> None:
    payload = build(Path('/tmp/coverage-audit-test-d'), [prior_row(icao="KLGA", source_scope="city_season_fallback", sample_n=90)])
    row = payload["rows"][0]
    assert row["coverage_status"] == "city_season_fallback"
    assert row["severity"] == "P1"
    assert row["repair_method"] == "run_existing_shadow_pack"


def test_remaining_base_config_cities_have_iem_backfill_path() -> None:
    payload = build(
        Path('/tmp/coverage-audit-test-e'),
        [
            prior_row(icao=icao, source_scope="city_all_dates_fallback", sample_n=0, prior_verdict="insufficient_history")
            for icao in ("CYYZ", "KBKF", "KSFO", "ZUCK")
        ],
    )
    by_icao = {row["icao"]: row for row in payload["rows"]}
    for icao in ("CYYZ", "KBKF", "KSFO", "ZUCK"):
        assert by_icao[icao]["repair_method"] == "run_iem_asos_backfill"
        assert "asian_history_scraper.py" in by_icao[icao]["repair_command_or_note"]
