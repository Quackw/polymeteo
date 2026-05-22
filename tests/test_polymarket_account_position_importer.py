import json

from scripts.polymarket_account_position_importer import (
    build_payload,
    normalize_position,
    run_import,
)


def test_normalize_data_api_weather_position() -> None:
    row = {
        "asset": "123",
        "conditionId": "cond",
        "size": 25,
        "avgPrice": 0.04,
        "curPrice": 0.001,
        "initialValue": 1.0,
        "currentValue": 0.03,
        "cashPnl": -0.97,
        "title": "Will the highest temperature in Busan be 4°C on May 20?",
        "eventSlug": "highest-temperature-in-busan-on-may-20-2026",
        "outcome": "Yes",
    }

    normalized = normalize_position(row)

    assert normalized["icao"] == "RKPK"
    assert normalized["city"] == "Busan"
    assert normalized["side"] == "YES"
    assert normalized["contract_label"] == "4c"
    assert normalized["market_kind"] == "weather_high_temperature"
    assert normalized["cost_basis_usd"] == 1.0
    assert normalized["current_value_usd"] == 0.03
    assert normalized["unrealized_pnl_usd"] == -0.97


def test_build_payload_attributes_manual_and_bot_positions() -> None:
    raw_positions = [
        {
            "asset": "bot-token",
            "size": 25,
            "avgPrice": 0.04,
            "curPrice": 0.001,
            "title": "Will the highest temperature in Shanghai be 4°C?",
            "eventSlug": "highest-temperature-in-shanghai-on-may-20-2026",
            "outcome": "No",
        },
        {
            "asset": "manual-token",
            "size": 25,
            "avgPrice": 0.04,
            "curPrice": 0.001,
            "title": "Will the highest temperature in Busan be 4°C?",
            "eventSlug": "highest-temperature-in-busan-on-may-20-2026",
            "outcome": "Yes",
        },
    ]
    payload = build_payload(
        address="0xabc",
        raw_positions=raw_positions,
        overrides=[
            {
                "icao": "RKPK",
                "side": "YES",
                "contract_label": "4c",
                "attribution": "manual_operator_entered",
            }
        ],
        bot_rows=[
            {
                "real_polymarket_order_sent": True,
                "icao": "ZSPD",
                "side": "NO",
                "bucket_c": 4,
                "token_id": "bot-token",
            }
        ],
    )

    by_icao = {row["icao"]: row for row in payload["positions"]}
    assert by_icao["ZSPD"]["attribution"] == "bot_live_order"
    assert by_icao["RKPK"]["attribution"] == "manual_operator_entered"
    assert payload["summary"]["bot_live_positions"] == 1
    assert payload["summary"]["manual_positions"] == 1


def test_run_import_writes_not_ready_without_address(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("scripts.polymarket_account_position_importer.resolve_account_address", lambda: "")
    output_json = tmp_path / "positions.json"
    output_md = tmp_path / "positions.md"

    payload = run_import(output_json=output_json, output_md=output_md)

    assert payload["status"] == "not_ready"
    assert "missing_polymarket_funder_address" in payload["blockers"]
    assert json.loads(output_json.read_text(encoding="utf-8"))["status"] == "not_ready"
    assert "missing_polymarket_funder_address" in output_md.read_text(encoding="utf-8")


def test_run_import_uses_fetcher_for_positions_and_trades(tmp_path) -> None:
    def fake_fetcher(url: str):
        if "/positions?" in url:
            return [
                {
                    "asset": "a",
                    "size": 10,
                    "avgPrice": 0.1,
                    "curPrice": 0.2,
                    "title": "Will the highest temperature in Ankara be 3°C?",
                    "eventSlug": "highest-temperature-in-ankara-on-may-20-2026",
                    "outcome": "No",
                }
            ]
        if "/trades?" in url:
            return [
                {
                    "asset": "a",
                    "size": 10,
                    "price": 0.1,
                    "title": "Will the highest temperature in Ankara be 3°C?",
                    "eventSlug": "highest-temperature-in-ankara-on-may-20-2026",
                    "outcome": "No",
                }
            ]
        raise AssertionError(url)

    payload = run_import(
        address="0xabc",
        fetcher=fake_fetcher,
        output_json=tmp_path / "positions.json",
        output_md=tmp_path / "positions.md",
    )

    assert payload["status"] == "ok"
    assert payload["summary"]["positions"] == 1
    assert payload["positions"][0]["icao"] == "LTAC"
    assert payload["positions"][0]["unrealized_pnl_usd"] == 1.0
    assert payload["fills"][0]["icao"] == "LTAC"
