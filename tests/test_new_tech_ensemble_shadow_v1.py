import json
from pathlib import Path

from core.new_tech_ensemble_shadow_v1 import (
    build_comparison_rows,
    build_health,
    build_model_cards,
    exact_bucket_probability,
)
from work.run_new_tech_ensemble_shadow_v1 import load_station_registry, parse_instant


ROOT = Path(__file__).resolve().parents[1]


def payload(control=(10.0, 12.0), member1=(11.0, 13.0), member2=(9.0, 11.0)):
    return {
        "hourly": {
            "time": ["2026-08-28T00:00", "2026-08-28T06:00"],
            "temperature_2m": list(control),
            "temperature_2m_member01": list(member1),
            "temperature_2m_member02": list(member2),
        }
    }


def card(model_id: str, values_payload=None):
    return build_model_cards(
        station="RKPK",
        timezone_name="Asia/Seoul",
        provider="TEST",
        model_id=model_id,
        technology=model_id,
        payload=values_payload or payload(),
        fetched_at_utc="2026-08-27T20:01:00Z",
        source_url_redacted="https://example.invalid?models=test",
        fixed_sigma_c=1.5,
        fixed_edge=0.05,
    )[0]


def test_member_daily_maxima_include_control_and_perturbed_members() -> None:
    row = card("ncep_aigefs025")
    assert row["member_count"] == 3
    assert row["member_daily_maxima_c"] == [12.0, 13.0, 11.0]
    assert row["spread_basis"] == "ensemble_members"
    assert row["local_day_coverage_hours"] == 2
    assert row["local_day_complete"] is False
    assert row["source_first_seen_at_utc"] == "2026-08-27T20:01:00Z"


def test_hgefs_mean_uses_fixed_sigma_without_claiming_member_spread() -> None:
    row = card(
        "ncep_hgefs025_ensemble_mean",
        {"hourly": {"time": ["2026-08-28T00:00"], "temperature_2m": [18.0]}},
    )
    assert row["member_count"] == 1
    assert row["ensemble_spread_c"] == 1.5
    assert row["spread_basis"] == "fixed_sigma_baseline"


def test_gaussian_exact_buckets_are_probabilities_and_fixed_edge_is_descriptive() -> None:
    assert 0.0 < exact_bucket_probability(20.0, 1.5, 20) < 1.0
    row = card("ecmwf_aifs025_ensemble")
    bucket = next(item for item in row["bucket_probabilities"] if item["bucket_c"] == 12)
    assert 0.0 <= bucket["gaussian_probability"] <= 1.0
    assert bucket["fixed_edge_max_entry_price"] == max(0.0, round(bucket["gaussian_probability"] - 0.05, 6))


def test_comparison_exposes_missing_models_and_divergence_without_gate() -> None:
    left = card("ncep_aigefs025")
    right = card("ncep_gefs025", payload((15.0, 16.0), (16.0, 17.0), (14.0, 15.0)))
    rows = build_comparison_rows(
        [left, right],
        expected_models=["ncep_aigefs025", "ncep_gefs025", "ecmwf_aifs025_ensemble"],
        divergence_watch_c=1.5,
    )
    assert rows[0]["divergence_status"] == "WATCH"
    assert rows[0]["models_missing"] == ["ecmwf_aifs025_ensemble"]
    assert rows[0]["complete_model_set"] is False
    assert rows[0]["technology_deltas"]["aigefs_minus_gefs_c"] == -4.0


def test_health_counts_fetch_failure_but_never_trading_mutation() -> None:
    cards = [card("ncep_aigefs025")]
    comparisons = build_comparison_rows(cards, expected_models=["ncep_aigefs025"], divergence_watch_c=1.5)
    health = build_health(
        cards=cards,
        comparisons=comparisons,
        fetches=[{"model_id": "ncep_aigefs025", "status": "OK"}, {"model_id": "x", "status": "ERROR"}],
        expected_models=["ncep_aigefs025", "x"],
    )
    assert health["status"] == "YELLOW"
    assert health["fetches_failed"] == 1
    assert health["trading_mutations"] == 0


def test_contract_and_systemd_are_isolated_and_cover_all_five_models() -> None:
    contract = json.loads((ROOT / "config/new_tech_ensemble_shadow_v1.json").read_text())
    models = {row["model_id"] for row in contract["models"]}
    assert models == {
        "ncep_hgefs025_ensemble_mean",
        "ncep_aigefs025",
        "ncep_gefs025",
        "ecmwf_aifs025_ensemble",
        "ecmwf_ifs025_ensemble",
    }
    assert all(value is False for value in contract["safety"].values())
    service = (ROOT / "deploy/systemd/weather-new-tech-ensemble-shadow-v1.service").read_text()
    assert "run_new_tech_ensemble_shadow_v1.py" in service
    assert "MemoryMax=256M" in service
    for forbidden in ("--live", "place-order", "telegram", "owner_replacement"):
        assert forbidden not in service.lower()


def test_station_registry_is_read_from_existing_source_not_retyped_in_runner() -> None:
    stations = load_station_registry(ROOT / "scripts/open_meteo_previous_runs_backfill.py")
    assert len(stations) >= 47
    assert {"RKPK", "UUWW", "KATL", "ZBAA"}.issubset(stations)


def test_forward_boundary_instant_is_timezone_safe() -> None:
    assert parse_instant("2026-08-27T20:00:00Z") < parse_instant("2026-08-27T20:00:01+00:00")


def test_provider_request_latency_does_not_change_evidence_identity() -> None:
    first = payload()
    second = payload()
    first["generationtime_ms"] = 0.1
    second["generationtime_ms"] = 9.9
    assert card("ncep_aigefs025", first)["evidence_id"] == card("ncep_aigefs025", second)["evidence_id"]
