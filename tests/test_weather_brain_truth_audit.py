import json
from pathlib import Path
from types import SimpleNamespace

from scripts import weather_brain_truth_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def brain_row(**overrides: object) -> dict:
    row = {
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "local_date": "2026-06-03",
        "market_unit": "C",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 34,
        "runner_up_buckets": [{"bucket": 33, "probability": 0.2}, {"bucket": 35, "probability": 0.18}],
        "confidence": 82,
        "heating_path": "accelerating",
        "source_trust": "high_weather_trust",
        "bucket_risk": "focused_bucket_risk",
        "why_this_bucket": "primary=34",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    brain_rows: list[dict],
    truth_rows: list[dict],
    closeout_rows: list[dict] | None = None,
    source_closeout_rows: list[dict] | None = None,
    station_profiles: dict | None = None,
) -> dict:
    brain = tmp_path / "brain.json"
    feature = tmp_path / "feature.jsonl"
    journal = tmp_path / "journal.jsonl"
    closeout = tmp_path / "closeout.json"
    source_closeout = tmp_path / "source_closeout.jsonl"
    write_json(brain, {"generated_at_utc": "2026-06-04T00:00:00+00:00", "rows": brain_rows})
    write_jsonl(feature, truth_rows)
    write_json(closeout, {"generated_at_utc": "2026-06-05T00:00:00+00:00", "rows": closeout_rows or []})
    write_jsonl(source_closeout, source_closeout_rows or [])
    return audit.build_payload(
        brain_json=brain,
        feature_log_jsonl=feature,
        journal_jsonl=journal,
        closeout_json=closeout,
        source_closeout_jsonl=source_closeout,
        station_profiles=station_profiles,
        append_current=True,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def test_truth_audit_scores_exact_hit(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row()],
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-03", "truth_bucket": 34, "truth_status": "market_confirmed"}],
    )

    assert payload["summary"]["new_snapshots_appended"] == 1
    assert payload["summary"]["by_audit_verdict"]["exact_hit"] == 1
    assert payload["summary"]["usable_hit_rate"] == 1.0
    assert payload["rows"][0]["audit_verdict"] == "exact_hit"


def test_truth_audit_counts_runner_up_as_usable_hit(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row(primary_bucket=34, runner_up_buckets=[{"bucket": 33, "probability": 0.31}])],
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-03", "truth_bucket": 33}],
    )

    assert payload["summary"]["by_audit_verdict"]["runner_up_hit"] == 1
    assert payload["summary"]["usable_hit_rate"] == 1.0


def test_truth_audit_does_not_punish_context_only_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row(brain_verdict="brain_blocked_source", primary_bucket=34)],
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-03", "truth_bucket": 32}],
    )

    assert payload["summary"]["by_audit_verdict"]["context_only_not_claimed"] == 1
    assert payload["summary"]["claimed_scored_snapshots"] == 0
    assert payload["summary"]["quality"] == "waiting_for_truth"


def test_truth_audit_marks_pending_truth(tmp_path: Path) -> None:
    payload = build(tmp_path, brain_rows=[brain_row()], truth_rows=[])

    assert payload["summary"]["by_audit_verdict"]["pending_truth"] == 1
    assert payload["rows"][0]["truth_bucket"] is None


def test_truth_audit_uses_closed_paper_closeout_as_supplemental_truth(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row()],
        truth_rows=[],
        closeout_rows=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-03",
                "status": "win",
                "actual_market_bucket": 34,
                "actual_max_c": 34.2,
                "resolution_basis": "resolved_from_local_daily_fact",
                "timestamp_utc": "2026-06-04T23:00:00+00:00",
            }
        ],
    )

    assert payload["summary"]["by_audit_verdict"]["exact_hit"] == 1
    assert payload["rows"][0]["truth_source"] == "thermal_core_paper_order_closeout"
    assert payload["summary"]["by_truth_source"]["thermal_core_paper_order_closeout"] == 1


def test_truth_audit_ignores_pending_closeout_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row()],
        truth_rows=[],
        closeout_rows=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-03",
                "status": "pending_closeout",
                "actual_market_bucket": 34,
            }
        ],
    )

    assert payload["summary"]["by_audit_verdict"]["pending_truth"] == 1


def test_truth_audit_uses_source_closeout_audit_fact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row(primary_bucket=34)],
        truth_rows=[],
        source_closeout_rows=[
            {
                "icao": "ZGSZ",
                "date_local": "2026-06-03",
                "audit_status": "finalized",
                "has_day_max": True,
                "day_max": 34.2,
                "timestamp_utc": "2026-06-04T23:00:00+00:00",
                "verification_quality_grade": "A",
            }
        ],
    )

    assert payload["summary"]["by_audit_verdict"]["exact_hit"] == 1
    assert payload["rows"][0]["truth_source"] == "source_closeout_audit"
    assert payload["rows"][0]["truth_bucket"] == 34


def test_truth_audit_converts_source_closeout_to_fahrenheit_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row(icao="KMIA", market_unit="F", primary_bucket=84)],
        truth_rows=[],
        source_closeout_rows=[
            {
                "icao": "KMIA",
                "date_local": "2026-06-03",
                "audit_status": "finalized",
                "has_day_max": True,
                "day_max": 28.9,
                "timestamp_utc": "2026-06-04T23:00:00+00:00",
            }
        ],
    )

    assert payload["summary"]["by_audit_verdict"]["exact_hit"] == 1
    assert payload["rows"][0]["truth_bucket"] == 84


def test_truth_audit_uses_station_daily_max_series_as_supplemental_truth(tmp_path: Path) -> None:
    daily = tmp_path / "ZSQD_daily_max_series.csv"
    daily.write_text(
        "\n".join(
            [
                "icao,city,local_date,daily_max_c,daily_max_time_local,observation_count,source",
                "ZSQD,Qingdao Jiaodong,2026-06-05,26.0,2026-06-05 15:00 CST,21,IEM_ASOS_METAR",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    station_profiles = {
        "ZSQD": SimpleNamespace(
            station_id="ZSQD",
            city="Qingdao",
            daily_path=daily,
            daily_date_column="local_date",
            daily_tmax_column="daily_max_c",
        )
    }

    payload = build(
        tmp_path,
        brain_rows=[brain_row(icao="ZSQD", market_unit="C", local_date="2026-06-05", primary_bucket=26)],
        truth_rows=[],
        station_profiles=station_profiles,
    )

    assert payload["summary"]["by_audit_verdict"]["exact_hit"] == 1
    assert payload["rows"][0]["truth_source"] == "station_daily_max_series"
    assert payload["rows"][0]["truth_max_c"] == 26.0
    assert payload["rows"][0]["truth_bucket"] == 26
