from __future__ import annotations

from datetime import datetime, timezone

from scripts.thermal_core_feed_freshness_watchdog import check_trade_feed, check_jsonl


def test_trade_feed_watchdog_flags_stale_or_undercovered_feed(tmp_path):
    feed = tmp_path / "polytrade_signals.json"
    feed.write_text(
        '{"generated_at_utc":"2026-05-23T10:00:00+00:00","cities":[{"icao":"LFPB"}]}',
        encoding="utf-8",
    )

    row = check_trade_feed(feed, datetime(2026, 5, 23, 10, 30, tzinfo=timezone.utc))

    assert row["status"] == "critical"
    assert "trade_feed_stale:30.0m>10.0m" in row["issues"]
    assert "trade_feed_city_coverage:1<24" in row["issues"]


def test_jsonl_watchdog_reads_latest_timestamp(tmp_path):
    log = tmp_path / "feature.jsonl"
    log.write_text(
        '{"timestamp_utc":"2026-05-23T10:00:00+00:00"}\n'
        '{"timestamp_utc":"2026-05-23T10:14:00+00:00"}\n',
        encoding="utf-8",
    )

    row = check_jsonl(
        log,
        datetime(2026, 5, 23, 10, 20, tzinfo=timezone.utc),
        name="dry_run_feature_log",
        max_age_min=15.0,
    )

    assert row["status"] == "ok"
    assert row["age_min"] == 6.0
