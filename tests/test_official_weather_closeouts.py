import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work" / "build_official_weather_closeouts.py"
SPEC = importlib.util.spec_from_file_location("official_closeouts", SCRIPT)
assert SPEC and SPEC.loader
closeouts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(closeouts)


def test_closeout_wu_registry_is_self_contained_and_unit_safe() -> None:
    stations = closeouts.wu_station_registry()

    assert stations["LIMC"]["tz"] == "Europe/Rome"
    assert stations["LIMC"]["market_temperature_unit"] == "C"
    assert stations["KLAX"]["market_temperature_unit"] == "F"
    assert stations["ZGSZ"]["source_url"].endswith("/cn/shenzhen/ZGSZ")


def test_multiple_control_manifests_preserve_duplicate_station_day_origins(
    tmp_path: Path,
) -> None:
    first = tmp_path / "screenshots.json"
    second = tmp_path / "peak_backfill.json"
    first.write_text(json.dumps({"requests": [{
        "case_id": "SCREENSHOT_ZUCK_2026_08_04",
        "station": "ZUCK",
        "market_date": "2026-08-04",
        "market_temperature_unit": "C",
    }]}), encoding="utf-8")
    second.write_text(json.dumps({
        "evidence_role": "peak_timing_profile",
        "requests": [{
        "case_id": "PEAK_PROFILE_ZUCK_2026_08_04",
        "station": "ZUCK",
        "market_date": "2026-08-04",
        "market_temperature_unit": "C",
    }]}), encoding="utf-8")

    requests = closeouts.load_control_manifests([first, second])

    assert len(requests) == 2
    assert [row["control_case_ids"] for row in requests] == [
        ["SCREENSHOT_ZUCK_2026_08_04"],
        [],
    ]
    assert requests[1]["request_origins"] == ["peak_timing_profile"]
    assert requests[1]["peak_profile_case_ids"] == [
        "PEAK_PROFILE_ZUCK_2026_08_04"
    ]


def test_peak_profile_ids_are_removed_from_market_reconciliation_scope() -> None:
    passport = {
        "control_case_ids": [
            "SCREENSHOT_ZUCK_2026_08_04",
            "PEAK_PROFILE_ZUCK_2026-08-04",
        ],
        "peak_profile_case_ids": [],
        "market_settlement_reconciliation": {"status": "NO_EVIDENCE"},
    }

    closeouts.separate_peak_profile_case_ids(passport)

    assert passport["control_case_ids"] == ["SCREENSHOT_ZUCK_2026_08_04"]
    assert passport["peak_profile_case_ids"] == [
        "PEAK_PROFILE_ZUCK_2026-08-04"
    ]
    assert passport["market_settlement_reconciliation"] == {
        "status": "NO_EVIDENCE"
    }

    profile_only = {
        "control_case_ids": ["PEAK_PROFILE_CYYZ_2026-08-03"],
        "request_origins": ["control_manifest", "peak_timing_profile"],
        "market_settlement_reconciliation": {"status": "NO_EVIDENCE"},
    }
    closeouts.separate_peak_profile_case_ids(profile_only)
    assert profile_only["control_case_ids"] == []
    assert profile_only["request_origins"] == ["peak_timing_profile"]
    assert "market_settlement_reconciliation" not in profile_only


def position(station: str, source: str, market_date: str = "2026-08-03") -> dict:
    return {
        "settlement_station": station,
        "market_date": market_date,
        "entry_passport": {
            "station_contract": {
                "market_station": station,
                "settlement_station": station,
                "bucket_rule": "one_decimal_floor" if station == "HKO" else "nearest_integer",
                "market_temperature_unit": "C",
                "source_roles": {"official_settlement": source},
            }
        },
    }


def exact_source_contract(
    station: str,
    market_date: str,
    provider: str,
    *,
    unit: str = "C",
) -> dict:
    return {
        "schema_version": 1,
        "publication_status": "PUBLISHED",
        "target_dates": [market_date],
        "rows": [{
            "icao": station,
            "declared_station_code": station,
            "polymarket_station_hint": station,
            "local_date": market_date,
            "event_found": True,
            "settlement_identity_ready": True,
            "settlement_identity_status": "MATCH",
            "source_match_status": "match",
            "polymarket_resolution_family": provider,
            "market_unit": unit,
            "contract_hash": f"hash-{station}-{market_date}",
            "event_slug": f"event-{station.lower()}-{market_date}",
            "resolution_source_url": "https://example.test/source",
            "resolution_table_or_field": "Temp",
            "source_precision": "integer",
            "passport_bucket_rule": "nearest_integer",
            "event_active": True,
            "event_closed": False,
        }],
    }


def test_current_event_contract_overrides_legacy_position_source() -> None:
    request = closeouts.required_station_dates({"active": {
        "NZWN|2026-08-27": position(
            "NZWN", "weather_underground_daily_history_summary", "2026-08-27"
        )
    }})

    bound, audit = closeouts.bind_requests_to_event_source_contract(
        request,
        event_source_contract=exact_source_contract(
            "NZWN", "2026-08-27", "NOAA_WRH"
        ),
        previous_passports={},
    )

    assert bound[0]["source_kind"] == "noaa_wrh_timeseries"
    assert bound[0]["legacy_source_kind_ignored"] == "wu_daily_history"
    assert bound[0]["event_source_authority_status"] == "PROVEN"
    assert audit["exact_event_authority_bound"] == 1
    assert audit["historical_settlement_or_pnl_rewritten"] is False


def test_published_market_day_without_exact_contract_fails_closed() -> None:
    request = closeouts.required_station_dates({"active": {
        "NZWN|2026-08-27": position(
            "NZWN", "weather_underground_daily_history_summary", "2026-08-27"
        )
    }})
    contract = exact_source_contract("RKPK", "2026-08-27", "NOAA_WRH")

    bound, audit = closeouts.bind_requests_to_event_source_contract(
        request, event_source_contract=contract, previous_passports={},
    )

    assert bound[0]["source_kind"] == "source_unknown"
    assert bound[0]["request_error"] == "event_source_contract_missing"
    assert audit["event_authority_fail_closed"] == 1


def test_pre_boundary_finalized_closeout_is_preserved_not_rewritten() -> None:
    request = closeouts.required_station_dates({"closed": {
        "NZWN|2026-08-27": position(
            "NZWN", "weather_underground_daily_history_summary", "2026-08-27"
        )
    }})
    previous = {
        "NZWN|2026-08-27": {
            "status": "PROVEN",
            "source_finalized": True,
            "source_kind": "wu_daily_history",
        }
    }

    bound, audit = closeouts.bind_requests_to_event_source_contract(
        request,
        event_source_contract=exact_source_contract(
            "NZWN", "2026-08-27", "NOAA_WRH"
        ),
        previous_passports=previous,
    )

    assert bound[0]["source_kind"] == "wu_daily_history"
    assert audit["legacy_finalized_source_mismatch_count"] == 1
    mismatch = audit["legacy_finalized_source_mismatches"][0]
    assert mismatch["exact_source_kind"] == "noaa_wrh_timeseries"
    assert mismatch["historical_pnl_rewritten"] is False


def test_legacy_source_fallback_is_explicit_outside_published_dates() -> None:
    request = closeouts.required_station_dates({"closed": {
        "NZWN|2026-08-20": position(
            "NZWN", "weather_underground_daily_history_summary", "2026-08-20"
        )
    }})

    bound, audit = closeouts.bind_requests_to_event_source_contract(
        request,
        event_source_contract=exact_source_contract(
            "NZWN", "2026-08-27", "NOAA_WRH"
        ),
        previous_passports={},
    )

    assert bound[0]["source_kind"] == "wu_daily_history"
    assert bound[0]["legacy_source_fallback"] is True
    assert audit["exact_event_authority_bound"] == 0


class FakeWu:
    WU_HISTORY_API_KEY = "test-key"

    @staticmethod
    def fetch_wu_daily_history_summary(station):
        assert station == "LIMC"
        return {
            "validTimeLocal": ["2026-08-03T07:00:00+02:00"],
            "validTimeUtc": [1785733200],
            "temperatureMax": [36.0],
            "temperatureMin": [23.0],
        }

    @staticmethod
    def build_wu_history_confirm_entry(
        station, config, raw, *, target_local_date, now_utc
    ):
        assert config["tz"] == "Europe/Rome"
        return {
            "icao": station,
            "target_local_date": target_local_date,
            "current_local_date": "2026-08-04",
            "source_row_valid_local": raw["validTimeLocal"][0],
            "source_row_valid_utc": raw["validTimeUtc"][0],
            "source_summary_max_c": raw["temperatureMax"][0],
            "source_summary_min_c": raw["temperatureMin"][0],
            "source_summary_bucket": 36,
            "finalized": True,
            "confirm_status": "finalized_confirmed",
            "source_url": "https://example.test/wu/LIMC",
            "fetched_at_utc": "2026-08-04T06:00:00Z",
        }


class FakeWebResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def wu_web_payload(
    station_day: str,
    values: list[float],
    *,
    name="Milano",
    obs_id="LIMC",
):
    base = datetime.fromisoformat(station_day + "T00:00:00+00:00")
    return {
        "observations": [
            {
                "valid_time_gmt": int(base.timestamp()) + index * 3600,
                "temp": value,
                "obs_name": name,
                "obs_id": obs_id,
                "key": obs_id,
            }
            for index, value in enumerate(values)
        ]
    }


def test_wu_web_station_observations_replace_daily_summary_proxy(
    tmp_path: Path,
) -> None:
    legacy = closeouts.finalized_passport(
        {
            "station": "LIMC",
            "market_date": "2026-08-03",
            "source_kind": "wu_daily_history",
            "bucket_rule": "nearest_integer",
            "market_temperature_unit": "C",
        },
        collected_at="2026-08-04T06:00:00Z",
        value_c=36.0,
        source_url="https://example.test/daily-summary",
        source_observed_at="2026-08-04T06:00:00Z",
        source_payload_hash="a" * 64,
        detail={},
    )
    legacy["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(legacy)
    )
    legacy["collector_first_seen_final_transition_status"] = "PROVEN"
    legacy["collector_first_seen_final_transition"] = {
        "polling_gap_minutes": 15.0,
        "provider_exact_publication_time_proven": False,
    }

    board = closeouts.build(
        {"closed": {"LIMC|2026-08-03": position(
            "LIMC", "weather_underground_daily_history_summary"
        )}},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"LIMC|2026-08-03": legacy}},
        collected_at="2026-08-06T08:00:00Z",
        wu_context=({"LIMC": {"tz": "Europe/Rome"}}, FakeWu()),
        wu_web_opener=lambda *_args, **_kwargs: FakeWebResponse(
            wu_web_payload("2026-08-03", [23.0, 35.0, 31.0])
        ),
    )

    passport = board["passports"]["LIMC|2026-08-03"]
    assert passport["official_daily_max_c"] == 35.0
    assert passport["official_source_family"] == (
        "wu_web_history_station_observations"
    )
    assert passport["wu_web_source_repair_status"] == "PROVEN"
    assert passport["legacy_daily_summary_evidence_retained"][
        "official_daily_max_c"
    ] == 36.0
    assert passport["legacy_wu_source_evidence_retained"][
        "collector_first_seen_final_transition"
    ] == {
        "polling_gap_minutes": 15.0,
        "provider_exact_publication_time_proven": False,
    }
    assert passport["source_detail"]["source_selection"] == {
        "selected": "wu_web_history_station_observations",
        "daily_summary_retained_as_observation": True,
        "daily_summary_disagrees": True,
        "decision_influence": False,
    }


