import json
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest

from work import capture_wu_intraday_station_observations as MODULE


UTC = timezone.utc


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class RecordingOpener:
    def __init__(self, *payloads):
        self.payloads = list(payloads)
        self.urls = []

    def __call__(self, url, *, timeout):
        self.urls.append((url, timeout))
        payload = self.payloads.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return FakeResponse(payload)


def epoch(value: str) -> int:
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def observation(
    *,
    observed_at: str,
    temp: float,
    observation_id: str = "EHAM",
    key: str | None = None,
    name: str = "Amsterdam",
):
    return {
        "valid_time_gmt": epoch(observed_at),
        "temp": temp,
        "obs_id": observation_id,
        "key": key if key is not None else observation_id,
        "obs_name": name,
    }


def payload(*rows):
    return {"observations": list(rows)}


def write_targets(path: Path, *rows):
    path.write_text(json.dumps({"targets": list(rows)}), encoding="utf-8")


def target(station="EHAM", date="2026-08-09", market_unit="C"):
    return {
        "station": station,
        "date": date,
        "market_unit": market_unit,
        "event_slug": f"{station.lower()}-{date}",
    }


def paths(tmp_path):
    return {
        "active_targets": tmp_path / "targets.json",
        "state_path": tmp_path / "state.json",
        "output_path": tmp_path / "latest.json",
        "journal_path": tmp_path / "journal.jsonl",
    }


def run(
    tmp_path, opener, *, reference="2026-08-09T10:00:00Z", limit=8,
    receipt_clock=None, priority_events=None,
):
    return MODULE.run_cycle(
        **paths(tmp_path),
        limit=limit,
        timeout=20,
        max_observation_age_seconds=5400,
        priority_events=priority_events,
        reference=datetime.fromisoformat(reference.replace("Z", "+00:00")),
        receipt_clock=receipt_clock,
        opener=opener,
        api_key="secret-value-never-persisted",
    )


def test_request_ceiling_accepts_twelve_but_never_more(tmp_path):
    locations = paths(tmp_path)
    stations = [
        station for station, meta in MODULE.WU_META.items()
        if station != "HKO" and meta.get("units") != "e"
    ][:13]
    rows = [target(station, date="2026-08-09") for station in stations]
    write_targets(locations["active_targets"], *rows)
    opener = RecordingOpener(*[
        payload(observation(
            observed_at="2026-08-09T09:30:00Z",
            temp=20,
            observation_id=MODULE.expected_identity(row["station"])[0],
            name=MODULE.expected_identity(row["station"])[1] or row["station"],
        ))
        for row in rows[:12]
    ])

    result = run(tmp_path, opener, limit=99)

    assert result["request_limit"] == 12
    assert result["requests_made"] == 12


