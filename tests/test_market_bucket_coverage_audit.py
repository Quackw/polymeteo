import json
from pathlib import Path

from scripts.market_bucket_coverage_audit import build_payload


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def test_audit_flags_winning_bucket_missing_from_evidence(tmp_path: Path) -> None:
    evidence = tmp_path / "weather_core_watch_evidence_queue.json"
    raw_events = tmp_path / "data" / "shenzhen" / "raw" / "polymarket_shenzhen_series_events.json"
    quote_dir = tmp_path / "quotes"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "local_date": "2026-06-03",
                    "bucket_c": 32,
                    "side": "YES",
                }
            ]
        },
    )
    write_json(
        raw_events,
        [
            {
                "slug": "highest-temperature-in-shenzhen-on-june-3-2026",
                "eventDate": "2026-06-03T12:00:00Z",
                "title": "Highest temperature in Shenzhen on June 3?",
                "markets": [
                    {
                        "groupItemTitle": "34°C",
                        "outcomes": '["Yes", "No"]',
                        "outcomePrices": '["0.999", "0.001"]',
                    },
                    {
                        "groupItemTitle": "35°C or higher",
                        "outcomes": '["Yes", "No"]',
                        "outcomePrices": '["0.001", "0.999"]',
                    },
                ],
            }
        ],
    )

    payload = build_payload(
        evidence_jsons=[evidence],
        raw_event_globs=[raw_events],
        quote_history_dir=quote_dir,
        generated_at_utc="2026-06-03T12:00:00+00:00",
    )

    assert payload["summary"]["missing_bucket_rows"] == 1
    row = payload["rows"][0]
    assert row["coverage_status"] == "missing_winning_bucket"
    assert row["icao"] == "ZGSZ"
    assert row["bucket_c"] == 34.0


def test_audit_flags_quote_helicopter_missing_from_evidence(tmp_path: Path) -> None:
    evidence = tmp_path / "forward_core_evidence_board.json"
    quote_dir = tmp_path / "quotes"
    write_json(evidence, {"rows": [{"icao": "ZGSZ", "local_date": "2026-06-03", "bucket": 32}]})
    write_jsonl(
        quote_dir / "2026-06-03.jsonl",
        [
            {"icao": "ZGSZ", "local_date": "2026-06-03", "side": "YES", "bucket_c": 33, "price": 0.04},
            {"icao": "ZGSZ", "local_date": "2026-06-03", "side": "YES", "bucket_c": 33, "price": 0.91},
        ],
    )

    payload = build_payload(
        evidence_jsons=[evidence],
        raw_event_globs=[],
        quote_history_dir=quote_dir,
        generated_at_utc="2026-06-03T12:00:00+00:00",
    )

    assert payload["summary"]["missing_bucket_rows"] == 1
    row = payload["rows"][0]
    assert row["coverage_status"] == "missing_quote_helicopter"
    assert row["bucket_c"] == 33
    assert row["move"] == 0.87