def test_shenzhen_settlement_uses_observed_market_backend_identity(
) -> None:
    requested_urls: list[str] = []

    def opener(url, **_kwargs):
        requested_urls.append(str(url))
        return FakeWebResponse(wu_web_payload(
            "2026-08-04",
            [29.0, 31.0, 30.0],
            name="Lau Fau Shan",
            obs_id="45035",
        ))

    result = closeouts.collect_wu_web_history_observations(
        "ZGSZ",
        "2026-08-04",
        market_unit="C",
        api_key="test-key",
        opener=opener,
    )

    assert result["status"] == "PROVEN"
    assert result["value_c"] == 31.0
    assert "/v1/location/ZGSZ:9:CN/" in requested_urls[0]
    assert "/v1/geocode/22.639/113.811/" not in requested_urls[0]
    assert result["station_query_identity"] == "location:ZGSZ:9:CN"
    assert result["operational_station_query_identity"] == (
        "geocode:22.639,113.811"
    )
    assert result["settlement_query_matches_registry"] is True
    assert result["settlement_query_contract_version"] == (
        "declared_wu_history_page_backend_plus_physical_station_v3"
    )
    assert result["settlement_source_identity_status"] == "PROVEN"
    assert result["settlement_source_identity_reason"] == (
        "declared_wu_history_page_backend_identity_matched"
    )
    assert result["first_daily_max_observation_utc"] == "2026-08-04T01:00:00+00:00"
    assert result["first_daily_max_observation_local"] == "2026-08-04T09:00:00+08:00"
    assert result["first_daily_max_local_time"] == "09:00"
    assert result["daily_max_observation_count"] == 1


def test_shenzhen_mixed_settlement_and_physical_rows_fail_identity() -> None:
    mixed = wu_web_payload(
        "2026-08-04", [29.0, 31.0],
        name="Lau Fau Shan", obs_id="45035",
    )
    mixed["observations"].append({
        "valid_time_gmt": mixed["observations"][-1]["valid_time_gmt"] + 3600,
        "temp": 36.0,
        "obs_name": "Shenzhen/Bao'An",
        "obs_id": "ZGSZ",
        "key": "ZGSZ",
    })

    result = closeouts.collect_wu_web_history_observations(
        "ZGSZ",
        "2026-08-04",
        market_unit="C",
        api_key="test-key",
        opener=lambda *_args, **_kwargs: FakeWebResponse(mixed),
    )

    assert result["status"] == "NO_EVIDENCE"
    assert result["reason"] == "wu_web_history_station_identity_not_exact"
    assert result["settlement_query_matches_registry"] is False
    assert result["settlement_source_identity_status"] == "NO_EVIDENCE"
    assert result["observation_ids"] == ["45035", "ZGSZ"]
    assert result["observation_keys"] == ["45035", "ZGSZ"]


def test_shenzhen_physical_airport_query_is_separate_diagnostic(
) -> None:
    requested_urls: list[str] = []

    def opener(url, **_kwargs):
        requested_urls.append(str(url))
        return FakeWebResponse(wu_web_payload(
            "2026-08-04",
            [29.0, 30.0, 30.0],
            name="Shenzhen/Bao'An",
            obs_id="ZGSZ",
        ))

    result = closeouts.collect_wu_web_history_observations(
        "ZGSZ",
        "2026-08-04",
        market_unit="C",
        api_key="test-key",
        opener=opener,
        query_role="physical_airport",
    )

    assert result["status"] == "PROVEN"
    assert result["value_c"] == 30.0
    assert "/v1/geocode/22.639/113.811/" in requested_urls[0]
    assert result["station_query_identity"] == "geocode:22.639,113.811"
    assert result["physical_station_identity_status"] == "PROVEN"
    assert result["settlement_source_identity_status"] is None


def test_old_proven_wu_final_is_selected_for_bounded_peak_timing_enrichment() -> None:
    prior = {
        "station": "LIMC",
        "market_date": "2026-08-03",
        "source_kind": "wu_daily_history",
        "settlement_source": "weather_underground_daily_history_summary",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
        "status": "PROVEN",
        "source_finalized": True,
        "official_source_family": "wu_web_history_station_observations",
        "settlement_source_identity_status": "PROVEN",
        "source_detail": {
            "wu_web_history_observation": {"status": "PROVEN"}
        },
    }

    assert closeouts.needs_wu_peak_timing_enrichment(prior) is True
    requests = closeouts.wu_peak_timing_enrichment_requests(
        {f"LIMC|2026-08-{day:02d}": {**prior, "market_date": f"2026-08-{day:02d}"}
         for day in range(1, 11)}
    )
    assert len(requests) == closeouts.WU_PEAK_TIMING_ENRICHMENT_BATCH
    assert all(row["wu_peak_timing_enrichment"] is True for row in requests)


def test_finalized_noaa_and_hko_rows_are_selected_for_station_timing_enrichment() -> None:
    rows = {}
    for station, kind in (("LTFM", "noaa_wrh_timeseries"), ("HKO", "hko_daily_extract")):
        rows[f"{station}|2026-08-03"] = {
            "station": station,
            "market_date": "2026-08-03",
            "source_kind": kind,
            "settlement_source": f"official/{station}",
            "bucket_rule": "one_decimal_floor" if station == "HKO" else "nearest_integer",
            "market_temperature_unit": "C",
            "status": "PROVEN",
            "source_finalized": True,
            "date_aligned": True,
            "station_aligned": True,
            "settlement_source_identity_status": "PROVEN",
            "source_detail": {},
        }

    requests = closeouts.station_peak_timing_enrichment_requests(rows)

    assert {(row["station"], row["source_kind"]) for row in requests} == {
        ("HKO", "hko_daily_extract"),
        ("LTFM", "noaa_wrh_timeseries"),
    }
    assert all(row["station_peak_timing_enrichment"] is True for row in requests)


def test_same_final_value_enriches_peak_time_without_creating_revision() -> None:
    prior = closeouts.finalized_passport(
        {
            "station": "LIMC",
            "market_date": "2026-08-03",
            "source_kind": "wu_daily_history",
            "settlement_source": "weather_underground_daily_history_summary",
            "bucket_rule": "nearest_integer",
            "market_temperature_unit": "C",
        },
        collected_at="2026-08-04T06:00:00Z",
        value_c=35.0,
        source_url="https://example.test/wu/LIMC",
        source_observed_at="2026-08-04T05:00:00Z",
        source_payload_hash="a" * 64,
        detail={"wu_web_history_observation": {"status": "PROVEN"}},
    )
    current = {
        **prior,
        "collected_at_utc": "2026-08-06T08:00:00Z",
        "source_detail": {
            "wu_web_history_observation": {
                "status": "PROVEN",
                "first_daily_max_local_time": "16:20",
                "first_daily_max_observation_utc": "2026-08-03T14:20:00+00:00",
            }
        },
    }

    enriched = closeouts.preserve_finalized_evidence(
        current, prior, collected_at="2026-08-06T08:00:00Z"
    )

    assert enriched["wu_peak_timing_enrichment_status"] == "PROVEN"
    assert enriched["source_detail"]["wu_web_history_observation"][
        "first_daily_max_local_time"
    ] == "16:20"
    assert "official_source_revision_observations" not in enriched


def test_same_final_value_enriches_station_peak_time_without_revision() -> None:
    request = {
        "station": "LTFM",
        "market_date": "2026-08-03",
        "source_kind": "noaa_wrh_timeseries",
        "settlement_source": "NOAA WRH timeseries Temp / LTFM",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
    }
    prior = closeouts.finalized_passport(
        request,
        collected_at="2026-08-04T06:00:00Z",
        value_c=28.0,
        source_url="https://example.test/wrh/LTFM",
        source_observed_at="2026-08-04T00:20:00+03:00",
        source_payload_hash="a" * 64,
        detail={},
    )
    current = {
        **prior,
        "collected_at_utc": "2026-08-06T08:00:00Z",
        "source_detail": {
            "first_daily_max_local_time": "15:20",
            "first_daily_max_observation_local": "2026-08-03T15:20:00+03:00",
            "peak_timing_source": "noaa_wrh_station_timeseries",
            "peak_timing_status": "PROVEN",
            "peak_timing_station": "LTFM",
        },
    }

    enriched = closeouts.preserve_finalized_evidence(
        current, prior, collected_at="2026-08-06T08:00:00Z"
    )

    assert enriched["station_peak_timing_enrichment_status"] == "PROVEN"
    assert enriched["source_detail"]["first_daily_max_local_time"] == "15:20"
    assert "official_source_revision_observations" not in enriched


def test_build_backfills_one_cached_peak_time_without_changing_frozen_max(
    tmp_path: Path,
) -> None:
    prior = closeouts.finalized_passport(
        {
            "station": "LIMC",
            "market_date": "2026-08-03",
            "source_kind": "wu_daily_history",
            "settlement_source": "weather_underground_daily_history_summary",
            "bucket_rule": "nearest_integer",
            "market_temperature_unit": "C",
        },
        collected_at="2026-08-04T06:00:00Z",
        value_c=35.0,
        source_url="https://example.test/wu/LIMC",
        source_observed_at="2026-08-04T05:00:00Z",
        source_payload_hash="a" * 64,
        detail={"wu_web_history_observation": {"status": "PROVEN"}},
    )
    prior.update({
        "official_source_family": "wu_web_history_station_observations",
        "settlement_source_identity_status": "PROVEN",
        "settlement_query_contract_version": "declared_wu_history_page_v1",
    })
    prior["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(prior)
    )

    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"LIMC|2026-08-03": prior}},
        collected_at="2026-08-06T08:00:00Z",
        wu_context=({"LIMC": {"tz": "Europe/Rome"}}, FakeWu()),
        wu_web_opener=lambda *_args, **_kwargs: FakeWebResponse(
            wu_web_payload("2026-08-03", [23.0, 35.0, 31.0])
        ),
    )

    enriched = board["passports"]["LIMC|2026-08-03"]
    assert enriched["official_daily_max_c"] == 35.0
    assert enriched["market_contract_frozen_official_daily_max_c"] == 35.0
    assert enriched["wu_peak_timing_enrichment_status"] == "PROVEN"
    assert enriched["source_detail"]["wu_web_history_observation"][
        "first_daily_max_local_time"
    ] == "03:00"
    assert board["summary"]["wu_peak_timing_enrichment_requests"] == 1


def test_legacy_shenzhen_single_source_final_requires_role_separation_repair(
) -> None:
    legacy = {
        "station": "ZGSZ",
        "market_date": "2026-08-04",
        "source_kind": "wu_daily_history",
        "status": "PROVEN",
        "official_source_family": "wu_web_history_station_observations",
        "official_daily_max_c": 30.0,
        "settlement_query_contract_version": (
            "declared_wu_history_page_station_identity_v2"
        ),
        "settlement_source_identity_status": "PROVEN",
    }

    assert closeouts.needs_wu_web_source_repair(legacy) is True
    repaired = dict(legacy)
    repaired["official_daily_max_c"] = 31.0
    repaired["settlement_query_contract_version"] = (
        "declared_wu_history_page_backend_plus_physical_station_v3"
    )
    repaired["settlement_source_identity_status"] = "PROVEN"
    assert closeouts.needs_wu_web_source_repair(repaired) is False


