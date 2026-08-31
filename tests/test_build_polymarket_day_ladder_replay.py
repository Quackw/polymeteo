from scripts.build_polymarket_day_ladder_replay import (
    build,
    classify,
    classify_summaries,
    outcome_index,
    load_official_token_settlements,
    iter_jsonl_range,
    read_ladder_for_market_date,
    update_incremental_ladder_index,
    update_summary,
    write_reports,
)
import json
import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def ladder_row(timestamp: str, ask: float, *, token: str = "zgsz-35"):
    return {
        "captured_at_utc": timestamp,
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "local_date": "2026-07-31",
        "side": "YES",
        "bucket_label": "35",
        "token_id": token,
        "best_ask": ask,
        "best_bid": max(ask - 0.01, 0),
        "ask_depth_usd": 3.0,
        "fill_1usd": {"fully_filled": True, "avg_price": ask},
    }


def outcome(*, status, bucket="35", settlement_source=""):
    return {
        "station": "ZGSZ",
        "date": "2026-07-24",
        "latest_bucket": bucket,
        "latest_observed_max_c": bucket,
        "outcome_status": status,
        "settlement_source": settlement_source,
    }


def execution():
    return {
        "token_id": "yes35",
        "generated_at_utc": "2026-07-24T05:00:00Z",
        "best_ask": "0.20",
        "station": "ZGSZ",
        "city": "Shenzhen",
        "date": "2026-07-24",
        "side": "BUY YES",
        "bucket": "35",
        "can_fill_1usd": "yes",
        "book_depth_usd": "10",
    }


def test_provisional_weather_bucket_is_not_an_official_final():
    indexed = outcome_index([outcome(status="provisional_win", bucket="33")])
    row = indexed[("ZGSZ", "2026-07-24")]
    assert row["latest_observed_bucket"] == "33"
    assert row["official_final_bucket"] == ""
    assert row["truth_status"] == "open_or_provisional"

    rows, _ = build(
        "2026-07-24",
        [execution()],
        [],
        [outcome(status="provisional_win", bucket="33")],
    )
    assert rows[0]["final_bucket"] == ""
    assert rows[0]["latest_observed_bucket"] == "33"
    assert rows[0]["outcome_truth_status"] == "open_or_provisional"
    assert rows[0]["pattern"] != "FALSE_MIDDLE"


def test_official_settlement_can_label_the_winning_bucket():
    rows, _ = build(
        "2026-07-24",
        [execution()],
        [],
        [outcome(status="official_settled", bucket="35")],
    )
    assert rows[0]["final_bucket"] == "35"
    assert rows[0]["outcome_truth_status"] == "official"


def test_online_summary_matches_point_classification():
    points = [
        {
            "timestamp": "2026-07-24T05:00:00Z",
            "station": "ZGSZ", "city": "Shenzhen", "date": "2026-07-24",
            "side": "BUY YES", "bucket": "35", "token_id": "yes35",
            "ask": 0.20, "can_fill_1usd": True, "event_url": "example",
        },
        {
            "timestamp": "2026-07-24T06:00:00Z",
            "station": "ZGSZ", "city": "Shenzhen", "date": "2026-07-24",
            "side": "BUY YES", "bucket": "35", "token_id": "yes35",
            "ask": 0.75, "can_fill_1usd": True, "event_url": "example",
        },
    ]
    summaries = {"all": None, "executable": None}
    for point in points:
        summaries["all"] = update_summary(summaries["all"], point)
        summaries["executable"] = update_summary(
            summaries["executable"], point
        )
    expected = classify(points, "35", truth_status="official")
    actual = classify_summaries(summaries, "35", truth_status="official")
    assert actual == expected


