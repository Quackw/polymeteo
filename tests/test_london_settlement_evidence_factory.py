from __future__ import annotations

from analysis import project_london_settlement_evidence_factory as london


def test_tmax_and_tmin_are_split_into_separate_market_types():
    dual = [
        {
            "date": "2026-04-05",
            "tmax_c": "14.0",
            "tmax_bucket": "14",
            "tmax_time_local": "2026-04-05T16:20:00+01:00",
            "tmax_segment": "normal_day_peak",
            "tmin_c": "8.0",
            "tmin_bucket": "8",
            "tmin_time_local": "2026-04-05T22:50:00+01:00",
            "tmin_segment": "evening_cold",
        }
    ]
    wu = [{"local_date": "2026-04-05", "wu_summary_max_c": "14.0", "wu_bucket": "14"}]

    tmax = london.build_tmax_evidence(dual, wu)
    tmin = london.build_tmin_evidence(dual, wu)

    assert tmax[0]["market_type"] == "tmax_day"
    assert tmax[0]["settlement_source"] == "WU_EGLC_daily_high"
    assert tmin[0]["market_type"] == "tmin_low"
    assert tmin[0]["temperature_side"] == "full_day_low"
    assert tmin[0]["settlement_source"] == "WU_EGLC_daily_low"


def test_tmin_evening_low_stays_eligible_not_overnight_only():
    dual = [
        {
            "date": "2026-04-05",
            "tmin_c": "8.0",
            "tmin_bucket": "8",
            "tmin_time_local": "2026-04-05T22:50:00+01:00",
            "tmin_segment": "evening_cold",
        }
    ]
    rows = london.build_tmin_evidence(dual, [{"local_date": "2026-04-05"}])

    assert rows[0]["archive_segment"] == "evening_cold"
    assert "full-day Tmin logic" in rows[0]["notes"]
    assert rows[0]["bucket_match"] == "pending"


def test_tmax_wu_archive_divergence_downgrades_trade_gate():
    dual = [{"date": "2026-04-18", "tmax_c": "16.0", "tmax_bucket": "16"}]
    wu = [{"local_date": "2026-04-18", "wu_summary_max_c": "18.0", "wu_bucket": "18"}]
    rows = london.build_tmax_evidence(dual, wu)

    assert rows[0]["bucket_match"] == "no"
    assert rows[0]["trade_gate"] == "support_only_clob_pending"
    assert "confidence must be downgraded" in rows[0]["notes"]


def test_summary_blocks_trading_without_tmin_wu_and_clob():
    tmax = [
        {"bucket_match": "yes", "settlement_minus_archive_c": "0.0"},
        {"bucket_match": "no", "settlement_minus_archive_c": "1.0"},
    ]
    tmin = [{"archive_segment": "morning_cold"}, {"archive_segment": "evening_cold"}]
    summary = london.evidence_summary(
        tmax,
        tmin,
        [{"source_status": "missing_clob_snapshot"}],
        [],
        [],
        london.daily_snapshot_skipped("2026-04-05"),
    )

    assert summary["trading_status"] == "not_trading"
    assert summary["tmin_wu_low_verified_rows"] == 0
    assert summary["clob_real_snapshot_rows"] == 0
    assert "London Tmin needs 7-10 WU low final rows" in summary["blocked_by"]


def test_summary_counts_unique_market_snapshots_not_bucket_rows():
    market_rows = [
        {
            "fetched_at_utc": "2026-04-27T08:00:00Z",
            "date": "2026-04-27",
            "market_type": "tmax_day",
            "snapshot_phase": "market_start",
            "slug": "highest-temperature-in-london-on-april-27-2026",
            "bucket": "16",
            "source_status": "ok",
        },
        {
            "fetched_at_utc": "2026-04-27T08:00:00Z",
            "date": "2026-04-27",
            "market_type": "tmax_day",
            "snapshot_phase": "market_start",
            "slug": "highest-temperature-in-london-on-april-27-2026",
            "bucket": "17",
            "source_status": "ok",
        },
        {
            "fetched_at_utc": "2026-04-27T22:00:00Z",
            "date": "2026-04-27",
            "market_type": "tmin_low",
            "snapshot_phase": "night_start",
            "slug": "lowest-temperature-in-london-on-april-27-2026",
            "bucket": "8",
            "source_status": "ok",
        },
        {
            "fetched_at_utc": "2026-04-27T22:00:00Z",
            "date": "2026-04-27",
            "market_type": "tmin_low",
            "snapshot_phase": "night_start",
            "slug": "lowest-temperature-in-london-on-april-27-2026",
            "bucket": "9",
            "source_status": "ok",
        },
    ]

    summary = london.evidence_summary([], [], [], market_rows, [], london.daily_snapshot_skipped("2026-04-27"))

    assert summary["market_snapshot_bucket_rows"] == 4
    assert summary["market_real_snapshot_bucket_rows"] == 4
    assert summary["market_snapshot_rows"] == 2
    assert summary["market_real_snapshot_rows"] == 2
    assert summary["clob_status"] == "partial"


def test_wu_payload_extracts_daily_high_and_low_buckets():
    payload = {
        "validTimeLocal": ["2026-04-05T00:00:00+0100"],
        "validTimeUtc": [1775343600],
        "temperatureMax": [14],
        "temperatureMin": [8],
    }
    row = london.wu_row_from_payload(payload, "2026-04-05")

    assert row["wu_tmax_c"] == "14.00"
    assert row["wu_tmin_c"] == "8.00"
    assert row["wu_tmax_bucket"] == "14"
    assert row["wu_tmin_bucket"] == "8"


def test_market_slugs_are_separate_for_high_and_low():
    assert london.market_slug("2026-04-27", "tmax_day") == "highest-temperature-in-london-on-april-27-2026"
    assert london.market_slug("2026-04-27", "tmin_low") == "lowest-temperature-in-london-on-april-27-2026"


def test_daily_reconciliation_uses_wu_low_for_tmin():
    archive = {
        "tmin_c": "7.0",
        "tmin_bucket": "7",
        "tmin_time_local": "2026-04-05T06:00:00+01:00",
        "tmin_segment": "morning_cold",
    }
    wu = {
        "source_status": "ok",
        "confirm_status": "finalized_confirmed",
        "finalized": "true",
        "wu_tmin_c": "8.00",
        "wu_tmin_bucket": "8",
    }
    market = {
        "source_status": "ok",
        "slug": "lowest-temperature-in-london-on-april-5-2026",
        "snapshot_phase": "closeout",
        "outcomes": [{"bucket": "8", "yes_price": 0.94}],
    }

    row = london.build_daily_reconciliation("2026-04-05", "tmin_low", archive, wu, market, "2026-04-06T07:00:00Z")

    assert row["temperature_side"] == "full_day_low"
    assert row["wu_final_c"] == "8.00"
    assert row["wu_archive_bucket_match"] == "no"
    assert row["market_top_bucket"] == "8"