def test_shenzhen_repair_restores_settlement_and_retains_physical_evidence(
    tmp_path: Path,
) -> None:
    class FakeShenzhenWu:
        WU_HISTORY_API_KEY = "test-key"

        @staticmethod
        def fetch_wu_daily_history_summary(station):
            assert station == "ZGSZ"
            return {
                "validTimeLocal": ["2026-08-04T08:00:00+08:00"],
                "validTimeUtc": [1785801600],
                "temperatureMax": [31.0],
                "temperatureMin": [28.0],
            }

        @staticmethod
        def build_wu_history_confirm_entry(
            station, config, raw, *, target_local_date, now_utc
        ):
            return {
                "icao": station,
                "target_local_date": target_local_date,
                "source_summary_max_c": raw["temperatureMax"][0],
                "source_summary_min_c": raw["temperatureMin"][0],
                "source_summary_bucket": 31,
                "source_summary_unit": "C",
                "source_summary_max_market_unit": 31.0,
                "finalized": True,
                "confirm_status": "finalized_confirmed",
                "source_url": "https://example.test/wu/ZGSZ",
                "fetched_at_utc": "2026-08-05T02:00:00Z",
            }

    legacy = closeouts.finalized_passport(
        {
            "station": "ZGSZ",
            "market_date": "2026-08-04",
            "source_kind": "wu_daily_history",
            "bucket_rule": "nearest_integer",
            "market_temperature_unit": "C",
        },
        collected_at="2026-08-05T02:00:00Z",
        value_c=30.0,
        source_url="https://api.weather.com/v1/geocode/22.639/113.811/",
        source_observed_at="2026-08-04T15:00:00Z",
        source_payload_hash="b" * 64,
        detail={},
    )
    legacy.update({
        "official_source_family": "wu_web_history_station_observations",
        "settlement_query_contract_version": (
            "declared_wu_history_page_station_identity_v2"
        ),
        "settlement_source_identity_status": "PROVEN",
        "settlement_source_observation_names": ["Shenzhen/Bao'An"],
        "settlement_source_observation_ids": ["ZGSZ"],
    })

    board = closeouts.build(
        {"closed": {"ZGSZ|2026-08-04": position(
            "ZGSZ",
            "weather_underground_daily_history_summary",
            "2026-08-04",
        )}},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"ZGSZ|2026-08-04": legacy}},
        collected_at="2026-08-06T08:00:00Z",
        wu_context=(
            {"ZGSZ": {"tz": "Asia/Shanghai"}},
            FakeShenzhenWu(),
        ),
        wu_web_opener=lambda url, **_kwargs: FakeWebResponse(
            wu_web_payload(
                "2026-08-04",
                [29.0, 31.0, 30.0]
                if "/location/" in str(url)
                else [29.0, 30.0, 30.0],
                name=(
                    "Lau Fau Shan"
                    if "/location/" in str(url)
                    else "Shenzhen/Bao'An"
                ),
                obs_id="45035" if "/location/" in str(url) else "ZGSZ",
            )
        ),
    )

    passport = board["passports"]["ZGSZ|2026-08-04"]
    assert passport["official_daily_max_c"] == 31.0
    assert passport["physical_airport_daily_max_c"] == 30.0
    assert passport["physical_settlement_delta_c"] == 1.0
    assert passport["settlement_source_identity_status"] == "PROVEN"
    assert passport["physical_station_identity_status"] == "PROVEN"
    assert passport["physical_settlement_role_separation_status"] == "PROVEN"
    assert passport["wu_web_source_repair_status"] == "PROVEN"
    retained = passport["legacy_wu_source_evidence_retained"]
    assert retained["official_daily_max_c"] == 30.0
    assert retained["official_daily_max_market_unit"] == 30.0
    assert retained["settlement_query_contract_version"] == (
        "declared_wu_history_page_station_identity_v2"
    )
    assert retained["settlement_source_identity_status"] == "PROVEN"
    assert retained["source_payload_sha256"] == "b" * 64
    assert retained["reason"] == (
        "legacy_physical_airport_series_used_as_settlement_truth"
    )
    assert retained["decision_influence"] is False


def test_existing_wu_web_final_without_identity_contract_is_recollected() -> None:
    legacy = {
        "station": "LIMC",
        "market_date": "2026-08-03",
        "source_kind": "wu_daily_history",
        "status": "PROVEN",
        "official_source_family": "wu_web_history_station_observations",
        "official_daily_max_c": 35.0,
    }

    assert closeouts.needs_wu_web_source_repair(legacy) is True
    legacy["settlement_query_contract_version"] = (
        "declared_wu_history_page_v1"
    )
    assert closeouts.needs_wu_web_source_repair(legacy) is False


def test_wu_web_missing_is_no_evidence_not_daily_summary_success(
    tmp_path: Path,
) -> None:
    board = closeouts.build(
        {"closed": {"LIMC|2026-08-03": position(
            "LIMC", "weather_underground_daily_history_summary"
        )}},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-06T08:00:00Z",
        wu_context=({"LIMC": {"tz": "Europe/Rome"}}, FakeWu()),
        wu_web_opener=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError("web source unavailable")
        ),
    )

    passport = board["passports"]["LIMC|2026-08-03"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["reason"] == "wu_web_history_fetch_failed"
    assert passport["source_detail"]["wu_daily_summary_observation"][
        "source_summary_max_c"
    ] == 36.0


def test_wu_web_collection_survives_independent_daily_summary_failure(
    tmp_path: Path,
) -> None:
    class DailySummaryMissing(FakeWu):
        @staticmethod
        def fetch_wu_daily_history_summary(_station):
            raise OSError("daily summary unavailable")

    board = closeouts.build(
        {"closed": {"LIMC|2026-08-03": position(
            "LIMC", "weather_underground_daily_history_summary"
        )}},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-06T08:00:00Z",
        wu_context=(
            {"LIMC": {"tz": "Europe/Rome"}}, DailySummaryMissing()
        ),
        wu_web_opener=lambda *_args, **_kwargs: FakeWebResponse(
            wu_web_payload("2026-08-03", [23.0, 35.0, 31.0])
        ),
    )

    passport = board["passports"]["LIMC|2026-08-03"]
    assert passport["status"] == "PROVEN"
    assert passport["official_daily_max_c"] == 35.0
    daily = passport["source_detail"]["wu_daily_summary_observation"]
    assert daily["status"] == "NO_EVIDENCE"
    assert "daily summary unavailable" in daily["source_error"]


def test_market_reconciliation_understands_us_two_degree_bucket() -> None:
    passport = closeouts.finalized_passport(
        {
            "station": "KATL",
            "market_date": "2026-07-30",
            "source_kind": "wu_daily_history",
            "bucket_rule": "nearest_integer",
            "market_temperature_unit": "F",
            "control_case_ids": ["ATLANTA"],
        },
        collected_at="2026-08-01T00:00:00Z",
        value_c=(89.0 - 32.0) * 5.0 / 9.0,
        value_market_unit=89.0,
        source_unit="F",
        source_url="https://example.test/wu-web/KATL",
        source_observed_at="2026-07-31T03:00:00Z",
        source_payload_hash="b" * 64,
        detail={},
    )
    report = {
        "summary": {"generated_at_utc": "2026-08-01T01:00:00Z"},
        "rows": [{
            "station": "KATL",
            "date": "2026-07-30",
            "side": "BUY YES",
            "bucket": "88",
            "official_final_value_per_share": 1.0,
            "outcome_truth_status": "official_token_settlement",
            "event_url": "https://example.test/atlanta",
        }],
    }

    counts = closeouts.attach_market_settlement_reconciliation(
        {"KATL|2026-07-30": passport}, [report]
    )

    assert counts == {"proven": 1, "broken": 0, "no_evidence": 0}
    reconciliation = passport["market_settlement_reconciliation"]
    assert reconciliation["official_market_bucket_contract"] == "88-89F"

def test_build_preserves_station_date_official_maxima_and_missing_sources(tmp_path: Path) -> None:
    archive = tmp_path / "hko"
    archive.mkdir()
    (archive / "snapshots_2026-08-03.jsonl").write_text(
        json.dumps(
            {
                "date": "2026-08-03",
                "settlement_station": "HKO",
                "hko_final_daily_max_c": 28.4,
                "final_published": True,
                "final_source_status": "published",
                "final_source_url": "https://example.test/hko",
                "generated_at_utc": "2026-08-04T02:00:00Z",
                "collector_version": "hko_source_roles_v3",
                "bucket_rule": "one_decimal_floor",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    state = {
        "closed": {
            "HKO|2026-08-03": position(
                "HKO", "hko_daily_extract_absolute_daily_max"
            ),
            "LIMC|2026-08-03": position(
                "LIMC", "weather_underground_daily_history_summary"
            ),
            "XXXX|2026-08-03": position("XXXX", "unknown"),
        }
    }
    board = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=archive,
        collected_at="2026-08-04T06:05:00Z",
        wu_context=({"LIMC": {"tz": "Europe/Rome"}}, FakeWu()),
    )
    assert board["passports"]["HKO|2026-08-03"]["official_daily_max_c"] == 28.4
    assert board["passports"]["LIMC|2026-08-03"]["official_daily_max_c"] == 36.0
    assert board["passports"]["XXXX|2026-08-03"]["status"] == "NO_EVIDENCE"
    assert board["summary"] == {
        "requested": 3,
        "total_passports": 3,
        "retained_unrequested": 0,
        "proven": 2,
        "no_evidence": 1,
        "finalized_preserved_across_refresh_failure": 0,
            "native_unit_repair_requests": 0,
            "wu_peak_timing_enrichment_requests": 0,
            "station_peak_timing_enrichment_requests": 0,
            "hko_peak_history_requests": 0,
            "cached_control_finals": 0,
            "cached_peak_profile_finals": 0,
        "market_settlement_reconciliation": {
            "proven": 0, "broken": 0, "no_evidence": 0,
        },
            "source_kinds": ["hko_daily_extract", "source_unknown", "wu_daily_history"],
            "event_source_binding": {
                "published_target_dates": [],
                "exact_event_authority_bound": 0,
                "event_authority_fail_closed": 0,
                "legacy_finalized_source_mismatch_count": 0,
                "legacy_finalized_source_mismatches": [],
                "historical_settlement_or_pnl_rewritten": False,
            },
        }
    assert all(row["decision_influence"] is False for row in board["passports"].values())


def test_unrequested_previous_passport_remains_in_durable_board(tmp_path: Path) -> None:
    request = {
        "station": "KSFO", "market_date": "2026-07-30",
        "source_kind": "wu_daily_history",
    }
    passport = closeouts.finalized_passport(
        request,
        collected_at="2026-07-31T08:00:00Z",
        value_c=22.0,
        source_url="https://example.test/wu/KSFO",
        source_observed_at="2026-07-31T08:00:00Z",
        source_payload_hash="a" * 64,
        detail={},
    )
    passport["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(passport)
    )

    board = closeouts.build(
        {}, executor_root=tmp_path, hko_archive=tmp_path / "missing",
        previous={"passports": {"KSFO|2026-07-30": passport}},
        collected_at="2026-08-05T20:00:00Z",
    )

    assert board["passports"]["KSFO|2026-07-30"] == passport
    assert board["summary"] == {
        "requested": 0,
        "total_passports": 1,
        "retained_unrequested": 1,
        "proven": 1,
        "no_evidence": 0,
        "finalized_preserved_across_refresh_failure": 0,
            "native_unit_repair_requests": 0,
            "wu_peak_timing_enrichment_requests": 0,
            "station_peak_timing_enrichment_requests": 0,
            "hko_peak_history_requests": 0,
            "cached_control_finals": 0,
            "cached_peak_profile_finals": 0,
        "market_settlement_reconciliation": {
            "proven": 0, "broken": 0, "no_evidence": 0,
        },
            "source_kinds": ["wu_daily_history"],
            "event_source_binding": {
                "published_target_dates": [],
                "exact_event_authority_bound": 0,
                "event_authority_fail_closed": 0,
                "legacy_finalized_source_mismatch_count": 0,
                "legacy_finalized_source_mismatches": [],
                "historical_settlement_or_pnl_rewritten": False,
            },
        }


def test_journal_recovers_proven_passport_missing_from_latest(tmp_path: Path) -> None:
    journal = tmp_path / "journal.jsonl"
    request = {
        "station": "KSFO", "market_date": "2026-07-30",
        "source_kind": "wu_daily_history",
    }
    passport = closeouts.finalized_passport(
        request,
        collected_at="2026-07-31T08:00:00Z",
        value_c=22.0,
        source_url="https://example.test/wu/KSFO",
        source_observed_at="2026-07-31T08:00:00Z",
        source_payload_hash="a" * 64,
        detail={},
    )
    passport["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(passport)
    )
    journal.write_text(json.dumps({
        "schema_version": closeouts.JOURNAL_SCHEMA_VERSION,
        "event": "official_weather_closeout_observed",
        "recorded_at_utc": "2026-07-31T08:00:00Z",
        "position_key": "KSFO|2026-07-30",
        "passport": passport,
    }) + "\n")

    recovered = closeouts.previous_board_with_journal_recovery(
        {"passports": {}}, journal,
    )

    assert recovered["journal_recovered_passports"] == 1
    assert recovered["passports"]["KSFO|2026-07-30"][
        "official_daily_max_c"
    ] == 22.0
    assert recovered["passports"]["KSFO|2026-07-30"]["status"] == "PROVEN"


def test_airport_transition_positions_are_included_with_v11_requests() -> None:
    v11 = {"active": {"HKO|2026-08-03": position(
        "HKO", "hko_daily_extract_absolute_daily_max"
    )}}
    airport = {"active_positions": {"WMKK|2026-08-03": position(
        "WMKK", "weather_underground_daily_history_summary"
    )}}
    requests = closeouts.required_station_dates(v11, airport)
    by_key = {f"{row['station']}|{row['market_date']}": row for row in requests}
    assert set(by_key) == {"HKO|2026-08-03", "WMKK|2026-08-03"}
    assert by_key["WMKK|2026-08-03"]["source_kind"] == "wu_daily_history"


def test_control_manifest_requests_official_result_without_paper_position() -> None:
    requests = closeouts.control_manifest_requests({"requests": [{
        "case_id": "NEW_YORK_CONTROL",
        "station": "klga",
        "market_date": "2026-08-03",
        "market_temperature_unit": "F",
    }, {
        "case_id": "HONG_KONG_CONTROL",
        "station": "HKO",
        "market_date": "2026-08-03",
        "market_temperature_unit": "C",
    }]})
    by_key = {f"{row['station']}|{row['market_date']}": row for row in requests}
    assert by_key["KLGA|2026-08-03"]["source_kind"] == "wu_daily_history"
    assert by_key["KLGA|2026-08-03"]["market_temperature_unit"] == "F"
    assert by_key["HKO|2026-08-03"]["source_kind"] == "hko_daily_extract"
    assert by_key["HKO|2026-08-03"]["bucket_rule"] == "one_decimal_floor"
    assert by_key["HKO|2026-08-03"]["request_origins"] == ["control_manifest"]


def test_control_manifest_preserves_exact_market_event_slug() -> None:
    request = closeouts.control_manifest_requests({"requests": [{
        "case_id": "HONG_KONG_CONTROL",
        "station": "HKO",
        "market_date": "2026-07-31",
        "market_temperature_unit": "C",
        "event_slug": "highest-temperature-in-hong-kong-on-july-31-2026",
    }]})[0]

    assert request["observed_event_slugs"] == [
        "highest-temperature-in-hong-kong-on-july-31-2026"
    ]


def test_control_manifest_request_is_merged_with_position_provenance(
    tmp_path: Path,
) -> None:
    state = {"closed": {"HKO|2026-08-03": position(
        "HKO", "hko_daily_extract_absolute_daily_max"
    )}}
    control = closeouts.control_manifest_requests({"requests": [{
        "case_id": "HONG_KONG_CONTROL",
        "station": "HKO",
        "market_date": "2026-08-03",
        "market_temperature_unit": "C",
    }]})
    archive = tmp_path / "hko"
    archive.mkdir()
    (archive / "snapshots.jsonl").write_text(json.dumps({
        "date": "2026-08-03",
        "settlement_station": "HKO",
        "hko_final_daily_max_c": 28.4,
        "final_published": True,
        "final_source_status": "published",
    }) + "\n")
    board = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=archive,
        collected_at="2026-08-04T06:05:00Z",
        additional_requests=control,
    )
    passport = board["passports"]["HKO|2026-08-03"]
    assert passport["request_origins"] == ["control_manifest", "paper_position"]
    assert passport["control_case_ids"] == ["HONG_KONG_CONTROL"]
    assert board["summary"]["requested"] == 1


def test_proven_control_only_final_is_cached_without_refetch(tmp_path: Path) -> None:
    control = closeouts.control_manifest_requests({"requests": [{
        "case_id": "AMSTERDAM_CONTROL",
        "station": "EHAM",
        "market_date": "2026-08-03",
        "market_temperature_unit": "C",
        "event_slug": "highest-temperature-in-amsterdam-on-august-3-2026",
    }]})
    prior = closeouts.finalized_passport(
        control[0],
        collected_at="2026-08-04T06:00:00Z",
        value_c=31.0,
        source_url="https://example.test/wu/EHAM",
        source_observed_at="2026-08-04T06:00:00Z",
        source_payload_hash="a" * 64,
        detail={},
    )
    prior["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(prior)
    )

    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"EHAM|2026-08-03": prior}},
        collected_at="2026-08-06T08:00:00Z",
        additional_requests=control,
        wu_context=({}, RuntimeError("WU must not be called")),
    )

    passport = board["passports"]["EHAM|2026-08-03"]
    assert passport["status"] == "PROVEN"
    assert passport["official_daily_max_c"] == 31.0
    assert passport["observed_event_slugs"] == [
        "highest-temperature-in-amsterdam-on-august-3-2026"
    ]
    assert board["summary"]["cached_control_finals"] == 1


