from __future__ import annotations

import json
from pathlib import Path

from core.settlement_source_identity_v1 import (
    BACKEND_PROXY_UNPROVEN,
    OFFICIAL_SOURCE_CONTRADICTION,
    OPERATIONAL_SOURCE_ONLY,
    OPERATIONAL_SETTLEMENT_PARITY_UNPROVEN,
    RESOLUTION_URL_MISMATCH,
    build_event_settlement_contract,
    classify_source_readiness,
    finalized_value_precedence,
    validate_shenzhen_backend_proxy,
)
from work.build_settlement_source_identity_audit_v1 import build_audit
from scripts.polymarket_weather_topology_watchdog import read_station_assignments


NOW = "2026-08-22T12:00:00+00:00"


def event(station: str, url: str, name: str = "Station") -> dict:
    return {
        "id": f"event-{station}",
        "slug": f"event-{station.lower()}",
        "declared_station_code": station,
        "declared_station_name": name,
        "resolutionSource": url,
    }


def contract(station: str, payload: dict) -> dict:
    return build_event_settlement_contract(
        market_station=station,
        market_date="2026-08-22",
        event=payload,
        fetched_at_utc=NOW,
    )


def test_shenzhen_contract_keeps_zgsz_and_proxy_separate() -> None:
    row = contract("ZGSZ", event(
        "ZGSZ",
        "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
        "Shenzhen Bao'an International Airport Station",
    ))
    assert row["identity_status"] == "MATCH"
    assert row["settlement_station"] == "ZGSZ"
    assert row["declared_station_name"] == "Shenzhen Bao'an International Airport Station"
    assert row["backend_proxy_identity"] == "45035 / Lau Fau Shan"
    assert row["resolution_table_or_field"] == "Daily Observations"


def test_shenzhen_proxy_requires_page_parity_proof() -> None:
    row = contract("ZGSZ", event(
        "ZGSZ",
        "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
        "Shenzhen Bao'an International Airport Station",
    ))
    proof = validate_shenzhen_backend_proxy(
        row,
        page_observations=[{"timestamp": "10:00", "temperature": 32}],
        proxy_observations=[{"timestamp": "10:00", "temperature": 33}],
        receipt_fresh=True,
    )
    assert proof["status"] == BACKEND_PROXY_UNPROVEN
    assert proof["proof_hash"] is None
    assert proof["settlement_station"] == "ZGSZ"


def test_operational_metar_does_not_replace_finalized_wu() -> None:
    selected = finalized_value_precedence(finalized_value=32, operational_running_max=33)
    assert selected["selected_value"] == 32
    assert selected["operational_running_max"] == 33
    assert selected["selected_source"] == "finalized_official_history"


def test_matching_proxy_preserves_both_names_and_proof_hash() -> None:
    row = contract("ZGSZ", event(
        "ZGSZ",
        "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
        "Shenzhen Bao'an International Airport Station",
    ))
    observations = [
        {"timestamp": "09:00", "temperature": 31},
        {"timestamp": "10:00", "temperature": 32},
    ]
    proof = validate_shenzhen_backend_proxy(
        row,
        page_observations=observations,
        proxy_observations=observations,
        receipt_fresh=True,
    )
    assert proof["status"] == "BACKEND_PROXY_PARITY_PROVEN"
    assert proof["proof_hash"]
    assert proof["settlement_station"] == "ZGSZ"
    assert proof["backend_proxy_identity"] == "45035 / Lau Fau Shan"


def test_hong_rejected_hko_accepted_and_vhhh_not_settlement() -> None:
    hko = contract("HKO", event(
        "HKO", "https://www.weather.gov.hk/en/cis/climat.htm", "Hong Kong Observatory"
    ))
    hong = contract("HKO", event(
        "HONG", "https://www.weather.gov.hk/en/cis/climat.htm", "Hong Kong Observatory"
    ))
    vhhh = contract("HKO", event(
        "VHHH", "https://www.weather.gov.hk/en/cis/climat.htm", "Hong Kong International Airport"
    ))
    assert hko["identity_status"] == "MATCH"
    assert hko["settlement_station"] == "HKO"
    assert hong["settlement_identity_ready"] is False
    assert vhhh["settlement_identity_ready"] is False