def test_targeted_replay_reads_celsius_and_us_book_archives(tmp_path):
    for directory, station in (
        ("temperature_ladder_books", "ZGSZ"),
        ("us_temperature_ladder_books", "KSFO"),
    ):
        path = tmp_path / directory / "books_2026-07-31.jsonl"
        path.parent.mkdir()
        path.write_text(
            json.dumps({
                "captured_at_utc": "2026-07-31T10:00:00+00:00",
                "icao": station,
                "city": station,
                "local_date": "2026-07-31",
                "side": "YES",
                "bucket_label": "30",
                "token_id": station + "-30",
                "best_ask": 0.2,
                "best_bid": 0.18,
                "ask_depth_usd": 3.0,
                "fill_1usd": {"fully_filled": True, "avg_price": 0.2},
            }) + "\n",
            encoding="utf-8",
        )

    rows = list(read_ladder_for_market_date(
        tmp_path,
        "2026-07-31",
        stations={"KSFO"},
    ))

    assert [row["icao"] for row in rows] == ["KSFO"]


def test_replay_reads_following_utc_file_for_american_local_day(tmp_path):
    path = tmp_path / "us_temperature_ladder_books" / "books_2026-08-01.jsonl"
    path.parent.mkdir()
    path.write_text(
        json.dumps({
            "captured_at_utc": "2026-08-01T00:15:00+00:00",
            "icao": "KSFO",
            "city": "San Francisco",
            "local_date": "2026-07-31",
            "side": "YES",
            "bucket_label": "72-73°F",
            "token_id": "ksfo-72-73",
            "best_ask": 0.2,
            "best_bid": 0.18,
            "ask_depth_usd": 3.0,
            "fill_1usd": {"fully_filled": True, "avg_price": 0.2},
        }) + "\n",
        encoding="utf-8",
    )

    rows = list(read_ladder_for_market_date(
        tmp_path,
        "2026-07-31",
        stations={"KSFO"},
    ))

    assert len(rows) == 1
    assert rows[0]["captured_at_utc"] == "2026-08-01T00:15:00+00:00"


def test_build_station_filter_excludes_unrequested_city():
    other = {**execution(), "station": "EPWA", "token_id": "epwa"}
    rows, summary = build(
        "2026-07-24",
        [execution(), other],
        [],
        [],
        stations={"ZGSZ"},
    )

    assert {row["station"] for row in rows} == {"ZGSZ"}
    assert summary["cities"] == 1


def test_write_reports_suffix_preserves_canonical_report(tmp_path):
    canonical = tmp_path / "polymarket_day_ladder_replay_2026-07-31.json"
    canonical.write_text("original\n", encoding="utf-8")
    summary = {
        "cities": 0,
        "tokens": 0,
        "observations": 0,
        "upper_bucket_early": 0,
        "false_middle": 0,
        "full_executable_series": 0,
    }

    write_reports(
        "2026-07-31",
        [],
        summary,
        tmp_path,
        report_suffix="screenshot 18/control",
    )

    assert canonical.read_text(encoding="utf-8") == "original\n"
    assert (
        tmp_path / "polymarket_day_ladder_replay_2026-07-31_screenshot-18-control.json"
    ).exists()


def test_resolved_token_cache_scores_replay_only_after_quote_path(tmp_path):
    cache = tmp_path / "settlements.json"
    cache.write_text(json.dumps({
        "event": {
            "resolution_status": "resolved",
            "token_settlements": {"yes35": 1, "no35": 0},
        },
        "open-event": {
            "resolution_status": "open",
            "token_settlements": {"ignored": 1},
        },
    }), encoding="utf-8")
    settlements = load_official_token_settlements(cache)

    rows, _ = build(
        "2026-07-24",
        [execution()],
        [],
        [],
        official_token_settlements=settlements,
    )

    assert settlements == {"yes35": 1.0, "no35": 0.0}
    assert rows[0]["final_bucket"] == "35"
    assert rows[0]["outcome_truth_status"] == "official_token_settlement"
    assert rows[0]["official_final_value_per_share"] == 1.0