def test_invalid_control_manifest_fails_loudly() -> None:
    try:
        closeouts.control_manifest_requests({"requests": [{
            "case_id": "BROKEN",
            "station": "EHAM",
            "market_date": "not-a-date",
            "market_temperature_unit": "C",
        }]})
    except ValueError as exc:
        assert "invalid market_date" in str(exc)
    else:
        raise AssertionError("invalid control manifest must not be ignored")

    try:
        closeouts.control_manifest_requests({"requests": [{
            "case_id": "BROKEN_SLUG",
            "station": "HKO",
            "market_date": "2026-07-31",
            "market_temperature_unit": "C",
            "event_slug": "https://polymarket.com/event/not-an-exact-slug",
        }]})
    except ValueError as exc:
        assert "invalid event_slug" in str(exc)
    else:
        raise AssertionError("ambiguous event URL must not be accepted as a slug")


def test_weather_final_and_official_market_payout_mismatch_is_broken() -> None:
    request = {
        "station": "WSSS",
        "market_date": "2026-08-04",
        "source_kind": "wu_daily_history",
        "settlement_source": "Weather Underground daily history / WSSS",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
        "request_origins": ["control_manifest"],
        "control_case_ids": ["SINGAPORE_CONTROL"],
    }
    passport = closeouts.finalized_passport(
        request,
        collected_at="2026-08-06T08:00:00Z",
        value_c=33.0,
        source_url="https://example.test/wu/WSSS",
        source_observed_at="2026-08-05T00:00:00Z",
        source_payload_hash="a" * 64,
        detail={},
    )
    counts = closeouts.attach_market_settlement_reconciliation(
        {"WSSS|2026-08-04": passport},
        [{
            "summary": {"generated_at_utc": "2026-08-06T00:00:00Z"},
            "rows": [{
                "station": "WSSS",
                "date": "2026-08-04",
                "side": "BUY YES",
                "bucket": "32",
                "official_final_value_per_share": 1.0,
                "outcome_truth_status": "official_token_settlement",
                "event_url": "https://example.test/market",
            }],
        }],
    )
    reconciliation = passport["market_settlement_reconciliation"]
    assert reconciliation["status"] == "BROKEN"
    assert reconciliation["official_source_bucket"] == "33"
    assert reconciliation["official_market_bucket"] == "32"
    assert counts == {"proven": 0, "broken": 1, "no_evidence": 0}


def test_weather_final_matching_official_market_payout_is_proven() -> None:
    passport = {
        "station": "HKO",
        "market_date": "2026-08-03",
        "status": "PROVEN",
        "source_finalized": True,
        "official_daily_max_c": 28.4,
        "official_daily_max_market_unit": 28.4,
        "bucket_rule": "one_decimal_floor",
        "control_case_ids": ["HONG_KONG_CONTROL"],
    }
    counts = closeouts.attach_market_settlement_reconciliation(
        {"HKO|2026-08-03": passport},
        [{"rows": [{
            "station": "HKO",
            "date": "2026-08-03",
            "side": "BUY YES",
            "bucket": "28",
            "official_final_value_per_share": 1.0,
            "outcome_truth_status": "official_token_settlement",
        }]}],
    )
    assert passport["market_settlement_reconciliation"]["status"] == "PROVEN"
    assert counts == {"proven": 1, "broken": 0, "no_evidence": 0}


def test_hko_weather_final_matches_late_official_settlement_cache() -> None:
    slug = "highest-temperature-in-hong-kong-on-july-31-2026"
    passport = {
        "station": "HKO",
        "market_date": "2026-07-31",
        "status": "PROVEN",
        "source_finalized": True,
        "official_daily_max_c": 27.6,
        "official_daily_max_market_unit": 27.6,
        "bucket_rule": "one_decimal_floor",
        "market_temperature_unit": "C",
        "control_case_ids": ["HONG_KONG_CONTROL"],
        "observed_event_slugs": [slug],
    }
    cache = {slug: {
        "resolution_status": "resolved",
        "checked_at_utc": "2026-08-06T08:00:00Z",
        "winning_yes_markets": [{
            "market_slug": f"{slug}-27c",
            "label": "27°C",
            "question": "Will the highest temperature be 27°C?",
            "yes_token_id": "yes-27",
        }],
    }}

    counts = closeouts.attach_market_settlement_reconciliation(
        {"HKO|2026-07-31": passport}, [], cache,
    )

    reconciliation = passport["market_settlement_reconciliation"]
    assert reconciliation["status"] == "PROVEN"
    assert reconciliation["official_source_bucket"] == "27"
    assert reconciliation["official_market_bucket"] == "27"
    assert reconciliation["settlement_evidence_sources"] == [
        "official_gamma_event_settlement_cache"
    ]
    assert counts == {"proven": 1, "broken": 0, "no_evidence": 0}


def test_market_replay_and_settlement_cache_disagreement_is_broken() -> None:
    slug = "highest-temperature-in-hong-kong-on-july-31-2026"
    passport = {
        "station": "HKO",
        "market_date": "2026-07-31",
        "status": "PROVEN",
        "official_daily_max_c": 27.6,
        "bucket_rule": "one_decimal_floor",
        "market_temperature_unit": "C",
        "control_case_ids": ["HONG_KONG_CONTROL"],
        "observed_event_slugs": [slug],
    }
    replay = {"rows": [{
        "station": "HKO",
        "date": "2026-07-31",
        "side": "BUY YES",
        "bucket": "28",
        "official_final_value_per_share": 1.0,
        "outcome_truth_status": "official_token_settlement",
    }]}
    cache = {slug: {
        "resolution_status": "resolved",
        "winning_yes_markets": [{"label": "27°C"}],
    }}

    counts = closeouts.attach_market_settlement_reconciliation(
        {"HKO|2026-07-31": passport}, [replay], cache,
    )

    reconciliation = passport["market_settlement_reconciliation"]
    assert reconciliation["status"] == "BROKEN"
    assert reconciliation["observed_winning_buckets"] == ["27", "28"]
    assert counts == {"proven": 0, "broken": 1, "no_evidence": 0}


def test_observed_station_day_is_registered_then_finalized_after_rollover(
    tmp_path: Path,
) -> None:
    requests = closeouts.observation_board_requests({"events": [{
        "icao": "HKO",
        "local_date": "2026-08-06",
        "market_unit": "C",
        "bucket_rule": "one_decimal_floor",
        "event_slug": "highest-temperature-in-hong-kong-on-august-6-2026",
        "weather": {"settlement_station": "HKO"},
    }]})
    first = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-06T12:00:00Z",
        additional_requests=requests,
        noaa_opener=lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("current station day must not fetch final source")
        ),
    )
    pending = first["passports"]["HKO|2026-08-06"]
    assert pending["status"] == "NO_EVIDENCE"
    assert pending["reason"] == "station_day_registered_closeout_not_due"
    assert pending["request_origins"] == ["observation_board"]

    archive = tmp_path / "hko"
    archive.mkdir()
    (archive / "snapshots.jsonl").write_text(json.dumps({
        "date": "2026-08-06",
        "settlement_station": "HKO",
        "hko_final_daily_max_c": 31.4,
        "final_published": True,
        "final_source_status": "published",
    }) + "\n")
    second = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=archive,
        previous=first,
        collected_at="2026-08-07T01:00:00Z",
    )
    final = second["passports"]["HKO|2026-08-06"]
    assert final["status"] == "PROVEN"
    assert final["official_daily_max_c"] == 31.4


