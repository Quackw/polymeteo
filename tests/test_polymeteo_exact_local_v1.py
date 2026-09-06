from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "polymeteo_exact_local_v1",
    ROOT / "work/build_polymeteo_exact_local_v1.py",
)
module = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(module)
CONTRACT = json.loads((ROOT / "config/polymeteo_exact_local_v1.json").read_text())


def bucket(token: str, low: float, probability: float, ask: float) -> dict:
    return {
        "side": "YES",
        "token_id": token,
        "bucket_label": str(low + 0.5),
        "interval": {"low": low, "high": low + 1},
        "model_probability": probability,
        "quote": {
            "captured_at_utc": "2026-09-07T08:30:00+00:00",
            "book_hash": f"book-{token}",
            "order_min_size": 5,
            "asks_top": [{"price": ask, "size": 100}],
        },
    }


def snapshot(*, captured: str = "2026-09-07T08:30:00+00:00", settled: bool = True) -> dict:
    rows = [
        bucket("yes-29", 28.5, 0.20, 0.10),
        bucket("yes-30", 29.5, 0.55, 0.30),
        bucket("yes-31", 30.5, 0.20, 0.10),
        bucket("yes-32", 31.5, 0.05, 0.04),
    ]
    for row in rows:
        row["quote"]["captured_at_utc"] = captured
    return {
        "schema_version": module.SNAPSHOT_SCHEMA,
        "snapshot_id": captured,
        "captured_at_utc": captured,
        "city": "Test City",
        "station": "TEST",
        "local_date": "2026-09-07",
        "station_timezone": "UTC",
        "settlement_identity_status": "PROVEN",
        "calibration_status": "PROVEN",
        "independent_model_families": 3,
        "buckets": rows,
        "official_settlement": {
            "status": "SETTLED" if settled else "OPEN",
            "winning_token_id": "yes-30" if settled else None,
            "closed_at_utc": "2026-09-08T00:00:00+00:00" if settled else None,
        },
    }


def test_contract_is_frozen_and_local_only() -> None:
    module.validate_contract(CONTRACT)
    assert CONTRACT["status"] == "LOCAL_FROZEN_PREDEPLOY"
    assert CONTRACT["safety"]["server_units_installed"] is False
    assert CONTRACT["safety"]["orders_sent"] is False


def test_fixed_windows_use_station_local_time() -> None:
    assert module.window_for(
        datetime(2026, 9, 6, 18, 30, tzinfo=timezone.utc),
        "2026-09-07", "UTC", CONTRACT["windows"],
    ) == "early"
    assert module.window_for(
        datetime(2026, 9, 7, 8, 30, tzinfo=timezone.utc),
        "2026-09-07", "UTC", CONTRACT["windows"],
    ) == "late"
    assert module.window_for(
        datetime(2026, 9, 7, 14, 0, tzinfo=timezone.utc),
        "2026-09-07", "UTC", CONTRACT["windows"],
    ) is None


def test_exact_and_basket_use_executable_asks_and_official_winner() -> None:
    report = module.build_report([snapshot()], CONTRACT)
    exact = next(row for row in report["decisions"] if row["strategy"] == "exact_yes")
    basket = next(row for row in report["decisions"] if row["strategy"] == "safe_basket")

    assert exact["token_ids"] == ["yes-30"]
    assert exact["status"] == "SETTLED_WIN"
    assert exact["edge"] >= CONTRACT["exact_yes_minimum_edge"]
    assert basket["token_ids"] == ["yes-29", "yes-30", "yes-31"]
    assert basket["status"] == "SETTLED_WIN"
    assert len({round(fill["shares"], 6) for fill in basket["fills"]}) == 1
    assert 0 <= CONTRACT["paper_budget_usd_including_fee"] - basket["total_cost_usd"] < 0.00001


def test_exact_rejects_price_without_frozen_edge() -> None:
    row = snapshot(settled=False)
    row["buckets"][1]["quote"]["asks_top"] = [{"price": 0.50, "size": 100}]
    report = module.build_report([row], CONTRACT)
    exact = next(item for item in report["decisions"] if item["strategy"] == "exact_yes")
    assert exact["status"] == "REJECTED"
    assert "EXACT_EDGE_BELOW_FLOOR" in exact["rejection_reasons"]


def test_first_snapshot_per_station_day_window_is_immutable() -> None:
    first = snapshot(captured="2026-09-07T08:10:00+00:00", settled=False)
    second = snapshot(captured="2026-09-07T09:10:00+00:00", settled=False)
    first["buckets"][1]["quote"]["asks_top"] = [{"price": 0.29, "size": 100}]
    second["buckets"][1]["quote"]["asks_top"] = [{"price": 0.01, "size": 100}]
    report = module.build_report([second, first], CONTRACT)
    exact = next(row for row in report["decisions"] if row["strategy"] == "exact_yes")
    assert report["selected_station_day_windows"] == 1
    assert exact["snapshot_id"] == first["snapshot_id"]


def test_first_fully_eligible_snapshot_skips_an_incomplete_earlier_capture() -> None:
    incomplete = snapshot(captured="2026-09-07T08:05:00+00:00", settled=False)
    complete = snapshot(captured="2026-09-07T08:10:00+00:00", settled=False)
    incomplete["calibration_status"] = "NO_EVIDENCE"
    report = module.build_report([complete, incomplete], CONTRACT)
    exact = next(row for row in report["decisions"] if row["strategy"] == "exact_yes")
    assert report["selected_station_day_windows"] == 1
    assert report["window_rejections"]["CALIBRATION_UNPROVEN"] == 1
    assert exact["snapshot_id"] == complete["snapshot_id"]


def test_pre_freeze_history_is_baseline_not_a_trade() -> None:
    old = snapshot(captured="2026-09-06T08:30:00+00:00")
    old["local_date"] = "2026-09-06"
    report = module.build_report([old], CONTRACT)
    assert report["baseline_snapshots_excluded"] == 1
    assert report["decisions"] == []


def test_weatherbuck_adapter_reuses_existing_case_and_registry() -> None:
    case = {
        "cases": {
            "case": {
                "city": "Test City", "station": "TEST", "date": "2026-09-07",
                "opened_at_utc": "2026-09-07T08:30:00+00:00",
                "independent_model_families": 3,
                "legs": [{
                    "side": "YES", "token_id": "yes-30", "bucket": "30",
                    "interval_low_c": 29.5, "interval_high_c": 30.5,
                    "entry_model_probability": 0.55, "entry_avg_ask": 0.30,
                    "entry_execution_passport": {
                        "book_hash": "book", "ask_depth_shares": 100,
                        "order_min_size": 5,
                    },
                }],
            }
        }
    }
    registry = {
        "TEST": {
            "calibration_status": "PROVEN", "source_status": "PROVEN",
            "station_timezone": "UTC",
        }
    }
    adapted = module.adapt_weatherbuck_cases(case, registry)
    assert adapted[0]["station_timezone"] == "UTC"
    assert adapted[0]["buckets"][0]["model_probability"] == 0.55


def test_module_has_no_network_or_server_runtime_dependency() -> None:
    source = (ROOT / "work/build_polymeteo_exact_local_v1.py").read_text()
    assert "urllib" not in source
    assert "subprocess" not in source
    assert "systemctl" not in source
    assert "ssh " not in source