def test_fact_zsqd_live_weather_does_not_make_decision_ready() -> None:
    for station in ("FACT", "ZSQD"):
        row = contract(station, {})
        readiness = classify_source_readiness(row, operational_live_status="ok")
        assert readiness["operational_ready"] is True
        assert readiness["settlement_identity_ready"] is False
        assert readiness["decision_ready"] is False
        assert readiness["source_readiness"] == "not_ready"
        assert OPERATIONAL_SOURCE_ONLY in readiness["reasons"]


def test_fact_and_zsqd_exact_event_rules_prove_station_names() -> None:
    cases = {
        "FACT": (
            "https://www.wunderground.com/history/daily/za/matroosfontein/FACT",
            "Cape Town International Airport Station",
        ),
        "ZSQD": (
            "https://www.wunderground.com/history/daily/cn/qingdao/ZSQD",
            "Qingdao Jiaodong International Airport Station",
        ),
    }
    for station, (url, name) in cases.items():
        row = contract(station, {
            "id": f"event-{station}",
            "slug": f"event-{station.lower()}",
            "description": (
                "This market will resolve to the temperature range that contains the highest "
                f"temperature recorded at the {name} in degrees Celsius on 22 Aug '26."
            ),
            "resolutionSource": url,
            "resolution_table_or_field": "Daily Observations",
        })
        assert row["declared_station_code"] == station
        assert row["declared_station_name"] == name
        assert row["settlement_identity_ready"] is True
        assert row["identity_status"] == "MATCH"


def test_noaa_query_station_identity_is_normalized_to_uppercase() -> None:
    row = contract("OEJN", {
        "id": "jeddah-2026-08-25",
        "slug": "highest-temperature-in-jeddah-on-august-25-2026",
        "description": (
            "This market resolves to the highest temperature recorded by NOAA "
            "at the King Abdulaziz International Airport in degrees Celsius."
        ),
        "resolutionSource": (
            "https://www.weather.gov/wrh/timeseries?site=oejn"
        ),
    })

    assert row["resolution_url_station_code"] == "OEJN"
    assert row["declared_station_code"] == "OEJN"
    assert row["settlement_station"] == "OEJN"
    assert row["settlement_identity_ready"] is True
    assert row["identity_status"] == "MATCH"


def test_noaa_event_is_not_rejected_by_old_wu_url_guard() -> None:
    row = contract("CYYZ", {
        "id": "toronto-2026-08-25",
        "slug": "highest-temperature-in-toronto-on-august-25-2026",
        "description": (
            "This market resolves to the highest temperature recorded by NOAA at the "
            "Toronto Pearson International Airport Station in degrees Celsius."
        ),
        "resolutionSource": "https://www.weather.gov/wrh/timeseries?site=CYYZ",
    })
    assert row["identity_status"] == "MATCH"
    assert row["settlement_identity_ready"] is True
    assert RESOLUTION_URL_MISMATCH not in row["identity_reasons"]


def test_paris_event_routes_lfpb_and_lfpg_without_cross_use() -> None:
    lfpg = contract("LFPB", event(
        "LFPG", "https://www.wunderground.com/history/daily/fr/roissy-en-france/LFPG", "Paris Charles de Gaulle"
    ))
    lfpb = contract("LFPB", event(
        "LFPB", "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB", "Paris Le Bourget"
    ))
    assert lfpg["settlement_station"] == "LFPG"
    assert lfpb["settlement_station"] == "LFPB"
    assert lfpg["contract_hash"] != lfpb["contract_hash"]