def test_hko_observation_collection_starts_after_local_not_utc_rollover(
    tmp_path: Path,
) -> None:
    requests = closeouts.observation_board_requests({"events": [{
        "icao": "HKO",
        "local_date": "2026-08-06",
        "market_unit": "C",
        "bucket_rule": "one_decimal_floor",
        "event_slug": "highest-temperature-in-hong-kong-on-august-6-2026",
        "weather": {"settlement_station": "HKO"},
    }]})
    archive = tmp_path / "hko"
    archive.mkdir()
    (archive / "snapshots.jsonl").write_text(json.dumps({
        "date": "2026-08-06",
        "settlement_station": "HKO",
        "hko_final_daily_max_c": 31.4,
        "final_published": True,
        "final_source_status": "published",
    }) + "\n")

    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=archive,
        # UTC is still August 6, but Hong Kong has rolled to August 7.
        collected_at="2026-08-06T16:30:00Z",
        additional_requests=requests,
    )

    passport = board["passports"]["HKO|2026-08-06"]
    assert passport["status"] == "PROVEN"
    assert passport["official_daily_max_c"] == 31.4
    assert passport["station_day_collection_due_evidence"] == {
        "status": "PROVEN",
        "reason": "station_local_date_compared_with_market_date",
        "station_timezone": "Asia/Hong_Kong",
        "station_local_date": "2026-08-07",
        "collection_due": True,
    }


def test_west_coast_observation_waits_for_local_rollover_even_after_utc_rollover(
    tmp_path: Path,
) -> None:
    request = {
        "station": "KSFO",
        "market_date": "2026-08-05",
        "source_kind": "wu_daily_history",
        "request_origins": ["observation_board"],
        "control_case_ids": [],
        "observed_event_slugs": ["san-francisco-august-5"],
        "market_temperature_unit": "F",
    }

    class MustNotFetch:
        @staticmethod
        def fetch_wu_daily_history_summary_for_units(*args, **kwargs):
            raise AssertionError("local station day is still open")

    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        # UTC is August 6 while San Francisco is still on August 5.
        collected_at="2026-08-06T01:00:00Z",
        additional_requests=[request],
        wu_context=({"KSFO": {"tz": "America/Los_Angeles"}}, MustNotFetch()),
    )

    passport = board["passports"]["KSFO|2026-08-05"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["reason"] == "station_day_registered_closeout_not_due"
    assert passport["station_day_collection_due_evidence"] == {
        "status": "PROVEN",
        "reason": "station_local_date_compared_with_market_date",
        "station_timezone": "America/Los_Angeles",
        "station_local_date": "2026-08-05",
        "collection_due": False,
    }


def test_unknown_station_timezone_never_silently_uses_utc_for_due_status(
    tmp_path: Path,
) -> None:
    request = {
        "station": "XXXX",
        "market_date": "2026-08-05",
        "source_kind": "source_unknown",
        "request_origins": ["observation_board"],
        "control_case_ids": [],
        "observed_event_slugs": ["unknown-station"],
        "market_temperature_unit": "C",
    }
    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-06T01:00:00Z",
        additional_requests=[request],
    )
    passport = board["passports"]["XXXX|2026-08-05"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["reason"] == "station_timezone_unknown_closeout_due_unproven"
    assert passport["station_day_collection_due_evidence"]["collection_due"] is None


def test_observation_board_preserves_fahrenheit_market_unit() -> None:
    requests = closeouts.observation_board_requests({"events": [{
        "icao": "KLGA",
        "local_date": "2026-08-06",
        "market_unit": "F",
        "bucket_rule": "nearest_integer",
        "event_slug": "highest-temperature-in-nyc-on-august-6-2026",
        "weather": {"settlement_station": "KLGA"},
    }]})
    assert requests[0]["market_temperature_unit"] == "F"
    assert requests[0]["source_kind"] == "wu_daily_history"


def test_observation_only_station_day_without_market_is_retained_explicitly(
    tmp_path: Path,
) -> None:
    requests = closeouts.observation_board_requests({"events": [{
        "icao": "ZGGG",
        "local_date": "2026-08-08",
        "market_unit": None,
        "event_slug": "",
        "weather": {"settlement_station": "ZGGG"},
    }]})
    assert requests[0]["request_error"] == (
        "observation_only_station_day_without_market_contract"
    )
    board = closeouts.build(
        {}, executor_root=tmp_path, hko_archive=tmp_path / "missing-hko",
        collected_at="2026-08-08T13:00:00Z",
        additional_requests=requests,
    )
    passport = board["passports"]["ZGGG|2026-08-08"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["reason"] == (
        "observation_only_station_day_without_market_contract"
    )
    assert passport["observed_event_slugs"] == []


def test_market_event_without_temperature_unit_remains_contract_gap() -> None:
    requests = closeouts.observation_board_requests({"events": [{
        "icao": "ZGGG",
        "local_date": "2026-08-08",
        "market_unit": None,
        "event_slug": "highest-temperature-in-guangzhou-on-august-8-2026",
        "weather": {"settlement_station": "ZGGG"},
    }]})
    assert requests[0]["request_error"] == "market_temperature_unit_missing"


def test_unknown_airport_position_does_not_silently_default_to_wu() -> None:
    airport = {"active_positions": {
        "XXXX|2026-08-03": {
            "settlement_station": "XXXX", "market_date": "2026-08-03",
            "entry_passport": {
                "version": "airport_transition_position_passport_v3",
                "status": "NO_EVIDENCE",
                "station_contract": {
                    "settlement_station": "XXXX",
                    "source_roles": {"official_settlement": None},
                },
            },
        }
    }}
    requests = closeouts.required_station_dates(airport)
    assert requests[0]["source_kind"] == "source_unknown"


def test_legacy_generic_contract_uses_current_station_specific_source() -> None:
    legacy = {"closed": {
        "LLBG|2026-08-03": position("LLBG", "market_station_contract"),
        "LTFM|2026-08-03": position("LTFM", "market_station_contract"),
    }}
    requests = closeouts.required_station_dates(legacy)
    by_key = {f"{row['station']}|{row['market_date']}": row for row in requests}
    assert by_key["LLBG|2026-08-03"]["source_kind"] == "wu_daily_history"
    assert by_key["LTFM|2026-08-03"]["source_kind"] == "noaa_wrh_timeseries"


def test_explicit_legacy_source_still_wins_over_current_station_registry() -> None:
    legacy = {"closed": {
        "LLBG|2026-08-03": position("LLBG", "NOAA WRH timeseries Temp / LLBG"),
    }}
    requests = closeouts.required_station_dates(legacy)
    assert requests[0]["source_kind"] == "noaa_wrh_timeseries"


def test_legacy_generic_llbg_closeout_uses_final_wu_not_preliminary_noaa(
    tmp_path: Path,
) -> None:
    class LlbgWu:
        @staticmethod
        def fetch_wu_daily_history_summary(station):
            assert station == "LLBG"
            return {
                "validTimeLocal": ["2026-08-03T07:00:00+03:00"],
                "validTimeUtc": [1785729600],
                "temperatureMax": [35.0],
                "temperatureMin": [24.0],
            }

        @staticmethod
        def build_wu_history_confirm_entry(
            station, config, raw, *, target_local_date, now_utc
        ):
            return {
                "icao": station,
                "target_local_date": target_local_date,
                "current_local_date": "2026-08-05",
                "source_row_valid_local": raw["validTimeLocal"][0],
                "source_row_valid_utc": raw["validTimeUtc"][0],
                "source_summary_max_c": raw["temperatureMax"][0],
                "source_summary_min_c": raw["temperatureMin"][0],
                "source_summary_bucket": 35,
                "finalized": True,
                "confirm_status": "finalized_confirmed",
                "source_url": "https://example.test/wu/LLBG",
                "fetched_at_utc": "2026-08-05T17:50:00Z",
            }

    state = {"closed": {
        "LLBG|2026-08-03": position("LLBG", "market_station_contract"),
    }}
    board = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-05T17:50:00Z",
        wu_context=({"LLBG": {"tz": "Asia/Jerusalem"}}, LlbgWu()),
        noaa_opener=lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("NOAA must not be called for canonical WU settlement")
        ),
    )
    passport = board["passports"]["LLBG|2026-08-03"]
    assert passport["source_kind"] == "wu_daily_history"
    assert passport["status"] == "PROVEN"
    assert passport["official_daily_max_c"] == 35.0


