import ast
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
if str(WORK) not in sys.path:
    sys.path.insert(0, str(WORK))

import build_peak_timing_shadow as shadow  # noqa: E402
from core.peak_timing_advisory import ICAO_TIMEZONES  # noqa: E402


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_time_layer_has_no_trading_or_messaging_imports() -> None:
    forbidden = {
        "notify_weather_ready_telegram",
        "orders",
        "risk",
        "live_trading",
    }
    for path in (
        ROOT / "core/peak_timing_advisory.py",
        ROOT / "work/build_peak_timing_shadow.py",
    ):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        assert not any(
            blocked in module for blocked in forbidden for module in imported
        )


def test_regional_profile_registry_uses_known_airport_identities() -> None:
    payload = json.loads(
        (ROOT / "config/peak_timing_profiles.json").read_text(encoding="utf-8")
    )
    stations = set(payload["station_regions"])

    assert "ZSPD" in stations
    assert "ZQCD" not in stations
    assert stations <= set(ICAO_TIMEZONES)


def test_station_profile_provenance_is_not_overwritten_by_global_cutoff() -> None:
    profile = shadow.profile_with_provenance(
        {
            "sample_count": 20,
            "source_end_local_date": "2026-07-31",
            "profile_generated_at_utc": "2026-08-05T12:00:00Z",
            "official_clean": True,
        },
        global_source_end="2026-07-27",
        global_generated_at="2026-07-28T16:15:00Z",
        profiles_declared_clean=True,
        city_passport={"passport_scope": "generated_baseline"},
    )

    assert profile["source_end_local_date"] == "2026-07-31"
    assert profile["profile_generated_at_utc"] == "2026-08-05T12:00:00Z"
    assert profile["official_clean"] is True


def _epwa_closeouts(collected_at: str) -> dict:
    passports = {}
    for local_date, peak in (
        ("2026-07-31", "14:00"),
        ("2026-08-04", "15:00"),
        ("2026-08-05", "15:00"),
    ):
        passports[f"EPWA|{local_date}"] = {
            "station": "EPWA",
            "status": "PROVEN",
            "source_finalized": True,
            "date_aligned": True,
            "station_aligned": True,
            "settlement_source_identity_status": "PROVEN",
            "collected_at_utc": collected_at,
            "source_detail": {
                "wu_web_history_observation": {
                    "status": "PROVEN",
                    "first_daily_max_local_time": peak,
                }
            },
        }
    return {"passports": passports}


def _epwa_weather(recorded_at: str, cutoff_at: str) -> dict:
    return {
        "icao": "EPWA",
        "city": "Warsaw",
        "local_date": "2026-08-06",
        "recorded_at_utc": recorded_at,
        "source_cutoff_utc": cutoff_at,
        "weather_snapshot": {},
    }


def _sparse_epwa_profiles() -> dict:
    return {
        "source_window": {"end_local_date": "2026-07-27"},
        "profiles_are_official_clean": True,
        "generated_at_utc": "2026-07-28T16:15:00Z",
        "stations": {
            "EPWA": {
                "sample_count": 1,
                "median_peak_local": "08:35",
            }
        },
    }


def test_official_forward_profile_is_not_used_before_it_was_collected() -> None:
    rows = shadow.build_rows(
        {("EPWA", "2026-08-06"): _epwa_weather(
            "2026-08-06T13:10:00Z", "2026-08-06T13:09:00Z"
        )},
        _sparse_epwa_profiles(),
        now=datetime(2026, 8, 6, 13, 10, tzinfo=timezone.utc),
        official_closeouts=_epwa_closeouts("2026-08-06T13:23:20Z"),
    )

    assert rows[0]["profile_sample_count"] == 1
    assert rows[0]["profile_source"] is None
    assert rows[0]["expected_peak_local"]["p50"] == "08:35"


def test_official_forward_profile_replaces_sparse_profile_after_collection() -> None:
    rows = shadow.build_rows(
        {("EPWA", "2026-08-06"): _epwa_weather(
            "2026-08-06T13:30:00Z", "2026-08-06T13:29:00Z"
        )},
        _sparse_epwa_profiles(),
        now=datetime(2026, 8, 6, 13, 30, tzinfo=timezone.utc),
        official_closeouts=_epwa_closeouts("2026-08-06T13:23:20Z"),
    )

    assert rows[0]["profile_sample_count"] == 3
    assert rows[0]["profile_source"] == (
        "official_weather_closeouts_station_specific"
    )
    assert rows[0]["expected_peak_local"] == {
        "p10": "14:12", "p50": "15:00", "p90": "15:00",
    }