def test_paris_current_exact_event_proves_lfpb_without_cross_use() -> None:
    row = contract("LFPB", {
        "id": "paris-2026-08-22",
        "slug": "highest-temperature-in-paris-on-august-22-2026",
        "description": (
            "This market will resolve to the temperature range that contains the highest "
            "temperature recorded at the Paris-Le Bourget Airport Station in degrees "
            "Celsius on 22 Aug '26."
        ),
        "resolutionSource": (
            "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB"
        ),
        "resolution_table_or_field": "Daily Observations",
    })
    assert row["declared_station_code"] == "LFPB"
    assert row["declared_station_name"] == "Paris-Le Bourget Airport Station"
    assert row["settlement_station"] == "LFPB"
    assert row["settlement_identity_ready"] is True
    assert row["identity_status"] == "MATCH"


def test_karachi_masroor_opkc_conflict_fails_closed() -> None:
    row = contract("OPKC", {
        "id": "karachi",
        "slug": "karachi",
        "declared_station_name": "Masroor Airbase",
        "description": "Maximum temperature at Masroor Airbase",
        "resolutionSource": "https://www.wunderground.com/history/daily/pk/karachi/OPKC",
    })
    assert row["identity_status"] == "MISMATCH"
    assert OFFICIAL_SOURCE_CONTRADICTION in row["identity_reasons"]
    assert row["settlement_identity_ready"] is False
    assert row["declared_station_code"] == "OPMR"
    assert row["declared_station_name"] == "Masroor Airbase"
    assert row["resolution_url_station_code"] == "OPKC"
    assert row["settlement_station"] == "OPMR"
    assert row["upstream_contract_clarification_required"] is True
    assert row["automatic_outcome_attribution_allowed"] is False
    assert row["causal_training_eligible"] is False
    assert row["contract_conflicts"] == [{
        "reason": OFFICIAL_SOURCE_CONTRADICTION,
        "conflict_type": "RULES_STATION_VS_RESOLUTION_URL_STATION",
        "rules_station_code": "OPMR",
        "rules_station_name": "Masroor Airbase",
        "resolution_url_station_code": "OPKC",
        "resolution_url_station_name": "Jinnah International Airport",
        "same_physical_station": False,
        "upstream_clarification_required": True,
        "automatic_resolution_forbidden": True,
        "nearest_station_fallback_forbidden": True,
    }]


def test_karachi_conflict_cannot_be_hidden_by_operational_weather() -> None:
    row = contract("OPKC", {
        "id": "karachi",
        "slug": "karachi",
        "declared_station_name": "Masroor Airbase",
        "description": "Maximum temperature at Masroor Airbase",
        "resolutionSource": "https://www.wunderground.com/history/daily/pk/karachi/OPKC",
    })
    readiness = classify_source_readiness(row, operational_live_status="ok")
    assert readiness["operational_ready"] is True
    assert readiness["settlement_identity_ready"] is False
    assert readiness["decision_ready"] is False
    assert readiness["settlement_status"] == OFFICIAL_SOURCE_CONTRADICTION
    assert OPERATIONAL_SOURCE_ONLY in readiness["reasons"]


def test_karachi_rule_name_cannot_be_relabelled_by_opkc_url() -> None:
    row = contract("OPKC", {
        "id": "karachi-no-explicit-name",
        "slug": "highest-temperature-in-karachi-on-august-22-2026",
        "description": (
            "This market will resolve to the temperature range that contains the highest "
            "temperature recorded at the Masroor Airbase Station in degrees Celsius."
        ),
        "resolutionSource": "https://www.wunderground.com/history/daily/pk/karachi/OPKC",
    })
    assert row["declared_station_code"] == "OPMR"
    assert row["resolution_url_station_code"] == "OPKC"
    assert row["identity_status"] == "MISMATCH"
    assert row["settlement_identity_ready"] is False
    assert OFFICIAL_SOURCE_CONTRADICTION in row["identity_reasons"]