def test_write_reports_accepts_mixed_resolved_and_open_token_rows(tmp_path):
    unresolved = {
        **execution(),
        "token_id": "open36",
        "bucket": "36",
    }
    rows, summary = build(
        "2026-07-24",
        [execution(), unresolved],
        [],
        [],
        official_token_settlements={"yes35": 1.0},
    )

    write_reports("2026-07-24", rows, summary, tmp_path)

    with (tmp_path / "polymarket_day_ladder_replay_2026-07-24.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        written = list(csv.DictReader(handle))
    assert len(written) == 2
    assert "official_final_value_per_share" in (written[0].keys())
    assert sorted(row["official_final_value_per_share"] for row in written) == ["", "1.0"]


def test_jsonl_cursor_does_not_consume_incomplete_final_row(tmp_path):
    path = tmp_path / "rows.jsonl"
    first = json.dumps({"row": 1}).encode() + b"\n"
    path.write_bytes(first + b'{"row":2')

    rows = list(iter_jsonl_range(path))

    assert rows == [({"row": 1}, len(first))]


def test_incremental_index_reads_only_appended_rows(tmp_path):
    books = tmp_path / "temperature_ladder_books"
    books.mkdir()
    source = books / "books_2026-07-31.jsonl"
    source.write_text(
        json.dumps(ladder_row("2026-07-31T05:00:00+00:00", 0.2)) + "\n",
        encoding="utf-8",
    )
    state = tmp_path / "radar_state.json"

    groups, count, first_health = update_incremental_ladder_index(
        tmp_path, "2026-07-31", state
    )
    with source.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(ladder_row("2026-07-31T06:00:00+00:00", 0.6)) + "\n"
        )
    groups, count, second_health = update_incremental_ladder_index(
        tmp_path, "2026-07-31", state
    )

    summary = groups[("ZGSZ", "2026-07-31", "zgsz-35")]["all"]
    assert count == 2
    assert summary["count"] == 2
    assert summary["peak_ask"] == 0.6
    assert first_health["scan_mode"] == "initial_index_build"
    assert second_health["scan_mode"] == "incremental_cursor"
    assert second_health["rows_scanned"] == 1


def test_incremental_index_rebuilds_on_inode_replacement_without_duplicates(tmp_path):
    books = tmp_path / "temperature_ladder_books"
    books.mkdir()
    source = books / "books_2026-07-31.jsonl"
    source.write_text(
        json.dumps(ladder_row("2026-07-31T05:00:00+00:00", 0.2)) + "\n",
        encoding="utf-8",
    )
    state = tmp_path / "radar_state.json"
    update_incremental_ladder_index(tmp_path, "2026-07-31", state)
    old_inode = source.stat().st_ino
    replacement = tmp_path / "replacement.jsonl"
    replacement.write_text(
        json.dumps(ladder_row("2026-07-31T06:00:00+00:00", 0.7)) + "\n",
        encoding="utf-8",
    )
    # Allocate while the original still exists: unlink/recreate can reuse
    # the same inode on Linux and would not test inode replacement at all.
    assert replacement.stat().st_ino != old_inode
    replacement.replace(source)

    groups, count, health = update_incremental_ladder_index(
        tmp_path, "2026-07-31", state
    )

    summary = groups[("ZGSZ", "2026-07-31", "zgsz-35")]["all"]
    assert count == 1
    assert summary["count"] == 1
    assert summary["peak_ask"] == 0.7
    assert health["rebuild_reason"] == "source_identity_or_size_changed"


def test_runtime_unit_uses_persistent_index_under_existing_limits():
    service = (
        ROOT / "deploy/systemd/weather-temperature-ladder-radar.service"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/weather-temperature-ladder-radar.timer"
    ).read_text(encoding="utf-8")

    assert "--incremental-state outputs/temperature_ladder_radar_state_v1.json" in service
    assert "--book-dir temperature_ladder_books" in service
    assert "MemoryMax=192M" in service
    assert "TimeoutStartSec=45min" in service
    assert "CPUQuota=20%" in service
    assert "OnCalendar=*-*-* *:08/15:00" in timer