def test_collects_exact_c_station_observations_and_appends_normalized_rows(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(
        observation(observed_at="2026-08-09T08:00:00Z", temp=18),
        observation(observed_at="2026-08-09T09:30:00Z", temp=20),
    )
    opener = RecordingOpener(source)

    result = run(tmp_path, opener)
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "PROVEN"
    assert row["native_unit"] == "C"
    assert row["query_role"] == "settlement"
    assert row["observation_ids"] == ["EHAM"]
    assert row["observation_names"] == ["Amsterdam"]
    assert row["station_day_max_native"] == 20
    assert row["station_day_max_observed_at_utc"] == "2026-08-09T09:30:00+00:00"
    assert row["station_day_max_first_seen_at_utc"] == "2026-08-09T10:00:00+00:00"
    assert row["station_day_max_source_payload_sha256"] == row["source_payload_sha256"]
    assert row["provisional_not_final"] is True
    assert row["decision_influence"] is False
    assert result["requests_made"] == 1
    assert result["safety"] == {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }
    journal = [json.loads(line) for line in locations["journal_path"].read_text().splitlines()]
    assert len(journal) == 2
    assert all(item["station"] == "EHAM" for item in journal)
    assert "secret-value-never-persisted" not in locations["state_path"].read_text()
    assert "secret-value-never-persisted" not in locations["journal_path"].read_text()


def test_registry_native_fahrenheit_unit_controls_request_and_output(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target("KSFO", market_unit="F"))
    opener = RecordingOpener(payload(observation(
        observed_at="2026-08-09T17:00:00Z",
        temp=66,
        observation_id="KSFO",
        name="San Francisco",
    )))

    result = run(tmp_path, opener, reference="2026-08-09T18:00:00Z")
    row = result["station_days"]["KSFO|2026-08-09"]

    assert row["status"] == "PROVEN"
    assert row["native_unit"] == "F"
    assert row["station_day_max_native"] == 66
    assert "units=e" in opener.urls[0][0]


def test_target_market_unit_mismatch_fails_closed_without_request(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target("KSFO", market_unit="C"))
    opener = RecordingOpener()

    result = run(tmp_path, opener, reference="2026-08-09T18:00:00Z")
    row = result["station_days"]["KSFO|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert row["reason"] == "target_market_unit_mismatch_registry"
    assert result["requests_made"] == 0
    assert opener.urls == []


@pytest.mark.parametrize(
    ("rows", "expected_status"),
    [
        ([observation(
            observed_at="2026-08-09T08:00:00Z", temp=34,
            observation_id="45035", name="Lau Fau Shan",
        )], "PROVEN"),
        ([observation(
            observed_at="2026-08-09T08:00:00Z", temp=36,
            observation_id="ZGSZ", name="Shenzhen/Bao'An",
        )], "NO_EVIDENCE"),
        ([
            observation(
                observed_at="2026-08-09T08:00:00Z", temp=34,
                observation_id="45035", name="Lau Fau Shan",
            ),
            observation(
                observed_at="2026-08-09T08:30:00Z", temp=36,
                observation_id="ZGSZ", name="Shenzhen/Bao'An",
            ),
        ], "NO_EVIDENCE"),
    ],
)
def test_zgsz_requires_every_row_to_match_lau_fau_shan(rows, expected_status, tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target("ZGSZ"))

    result = run(tmp_path, RecordingOpener(payload(*rows)))
    row = result["station_days"]["ZGSZ|2026-08-09"]

    assert row["status"] == expected_status
    if expected_status == "PROVEN":
        assert row["observation_ids"] == ["45035"]
        assert row["observation_names"] == ["Lau Fau Shan"]
    else:
        assert row["settlement_source_identity_status"] == "NO_EVIDENCE"
        retained = [
            json.loads(line)
            for line in locations["journal_path"].read_text().splitlines()
        ]
        assert retained
        assert all(item["capture_validation_status"] == "NO_EVIDENCE" for item in retained)
        assert all(item["decision_influence"] is False for item in retained)


def test_shenzhen_valid_35c_rows_survive_missing_temperature_sibling(tmp_path):
    locations = paths(tmp_path)
    write_targets(
        locations["active_targets"],
        target("ZGSZ", date="2026-08-19"),
    )
    missing_temperature = observation(
        observed_at="2026-08-19T06:00:00Z",
        temp=34,
        observation_id="45035",
        name="Lau Fau Shan",
    )
    missing_temperature["temp"] = None
    source = payload(
        observation(
            observed_at="2026-08-19T05:00:00Z",
            temp=35,
            observation_id="45035",
            name="Lau Fau Shan",
        ),
        missing_temperature,
        observation(
            observed_at="2026-08-19T07:00:00Z",
            temp=35,
            observation_id="45035",
            name="Lau Fau Shan",
        ),
    )

    result = run(
        tmp_path,
        RecordingOpener(source),
        reference="2026-08-19T07:55:10Z",
    )
    row = result["station_days"]["ZGSZ|2026-08-19"]

    assert row["status"] == "PROVEN"
    assert row["payload_quality_status"] == "PROVEN_WITH_ROW_QUARANTINE"
    assert row["reason"] == (
        "exact_settlement_station_observations_collected_with_row_quarantine"
    )
    assert row["rejection_reasons"] == []
    assert row["row_rejection_reasons"] == ["observation_temperature_missing"]
    assert row["quarantined_row_count"] == 1
    assert row["valid_row_count"] == 2
    assert row["station_day_max_native"] == 35
    assert row["station_day_max_observed_at_utc"] == "2026-08-19T05:00:00+00:00"
    assert row["station_day_max_first_seen_at_utc"] == "2026-08-19T07:55:10+00:00"
    assert row["settlement_source_identity_status"] == "PROVEN"
    retained = [
        json.loads(line)
        for line in locations["journal_path"].read_text().splitlines()
    ]
    assert len(retained) == 2
    assert all(item["capture_validation_status"] == "PROVEN" for item in retained)
    assert all(item["capture_rejection_reasons"] == [] for item in retained)
    assert all(
        item["capture_payload_quality_status"] == "PROVEN_WITH_ROW_QUARANTINE"
        for item in retained
    )
    assert all(
        item["capture_row_quarantine_reasons"]
        == ["observation_temperature_missing"]
        for item in retained
    )


def test_missing_or_inconsistent_observation_name_fails_identity(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    rows = [
        observation(observed_at="2026-08-09T08:00:00Z", temp=18, name=""),
        observation(observed_at="2026-08-09T09:00:00Z", temp=19, name="Amsterdam"),
    ]

    result = run(tmp_path, RecordingOpener(payload(*rows)))
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert "observation_name_missing" in row["rejection_reasons"]
    assert row["settlement_source_identity_status"] == "NO_EVIDENCE"


def test_wrong_local_day_rows_do_not_seed_high_water(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(observation(observed_at="2026-08-08T09:00:00Z", temp=40))

    result = run(tmp_path, RecordingOpener(source))
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert row["station_day_max_native"] is None
    assert row["station_day_max_first_seen_at_utc"] is None
    assert not locations["journal_path"].exists()


def test_lower_later_payload_retains_causal_high_water_but_blocks_new_money(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    first = payload(
        observation(observed_at="2026-08-09T08:00:00Z", temp=20),
        observation(observed_at="2026-08-09T08:30:00Z", temp=19),
    )
    second = payload(observation(observed_at="2026-08-09T09:30:00Z", temp=19))

    first_result = run(tmp_path, RecordingOpener(first), reference="2026-08-09T09:00:00Z")
    first_row = first_result["station_days"]["EHAM|2026-08-09"]
    first_hash = first_row["station_day_max_source_payload_sha256"]
    first_journal = locations["journal_path"].read_bytes()
    second_result = run(tmp_path, RecordingOpener(second), reference="2026-08-09T10:00:00Z")
    row = second_result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert row["reason"] == "source_max_regression_retained"
    assert row["station_day_max_native"] == 20
    assert row["raw_station_day_max_native"] == 19
    assert row["station_day_max_observed_at_utc"] == "2026-08-09T08:00:00+00:00"
    assert row["station_day_max_first_seen_at_utc"] == "2026-08-09T09:00:00+00:00"
    assert row["station_day_max_source_payload_sha256"] == first_hash
    assert row["new_money_authorized"] is False
    assert locations["journal_path"].read_bytes().startswith(first_journal)


def test_same_cumulative_payload_is_journaled_once_across_restart(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(observation(observed_at="2026-08-09T09:00:00Z", temp=19))

    run(tmp_path, RecordingOpener(source), reference="2026-08-09T10:00:00Z")
    before = locations["journal_path"].read_bytes()
    result = run(tmp_path, RecordingOpener(source), reference="2026-08-09T10:05:00Z")

    assert locations["journal_path"].read_bytes() == before
    assert result["station_days"]["EHAM|2026-08-09"]["new_observations_this_fetch"] == 0


def test_restart_quarantines_high_water_whose_observation_is_from_wrong_local_day(
    tmp_path,
):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    previous = {
        "station": "EHAM",
        "local_date": "2026-08-09",
        "native_unit": "C",
        "query_role": "settlement",
        "expected_observation_id": "EHAM",
        "expected_observation_name": None,
        "observation_ids": ["EHAM"],
        "observation_names": ["Amsterdam"],
        "settlement_source_identity_status": "PROVEN",
        "settlement_query_matches_registry": True,
        "station_day_max_native": 40,
        "station_day_max_observed_at_utc": "2026-08-08T09:00:00+00:00",
        "station_day_max_first_seen_at_utc": "2026-08-09T09:00:00+00:00",
        "station_day_max_source_payload_sha256": "a" * 64,
        "provisional_not_final": True,
        "decision_influence": False,
    }
    locations["state_path"].write_text(json.dumps({
        "rotation_cursor": 0,
        "station_days": {"EHAM|2026-08-09": previous},
    }), encoding="utf-8")

    result = run(
        tmp_path,
        RecordingOpener(payload(observation(
            observed_at="2026-08-09T09:30:00Z", temp=20,
        ))),
        reference="2026-08-09T10:00:00Z",
    )
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "PROVEN"
    assert row["station_day_max_native"] == 20
    assert row["station_day_max_observed_at_utc"] == "2026-08-09T09:30:00+00:00"
    assert row["prior_high_water_quarantined"] is True


def test_fetch_failure_preserves_high_water_as_no_evidence_without_key_leak(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(observation(observed_at="2026-08-09T09:00:00Z", temp=19))
    run(tmp_path, RecordingOpener(source), reference="2026-08-09T10:00:00Z")
    failing = RecordingOpener(urllib.error.HTTPError(
        "https://example.invalid/?apiKey=secret-value-never-persisted",
        503, "secret-value-never-persisted", {}, None,
    ))

    result = run(tmp_path, failing, reference="2026-08-09T10:05:00Z")
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert row["station_day_max_native"] == 19
    assert row["latest_fetch_error"] == "HTTPError:http_503"
    assert row["fetched_at_utc"] is None
    assert row["source_payload_sha256"] is None
    assert row["latest_observation_at_utc"] is None
    assert row["last_fetch_attempt_at_utc"] == "2026-08-09T10:05:00+00:00"
    assert row["last_successful_fetched_at_utc"] == "2026-08-09T10:00:00+00:00"
    assert row["station_day_high_water_evidence"]["station_day_max_native"] == 19
    assert "secret-value-never-persisted" not in locations["state_path"].read_text()


def test_request_limit_rotation_and_target_dedup_are_hard_bounded(tmp_path):
    locations = paths(tmp_path)
    write_targets(
        locations["active_targets"],
        target("EHAM"), target("EHAM"), target("EPWA"), target("FACT"),
    )
    opener = RecordingOpener(
        payload(observation(
            observed_at="2026-08-09T09:00:00Z", temp=19,
            observation_id="EHAM", name="Amsterdam",
        )),
        payload(observation(
            observed_at="2026-08-09T09:00:00Z", temp=15,
            observation_id="EPWA", name="Warsaw",
        )),
    )

    result = run(tmp_path, opener, limit=2)

    assert result["active_target_count"] == 3
    assert result["selected_target_count"] == 2
    assert result["requests_made"] == 2
    assert len(opener.urls) == 2


def test_fresh_paper_timing_prioritizes_decision_relevant_station_days(tmp_path):
    locations = paths(tmp_path)
    write_targets(
        locations["active_targets"],
        target("EHAM"), target("EPWA"), target("FACT"),
    )
    priority = tmp_path / "transition.json"
    priority.write_text(json.dumps({
        "generated_at_utc": "2026-08-09T09:59:00+00:00",
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "events": [
            {
                "icao": "EHAM", "local_date": "2026-08-09",
                "timing_evidence": {
                    "phase": "AFTER_EXPECTED_WINDOW",
                    "fifth_layer_verdict": "COOLING_STARTED",
                },
                "strategy_observations": {
                    "CONFIRMED_FACT_LAG_YES": {"candidate": {
                        "monetary_shadow_contract": {
                            "status": "OBSERVATION_ONLY",
                            "reasons": [
                                "settlement_source_candidate_bucket_not_confirmed"
                            ],
                        },
                    }},
                },
            },
            {
                "icao": "EPWA", "local_date": "2026-08-09",
                "timing_evidence": {
                    "phase": "EXPECTED_PEAK_WINDOW",
                    "fifth_layer_verdict": "COOLING_STARTED",
                },
                "strategy_observations": {
                    "CONFIRMED_FACT_LAG_YES": {"candidate": {
                        "monetary_shadow_contract": {
                            "status": "OBSERVATION_ONLY",
                            "reasons": [
                                "settlement_source_candidate_bucket_not_confirmed"
                            ],
                        },
                    }},
                },
            },
        ],
    }), encoding="utf-8")
    opener = RecordingOpener(
        payload(observation(
            observed_at="2026-08-09T09:00:00Z", temp=19,
            observation_id="EHAM", name="Amsterdam",
        )),
        payload(observation(
            observed_at="2026-08-09T09:00:00Z", temp=15,
            observation_id="EPWA", name="Warsaw",
        )),
    )

    result = run(
        tmp_path, opener, limit=2, priority_events=priority,
    )

    assert result["priority_source_status"] == "PROVEN"
    assert result["priority_target_count"] == 2
    assert result["priority_selected_count"] == 2
    assert result["priority_overflow_count"] == 0
    assert result["decision_relevant_coverage_status"] == "PROVEN"
    assert set(result["station_days"]) == {
        "EHAM|2026-08-09", "EPWA|2026-08-09",
    }


def test_priority_requires_all_non_wu_gates_and_keeps_active_positive_yes(
    tmp_path,
):
    payload_path = tmp_path / "priority-board.json"
    payload = {
        "generated_at_utc": "2026-08-09T09:59:00+00:00",
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "combined_portfolio": {
            "active_positions": {
                "FACT|2026-08-09": {
                    "strategy": "CONFIRMED_FACT_LAG_YES",
                },
                "CYYZ|2026-08-09": {
                    "strategy": "POST_PEAK_UPPER_NO",
                },
            },
        },
        "events": [],
    }
    for station, reasons in (
        ("EHAM", ["settlement_source_candidate_bucket_not_confirmed"]),
        ("EPWA", [
            "settlement_source_candidate_bucket_not_confirmed",
            "real_exit_not_executable",
        ]),
    ):
        payload["events"].append({
            "icao": station,
            "local_date": "2026-08-09",
            "timing_evidence": {
                "phase": "AFTER_EXPECTED_WINDOW",
                "fifth_layer_verdict": "COOLING_STARTED",
            },
            "strategy_observations": {
                "CONFIRMED_FACT_LAG_YES": {"candidate": {
                    "monetary_shadow_contract": {
                        "status": "OBSERVATION_ONLY",
                        "reasons": reasons,
                    },
                }},
            },
        })

    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    tiers, status = MODULE.load_priority_target_tiers(
        payload_path,
        reference=datetime(2026, 8, 9, 10, 0, tzinfo=UTC),
    )

    assert status == "PROVEN"
    assert tiers == {
        ("FACT", "2026-08-09"): -1,
        ("EHAM", "2026-08-09"): 0,
    }


def test_positive_executable_post_peak_candidate_is_prewarmed_before_cooling(
    tmp_path,
):
    payload_path = tmp_path / "priority-board.json"
    payload_path.write_text(json.dumps({
        "generated_at_utc": "2026-08-09T09:59:00+00:00",
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "events": [{
            "icao": "SAEZ",
            "local_date": "2026-08-09",
            "timing_evidence": {
                "phase": "EXPECTED_PEAK_WINDOW",
                "fifth_layer_verdict": "HEATING_LIMITED",
            },
            "strategy_observations": {
                "POST_PEAK_UPPER_NO": {"candidate": {
                    "economics": {
                        "entry_status": "executable",
                        "expected_settlement_pnl_usd": 0.27,
                    },
                    "monetary_shadow_contract": {
                        "status": "OBSERVATION_ONLY",
                        "reasons": ["post_peak_cooling_not_confirmed"],
                    },
                }},
            },
        }],
    }), encoding="utf-8")

    tiers, status = MODULE.load_priority_target_tiers(
        payload_path,
        reference=datetime(2026, 8, 9, 10, 0, tzinfo=UTC),
    )

    assert status == "PROVEN"
    assert tiers == {("SAEZ", "2026-08-09"): 2}


def test_operational_reached_diagnostic_prioritizes_receipt_without_authority(
    tmp_path,
):
    architecture = tmp_path / "architecture.json"
    architecture.write_text(json.dumps({
        "schema_version": "weather_architecture_repair_shadow_report_v4",
        "generated_at_utc": "2026-08-09T09:59:00+00:00",
        "observations": [{
            "family": "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC",
            "station": "EPWA",
            "local_date": "2026-08-09",
            "diagnostic_status": "OBSERVED_EXECUTABLE",
            "priority_hint_for_next_settlement_receipt": True,
            "operational_indicator_only": True,
            "probability_authority": False,
            "monetary_permission": False,
        }],
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }), encoding="utf-8")

    tiers, status = MODULE.load_priority_target_tiers(
        [architecture],
        reference=datetime(2026, 8, 9, 10, 0, tzinfo=UTC),
    )

    assert status == "PROVEN"
    assert tiers == {("EPWA", "2026-08-09"): 0}


def test_waiting_single_owner_candidate_gets_next_receipt_without_relaxing_gate(
    tmp_path,
):
    proposal = tmp_path / "single-owner.json"
    safety = {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }

    def card(station, status):
        return {
            "station": station,
            "local_date": "2026-08-09",
            "strategy_id": "causal_transaction_orchestrator_v1",
            "side": "YES",
            "selection": {
                "proposal_class": "EXACT_NEXT_CAUSAL",
                "weather_selected_before_sizing": True,
            },
            "execution_policies": {
                "EXACT_BOUNDARY_ADAPTIVE": {"status": status},
            },
        }

    proposal.write_text(json.dumps({
        "schema_version": "single_owner_proposal_board_v2",
        "generated_at_utc": "2026-08-09T09:59:00+00:00",
        "cards": [
            card("EPWA", "WAITING_SETTLEMENT_AUTHORITY"),
            card("EHAM", "EXPIRED_SETTLEMENT_AUTHORITY"),
            card("FACT", "OWNER_PROPOSAL_READY"),
        ],
        "safety": safety,
    }), encoding="utf-8")

    tiers, status = MODULE.load_priority_target_tiers(
        proposal,
        reference=datetime(2026, 8, 9, 10, 0, tzinfo=UTC),
    )

    assert status == "PROVEN"
    assert tiers == {("EPWA", "2026-08-09"): -2}


def test_waiting_owner_candidate_wins_bounded_one_request_canary(tmp_path):
    locations = paths(tmp_path)
    write_targets(
        locations["active_targets"],
        target("EHAM"), target("EPWA"), target("FACT"),
    )
    proposal = tmp_path / "single-owner.json"
    proposal.write_text(json.dumps({
        "schema_version": "single_owner_proposal_board_v2",
        "generated_at_utc": "2026-08-09T09:59:00+00:00",
        "cards": [{
            "station": "EPWA",
            "local_date": "2026-08-09",
            "strategy_id": "causal_transaction_orchestrator_v1",
            "side": "YES",
            "selection": {
                "proposal_class": "EXACT_NEXT_CAUSAL",
                "weather_selected_before_sizing": True,
            },
            "execution_policies": {
                "EXACT_BOUNDARY_ADAPTIVE": {
                    "status": "WAITING_SETTLEMENT_AUTHORITY",
                },
            },
        }],
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }), encoding="utf-8")
    opener = RecordingOpener(payload(observation(
        observed_at="2026-08-09T09:00:00Z",
        temp=15,
        observation_id="EPWA",
        name="Warsaw",
    )))

    result = run(tmp_path, opener, limit=1, priority_events=[proposal])

    assert set(result["station_days"]) == {"EPWA|2026-08-09"}
    assert result["request_limit"] == 1
    assert result["requests_made"] == 1
    assert result["priority_target_count"] == 1
    assert result["priority_overflow_count"] == 0
    assert result["decision_relevant_coverage_status"] == "PROVEN"


@pytest.mark.parametrize(
    ("entry_status", "expected_pnl", "reasons"),
    [
        ("not_executable", 0.27, ["post_peak_cooling_not_confirmed"]),
        ("executable", 0.049, ["post_peak_cooling_not_confirmed"]),
        ("executable", 0.27, [
            "post_peak_cooling_not_confirmed",
            "same_station_physical_max_reached_candidate_bucket",
        ]),
    ],
)
def test_post_peak_prewarm_rejects_weak_or_unsafe_candidate(
    tmp_path, entry_status, expected_pnl, reasons,
):
    payload_path = tmp_path / "priority-board.json"
    payload_path.write_text(json.dumps({
        "generated_at_utc": "2026-08-09T09:59:00+00:00",
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "events": [{
            "icao": "SAEZ",
            "local_date": "2026-08-09",
            "timing_evidence": {
                "phase": "EXPECTED_PEAK_WINDOW",
                "fifth_layer_verdict": "HEATING_LIMITED",
            },
            "strategy_observations": {
                "POST_PEAK_UPPER_NO": {"candidate": {
                    "economics": {
                        "entry_status": entry_status,
                        "expected_settlement_pnl_usd": expected_pnl,
                    },
                    "monetary_shadow_contract": {
                        "status": "OBSERVATION_ONLY",
                        "reasons": reasons,
                    },
                }},
            },
        }],
    }), encoding="utf-8")

    tiers, status = MODULE.load_priority_target_tiers(
        payload_path,
        reference=datetime(2026, 8, 9, 10, 0, tzinfo=UTC),
    )

    assert status == "PROVEN"
    assert tiers == {}


def test_priority_overflow_is_explicit_no_evidence_not_false_full_coverage():
    targets = [
        {**target(station), "local_date": "2026-08-09"}
        for station in ("EHAM", "EPWA", "FACT")
    ]
    tiers = {
        (str(row["station"]), str(row["date"])): 0 for row in targets
    }

    selected, _cursor, priority_count, overflow = (
        MODULE.select_priority_then_rotation(
            targets, priority_tiers=tiers, cursor=0, limit=2,
        )
    )

    assert len(selected) == 2
    assert priority_count == 3
    assert overflow == 1


def test_priority_overflow_rotates_the_cutoff_tier_instead_of_starving_tail():
    targets = [
        {**target(station), "local_date": "2026-08-09"}
        for station in ("EHAM", "EPWA", "FACT")
    ]
    tiers = {
        (str(row["station"]), str(row["date"])): 0 for row in targets
    }

    first, cursor, priority_count, overflow = (
        MODULE.select_priority_then_rotation(
            targets, priority_tiers=tiers, cursor=0, limit=2,
        )
    )
    second, next_cursor, next_priority_count, next_overflow = (
        MODULE.select_priority_then_rotation(
            targets, priority_tiers=tiers, cursor=cursor, limit=2,
        )
    )

    assert [row["station"] for row in first] == ["EHAM", "EPWA"]
    assert [row["station"] for row in second] == ["FACT", "EHAM"]
    assert cursor == 2
    assert next_cursor == 1
    assert (priority_count, overflow) == (3, 1)
    assert (next_priority_count, next_overflow) == (3, 1)


def test_priority_overflow_never_rotates_past_a_higher_tier():
    targets = [
        {**target(station), "local_date": "2026-08-09"}
        for station in ("EHAM", "EPWA", "FACT")
    ]
    tiers = {
        ("EHAM", "2026-08-09"): -1,
        ("EPWA", "2026-08-09"): 0,
        ("FACT", "2026-08-09"): 0,
    }

    selected, cursor, priority_count, overflow = (
        MODULE.select_priority_then_rotation(
            targets, priority_tiers=tiers, cursor=1, limit=2,
        )
    )

    assert [row["station"] for row in selected] == ["EHAM", "FACT"]
    assert cursor == 0
    assert (priority_count, overflow) == (3, 1)


def test_missing_target_market_unit_fails_closed_without_request(tmp_path):
    locations = paths(tmp_path)
    row = target()
    row.pop("market_unit")
    write_targets(locations["active_targets"], row)
    opener = RecordingOpener()

    result = run(tmp_path, opener)
    evidence = result["station_days"]["EHAM|2026-08-09"]

    assert evidence["status"] == "NO_EVIDENCE"
    assert evidence["reason"] == "target_market_unit_missing_or_invalid"
    assert result["requests_made"] == 0
    assert opener.urls == []


def test_code_level_request_ceiling_cannot_be_raised_by_cli(tmp_path):
    locations = paths(tmp_path)
    stations = [
        station for station, meta in MODULE.WU_META.items()
        if station != "HKO" and meta.get("units") != "e"
    ][:13]
    write_targets(locations["active_targets"], *(target(station) for station in stations))
    responses = [
        payload(observation(
            observed_at="2026-08-09T09:00:00Z", temp=20,
            observation_id=station, name=f"name-{station}",
        ))
        for station in sorted(stations)[:12]
    ]
    opener = RecordingOpener(*responses)

    result = run(tmp_path, opener, limit=100)

    assert result["request_limit"] == 12
    assert result["hard_request_ceiling"] == 12
    assert result["requests_made"] == 12
    assert len(opener.urls) == 12


def test_stale_observation_fact_is_retained_but_freshness_is_separate(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(observation(observed_at="2026-08-09T06:00:00Z", temp=18))

    result = run(tmp_path, RecordingOpener(source), reference="2026-08-09T10:00:00Z")
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "PROVEN"
    assert row["observation_freshness_status"] == "stale"
    assert row["station_day_max_native"] == 18
    assert row["decision_influence"] is False


def test_future_observation_never_seeds_high_water(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(observation(observed_at="2026-08-09T11:00:00Z", temp=40))

    result = run(tmp_path, RecordingOpener(source), reference="2026-08-09T10:00:00Z")
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert "observation_after_fetch" in row["rejection_reasons"]
    assert row["station_day_max_first_seen_at_utc"] is None


def test_equal_max_keeps_first_seen_hash_and_higher_max_advances_at_receipt(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    first = payload(observation(observed_at="2026-08-09T08:00:00Z", temp=20))
    equal = payload(
        observation(observed_at="2026-08-09T08:00:00Z", temp=20),
        observation(observed_at="2026-08-09T09:00:00Z", temp=19),
    )
    higher = payload(
        observation(observed_at="2026-08-09T08:00:00Z", temp=20),
        observation(observed_at="2026-08-09T10:00:00Z", temp=21),
    )

    first_result = run(tmp_path, RecordingOpener(first), reference="2026-08-09T09:00:00Z")
    initial = first_result["station_days"]["EHAM|2026-08-09"]
    initial_hash = initial["station_day_max_source_payload_sha256"]
    equal_result = run(tmp_path, RecordingOpener(equal), reference="2026-08-09T09:30:00Z")
    equal_row = equal_result["station_days"]["EHAM|2026-08-09"]

    assert equal_row["status"] == "PROVEN"
    assert equal_row["station_day_max_first_seen_at_utc"] == "2026-08-09T09:00:00+00:00"
    assert equal_row["station_day_max_source_payload_sha256"] == initial_hash

    higher_result = run(tmp_path, RecordingOpener(higher), reference="2026-08-09T10:05:00Z")
    higher_row = higher_result["station_days"]["EHAM|2026-08-09"]
    assert higher_row["status"] == "PROVEN"
    assert higher_row["station_day_max_native"] == 21
    assert higher_row["station_day_max_observed_at_utc"] == "2026-08-09T10:00:00+00:00"
    assert higher_row["station_day_max_first_seen_at_utc"] == "2026-08-09T10:05:00+00:00"
    assert higher_row["station_day_max_source_payload_sha256"] != initial_hash


def test_new_station_local_day_does_not_inherit_previous_day_high_water(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target(date="2026-08-09"))
    run(
        tmp_path,
        RecordingOpener(payload(observation(
            observed_at="2026-08-09T20:00:00Z", temp=30,
        ))),
        reference="2026-08-09T20:05:00Z",
    )
    write_targets(locations["active_targets"], target(date="2026-08-10"))
    result = run(
        tmp_path,
        RecordingOpener(payload(observation(
            observed_at="2026-08-10T06:00:00Z", temp=15,
        ))),
        reference="2026-08-10T06:05:00Z",
    )

    assert result["station_days"]["EHAM|2026-08-09"]["station_day_max_native"] == 30
    assert result["station_days"]["EHAM|2026-08-10"]["station_day_max_native"] == 15
    assert result["station_days"]["EHAM|2026-08-10"]["prior_high_water_quarantined"] is False


def test_receipt_time_is_recorded_after_network_return_not_cycle_start(tmp_path):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(observation(observed_at="2026-08-09T10:00:01Z", temp=20))
    receipt = datetime(2026, 8, 9, 10, 0, 2, tzinfo=UTC)

    result = run(
        tmp_path,
        RecordingOpener(source),
        reference="2026-08-09T10:00:00Z",
        receipt_clock=lambda: receipt,
    )
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "PROVEN"
    assert row["fetched_at_utc"] == "2026-08-09T10:00:02+00:00"
    assert row["station_day_max_first_seen_at_utc"] == "2026-08-09T10:00:02+00:00"
    journal = json.loads(locations["journal_path"].read_text().splitlines()[0])
    assert journal["journaled_at_utc"] == "2026-08-09T10:00:02+00:00"


@pytest.mark.parametrize(
    "bad_value",
    [float("nan"), float("inf"), float("-inf")],
)
def test_non_finite_temperature_is_no_evidence_and_does_not_crash(
    bad_value, tmp_path,
):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = payload(observation(
        observed_at="2026-08-09T09:00:00Z", temp=bad_value,
    ))

    result = run(tmp_path, RecordingOpener(source))
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert "observation_temperature_missing" in row["rejection_reasons"]
    assert row["station_day_max_native"] is None


@pytest.mark.parametrize("bad_epoch", [float("nan"), float("inf"), 1e100])
def test_non_finite_or_out_of_range_epoch_is_no_evidence_and_does_not_crash(
    bad_epoch, tmp_path,
):
    locations = paths(tmp_path)
    write_targets(locations["active_targets"], target())
    source = {"observations": [{
        "valid_time_gmt": bad_epoch,
        "temp": 20,
        "obs_id": "EHAM",
        "key": "EHAM",
        "obs_name": "Amsterdam",
    }]}

    result = run(tmp_path, RecordingOpener(source))
    row = result["station_days"]["EHAM|2026-08-09"]

    assert row["status"] == "NO_EVIDENCE"
    assert any(
        reason in row["rejection_reasons"]
        for reason in ("observation_time_missing", "observation_time_invalid")
    )
    assert row["station_day_max_native"] is None