def test_wu_open_day_is_not_mislabeled_as_final(tmp_path: Path) -> None:
    class OpenWu(FakeWu):
        @staticmethod
        def build_wu_history_confirm_entry(*args, **kwargs):
            row = FakeWu.build_wu_history_confirm_entry(*args, **kwargs)
            row["finalized"] = False
            row["confirm_status"] = "current_day_summary_open"
            return row

    state = {
        "closed": {
            "LIMC|2026-08-03": position(
                "LIMC", "weather_underground_daily_history_summary"
            )
        }
    }
    board = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-03T16:00:00Z",
        wu_context=({"LIMC": {"tz": "Europe/Rome"}}, OpenWu()),
    )
    passport = board["passports"]["LIMC|2026-08-03"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["reason"] == "station_day_registered_closeout_not_due"
    assert passport["official_daily_max_c"] is None


def test_current_day_paper_position_cannot_bypass_rollover_via_wu_web(
    tmp_path: Path,
) -> None:
    state = {
        "active_positions": {
            "RKSI|2026-08-06": position(
                "RKSI", "weather_underground_daily_history_summary", "2026-08-06"
            )
        }
    }

    class MustNotFetch:
        @staticmethod
        def fetch_wu_daily_history_summary(*args, **kwargs):
            raise AssertionError("current station day must not fetch final source")

    board = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-06T06:21:00Z",
        wu_context=({"RKSI": {"tz": "Asia/Seoul"}}, MustNotFetch()),
        wu_web_opener=lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("current station day must not fetch WU web history")
        ),
    )

    passport = board["passports"]["RKSI|2026-08-06"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["reason"] == "station_day_registered_closeout_not_due"
    assert passport["source_finalized"] is False
    assert passport["official_daily_max_c"] is None
    assert passport["request_origins"] == ["paper_position"]


def test_premature_stored_final_is_quarantined_instead_of_monotonically_preserved(
    tmp_path: Path,
) -> None:
    state = {"active_positions": {
        "RKSI|2026-08-06": position(
            "RKSI", "weather_underground_daily_history_summary", "2026-08-06"
        )
    }}
    request = closeouts.required_station_dates(state)[0]
    premature = closeouts.finalized_passport(
        request,
        collected_at="2026-08-06T06:21:00Z",
        value_c=35.0,
        source_url="https://example.test/wu/RKSI",
        source_observed_at="2026-08-06T06:00:00Z",
        source_payload_hash="premature",
        detail={},
    )
    premature["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(premature)
    )

    board = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"RKSI|2026-08-06": premature}},
        collected_at="2026-08-06T08:00:00Z",
        wu_context=({"RKSI": {"tz": "Asia/Seoul"}}, object()),
        wu_web_opener=lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("current station day must not fetch final source")
        ),
    )

    passport = board["passports"]["RKSI|2026-08-06"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["source_finalized"] is False
    assert passport["official_daily_max_c"] is None
    assert passport["premature_finalization_repair_status"] == "NO_EVIDENCE"
    retained = passport["premature_finalization_evidence_retained"]
    assert retained["status"] == "BROKEN"
    assert retained["prior_official_daily_max_c"] == 35.0
    assert retained["decision_influence"] is False


def test_premature_freeze_is_detected_after_later_refresh_updates_collected_time() -> None:
    request = {
        "station": "ZGGG",
        "market_date": "2026-08-06",
        "station_timezone": "Asia/Shanghai",
    }
    premature = {
        "status": "PROVEN",
        "source_finalized": True,
        "official_daily_max_c": 35.0,
        "collected_at_utc": "2026-08-06T19:06:18Z",
        "market_contract_frozen_at_utc": "2026-08-06T05:21:16Z",
        "passport_sha256": "premature-passport",
        "source_payload_sha256": "premature-source",
    }

    evidence = closeouts.premature_finalization_evidence(
        premature,
        request,
        stations={"ZGGG": {"tz": "Asia/Shanghai"}},
    )

    assert evidence is not None
    assert evidence["status"] == "BROKEN"
    assert evidence["prior_finalized_at_utc"] == "2026-08-06T05:21:16Z"
    assert evidence["prior_collected_at_utc"] == "2026-08-06T19:06:18Z"
    assert evidence["station_day_collection_due_evidence"]["collection_due"] is False


def test_bounded_nonfinal_to_final_poll_transition_is_recorded_without_claiming_exact_publication(
    tmp_path: Path,
) -> None:
    request = {
        "station": "LIMC",
        "market_date": "2026-08-03",
        "source_kind": "wu_daily_history",
    }
    previous = closeouts.base_passport(
        request,
        collected_at="2026-08-04T00:06:00Z",
    )
    previous["reason"] = "current_day_summary_open"
    current = closeouts.finalized_passport(
        request,
        collected_at="2026-08-04T00:21:00Z",
        value_c=31.0,
        source_url="https://example.test/wu/LIMC",
        source_observed_at="2026-08-03T07:00:00+02:00",
        source_payload_hash="abc",
        detail={},
    )

    merged = closeouts.preserve_finalized_evidence(
        current,
        previous,
        collected_at="2026-08-04T00:21:00Z",
    )

    assert merged["market_contract_initial_publication_status"] == "NO_EVIDENCE"
    assert merged["collector_first_seen_final_transition_status"] == "PROVEN"
    assert merged["collector_first_seen_final_transition"]["polling_gap_minutes"] == 15.0
    assert merged["collector_first_seen_final_transition"][
        "provider_exact_publication_time_proven"
    ] is False


def test_late_nonfinal_to_final_transition_does_not_gain_bounded_proof(
    tmp_path: Path,
) -> None:
    request = {
        "station": "LIMC",
        "market_date": "2026-08-03",
        "source_kind": "wu_daily_history",
    }
    previous = closeouts.base_passport(
        request,
        collected_at="2026-08-04T00:06:00Z",
    )
    previous["reason"] = "current_day_summary_open"
    current = closeouts.finalized_passport(
        request,
        collected_at="2026-08-04T02:21:00Z",
        value_c=31.0,
        source_url="https://example.test/wu/LIMC",
        source_observed_at="2026-08-03T07:00:00+02:00",
        source_payload_hash="abc",
        detail={},
    )

    merged = closeouts.preserve_finalized_evidence(
        current,
        previous,
        collected_at="2026-08-04T02:21:00Z",
    )

    assert "collector_first_seen_final_transition_status" not in merged


def test_fahrenheit_closeout_preserves_native_wu_value_without_metric_roundtrip(
    tmp_path: Path,
) -> None:
    class FahrenheitWu:
        WU_HISTORY_API_KEY = "unused"
        WU_HISTORY_API_URL = "https://example.test/wu"

        @staticmethod
        def fetch_wu_daily_history_summary_for_units(station, units):
            assert station == "KSFO"
            assert units == "e"
            return {
                "validTimeLocal": ["2026-08-05T07:00:00-07:00"],
                "validTimeUtc": [1785938400],
                "temperatureMax": [70.0],
                "temperatureMin": [55.0],
            }

        @staticmethod
        def build_wu_history_confirm_entry(
            station, config, raw, *, target_local_date, now_utc
        ):
            return {
                "icao": station,
                "target_local_date": target_local_date,
                "current_local_date": "2026-08-06",
                "source_row_valid_local": raw["validTimeLocal"][0],
                "source_row_valid_utc": raw["validTimeUtc"][0],
                # The executor parser uses historical names ending in _c.
                # normalize_history_entry reinterprets them using query units.
                "source_summary_max_c": raw["temperatureMax"][0],
                "source_summary_min_c": raw["temperatureMin"][0],
                "source_summary_bucket": 70,
                "finalized": True,
                "confirm_status": "finalized_confirmed",
                "source_url": "https://example.test/wu/KSFO",
                "fetched_at_utc": "2026-08-06T08:00:00Z",
            }

    ksfo = position(
        "KSFO", "weather_underground_daily_history_summary", "2026-08-05"
    )
    ksfo["entry_passport"]["station_contract"]["market_temperature_unit"] = "F"
    board = closeouts.build(
        {"closed": {"KSFO|2026-08-05": ksfo}},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-06T08:00:00Z",
        wu_context=(
            {"KSFO": {"tz": "America/Los_Angeles"}},
            FahrenheitWu(),
        ),
    )

    passport = board["passports"]["KSFO|2026-08-05"]
    assert passport["status"] == "PROVEN"
    assert passport["official_source_unit"] == "F"
    assert passport["official_daily_max_market_unit"] == 70.0
    assert passport["official_daily_max_native"] == 70.0
    assert round(passport["official_daily_max_c"], 6) == 21.111111
    assert passport["source_detail"]["source_summary_bucket_market_unit"] == 70


def test_legacy_fahrenheit_proven_passport_is_recollected_in_native_units(
    tmp_path: Path,
) -> None:
    legacy = {
        "schema_version": "official_weather_closeout_passport_v2",
        "station": "KSFO",
        "market_date": "2026-08-05",
        "source_kind": "wu_daily_history",
        "settlement_source": "weather_underground_daily_history_summary",
        "market_temperature_unit": "F",
        "bucket_rule": "nearest_integer",
        "status": "PROVEN",
        "source_finalized": True,
        "official_daily_max_c": 22.0,
    }
    requests = closeouts.native_unit_repair_requests(
        {"KSFO|2026-08-05": legacy}
    )
    assert requests == [{
        "station": "KSFO",
        "market_date": "2026-08-05",
        "source_kind": "wu_daily_history",
        "settlement_source": "weather_underground_daily_history_summary",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "F",
        "native_unit_repair": True,
    }]


def test_failed_native_repair_downgrades_lossy_fahrenheit_final_to_no_evidence(
    tmp_path: Path,
) -> None:
    class FailedWu:
        WU_HISTORY_API_KEY = "unused"
        WU_HISTORY_API_URL = "https://example.test/wu"

        @staticmethod
        def fetch_wu_daily_history_summary_for_units(station, units):
            raise OSError("native source unavailable")

    legacy = {
        "schema_version": "official_weather_closeout_passport_v2",
        "station": "KSFO",
        "market_date": "2026-08-05",
        "source_kind": "wu_daily_history",
        "settlement_source": "weather_underground_daily_history_summary",
        "market_temperature_unit": "F",
        "bucket_rule": "nearest_integer",
        "status": "PROVEN",
        "source_finalized": True,
        "official_daily_max_c": 22.0,
    }
    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"KSFO|2026-08-05": legacy}},
        collected_at="2026-08-06T08:00:00Z",
        wu_context=(
            {"KSFO": {"tz": "America/Los_Angeles"}},
            FailedWu(),
        ),
    )

    passport = board["passports"]["KSFO|2026-08-05"]
    assert passport["status"] == "NO_EVIDENCE"
    assert passport["official_daily_max_c"] is None
    assert passport["native_unit_repair_status"] == "NO_EVIDENCE"
    assert passport["legacy_lossy_evidence_retained"]["official_daily_max_c"] == 22.0
    assert board["summary"]["native_unit_repair_requests"] == 1


def test_publish_is_idempotent_when_only_collection_time_changes(tmp_path: Path) -> None:
    output = tmp_path / "latest.json"
    journal = tmp_path / "journal.jsonl"
    request = {
        "station": "HKO",
        "market_date": "2026-08-03",
        "source_kind": "hko_daily_extract",
    }
    passport = closeouts.base_passport(request, collected_at="2026-08-04T01:00:00Z")
    stable = {k: v for k, v in passport.items() if k != "collected_at_utc"}
    passport["passport_sha256"] = closeouts.canonical_hash(stable)
    first = {
        "schema_version": closeouts.SCHEMA_VERSION,
        "generated_at_utc": "2026-08-04T01:00:00Z",
        "passports": {"HKO|2026-08-03": passport},
    }
    closeouts.publish(output, journal, first, {})
    second_passport = {**passport, "collected_at_utc": "2026-08-04T02:00:00Z"}
    second = {**first, "generated_at_utc": "2026-08-04T02:00:00Z", "passports": {"HKO|2026-08-03": second_passport}}
    closeouts.publish(output, journal, second, first)
    assert len(journal.read_text(encoding="utf-8").splitlines()) == 1


def test_passport_identity_ignores_poll_time_but_not_official_max() -> None:
    first = {
        "station": "HKO",
        "market_date": "2026-08-03",
        "official_daily_max_c": 28.4,
        "collected_at_utc": "2026-08-04T01:00:00Z",
        "source_observed_at": "2026-08-04T01:00:00Z",
        "source_payload_sha256": "a" * 64,
        "source_detail": {
            "fetched_at_utc": "2026-08-04T01:00:00Z",
            "current_local_date": "2026-08-04",
        },
    }
    second = {
        **first,
        "collected_at_utc": "2026-08-04T02:00:00Z",
        "source_observed_at": "2026-08-04T02:00:00Z",
        "source_payload_sha256": "b" * 64,
        "source_detail": {
            "fetched_at_utc": "2026-08-04T02:00:00Z",
            "current_local_date": "2026-08-05",
        },
    }
    assert closeouts.canonical_hash(
        closeouts.passport_identity_material(first)
    ) == closeouts.canonical_hash(closeouts.passport_identity_material(second))
    second["official_daily_max_c"] = 28.5
    assert closeouts.canonical_hash(
        closeouts.passport_identity_material(first)
    ) != closeouts.canonical_hash(closeouts.passport_identity_material(second))


def test_proven_final_survives_later_missing_source_observation(tmp_path: Path) -> None:
    state = {"closed": {"LIMC|2026-08-03": position(
        "LIMC", "weather_underground_daily_history_summary"
    )}}
    first = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        collected_at="2026-08-04T06:05:00Z",
        wu_context=({"LIMC": {"tz": "Europe/Rome"}}, FakeWu()),
    )

    class MissingWu(FakeWu):
        @staticmethod
        def build_wu_history_confirm_entry(*args, **kwargs):
            row = FakeWu.build_wu_history_confirm_entry(*args, **kwargs)
            row.update({
                "source_summary_max_c": None,
                "finalized": False,
                "confirm_status": "row_missing",
            })
            return row

    second = closeouts.build(
        state,
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous=first,
        collected_at="2026-08-04T07:05:00Z",
        wu_context=({"LIMC": {"tz": "Europe/Rome"}}, MissingWu()),
    )
    passport = second["passports"]["LIMC|2026-08-03"]
    assert passport["status"] == "PROVEN"
    assert passport["official_daily_max_c"] == 36.0
    assert passport["finalization_monotonic_preserved"] is True
    assert passport["latest_refresh_observation"]["reason"] == "row_missing"
    assert second["summary"]["finalized_preserved_across_refresh_failure"] == 1


