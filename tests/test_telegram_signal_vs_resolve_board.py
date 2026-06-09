import json
from pathlib import Path

from scripts import telegram_signal_vs_resolve_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_build_payload_scores_cards_and_city_days(tmp_path: Path) -> None:
    state_json = tmp_path / "weather_brain_pre_flip_telegram_state.json"
    closeout_jsonl = tmp_path / "source_closeout_audit.jsonl"
    write_json(
        state_json,
        {
            "notified": {
                "2026-06-05|KATL|86|86|bucket_hold_strong": "2026-06-05T21:24:36+00:00",
                "2026-06-05|OPKC|35|36|pre_flip_strong": "2026-06-05T03:15:46+00:00",
                "2026-06-05|OPKC|36|37|pre_flip_strong": "2026-06-05T05:15:46+00:00",
                "2026-06-05|LFPB|18|18|bucket_hold_strong": "2026-06-05T12:59:52+00:00",
                "2026-06-05|LFPB|19|19|bucket_hold_strong": "2026-06-05T15:37:09+00:00",
                "2026-06-06|FACT|19|19|bucket_hold_strong": "2026-06-06T11:00:00+00:00",
            }
        },
    )
    write_jsonl(
        closeout_jsonl,
        [
            {
                "audit_status": "finalized",
                "closeout_mode": True,
                "date_local": "2026-06-05",
                "day_max": 30.0,
                "has_day_max": True,
                "icao": "KATL",
                "timestamp_utc": "2026-06-05T23:00:00+00:00",
                "verification_quality_grade": "B",
            },
            {
                "audit_status": "finalized",
                "closeout_mode": True,
                "date_local": "2026-06-05",
                "day_max": 36.0,
                "has_day_max": True,
                "icao": "OPKC",
                "timestamp_utc": "2026-06-05T21:00:00+00:00",
                "verification_quality_grade": "C",
            },
            {
                "audit_status": "finalized",
                "closeout_mode": True,
                "date_local": "2026-06-05",
                "day_max": 20.0,
                "has_day_max": True,
                "icao": "LFPB",
                "timestamp_utc": "2026-06-05T18:00:00+00:00",
                "verification_quality_grade": "B",
            },
        ],
    )

    payload = board.build_payload(
        state_json=state_json,
        source_closeout_audit_jsonl=closeout_jsonl,
        generated_at_utc="2026-06-06T18:00:00+00:00",
    )

    summary = payload["summary"]
    assert summary["sent_cards"] == 6
    assert summary["closed_cards"] == 5
    assert summary["pending_cards"] == 1
    assert summary["matched_cards"] == 2
    assert summary["mismatched_cards"] == 3
    assert summary["card_match_rate_on_closed"] == 0.4
    assert summary["sent_city_days"] == 4
    assert summary["closed_city_days"] == 3
    assert summary["pending_city_days"] == 1
    assert summary["matched_city_days"] == 2
    assert summary["mismatched_city_days"] == 1
    assert summary["city_day_match_rate_on_closed"] == 0.6667
    assert summary["multi_signal_city_days"] == 2
    assert summary["by_alert_status"] == {"bucket_hold_strong": 4, "pre_flip_strong": 2}
    assert summary["matched_by_alert_status"] == {"bucket_hold_strong": 1, "pre_flip_strong": 1}
    assert summary["mismatched_by_alert_status"] == {"bucket_hold_strong": 2, "pre_flip_strong": 1}

    cards = {row["signature"]: row for row in payload["rows"]}
    assert cards["2026-06-05|KATL|86|86|bucket_hold_strong"]["actual_market_bucket"] == 86
    assert cards["2026-06-05|KATL|86|86|bucket_hold_strong"]["market_unit"] == "F"
    assert cards["2026-06-05|KATL|86|86|bucket_hold_strong"]["match_status"] == "matched"
    assert cards["2026-06-05|OPKC|35|36|pre_flip_strong"]["match_status"] == "matched"
    assert cards["2026-06-05|OPKC|36|37|pre_flip_strong"]["match_status"] == "mismatched"
    assert cards["2026-06-06|FACT|19|19|bucket_hold_strong"]["match_status"] == "pending_closeout"

    city_days = {(row["icao"], row["local_date"]): row for row in payload["city_day_rows"]}
    assert city_days[("OPKC", "2026-06-05")]["match_status"] == "matched"
    assert city_days[("OPKC", "2026-06-05")]["matching_expected_buckets"] == [36]
    assert city_days[("LFPB", "2026-06-05")]["match_status"] == "mismatched"
    assert city_days[("FACT", "2026-06-06")]["match_status"] == "pending_closeout"


def test_build_payload_counts_invalid_signatures(tmp_path: Path) -> None:
    state_json = tmp_path / "weather_brain_pre_flip_telegram_state.json"
    closeout_jsonl = tmp_path / "source_closeout_audit.jsonl"
    write_json(
        state_json,
        {
            "notified": {
                "bad-signature": "2026-06-05T00:00:00+00:00",
                "2026-06-05|EFHK|19|19|bucket_hold_strong": "2026-06-05T07:07:48+00:00",
            }
        },
    )
    write_jsonl(
        closeout_jsonl,
        [
            {
                "audit_status": "finalized",
                "closeout_mode": True,
                "date_local": "2026-06-05",
                "day_max": 19.0,
                "has_day_max": True,
                "icao": "EFHK",
                "timestamp_utc": "2026-06-05T18:00:00+00:00",
                "verification_quality_grade": "A",
            }
        ],
    )

    payload = board.build_payload(
        state_json=state_json,
        source_closeout_audit_jsonl=closeout_jsonl,
        generated_at_utc="2026-06-06T18:00:00+00:00",
    )

    assert payload["summary"]["invalid_signatures"] == 1
    assert payload["summary"]["sent_cards"] == 1
    assert payload["summary"]["matched_cards"] == 1