def test_shadow_builder_keeps_latest_cutoff_safe_row_and_is_non_blocking(
    tmp_path: Path,
) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    output = tmp_path / "out"
    write_jsonl(
        fifth,
        [
            {
                "icao": "KATL",
                "city": "Atlanta",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T16:00:00Z",
                "source_cutoff_utc": "2026-07-28T15:59:00Z",
                "weather_snapshot": {"precip_mm_h": 0},
                "decision": {"verdict": "UNCERTAIN"},
            },
            {
                "icao": "KATL",
                "city": "Atlanta",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T16:05:00Z",
                "source_cutoff_utc": "2026-07-28T16:04:00Z",
                "weather_snapshot": {
                    "recent_precipitation_60m": True,
                    "satellite_cloud_change_signal": "clearing",
                },
                "decision": {"verdict": "HEATING_CONTINUES"},
            },
            {
                "icao": "KATL",
                "city": "Atlanta",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T17:00:00Z",
                "source_cutoff_utc": "2026-07-28T17:00:00Z",
                "weather_snapshot": {},
            },
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-27"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-28T08:00:00Z",
                "stations": {
                    "KATL": {
                        "sample_count": 6,
                        "median_peak_local": "14:27",
                    }
                },
                "city_passports": {
                    "KATL": {
                        "passport_version": 1,
                        "city": "Atlanta",
                        "settlement_station": "KATL",
                        "timing_basis": "city_history",
                        "weather_scenarios_to_record": [
                            "post_rain_reheating"
                        ],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=datetime(2026, 7, 28, 16, 10, tzinfo=timezone.utc),
    )
    assert len(result["rows"]) == 1
    row = result["rows"][0]
    assert row["weather_recorded_at_utc"] == "2026-07-28T16:05:00Z"
    assert row["fifth_layer_verdict"] == "HEATING_CONTINUES"
    assert row["profile_sample_count"] == 6
    assert row["decision_influence"] is False
    assert row["close_permission"] is False
    assert row["orders_allowed"] is False
    assert row["city_passport"]["city"] == "Atlanta"
    assert row["city_passport"]["decision_influence"] is False
    assert result["data_quality"]["city_passport_rows"] == 1
    assert result["priority_count"] in {0, 1}
    assert result["safety"]["telegram_allowed"] is False
    assert (output / "state.json").exists()
    assert (output / "journal.jsonl").exists()
    assert (output / "report.md").exists()
    report = (output / "report.md").read_text(encoding="utf-8")
    assert "| Паспорт |" in report
    assert "city_history" in report


def test_baseline_passport_is_generated_for_every_observed_city(
    tmp_path: Path,
) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    output = tmp_path / "out"
    write_jsonl(
        fifth,
        [
            {
                "icao": "RKPK",
                "city": "Busan",
                "local_date": "2026-07-29",
                "recorded_at_utc": "2026-07-29T06:00:00Z",
                "source_cutoff_utc": "2026-07-29T05:59:00Z",
                "weather_snapshot": {},
            }
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-28"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-29T00:00:00Z",
                "stations": {
                    "RKPK": {
                        "sample_count": 3,
                        "median_peak_local": "13:09",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=datetime(2026, 7, 29, 6, 5, tzinfo=timezone.utc),
    )

    passport = result["rows"][0]["city_passport"]
    assert passport["passport_scope"] == "generated_baseline"
    assert passport["settlement_station"] == "RKPK"
    assert passport["timezone"] == "Asia/Seoul"
    assert passport["decision_influence"] is False
    assert result["data_quality"]["city_passport_rows"] == 1
    assert result["data_quality"]["baseline_city_passport_rows"] == 1


def test_candidate_timing_uses_matching_bucket_instead_of_other_first_move(
    tmp_path: Path,
) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    candidates = tmp_path / "candidates.json"
    books = tmp_path / "books"
    output = tmp_path / "out"
    books.mkdir()
    write_jsonl(
        fifth,
        [
            {
                "icao": "RKPK",
                "city": "Busan",
                "local_date": "2026-07-29",
                "recorded_at_utc": "2026-07-29T06:09:40Z",
                "source_cutoff_utc": "2026-07-29T06:09:34Z",
                "weather_snapshot": {
                    "current_temp_c": 38.0,
                    "observed_max_c": 38.0,
                },
                "decision": {"verdict": "HEATING_CONTINUES"},
            }
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-28"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-29T00:00:00Z",
                "stations": {
                    "RKPK": {
                        "sample_count": 3,
                        "median_peak_local": "13:09",
                        "p10_local": "11:35",
                        "p90_local": "13:42",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    candidates.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-07-29T06:11:00Z",
                "scored_rows": [
                    {
                        "candidate_key": "RKPK|2026-07-29|38|NEXT|39",
                        "station": "RKPK",
                        "date": "2026-07-29",
                        "token_id": "bucket-39",
                        "target_bucket": 39,
                        "observed_max_c": 38,
                        "wu_event_at_utc": "2026-07-29T06:09:34Z",
                        "opened_at_utc": "2026-07-29T06:10:29Z",
                        "entry_best_bid": 0.007,
                        "entry_best_ask": 0.026,
                        "selector_score": 70,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    quotes = []
    for token, bucket, start, high in (
        ("bucket-37", 37, "04", 0.60),
        ("bucket-39", 39, "06", 0.70),
    ):
        for minute, mid in ((0, 0.20), (5, 0.21), (10, high), (15, high + 0.02)):
            quotes.append(
                {
                    "icao": "RKPK",
                    "local_date": "2026-07-29",
                    "side": "YES",
                    "token_id": token,
                    "bucket_label": str(bucket),
                    "bucket_c": bucket,
                    "captured_at_utc": (
                        f"2026-07-29T{start}:{minute:02d}:00Z"
                    ),
                    "fetch_status": "ok",
                    "best_bid": max(0.001, mid - 0.01),
                    "best_ask": mid + 0.01,
                    "bid_depth_usd": 20,
                    "ask_depth_usd": 20,
                    "book_hash": f"{token}-{minute}",
                }
            )
    write_jsonl(books / "books_2026-07-29.jsonl", quotes)

    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        market_book_dirs=(books,),
        paper_candidates=candidates,
        now=datetime(2026, 7, 29, 6, 30, tzinfo=timezone.utc),
    )

    row = result["rows"][0]
    assert row["market_evidence"]["first_sustained_repricing"][
        "bucket_label"
    ] == "37"
    chain = row["paper_candidate_timing_chains"][0]
    assert chain["target_bucket"] == 39
    assert chain["matching_bucket_first_sustained_repricing"][
        "bucket_label"
    ] == "39"
    assert chain["weather_event_to_entry_minutes"] == 1
    ladder = row["current_plus_1_plus_2_timing"]["rows"]
    assert [item["role"] for item in ladder] == [
        "CURRENT",
        "PLUS_1",
        "PLUS_2",
    ]
    assert ladder[1]["candidate_keys"] == [
        "RKPK|2026-07-29|38|NEXT|39"
    ]
    assert result["data_quality"]["paper_candidate_linked_rows"] == 1
    assert result["safety"]["decision_influence"] is False


def test_native_fahrenheit_ladder_uses_two_degree_market_steps() -> None:
    rows = shadow.current_and_next_market_buckets(
        36.8,
        [
            {"bucket_c": 96, "market_unit": "F"},
            {"bucket_c": 98, "market_unit": "F"},
            {"bucket_c": 100, "market_unit": "F"},
            {"bucket_c": 102, "market_unit": "F"},
        ],
    )
    assert rows == [
        ("CURRENT", 98.0, "F"),
        ("PLUS_1", 100.0, "F"),
        ("PLUS_2", 102.0, "F"),
    ]


def test_shadow_builder_does_not_duplicate_unchanged_journal_rows(
    tmp_path: Path,
) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    output = tmp_path / "out"
    write_jsonl(
        fifth,
        [
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T15:00:00Z",
                "source_cutoff_utc": "2026-07-28T15:00:00Z",
                "weather_snapshot": {},
                "decision": {"verdict": "UNCERTAIN"},
            }
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-27"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-28T08:00:00Z",
                "stations": {
                    "SAEZ": {
                        "sample_count": 4,
                        "median_peak_local": "14:44",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    now = datetime(2026, 7, 28, 15, 5, tzinfo=timezone.utc)
    first = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=now,
    )
    second = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=now,
    )
    assert first["appended_rows"] == 1
    assert second["appended_rows"] == 0
    assert first["source_read"]["status"] == "full_initial_scan"
    assert second["source_read"]["status"] == "incremental"
    assert second["source_read"]["new_lines"] == 0
    assert len((output / "journal.jsonl").read_text().splitlines()) == 1


def test_market_cache_is_bounded_after_first_movement_is_frozen(tmp_path: Path) -> None:
    books = tmp_path / "books"
    books.mkdir()
    cache = tmp_path / "market_cache.json"
    rows = []
    for minute in range(40):
        rows.append(
            {
                "icao": "KDAL",
                "local_date": "2026-07-28",
                "side": "YES",
                "token_id": "winner",
                "bucket_label": "98-99°F",
                "bucket_c": 98,
                "captured_at_utc": f"2026-07-28T18:{minute:02d}:00Z",
                "fetch_status": "ok",
                "best_bid": 0.19 if minute < 10 else 0.59,
                "best_ask": 0.21 if minute < 10 else 0.61,
                "bid_depth_usd": 20,
                "ask_depth_usd": 20,
                "book_hash": f"hash-{minute}",
            }
        )
    write_jsonl(books / "books_2026-07-28.jsonl", rows)

    shadow.read_market_quotes_incremental(
        (books,),
        cache_path=cache,
        not_after=datetime(2026, 7, 28, 19, 0, tzinfo=timezone.utc),
    )

    payload = json.loads(cache.read_text())
    retained = next(iter(payload["quotes_by_token"].values()))
    assert len(retained) == shadow.MARKET_QUOTES_PER_TOKEN == 8
    assert payload["first_sustained_repricing_by_token"]


def test_unchanged_market_cache_is_not_rewritten(
    tmp_path: Path,
    monkeypatch,
) -> None:
    books = tmp_path / "books"
    books.mkdir()
    cache = tmp_path / "market_cache.json"
    write_jsonl(
        books / "books_2026-07-28.jsonl",
        [
            {
                "icao": "KDAL",
                "local_date": "2026-07-28",
                "side": "YES",
                "token_id": "winner",
                "bucket_label": "98-99°F",
                "captured_at_utc": "2026-07-28T18:00:00Z",
                "fetch_status": "ok",
                "best_bid": 0.19,
                "best_ask": 0.21,
                "bid_depth_usd": 20,
                "ask_depth_usd": 20,
                "book_hash": "hash-0",
            }
        ],
    )
    now = datetime(2026, 7, 28, 19, 0, tzinfo=timezone.utc)
    first = shadow.read_market_quotes_incremental(
        (books,), cache_path=cache, not_after=now
    )[2]
    assert first["cache_write"] == "updated"

    writes = []
    original = shadow.atomic_write_json

    def track_write(path, payload, **kwargs):
        writes.append(path)
        return original(path, payload, **kwargs)

    monkeypatch.setattr(shadow, "atomic_write_json", track_write)
    second = shadow.read_market_quotes_incremental(
        (books,), cache_path=cache, not_after=now
    )[2]

    assert second["cache_write"] == "unchanged"
    assert second["new_lines"] == 0
    assert second["migration_tokens_evaluated"] == 0
    assert writes == []


def test_release_alias_reuses_legacy_source_cursor_and_canonicalises_path(tmp_path):
    actual = tmp_path / "actual.jsonl"
    old = tmp_path / "old.jsonl"
    new = tmp_path / "new.jsonl"
    old.symlink_to(actual)
    new.symlink_to(actual)
    cache = tmp_path / "cache.json"
    write_jsonl(actual, [{"icao": "SAEZ", "local_date": "2026-07-28",
        "recorded_at_utc": "2026-07-28T15:00:00Z"}])
    now = datetime(2026, 7, 28, 16, tzinfo=timezone.utc)
    before, _ = shadow.read_latest_weather_rows_incremental(old, cache_path=cache, not_after=now)
    payload = json.loads(cache.read_text())
    payload["source_path"] = str(old)  # persisted by the pre-repair release
    cache.write_text(json.dumps(payload))
    after, stats = shadow.read_latest_weather_rows_incremental(new, cache_path=cache, not_after=now)
    assert after == before
    assert stats["status"] == "incremental"
    assert stats["new_lines"] == 0
    assert json.loads(cache.read_text())["source_path"] == str(actual)
    old.unlink()  # retiring the old alias must no longer invalidate the cache
    assert shadow.read_latest_weather_rows_incremental(new, cache_path=cache, not_after=now)[1]["new_lines"] == 0


def test_source_replacement_and_truncation_still_invalidate_cursor(tmp_path):
    path = tmp_path / "source.jsonl"
    cache = tmp_path / "cache.json"
    row = {"icao": "SAEZ", "local_date": "2026-07-28", "recorded_at_utc": "2026-07-28T15:00:00Z"}
    now = datetime(2026, 7, 28, 16, tzinfo=timezone.utc)
    write_jsonl(path, [row, row])
    shadow.read_latest_weather_rows_incremental(path, cache_path=cache, not_after=now)
    replacement = tmp_path / "replacement.jsonl"
    write_jsonl(replacement, [row])
    replacement.replace(path)
    assert shadow.read_latest_weather_rows_incremental(path, cache_path=cache, not_after=now)[1]["status"] == "full_initial_scan"
    path.write_text("")
    rows, stats = shadow.read_latest_weather_rows_incremental(path, cache_path=cache, not_after=now)
    assert stats["status"] == "full_initial_scan"
    assert rows == {}


def test_release_alias_reuses_market_cursor_without_bootstrap(tmp_path):
    actual = tmp_path / "actual"
    actual.mkdir()
    old = tmp_path / "old"
    new = tmp_path / "new"
    old.symlink_to(actual, target_is_directory=True)
    new.symlink_to(actual, target_is_directory=True)
    file = actual / "books_2026-07-28.jsonl"
    write_jsonl(file, [{"icao": "KDAL", "local_date": "2026-07-28", "side": "YES",
        "token_id": "winner", "bucket_label": "98-99°F", "captured_at_utc": "2026-07-28T18:00:00Z",
        "fetch_status": "ok", "best_bid": 0.19, "best_ask": 0.21,
        "bid_depth_usd": 20, "ask_depth_usd": 20, "book_hash": "hash-0"}])
    cache = tmp_path / "market.json"
    now = datetime(2026, 7, 28, 19, tzinfo=timezone.utc)
    before = shadow.read_market_quotes_incremental((old,), cache_path=cache, not_after=now)
    payload = json.loads(cache.read_text())
    payload["files"] = {str(old / file.name): payload["files"][str(file)]}
    cache.write_text(json.dumps(payload))
    after = shadow.read_market_quotes_incremental((new,), cache_path=cache, not_after=now)
    assert before[:2] == after[:2]
    assert after[2]["bootstrap_files"] == 0
    assert after[2]["new_lines"] == 0
    assert list(json.loads(cache.read_text())["files"]) == [str(file)]


def test_conflicting_or_unproven_aliases_never_choose_a_cursor(tmp_path):
    file = tmp_path / "book"
    file.write_text("x")
    alias = tmp_path / "alias"
    alias.symlink_to(file)
    first = {"inode": file.stat().st_ino, "offset": 0}
    second = {**first, "offset": 1}
    assert shadow.cached_book_cursor({str(file): first, str(alias): second}, file) == {}
    assert shadow.cached_book_cursor({str(tmp_path / "missing"): first}, file) == {}
    assert not shadow.same_cache_file(None, file)


def test_unchanged_source_and_signature_caches_are_not_rewritten(
    tmp_path: Path,
    monkeypatch,
) -> None:
    fifth = tmp_path / "fifth.jsonl"
    source_cache = tmp_path / "source_cache.json"
    signature_cache = tmp_path / "signature_state.json"
    write_jsonl(
        fifth,
        [
            {
                "icao": "SAEZ",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T15:00:00Z",
            }
        ],
    )
    now = datetime(2026, 7, 28, 15, 5, tzinfo=timezone.utc)
    shadow.read_latest_weather_rows_incremental(
        fifth, cache_path=source_cache, not_after=now
    )
    shadow.append_changed_rows(
        tmp_path / "journal.jsonl",
        [{"station": "SAEZ", "local_date": "2026-07-28"}],
        signature_state_path=signature_cache,
    )

    writes = []
    original = shadow.atomic_write_json

    def track_write(path, payload, **kwargs):
        writes.append(path)
        return original(path, payload, **kwargs)

    monkeypatch.setattr(shadow, "atomic_write_json", track_write)
    source_read = shadow.read_latest_weather_rows_incremental(
        fifth, cache_path=source_cache, not_after=now
    )[1]
    appended = shadow.append_changed_rows(
        tmp_path / "journal.jsonl",
        [{"station": "SAEZ", "local_date": "2026-07-28"}],
        signature_state_path=signature_cache,
    )

    assert source_read["cache_write"] == "unchanged"
    assert appended == 0
    assert writes == []


def test_ladder_fallback_retains_station_without_physics_verdict(tmp_path: Path) -> None:
    latest = tmp_path / "latest.json"
    latest.write_text(
        json.dumps(
            {
                "captured_at_utc": "2026-08-03T11:50:00Z",
                "rows": [
                    {
                        "icao": "ZBAA",
                        "city": "Beijing",
                        "local_date": "2026-08-03",
                        "captured_at_utc": "2026-08-03T11:50:00Z",
                        "weather_facts": {
                            "date_aligned": True,
                            "current_temp_c": 26.0,
                            "observed_max_c": 36.0,
                            "observation_utc": "2026-08-03T11:40:00Z",
                            "temperature_phase": "past_peak",
                            "remaining_gain_c": 0.0,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    weather = {}

    added = shadow.supplement_weather_rows_from_ladder(
        weather,
        latest,
        not_after=datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc),
    )

    assert added == 1
    retained = weather[("ZBAA", "2026-08-03")]
    assert retained["weather_snapshot"]["current_temp_c"] == 26.0
    assert retained["weather_snapshot"]["observed_max_c"] == 36.0
    assert retained["decision_influence"] is False


def test_ladder_weather_sidecar_falls_back_to_full_snapshot(tmp_path: Path) -> None:
    full = tmp_path / "latest.json"
    full.write_text(
        json.dumps(
            {
                "captured_at_utc": "2026-08-03T11:50:00Z",
                "rows": [
                    {
                        "icao": "ZBAA",
                        "local_date": "2026-08-03",
                        "weather_facts": {
                            "date_aligned": True,
                            "current_temp_c": 35.0,
                            "observed_max_c": 36.0,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    weather = {}

    added = shadow.supplement_weather_rows_from_ladder(
        weather,
        tmp_path / "weather_latest.json",
        not_after=datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc),
    )

    assert added == 1
    assert weather[("ZBAA", "2026-08-03")]["decision_influence"] is False


def test_shadow_attaches_causal_executable_market_movement(tmp_path: Path) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    books = tmp_path / "books"
    output = tmp_path / "out"
    books.mkdir()
    write_jsonl(
        fifth,
        [
            {
                "icao": "KDAL",
                "city": "Dallas",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T18:00:00Z",
                "source_cutoff_utc": "2026-07-28T18:00:00Z",
                "weather_snapshot": {},
            }
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-27"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-28T08:00:00Z",
                "stations": {
                    "KDAL": {
                        "sample_count": 5,
                        "median_peak_local": "14:43",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    quotes = []
    for minute, bid, ask in (
        (0, 0.19, 0.21),
        (5, 0.20, 0.22),
        (10, 0.54, 0.56),
        (15, 0.57, 0.59),
    ):
        quotes.append(
            {
                "icao": "KDAL",
                "local_date": "2026-07-28",
                "side": "YES",
                "token_id": "winner",
                "bucket_label": "98-99°F",
                "captured_at_utc": f"2026-07-28T18:{minute:02d}:00Z",
                "fetch_status": "ok",
                "best_bid": bid,
                "best_ask": ask,
                "bid_depth_usd": 20,
                "ask_depth_usd": 20,
                "book_hash": f"hash-{minute}",
            }
        )
    write_jsonl(books / "books_2026-07-28.jsonl", quotes)

    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        market_book_dirs=(books,),
        now=datetime(2026, 7, 28, 18, 20, tzinfo=timezone.utc),
    )

    evidence = result["rows"][0]["market_evidence"]
    assert result["market_read"]["status"] == "bounded_bootstrap"
    assert evidence["status"] == "sustained_repricing_detected"
    assert evidence["first_sustained_repricing"]["first_sustained_at_utc"] == (
        "2026-07-28T18:10:00+00:00"
    )
    assert evidence["first_sustained_repricing"]["bucket_label"] == "98-99°F"
    assert evidence["first_sustained_repricing"]["history_scope"] == (
        "complete_file_from_start"
    )
    assert evidence["move_vs_intensive_window"] == "before_intensive_window"
    assert evidence["movement_label"] == (
        "first_sustained_repricing_in_complete_file"
    )
    assert evidence["absolute_first_known"] is True
    assert result["safety"]["decision_influence"] is False

    with (books / "books_2026-07-28.jsonl").open("a", encoding="utf-8") as handle:
        for index in range(60):
            minute = 20 + index
            hour, minute = 18 + minute // 60, minute % 60
            handle.write(
                json.dumps(
                    {
                        "icao": "KDAL",
                        "local_date": "2026-07-28",
                        "side": "YES",
                        "token_id": "winner",
                        "bucket_label": "98-99°F",
                        "captured_at_utc": (
                            f"2026-07-28T{hour:02d}:{minute:02d}:00Z"
                        ),
                        "fetch_status": "ok",
                        "best_bid": 0.75,
                        "best_ask": 0.77,
                        "bid_depth_usd": 20,
                        "ask_depth_usd": 20,
                        "book_hash": f"late-{index}",
                    }
                )
                + "\n"
            )
    later = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        market_book_dirs=(books,),
        now=datetime(2026, 7, 28, 19, 30, tzinfo=timezone.utc),
    )
    later_move = later["rows"][0]["market_evidence"][
        "first_sustained_repricing"
    ]
    assert later_move["first_sustained_at_utc"] == "2026-07-28T18:10:00+00:00"


def test_bounded_market_history_is_not_called_absolute_first(
    tmp_path: Path,
) -> None:
    row = {
        "station": "EDDM",
        "local_date": "2026-07-28",
        "timezone": "Europe/Berlin",
        "watch_window_local": {
            "intensive_start": "14:00",
            "intensive_end": "18:00",
        },
    }
    frozen = {
        "EDDM|2026-07-28|winner": {
            "status": "detected",
            "first_sustained_at_utc": "2026-07-28T16:10:00+00:00",
            "history_scope": "bounded_bootstrap_recent_tail",
        }
    }
    shadow.attach_market_evidence(
        [row],
        {
            ("EDDM", "2026-07-28"): [
                {
                    "token_id": "winner",
                    "captured_at_utc": "2026-07-28T16:15:00+00:00",
                }
            ]
        },
        frozen,
    )
    evidence = row["market_evidence"]
    assert evidence["movement_label"] == (
        "first_sustained_repricing_from_observation_start"
    )
    assert evidence["absolute_first_known"] is False
    assert "after observation began" in evidence["meaning"]


def test_shadow_state_excludes_finished_historical_dates(tmp_path: Path) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    output = tmp_path / "out"
    write_jsonl(
        fifth,
        [
            {
                "icao": "KDAL",
                "city": "Dallas",
                "local_date": "2026-07-27",
                "recorded_at_utc": "2026-07-27T20:00:00Z",
                "source_cutoff_utc": "2026-07-27T20:00:00Z",
                "weather_snapshot": {},
            },
            {
                "icao": "KDAL",
                "city": "Dallas",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T18:00:00Z",
                "source_cutoff_utc": "2026-07-28T18:00:00Z",
                "weather_snapshot": {},
            },
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-27"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-28T08:00:00Z",
                "stations": {
                    "KDAL": {
                        "sample_count": 5,
                        "median_peak_local": "14:43",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=datetime(2026, 7, 28, 18, 5, tzinfo=timezone.utc),
    )
    assert [row["local_date"] for row in result["rows"]] == ["2026-07-28"]
    assert result["rows"][0]["watch_status"] == "PREPARE_WINDOW"
    assert result["rows"][0]["observation_priority"] is True
    assert result["priority_count"] == 1


def test_shadow_uses_wide_regional_prior_when_city_history_is_missing(
    tmp_path: Path,
) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    output = tmp_path / "out"
    write_jsonl(
        fifth,
        [
            {
                "icao": "EGLC",
                "city": "London",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T12:00:00Z",
                "source_cutoff_utc": "2026-07-28T12:00:00Z",
                "weather_snapshot": {},
            }
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-27"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-28T08:00:00Z",
                "stations": {},
                "regions": {
                    "europe": {
                        "median_peak_local": "15:45",
                        "p25_local": "14:49",
                        "p75_local": "16:37",
                    }
                },
                "station_regions": {"EGLC": "europe"},
            }
        ),
        encoding="utf-8",
    )
    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=datetime(2026, 7, 28, 12, 5, tzinfo=timezone.utc),
    )
    row = result["rows"][0]
    assert row["profile_basis"] == "regional_prior"
    assert row["profile_region"] == "europe"
    assert row["confidence"] == "low"
    assert row["expected_peak_local"] == {
        "p10": "13:49",
        "p50": "15:45",
        "p90": "17:37",
    }


def test_explicit_unclean_profile_is_rejected(tmp_path: Path) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    output = tmp_path / "out"
    write_jsonl(
        fifth,
        [
            {
                "icao": "KATL",
                "city": "Atlanta",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T16:00:00Z",
                "source_cutoff_utc": "2026-07-28T16:00:00Z",
                "weather_snapshot": {},
            }
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-27"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-28T08:00:00Z",
                "stations": {
                    "KATL": {
                        "official_clean": False,
                        "sample_count": 99,
                        "median_peak_local": "05:00",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=datetime(2026, 7, 28, 16, 5, tzinfo=timezone.utc),
    )
    row = result["rows"][0]
    assert row["fallback_used"] is True
    assert row["profile_sample_count"] == 0
    assert "profile_not_cutoff_safe_or_not_clean" in row[
        "rejected_sample_reasons"
    ]


def test_stale_weather_does_not_shift_watch_window(tmp_path: Path) -> None:
    fifth = tmp_path / "fifth.jsonl"
    profiles = tmp_path / "profiles.json"
    output = tmp_path / "out"
    write_jsonl(
        fifth,
        [
            {
                "icao": "RPLL",
                "city": "Manila",
                "local_date": "2026-07-28",
                "recorded_at_utc": "2026-07-28T02:00:00Z",
                "source_cutoff_utc": "2026-07-28T02:00:00Z",
                "weather_snapshot": {
                    "recent_precipitation_60m": True,
                    "satellite_cloud_change_signal": "clearing",
                },
                "decision": {"verdict": "HEATING_CONTINUES"},
            }
        ],
    )
    profiles.write_text(
        json.dumps(
            {
                "source_window": {"end_local_date": "2026-07-27"},
                "profiles_are_official_clean": True,
                "generated_at_utc": "2026-07-28T01:00:00Z",
                "stations": {
                    "RPLL": {
                        "sample_count": 3,
                        "median_peak_local": "11:28",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    result = shadow.run(
        fifth_journal=fifth,
        profiles=profiles,
        output_dir=output,
        now=datetime(2026, 7, 28, 4, 0, tzinfo=timezone.utc),
    )
    row = result["rows"][0]
    assert row["weather_context_fresh"] is False
    assert row["weather_context_usable"] is False
    assert row["physical_adjustment_minutes"] == 0
    assert row["fifth_layer_verdict"] is None


def test_hourly_station_observation_remains_usable_but_is_not_called_fresh() -> None:
    context = shadow.physical_context(
        {
            "source_cutoff_utc": "2026-07-28T03:05:00Z",
            "weather_snapshot": {
                "current_temp_c": 31.0,
                "observed_max_c": 31.0,
                "recent_precipitation_60m": True,
            },
            "decision": {"verdict": "HEATING_CONTINUES"},
        },
        now=datetime(2026, 7, 28, 4, 0, tzinfo=timezone.utc),
    )
    assert context["weather_context_fresh"] is False
    assert context["weather_context_usable"] is True
    assert context["weather_context_freshness"] == "hourly_station_usable"
    assert context["current_temp_c"] == 31.0
    assert context["fifth_layer_verdict"] == "HEATING_CONTINUES"