def test_karachi_conflict_repeats_fail_closed_across_event_dates() -> None:
    for day in ("21", "22", "23"):
        row = build_event_settlement_contract(
            market_station="OPKC",
            market_date=f"2026-08-{day}",
            event={
                "id": f"karachi-{day}",
                "slug": f"highest-temperature-in-karachi-on-august-{day}-2026",
                "description": (
                    "This market will resolve to the temperature range that contains the highest "
                    f"temperature recorded at the Masroor Airbase Station in degrees Celsius on {day} Aug '26."
                ),
                "resolutionSource": "https://www.wunderground.com/history/daily/pk/karachi/OPKC",
            },
            fetched_at_utc=NOW,
        )
        assert row["declared_station_code"] == "OPMR"
        assert row["resolution_url_station_code"] == "OPKC"
        assert row["identity_status"] == "MISMATCH"
        assert row["automatic_outcome_attribution_allowed"] is False


def test_path_drift_is_not_accepted_for_same_icao() -> None:
    wrong = contract("CYYZ", event(
        "CYYZ", "https://www.wunderground.com/history/daily/ca/toronto/CYYZ", "Toronto Pearson"
    ))
    right = contract("CYYZ", event(
        "CYYZ", "https://www.wunderground.com/history/daily/ca/mississauga/CYYZ", "Toronto Pearson"
    ))
    assert wrong["identity_status"] == "MISMATCH"
    assert RESOLUTION_URL_MISMATCH in wrong["identity_reasons"]
    assert right["identity_status"] == "MATCH"


def test_finalization_readiness_is_separate_from_identity() -> None:
    row = contract("ZGSZ", event(
        "ZGSZ",
        "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
        "Shenzhen Bao'an International Airport Station",
    ))
    open_day = classify_source_readiness(row, operational_live_status="ok")
    final = classify_source_readiness(row, operational_live_status="ok", finalized_settlement_value=32)
    assert open_day["decision_ready"] is True
    assert open_day["settlement_finalization_ready"] is False
    assert final["settlement_finalization_ready"] is True


def test_all_47_fixture_markets_remain_visible() -> None:
    root = Path(__file__).resolve().parents[1]
    fixture = json.loads(
        (root / "config/settlement_source_identity_47_markets_v1.json").read_text(encoding="utf-8")
    )
    payload = build_audit(fixture, generated_at_utc=NOW)
    assert payload["summary"]["markets"] == 47
    assert len(payload["rows"]) == 47
    assert len({row["market_station"] for row in payload["rows"]}) == 47
    assert {row["identity_status"] for row in payload["rows"]} <= {"MATCH", "MISMATCH", "UNPROVEN"}
    by_station = {row["market_station"]: row for row in payload["rows"]}
    assert by_station["FACT"]["identity_status"] == "MATCH"
    assert by_station["LFPB"]["identity_status"] == "MATCH"
    assert by_station["ZSQD"]["identity_status"] == "MATCH"
    assert by_station["OPKC"]["identity_status"] == "MISMATCH"


