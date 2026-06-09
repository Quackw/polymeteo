import json
from pathlib import Path

from scripts import weather_brain_historical_station_prior as prior


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def brain_row(**overrides: object) -> dict:
    row = {
        "icao": "KORD",
        "city": "Chicago 🇺🇸",
        "local_date": "2026-06-05",
        "market_unit": "F",
        "brain_verdict": "brain_primary_with_neighbor_watch",
        "primary_bucket": 89,
        "runner_up_buckets": [{"bucket": 88, "probability": 0.18}, {"bucket": 90, "probability": 0.16}],
        "confidence": 61,
    }
    row.update(overrides)
    return row


def shadow_row(station: str, date: str, bucket: int, unit: str = "F", city: str = "Chicago") -> dict:
    return {
        "station": station,
        "city": city,
        "local_date": date,
        "daily_max_display_bucket": bucket,
        "daily_max_display_unit": unit,
        "closeout_status": "matched_wu_web_market",
        "settlement_source": "WU_WEB",
    }


def build(tmp_path: Path, *, brain: list[dict], shadow: list[dict], city_days=None, profile=None, weather=None) -> dict:
    brain_p = tmp_path / "brain.json"
    profile_p = tmp_path / "profile.json"
    weather_p = tmp_path / "weather.json"
    city_days_p = tmp_path / "weather_city_days.jsonl"
    data_dir = tmp_path / "data"
    write_json(brain_p, {"rows": brain})
    write_json(profile_p, {"rows": profile or []})
    write_json(weather_p, {"rows": weather or []})
    write_jsonl(city_days_p, city_days or [])
    write_jsonl(data_dir / "chicago" / "chicago_shadow_journal.jsonl", shadow)
    return prior.build_payload(
        brain_json=brain_p,
        city_profile_json=profile_p,
        weather_impact_json=weather_p,
        weather_city_days=city_days_p,
        data_dir=data_dir,
        include_station_daily_archives=False,
        generated_at_utc="2026-06-05T10:00:00+00:00",
    )


def test_station_season_prior_supports_primary(tmp_path: Path) -> None:
    shadow = [
        shadow_row("KORD", f"2025-06-{day:02d}", 89 if day <= 4 else 88)
        for day in range(1, 10)
    ]
    payload = build(tmp_path, brain=[brain_row()], shadow=shadow)

    row = payload["rows"][0]
    assert row["source_scope"] == "station_season"
    assert row["sample_n"] == 9
    assert row["primary_bucket_hits"] == 4
    assert row["primary_bucket_rate"] == 0.4444
    assert row["prior_verdict"] == "supports_primary"
    assert row["severity"] == "clean"


def test_city_fallback_is_used_when_station_history_missing(tmp_path: Path) -> None:
    city_days = [
        {
            "city": "Chicago",
            "contract_date_iso": f"2026-06-{day:02d}",
            "winning_bucket": "89°F",
            "source_hints": ["wunderground"],
        }
        for day in range(1, 14)
    ]
    payload = build(tmp_path, brain=[brain_row()], shadow=[], city_days=city_days)

    row = payload["rows"][0]
    assert row["source_scope"] == "city_season_fallback"
    assert row["sample_n"] == 13
    assert row["prior_verdict"] == "supports_primary"


def test_low_history_is_reported_as_insufficient(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(icao="ZSQD", city="Qingdao 🇨🇳", market_unit="C", primary_bucket=27)],
        shadow=[shadow_row("ZSQD", "2026-06-01", 27, unit="C", city="Qingdao")],
    )

    row = payload["rows"][0]
    assert row["prior_verdict"] == "insufficient_history"
    assert row["severity"] == "P1"
    assert payload["summary"]["active_p1"] == 1


def test_directional_bias_is_context_not_repair(tmp_path: Path) -> None:
    shadow = [
        shadow_row("KORD", f"2025-06-{day:02d}", 93 if day <= 6 else 92)
        for day in range(1, 10)
    ]
    payload = build(tmp_path, brain=[brain_row()], shadow=shadow)

    row = payload["rows"][0]
    assert row["prior_verdict"] == "station_directional_context"
    assert row["directional_bias"] == "history_tends_above_primary"
    assert row["severity"] == "clean"


def test_city_all_dates_directional_bias_is_context_not_repair(tmp_path: Path) -> None:
    city_days = [
        {
            "city": "Chicago",
            "contract_date_iso": f"2026-01-{day:02d}",
            "winning_bucket": "93°F",
            "source_hints": ["wunderground"],
        }
        for day in range(1, 14)
    ]
    payload = build(tmp_path, brain=[brain_row()], shadow=[], city_days=city_days)

    row = payload["rows"][0]
    assert row["source_scope"] == "city_all_dates_fallback"
    assert row["prior_verdict"] == "weak_directional_context"
    assert row["severity"] == "clean"