def test_later_proven_source_revision_cannot_replace_market_contract_freeze() -> None:
    request = {
        "station": "EHAM",
        "market_date": "2026-08-03",
        "source_kind": "wu_daily_history",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
    }
    previous = closeouts.finalized_passport(
        request,
        collected_at="2026-08-04T01:00:00Z",
        value_c=31.0,
        source_url="https://example.test/wu/EHAM",
        source_observed_at="2026-08-04T00:05:00Z",
        source_payload_hash="a" * 64,
        detail={"temperatureMax": 31.0},
    )
    previous["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(previous)
    )
    revised = closeouts.finalized_passport(
        request,
        collected_at="2026-08-06T01:00:00Z",
        value_c=32.0,
        source_url="https://example.test/wu/EHAM",
        source_observed_at="2026-08-06T00:05:00Z",
        source_payload_hash="b" * 64,
        detail={"temperatureMax": 32.0},
    )

    merged = closeouts.preserve_finalized_evidence(
        revised, previous, collected_at="2026-08-06T01:00:00Z"
    )

    assert merged["official_daily_max_c"] == 31.0
    assert merged["market_contract_frozen_official_daily_max_c"] == 31.0
    assert closeouts.source_market_bucket(merged) == "31"
    assert merged["market_contract_revision_ignored"] is True
    observations = merged["official_source_revision_observations"]
    assert len(observations) == 1
    assert observations[0]["official_daily_max_c"] == 32.0
    assert observations[0]["decision_influence"] is False

    repeated = closeouts.preserve_finalized_evidence(
        revised, merged, collected_at="2026-08-06T02:00:00Z"
    )
    assert repeated["official_daily_max_c"] == 31.0
    assert len(repeated["official_source_revision_observations"]) == 1
    assert closeouts.canonical_hash(
        closeouts.passport_identity_material(repeated)
    ) == closeouts.canonical_hash(closeouts.passport_identity_material(merged))


def test_source_bucket_prefers_explicit_market_contract_freeze() -> None:
    passport = {
        "official_daily_max_c": 32.0,
        "official_daily_max_market_unit": 32.0,
        "market_contract_frozen_official_daily_max_c": 31.0,
        "market_contract_frozen_official_daily_max_market_unit": 31.0,
        "bucket_rule": "nearest_integer",
    }
    assert closeouts.source_market_bucket(passport) == "31"


def test_retained_proven_passport_is_migrated_without_changing_result(
    tmp_path: Path,
) -> None:
    legacy = closeouts.finalized_passport(
        {
            "station": "EHAM",
            "market_date": "2026-08-03",
            "source_kind": "wu_daily_history",
            "bucket_rule": "nearest_integer",
            "market_temperature_unit": "C",
        },
        collected_at="2026-08-04T01:00:00Z",
        value_c=31.0,
        source_url="https://example.test/wu/EHAM",
        source_observed_at="2026-08-04T00:05:00Z",
        source_payload_hash="a" * 64,
        detail={},
    )
    for field in list(legacy):
        if field.startswith("market_contract_"):
            legacy.pop(field)
    legacy["schema_version"] = "official_weather_closeout_passport_v4"
    legacy["passport_sha256"] = closeouts.canonical_hash(
        closeouts.passport_identity_material(legacy)
    )

    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"EHAM|2026-08-03": legacy}},
        collected_at="2026-08-06T08:00:00Z",
    )
    migrated = board["passports"]["EHAM|2026-08-03"]
    assert migrated["official_daily_max_c"] == 31.0
    assert migrated["schema_version"] == closeouts.PASSPORT_SCHEMA_VERSION
    assert migrated["market_contract_frozen_official_daily_max_c"] == 31.0
    assert migrated["market_contract_initial_publication_status"] == "NO_EVIDENCE"


def test_journal_recovery_enriches_same_value_without_false_revision(
    tmp_path: Path,
) -> None:
    request = {
        "station": "HKO",
        "market_date": "2026-08-03",
        "source_kind": "hko_daily_extract",
        "settlement_source": "hko_daily_extract_absolute_daily_max",
        "bucket_rule": "one_decimal_floor",
        "market_temperature_unit": "C",
    }
    early = closeouts.finalized_passport(
        request,
        collected_at="2026-08-04T01:00:00Z",
        value_c=28.4,
        source_url="https://example.test/hko",
        source_observed_at="2026-08-04T01:00:00Z",
        source_payload_hash="a" * 64,
        detail={},
    )
    for field in list(early):
        if field.startswith("market_contract_"):
            early.pop(field)
    early.pop("official_daily_max_market_unit")
    early.pop("official_daily_max_native")
    early.pop("official_source_unit")
    latest = closeouts.finalized_passport(
        {
            **request,
            "request_origins": ["control_manifest"],
            "control_case_ids": ["HONG_KONG_CONTROL"],
        },
        collected_at="2026-08-06T01:00:00Z",
        value_c=28.4,
        value_market_unit=28.4,
        source_unit="C",
        source_url="https://example.test/hko",
        source_observed_at="2026-08-06T01:00:00Z",
        source_payload_hash="b" * 64,
        detail={},
    )
    latest["market_settlement_reconciliation"] = {
        "status": "PROVEN",
        "reason": "official_weather_bucket_matches_market_payout",
        "official_source_bucket": "28",
        "official_market_bucket": "28",
        "decision_influence": False,
    }
    journal = tmp_path / "journal.jsonl"
    journal.write_text(json.dumps({
        "position_key": "HKO|2026-08-03",
        "recorded_at_utc": "2026-08-04T01:00:00Z",
        "passport": early,
    }) + "\n")

    recovered = closeouts.previous_board_with_journal_recovery(
        {"passports": {"HKO|2026-08-03": latest}}, journal
    )["passports"]["HKO|2026-08-03"]

    assert recovered["official_daily_max_c"] == 28.4
    assert recovered["official_daily_max_market_unit"] == 28.4
    assert recovered["market_contract_frozen_official_daily_max_market_unit"] == 28.4
    assert recovered["control_case_ids"] == ["HONG_KONG_CONTROL"]
    assert recovered["market_settlement_reconciliation"]["status"] == "PROVEN"
    assert "official_source_revision_observations" not in recovered

    incomplete_same_value = dict(early)
    incomplete_same_value["collected_at_utc"] = "2026-08-06T02:00:00Z"
    stable = closeouts.preserve_finalized_evidence(
        incomplete_same_value,
        recovered,
        collected_at="2026-08-06T02:00:00Z",
    )
    assert stable["official_daily_max_market_unit"] == 28.4
    assert "official_source_revision_observations" not in stable


def test_journal_recovery_keeps_proven_native_unit_repair_idempotent(
    tmp_path: Path,
) -> None:
    lossy = {
        "schema_version": "official_weather_closeout_passport_v4",
        "station": "KSFO",
        "market_date": "2026-07-30",
        "source_kind": "wu_daily_history",
        "market_temperature_unit": "F",
        "bucket_rule": "nearest_integer",
        "status": "PROVEN",
        "source_finalized": True,
        "official_daily_max_c": 22.0,
    }
    repaired = closeouts.finalized_passport(
        {
            "station": "KSFO",
            "market_date": "2026-07-30",
            "source_kind": "wu_daily_history",
            "market_temperature_unit": "F",
            "bucket_rule": "nearest_integer",
        },
        collected_at="2026-08-06T01:00:00Z",
        value_c=22.777778,
        value_market_unit=73.0,
        source_unit="F",
        source_url="https://example.test/wu/KSFO",
        source_observed_at="2026-08-06T01:00:00Z",
        source_payload_hash="b" * 64,
        detail={},
    )
    repaired["native_unit_repair_status"] = "PROVEN"
    journal = tmp_path / "journal.jsonl"
    journal.write_text("".join(json.dumps(row) + "\n" for row in ({
        "position_key": "KSFO|2026-07-30",
        "recorded_at_utc": "2026-08-05T01:00:00Z",
        "passport": lossy,
    }, {
        "position_key": "KSFO|2026-07-30",
        "recorded_at_utc": "2026-08-06T01:00:00Z",
        "passport": repaired,
    })))

    recovered = closeouts.previous_board_with_journal_recovery(
        {"passports": {}}, journal
    )["passports"]["KSFO|2026-07-30"]

    assert recovered["official_daily_max_market_unit"] == 73.0
    assert recovered["native_unit_repair_status"] == "PROVEN"
    assert closeouts.needs_native_unit_repair(recovered) is False


def test_different_station_date_cannot_inherit_previous_final() -> None:
    request = {
        "station": "EHAM",
        "market_date": "2026-08-04",
        "source_kind": "wu_daily_history",
    }
    current = closeouts.base_passport(
        request, collected_at="2026-08-05T01:00:00Z"
    )
    previous = {
        **closeouts.finalized_passport(
            {**request, "market_date": "2026-08-03"},
            collected_at="2026-08-04T01:00:00Z",
            value_c=31.0,
            source_url="https://example.test/wu/EHAM",
            source_observed_at="2026-08-04T01:00:00Z",
            source_payload_hash="a" * 64,
            detail={},
        ),
        "passport_sha256": "b" * 64,
    }
    merged = closeouts.preserve_finalized_evidence(
        current, previous, collected_at="2026-08-05T01:00:00Z"
    )
    assert merged["status"] == "NO_EVIDENCE"
    assert merged["official_daily_max_c"] is None


def test_noaa_wrh_max_is_retained_but_not_false_finalized() -> None:
    class Response:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self.body

    def opener(request, timeout):
        if "apiKey.js" in request.full_url:
            return Response(b"var mesoToken='public-token';")
        assert request.get_header("Referer") == "https://www.weather.gov/"
        assert request.get_header("Origin") == "https://www.weather.gov"
        return Response(
            json.dumps(
                {
                    "STATION": [
                        {
                            "STID": "LLBG",
                            "TIMEZONE": "Asia/Jerusalem",
                            "OBSERVATIONS": {
                                "date_time": [
                                    "2026-08-03T14:00:00+0300",
                                    "2026-08-03T15:00:00+0300",
                                ],
                                "air_temp_set_1": [33.0, 34.0],
                            },
                        }
                    ]
                }
            ).encode()
        )

    request = {
        "station": "LLBG",
        "market_date": "2026-08-03",
        "source_kind": "noaa_wrh_timeseries",
        "settlement_source": "NOAA WRH timeseries Temp / LLBG",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
    }
    passport = closeouts.collect_noaa(
        request, collected_at="2026-08-04T06:00:00Z", opener=opener
    )
    assert passport["official_daily_max_c"] == 34.0
    assert passport["status"] == "PARTIAL"
    assert passport["source_finalized"] is False
    assert passport["reason"] == "noaa_wrh_daily_max_preliminary_not_finalized"
    assert passport["source_detail"]["market_contract_freeze_trigger_observed"] is False


def test_noaa_target_day_finalizes_after_next_day_freeze_trigger() -> None:
    class Response:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self.body

    def opener(request, timeout):
        if request.full_url.endswith("apiKey.js"):
            return Response(b"var mesoToken='public-token';")
        return Response(
            json.dumps(
                {
                    "STATION": [
                        {
                            "STID": "LTFM",
                            "TIMEZONE": "Europe/Istanbul",
                            "OBSERVATIONS": {
                                "date_time": [
                                    "2026-08-03T14:00:00+0300",
                                    "2026-08-03T23:50:00+0300",
                                    "2026-08-04T00:20:00+0300",
                                ],
                                "air_temp_set_1": [27.0, 28.0, 22.0],
                            },
                        }
                    ]
                }
            ).encode()
        )

    request = {
        "station": "LTFM",
        "market_date": "2026-08-03",
        "source_kind": "noaa_wrh_timeseries",
        "settlement_source": "NOAA WRH timeseries Temp / LTFM",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
    }
    passport = closeouts.collect_noaa(
        request, collected_at="2026-08-03T21:00:00Z", opener=opener
    )
    assert passport["official_daily_max_c"] == 28.0
    assert passport["status"] == "PROVEN"
    assert passport["source_finalized"] is True
    assert passport["reason"] == "official_station_date_daily_max_finalized"
    assert passport["source_detail"]["market_contract_freeze_trigger_observed"] is True
    assert passport["source_detail"]["first_next_day_observation_local"] == (
        "2026-08-04T00:20:00+0300"
    )
    assert passport["source_detail"]["finalization_rule"] == (
        "polymarket_first_next_day_datapoint_freeze"
    )
    assert passport["source_detail"]["first_daily_max_local_time"] == "23:50"
    assert passport["source_detail"]["first_daily_max_observation_local"] == (
        "2026-08-03T23:50:00+0300"
    )
    assert passport["source_detail"]["first_daily_max_observation_utc"] == (
        "2026-08-03T20:50:00+00:00"
    )
    assert passport["source_detail"]["peak_timing_status"] == "PROVEN"
    assert passport["source_detail"]["peak_timing_station"] == "LTFM"