def test_official_event_rows_promote_only_exact_self_consistent_contracts() -> None:
    fixture = {
        "markets": [f"K{i:03d}" for i in range(47)],
        "known_contracts": {},
        "forced_unproven": ["K001"],
        "forced_mismatch": [],
    }
    rows = [
        {
            "icao": "K000",
            "event_found": True,
            "source_match_status": "match",
            "timezone_status": "match",
            "issues": [],
            "local_date": "2026-08-22",
            "event_slug": "exact-k000",
            "rule_excerpt": (
                "This market resolves to the highest temperature recorded at the Exact Airport "
                "Station in degrees Celsius on 22 Aug '26."
            ),
            "resolution_source_url": "https://www.wunderground.com/history/daily/us/test/K000",
            "resolution_table_or_field": "Daily Observations",
            "contract_fetched_at_utc": NOW,
        },
        {
            "icao": "K001",
            "event_found": True,
            "source_match_status": "match",
            "timezone_status": "match",
            "issues": [],
            "local_date": "2026-08-22",
            "event_slug": "gated-k001",
            "rule_excerpt": (
                "This market resolves to the highest temperature recorded at the Gated Airport "
                "Station in degrees Celsius on 22 Aug '26."
            ),
            "resolution_source_url": "https://www.wunderground.com/history/daily/us/test/K001",
            "contract_fetched_at_utc": NOW,
        },
        {
            "icao": "K002",
            "event_found": True,
            "source_match_status": "mismatch",
            "timezone_status": "match",
            "issues": ["source_family_mismatch"],
            "local_date": "2026-08-22",
            "event_slug": "bad-k002",
            "rule_excerpt": "recorded at the Wrong Airport Station",
            "resolution_source_url": "https://www.wunderground.com/history/daily/us/test/K002",
            "contract_fetched_at_utc": NOW,
        },
    ]
    payload = build_audit(fixture, generated_at_utc=NOW, official_rows=rows)
    by_station = {row["market_station"]: row for row in payload["rows"]}
    assert by_station["K000"]["identity_status"] == "MATCH"
    assert by_station["K000"]["event_slug"] == "exact-k000"
    assert by_station["K001"]["identity_status"] == "MATCH"
    assert by_station["K001"]["operational_settlement_parity_status"] == "UNPROVEN"
    assert by_station["K001"]["operational_parity_blocks_decision"] is True
    assert by_station["K002"]["identity_status"] == "UNPROVEN"
    assert payload["official_event_rows_used"] == 2


def test_noaa_url_is_extracted_from_exact_rule_text_with_station_query() -> None:
    row = contract("UUWW", {
        "id": "moscow-2026-08-22",
        "slug": "highest-temperature-in-moscow-on-august-22-2026",
        "description": (
            "This market will resolve to the highest temperature recorded by NOAA at the "
            "Vnukovo International Airport Station in degrees Celsius on 22 Aug '26. "
            "The Temp table is available here: "
            "https://www.weather.gov/wrh/timeseries?site=UUWW"
        ),
    })
    assert row["identity_status"] == "MATCH"
    assert row["declared_station_code"] == "UUWW"
    assert row["declared_station_name"] == "Vnukovo International Airport Station"
    assert row["resolution_source_url"].endswith("?site=UUWW")
    assert row["settlement_source"] == "NOAA / NWS WRH Time Series"
    assert row["resolution_table_or_field"] == "Temp"


def test_exact_warsaw_identity_is_match_while_operational_parity_blocks_decision() -> None:
    row = contract("EPWA", {
        "id": "warsaw-2026-08-22",
        "slug": "highest-temperature-in-warsaw-on-august-22-2026",
        "description": (
            "This market resolves to the highest temperature recorded at the Warsaw Chopin "
            "Airport Station in degrees Celsius on 22 Aug '26."
        ),
        "resolutionSource": "https://www.wunderground.com/history/daily/pl/warsaw/EPWA",
    })
    readiness = classify_source_readiness(row, operational_live_status="ok")
    assert row["identity_status"] == "MATCH"
    assert row["settlement_identity_ready"] is True
    assert row["operational_settlement_parity_status"] == "UNPROVEN"
    assert readiness["settlement_identity_ready"] is True
    assert readiness["decision_ready"] is False
    assert OPERATIONAL_SETTLEMENT_PARITY_UNPROVEN in readiness["reasons"]


