import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work" / "compare_v11_v12_causal.py"
SPEC = importlib.util.spec_from_file_location("compare_v11_v12", SCRIPT)
assert SPEC and SPEC.loader
compare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compare)


def v11(opened="2026-08-03T15:00:00Z"):
    return {
        "closed": {
            "LIMC|2026-08-03": {
                "settlement_station": "LIMC",
                "market_date": "2026-08-03",
                "opened_at_utc": opened,
                "selected_role": "higher_step_1_no",
                "bucket": 37,
                "status": "officially_settled",
            }
        }
    }


def record(generated):
    event = {
        "icao": "LIMC",
        "local_date": "2026-08-03",
        "single_monetary_shadow_selection": {
            "role": "current_yes",
            "bucket_label": "36",
            "side": "YES",
        },
        "alternatives": {
            "current_yes": {
                "execution": {
                    "entry_execution_status": "executable",
                    "shares": 2.0,
                    "stake_usd": 1.0,
                    "entry_fee_usd": 0.02,
                }
            }
        },
    }
    return {
        "board_generated_at_utc": generated,
        "capture_generation_id": "generation-1",
        "event_receipts": [
            {
                "icao": "LIMC",
                "local_date": "2026-08-03",
                "selected": True,
            }
        ],
        "selection_events": [event],
    }


def closeout():
    return {
        "passports": {
            "LIMC|2026-08-03": {
                "status": "PROVEN",
                "official_daily_max_c": 36.0,
                "bucket_rule": "nearest_integer",
                "market_temperature_unit": "C",
            }
        }
    }


def test_future_v12_board_is_never_used_as_causal_evidence():
    report = compare.build(v11(), [record("2026-08-03T15:01:00Z")], closeout())
    row = report["positions"][0]
    assert row["comparison_status"] == "NO_EVIDENCE"
    assert row["reason"] == "no_v12_record_at_or_before_v11_entry"
    assert report["summary"]["causally_comparable"] == 0


def test_same_event_pre_entry_v12_board_is_compared_and_scored():
    report = compare.build(v11(), [record("2026-08-03T14:59:00Z")], closeout())
    row = report["positions"][0]
    assert row["comparison_status"] == "PROVEN"
    assert row["v12_role"] == "current_yes"
    assert row["selection_agreement"] is False
    assert row["v12_score"]["won"] is True
    assert row["v12_score"]["hold_pnl_after_entry_costs_usd"] == 0.98