def test_hko_fetches_target_date_final_when_live_archive_has_no_final() -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {
                    "stn": {
                        "data": [
                            {
                                "month": 8,
                                "dayData": [[3, 25.1, 28.4], [4, 26.2, None]],
                            }
                        ]
                    }
                }
            ).encode()

    request = {
        "station": "HKO",
        "market_date": "2026-08-03",
        "source_kind": "hko_daily_extract",
        "settlement_source": "hko_daily_extract_absolute_daily_max",
        "bucket_rule": "one_decimal_floor",
        "market_temperature_unit": "C",
    }
    passport = closeouts.collect_hko(
        request,
        collected_at="2026-08-04T06:00:00Z",
        archive_rows=[],
        opener=lambda request, timeout: Response(),
    )
    assert passport["status"] == "PROVEN"
    assert passport["official_daily_max_c"] == 28.4
    assert passport["source_detail"]["date"] == "2026-08-03"


def test_hko_peak_time_uses_hko_regional_observation_not_vhhh() -> None:
    rows = [
        {
            "date": "2026-08-05",
            "station": "HKO",
            "actual_observation_station": "HKO",
            "hko_source_day_epoch_confirmed": True,
            "hko_running_daily_max_c": 32.8,
            "observed_at_local": "2026-08-05T14:50:00+08:00",
            "observed_at_utc": "2026-08-05T06:50:00+00:00",
        },
        {
            "date": "2026-08-05",
            "station": "HKO",
            "actual_observation_station": "HKO",
            "hko_source_day_epoch_confirmed": True,
            "hko_running_daily_max_c": 33.1,
            "observed_at_local": "2026-08-05T15:10:00+08:00",
            "observed_at_utc": "2026-08-05T07:10:00+00:00",
            "vhhh_running_daily_max_c": 31.3,
        },
    ]

    timing = closeouts.hko_official_peak_timing(
        rows, market_date="2026-08-05", official_final_c=33.1
    )

    assert timing["first_daily_max_local_time"] == "15:10"
    assert timing["peak_timing_station"] == "HKO"
    assert timing["nearby_aviation_reference_excluded"] == "VHHH"


def test_hko_peak_time_is_not_proven_when_regional_max_disagrees_with_final() -> None:
    timing = closeouts.hko_official_peak_timing(
        [{
            "date": "2026-08-05",
            "station": "HKO",
            "actual_observation_station": "HKO",
            "hko_source_day_epoch_confirmed": True,
            "hko_running_daily_max_c": 33.2,
            "observed_at_local": "2026-08-05T15:10:00+08:00",
            "observed_at_utc": "2026-08-05T07:10:00+00:00",
        }],
        market_date="2026-08-05",
        official_final_c=33.1,
    )

    assert timing == {}


def test_hko_archive_registers_missing_prior_days_for_peak_history() -> None:
    rows = [{
        "date": day,
        "station": "HKO",
        "actual_observation_station": "HKO",
        "hko_source_day_epoch_confirmed": True,
        "hko_running_daily_max_c": 30.0,
    } for day in ("2026-08-03", "2026-08-04", "2026-08-05")]
    previous = {
        "HKO|2026-08-03": {
            "source_detail": {"first_daily_max_local_time": "15:30"}
        }
    }

    requests = closeouts.hko_peak_history_requests(
        rows, previous, collected_at="2026-08-06T12:00:00Z"
    )

    assert [row["market_date"] for row in requests] == [
        "2026-08-05", "2026-08-04"
    ]
    assert all(row["request_origins"] == ["peak_timing_profile"] for row in requests)


def test_hko_missing_daily_extract_day_uses_official_monthly_report() -> None:
    daily = json.dumps({
        "stn": {"data": [{"month": 7, "dayData": [[30, 26.9, 28.8]]}]}
    }).encode()
    monthly = b"""
    <html><head><title>Extract July 2026</title></head><body>
    <table><tr><td>Station</td><td>Hong Kong Observatory</td></tr>
    <tr><td id="d31" headers="date">31</td>
    <td headers="pp d32">1009.5</td><td headers="tma d32">27.6</td>
    <td headers="tme d32">26.0</td><td headers="tmi d32">23.9</td>
    <td headers="dp d32">24.5</td><td headers="rh d32">92</td>
    <td headers="ca d32">93</td><td headers="rf d32">70.9</td></tr>
    </table></body></html>
    """
    requested: list[str] = []

    class Response:
        def __init__(self, payload: bytes):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self.payload

    def opener(request, timeout):
        url = request.full_url
        requested.append(url)
        return Response(monthly if "metob202607" in url else daily)

    request = {
        "station": "HKO",
        "market_date": "2026-07-31",
        "source_kind": "hko_daily_extract",
        "settlement_source": "hko_daily_extract_absolute_daily_max",
        "bucket_rule": "one_decimal_floor",
        "market_temperature_unit": "C",
    }
    passport = closeouts.collect_hko(
        request,
        collected_at="2026-08-06T12:00:00Z",
        archive_rows=[],
        opener=opener,
    )

    assert passport["status"] == "PROVEN"
    assert passport["official_daily_max_c"] == 27.6
    assert passport["bucket_rule"] == "one_decimal_floor"
    assert passport["source_detail"]["final_source_status"] == (
        "published_from_official_monthly_report_fallback"
    )
    assert passport["source_detail"]["daily_extract_missing_target_date"] is True
    assert passport["source_detail"]["final_source_contract_version"] == (
        "hko_final_sources_v2_monthly_fallback"
    )
    assert passport["source_detail"]["mean_cloud_amount_pct"] == 93.0
    assert passport["source_detail"]["total_rainfall_mm"] == 70.9
    assert any("dailyExtract_202607" in url for url in requested)
    assert any("metob202607" in url for url in requested)


def test_hko_monthly_report_wrong_period_stays_no_evidence() -> None:
    daily = json.dumps({
        "stn": {"data": [{"month": 7, "dayData": [[30, 26.9, 28.8]]}]}
    }).encode()
    wrong_month = b"""
    <html><head><title>Extract June 2026</title></head><body>
    <table><tr><td>Station</td><td>Hong Kong Observatory</td></tr>
    <tr><td id="d31" headers="date">31</td>
    <td headers="tma d32">35.9</td></tr></table></body></html>
    """

    class Response:
        def __init__(self, payload: bytes):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return self.payload

    def opener(request, timeout):
        return Response(wrong_month if "metob" in request.full_url else daily)

    passport = closeouts.collect_hko(
        {
            "station": "HKO",
            "market_date": "2026-07-31",
            "source_kind": "hko_daily_extract",
            "settlement_source": "hko_daily_extract_absolute_daily_max",
            "bucket_rule": "one_decimal_floor",
            "market_temperature_unit": "C",
        },
        collected_at="2026-08-06T12:00:00Z",
        archive_rows=[],
        opener=opener,
    )

    assert passport["status"] == "NO_EVIDENCE"
    assert passport["reason"] == "hko_final_not_published"


def test_unfinished_closeout_requests_retry_due_transient_final() -> None:
    requests = closeouts.unfinished_closeout_requests(
        {
            "UUWW|2026-08-05": {
                "station": "UUWW",
                "market_date": "2026-08-05",
                "status": "PARTIAL",
                "reason": "noaa_wrh_daily_max_preliminary_not_finalized",
                "source_finalized": False,
                "source_kind": "noaa_wrh_timeseries",
                "settlement_source": "NOAA WRH station time series",
                "bucket_rule": "whole_degree_celsius",
                "market_temperature_unit": "C",
                "station_timezone": "Europe/Moscow",
                "request_origins": ["paper_position"],
            }
        },
        collected_at="2026-08-06T01:00:00+00:00",
    )

    assert requests == [{
        "source_kind": "noaa_wrh_timeseries",
        "settlement_source": "NOAA WRH station time series",
        "bucket_rule": "whole_degree_celsius",
        "market_temperature_unit": "C",
        "station_timezone": "Europe/Moscow",
        "request_origins": ["paper_position", "retained_nonfinal_retry"],
        "control_case_ids": None,
        "observed_event_slugs": None,
        "station": "UUWW",
        "market_date": "2026-08-05",
        "retained_nonfinal_retry": True,
    }]


def test_unfinished_closeout_requests_skip_open_or_permanent_failure() -> None:
    requests = closeouts.unfinished_closeout_requests(
        {
            "UUWW|2026-08-06": {
                "station": "UUWW",
                "market_date": "2026-08-06",
                "status": "PARTIAL",
                "reason": "noaa_wrh_daily_max_preliminary_not_finalized",
                "source_finalized": False,
                "source_kind": "noaa_wrh_timeseries",
                "station_timezone": "Europe/Moscow",
            },
            "ZGSZ|2026-08-05": {
                "station": "ZGSZ",
                "market_date": "2026-08-05",
                "status": "BROKEN",
                "reason": "official_source_station_identity_conflict",
                "source_finalized": False,
                "source_kind": "wu_daily_history",
                "station_timezone": "Asia/Shanghai",
            },
        },
        collected_at="2026-08-06T01:00:00+00:00",
    )

    assert requests == []


def test_unfinished_closeout_requests_keep_retrying_after_transient_fetch_failure() -> None:
    requests = closeouts.unfinished_closeout_requests(
        {
            "LTFM|2026-08-05": {
                "station": "LTFM",
                "market_date": "2026-08-05",
                "status": "NO_EVIDENCE",
                "reason": "noaa_wrh_fetch_failed",
                "source_finalized": False,
                "source_kind": "noaa_wrh_timeseries",
                "station_timezone": "Europe/Istanbul",
            }
        },
        collected_at="2026-08-06T01:00:00+00:00",
    )

    assert len(requests) == 1
    assert requests[0]["station"] == "LTFM"
    assert requests[0]["retained_nonfinal_retry"] is True


def test_build_refreshes_unrequested_transient_noaa_passport(tmp_path: Path) -> None:
    previous = {
        "station": "UUWW",
        "market_date": "2026-08-05",
        "status": "PARTIAL",
        "reason": "noaa_wrh_daily_max_preliminary_not_finalized",
        "source_finalized": False,
        "source_kind": "noaa_wrh_timeseries",
        "settlement_source": "NOAA WRH station time series",
        "bucket_rule": "nearest_integer",
        "market_temperature_unit": "C",
        "station_timezone": "Europe/Moscow",
        "request_origins": ["paper_position"],
    }

    payload = {
        "STATION": [{
            "STID": "UUWW",
            "TIMEZONE": "Europe/Moscow",
            "OBSERVATIONS": {
                "date_time": [
                    "2026-08-05T15:00:00+0300",
                    "2026-08-05T23:50:00+0300",
                    "2026-08-06T00:20:00+0300",
                ],
                "air_temp_set_1": [27.0, 26.0, 21.0],
            },
        }],
    }

    calls = 0

    def noaa_opener(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            class TokenResponse(FakeWebResponse):
                def read(self):
                    return b"const mesoToken='testtoken123'"

            return TokenResponse({})
        return FakeWebResponse(payload)

    board = closeouts.build(
        {},
        executor_root=tmp_path,
        hko_archive=tmp_path / "missing",
        previous={"passports": {"UUWW|2026-08-05": previous}},
        collected_at="2026-08-06T01:00:00+00:00",
        noaa_opener=noaa_opener,
    )

    passport = board["passports"]["UUWW|2026-08-05"]
    assert passport["status"] == "PROVEN"
    assert passport["source_finalized"] is True
    assert passport["official_daily_max_c"] == 27.0
    assert "retained_nonfinal_retry" in passport["request_origins"]
    assert board["summary"]["requested"] == 1
    assert board["summary"]["retained_unrequested"] == 0