def test_duplicate_official_station_date_rows_are_not_first_or_last_wins() -> None:
    fixture = {
        "markets": [f"D{i:03d}" for i in range(47)],
        "known_contracts": {},
        "forced_unproven": [],
        "forced_mismatch": [],
    }
    base = {
        "icao": "D000",
        "event_found": True,
        "source_match_status": "match",
        "timezone_status": "match",
        "issues": [],
        "local_date": "2026-08-22",
        "rule_excerpt": (
            "This market resolves to the highest temperature recorded at the Duplicate Airport "
            "Station in degrees Celsius on 22 Aug '26."
        ),
        "resolution_source_url": "https://www.wunderground.com/history/daily/us/test/D000",
        "contract_fetched_at_utc": NOW,
    }
    rows = [
        {**base, "event_slug": "duplicate-one"},
        {**base, "event_slug": "duplicate-two"},
        {**base, "event_slug": "duplicate-three"},
    ]
    payload = build_audit(fixture, generated_at_utc=NOW, official_rows=rows)
    row = next(item for item in payload["rows"] if item["market_station"] == "D000")
    assert row["identity_status"] == "UNPROVEN"
    assert payload["official_event_rows_used"] == 0


def test_incomplete_official_row_does_not_mask_proven_fixture_contract() -> None:
    fixture = {
        "markets": ["HKO", *[f"H{i:03d}" for i in range(46)]],
        "known_contracts": {
            "HKO": {
                "declared_station_code": "HKO",
                "declared_station_name": "Hong Kong Observatory",
                "resolutionSource": "https://www.weather.gov.hk/en/cis/climat.htm",
            }
        },
        "forced_unproven": [],
        "forced_mismatch": [],
    }
    official = [{
        "icao": "HKO",
        "event_found": True,
        "source_match_status": "match",
        "timezone_status": "match",
        "issues": [],
        "local_date": "2026-08-22",
        "event_slug": "hong-kong-incomplete",
        "rule_excerpt": "Recorded by the Hong Kong Observatory.",
        "resolution_source_url": "",
        "contract_fetched_at_utc": NOW,
    }]
    payload = build_audit(fixture, generated_at_utc=NOW, official_rows=official)
    row = next(item for item in payload["rows"] if item["market_station"] == "HKO")
    assert row["identity_status"] == "MATCH"
    assert row["event_slug"] == "fixture-hko"
    assert payload["official_event_rows_used"] == 0


def test_saved_declared_identity_is_forwarded_without_reparsing_truncated_excerpt() -> None:
    fixture = {
        "markets": ["MPMG", *[f"P{i:03d}" for i in range(46)]],
        "known_contracts": {},
        "forced_unproven": [],
        "forced_mismatch": [],
    }
    official = [{
        "icao": "MPMG",
        "event_found": True,
        "source_match_status": "match",
        "timezone_status": "match",
        "issues": [],
        "local_date": "2026-08-22",
        "event_slug": "panama-exact",
        "declared_station_code": "MPMG",
        "declared_station_name": "Marcos A. Gelabert Intl Airport Station",
        "rule_excerpt": "recorded at the Marcos A.",
        "resolution_source_url": "https://www.wunderground.com/history/daily/pa/panama-city/MPMG",
        "resolution_table_or_field": "Daily Observations",
        "contract_fetched_at_utc": NOW,
    }]
    payload = build_audit(fixture, generated_at_utc=NOW, official_rows=official)
    row = next(item for item in payload["rows"] if item["market_station"] == "MPMG")
    assert row["identity_status"] == "MATCH"
    assert row["declared_station_name"] == "Marcos A. Gelabert Intl Airport Station"


def test_frozen_47_scope_plus_named_exclusions_covers_current_topology() -> None:
    root = Path(__file__).resolve().parents[1]
    fixture = json.loads(
        (root / "config/settlement_source_identity_47_markets_v1.json").read_text(encoding="utf-8")
    )
    frozen = set(fixture["markets"])
    stations = read_station_assignments().get("STATIONS") or {}
    current = {
        str(icao).upper()
        for icao, cfg in stations.items()
        if isinstance(cfg, dict) and cfg.get("polymarket_city")
    }
    # Source-only onboarding is intentionally outside the frozen 47-market
    # trading/UI roster until its observation and model evidence is proven.
    assert current == frozen | {"KAUS", "KDAL", "ZSJN", "ZHCC"}
