from __future__ import annotations

from datetime import date
from pathlib import Path

from scripts.thermal_core_closeout_monitor import (
    build_monitor,
    collect_candidate_rows,
    load_day_max_regression_audit_facts,
    load_source_closeout_audit_facts,
)


def candidate(**kwargs):
    row = {
        "icao": "LEMD",
        "city": "Madrid",
        "local_date": "2026-05-20",
        "bucket_c": 30.0,
        "market_unit": "C",
        "side": "NO",
        "thermal_core_label": "post_peak_upper_NO",
        "strategy_code": "THERMAL_CORE_post_peak_upper_NO",
        "price": 0.45,
    }
    row.update(kwargs)
    return row


def test_closeout_monitor_resolves_no_and_yes_from_daily_fact() -> None:
    rows = [
        candidate(bucket_c=30.0, side="NO", thermal_core_label="post_peak_upper_NO"),
        candidate(bucket_c=25.0, side="YES", thermal_core_label="confirmed_bucket_lag"),
    ]
    facts = {
        ("LEMD", "2026-05-20"): {
            "actual_max_c": 25.2,
            "source": "fixture",
        }
    }

    payload = build_monitor(
        candidate_rows=rows,
        closeout_payload={"rows": []},
        daily_facts=facts,
        reference_date=date(2026, 5, 21),
    )

    assert payload["by_status"] == {"win": 2}
    assert payload["by_outcome"] == {"NO_win": 1, "YES_win": 1}
    groups = {row["label"]: row for row in payload["groups"]}
    assert groups["confirmed_bucket_lag"]["wins"] == 1
    assert groups["post_peak_upper_NO"]["wins"] == 1


def test_closeout_monitor_uses_market_unit_for_us_fahrenheit_contracts() -> None:
    rows = [
        candidate(
            icao="KLGA",
            city="New York",
            bucket_c=77.0,
            market_unit="F",
            side="YES",
            thermal_core_label="confirmed_bucket_lag",
        )
    ]
    facts = {
        ("KLGA", "2026-05-20"): {
            "actual_max_c": 25.0,
            "source": "fixture",
        }
    }

    payload = build_monitor(
        candidate_rows=rows,
        closeout_payload={"rows": []},
        daily_facts=facts,
        reference_date=date(2026, 5, 21),
    )

    row = payload["rows"][0]
    assert row["actual_market_bucket"] == 77.0
    assert row["outcome"] == "YES_win"


def test_closeout_monitor_keeps_current_day_pending() -> None:
    payload = build_monitor(
        candidate_rows=[candidate(local_date="2026-05-21")],
        closeout_payload={"rows": []},
        daily_facts={("LEMD", "2026-05-21"): {"actual_max_c": 29.8}},
        reference_date=date(2026, 5, 21),
    )

    assert payload["by_status"] == {"pending_closeout": 1}
    assert payload["rows"][0]["resolution_basis"] == "open_or_current_day"


def test_closeout_monitor_prefers_joined_closeout_over_daily_fact() -> None:
    payload = build_monitor(
        candidate_rows=[candidate(bucket_c=30.0, side="NO")],
        closeout_payload={
            "rows": [
                {
                    "icao": "LEMD",
                    "local_date": "2026-05-20",
                    "bucket_c": 30.0,
                    "settlement_yes": True,
                }
            ]
        },
        daily_facts={("LEMD", "2026-05-20"): {"actual_max_c": 25.2}},
        reference_date=date(2026, 5, 21),
    )

    row = payload["rows"][0]
    assert row["resolution_basis"] == "joined_no_avoid_closeout"
    assert row["outcome"] == "NO_lose"
    assert payload["by_status"] == {"loss": 1}


def test_collect_candidate_rows_deduplicates_across_sources() -> None:
    base = candidate()
    rows = collect_candidate_rows(
        {"rows": [base]},
        {"rows": [dict(base, price=0.44)]},
        firehose_rows=[dict(base, learning_class="THERMAL_CORE_post_peak_upper_NO")],
    )

    assert len(rows) == 1
    assert rows[0]["price"] == 0.45


def test_closeout_monitor_normalizes_paris_lfpg_to_lfpb_fact() -> None:
    rows = [
        candidate(
            icao="LFPG",
            city="Paris",
            bucket_c=24.0,
            side="NO",
            thermal_core_label="post_peak_upper_NO",
        )
    ]
    facts = {
        ("LFPB", "2026-05-20"): {
            "actual_max_c": 20.0,
            "source": "fixture",
        }
    }

    payload = build_monitor(
        candidate_rows=rows,
        closeout_payload={"rows": []},
        daily_facts=facts,
        reference_date=date(2026, 5, 21),
    )

    row = payload["rows"][0]
    assert row["icao"] == "LFPB"
    assert row["source_icao"] == "LFPG"
    assert row["outcome"] == "NO_win"


def test_load_source_closeout_audit_facts_reads_finalized_day_max(tmp_path: Path) -> None:
    path = tmp_path / "source_closeout_audit.jsonl"
    path.write_text(
        "\n".join(
            [
                '{"timestamp_utc":"2026-05-21T21:00:00+00:00","icao":"EFHK","date_local":"2026-05-21","day_max":18.0,"has_day_max":true,"audit_status":"finalized","closeout_mode":true,"verification_quality_grade":"C"}',
                '{"timestamp_utc":"2026-05-21T21:05:00+00:00","icao":"LFPG","date_local":"2026-05-21","day_max":20.0,"has_day_max":true,"audit_status":"finalized","closeout_mode":true,"verification_quality_grade":"B"}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    facts = load_source_closeout_audit_facts(path)

    assert facts[("EFHK", "2026-05-21")]["actual_max_c"] == 18.0
    assert facts[("LFPB", "2026-05-21")]["actual_max_c"] == 20.0
    assert facts[("LFPB", "2026-05-21")]["source_icao"] == "LFPG"


def test_load_day_max_regression_audit_facts_uses_max_saved_value(tmp_path: Path) -> None:
    path = tmp_path / "day_max_regression_audit.jsonl"
    path.write_text(
        "\n".join(
            [
                '{"timestamp_utc":"2026-05-22T10:00:00+00:00","icao":"EDDM","date":"2026-05-22","saved_max":23.0,"saved_time_local":"12:00"}',
                '{"timestamp_utc":"2026-05-22T14:00:00+00:00","icao":"EDDM","date":"2026-05-22","saved_max":24.0,"saved_time_local":"16:00"}',
                '{"timestamp_utc":"2026-05-22T15:00:00+00:00","icao":"LFPG","date":"2026-05-22","candidate_max":29.0,"saved_time_local":"17:00"}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    facts = load_day_max_regression_audit_facts(path)

    assert facts[("EDDM", "2026-05-22")]["actual_max_c"] == 24.0
    assert facts[("EDDM", "2026-05-22")]["obs_count"] == 2
    assert facts[("LFPB", "2026-05-22")]["actual_max_c"] == 29.0
    assert facts[("LFPB", "2026-05-22")]["source_layer"] == "day_max_regression_audit_fallback"
