from pathlib import Path

from scripts.polymarket_unknown_position_attribution_audit import build_payload, run_unknown_position_attribution_audit


def test_unknown_position_audit_classifies_negative_risk_decomposition() -> None:
    event_slug = "highest-temperature-in-shanghai-on-april-7-2026"
    payload = build_payload(
        account_payload={
            "status": "ok",
            "positions": [
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "YES",
                    "contract_label": "16c",
                    "event_slug": event_slug,
                    "token_id": "yes-16",
                    "shares": 26.6261,
                    "cost_basis_usd": 1.9459,
                    "unrealized_pnl_usd": -1.9459,
                    "attribution": "account_position_not_in_local_ledger",
                },
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "YES",
                    "contract_label": "14c",
                    "event_slug": event_slug,
                    "token_id": "yes-14",
                    "shares": 26.6261,
                    "cost_basis_usd": 1.9459,
                    "unrealized_pnl_usd": -1.9459,
                    "attribution": "account_position_not_in_local_ledger",
                },
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "NO",
                    "contract_label": "17c",
                    "event_slug": event_slug,
                    "token_id": "no-17",
                    "shares": 0.3171,
                    "cost_basis_usd": 0.2317,
                    "unrealized_pnl_usd": -0.2317,
                    "attribution": "account_position_not_in_local_ledger",
                },
            ],
            "fills": [
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "NO",
                    "contract_label": "17c",
                    "event_slug": event_slug,
                    "token_id": "no-17",
                    "shares": 26.943267,
                    "price": 0.730846,
                    "notional_usd": 19.691382,
                    "timestamp_utc": "2026-04-07T12:00:00+00:00",
                }
            ],
        },
        generated_at_utc="2026-05-20T12:00:00+00:00",
    )

    assert payload["summary"]["unknown_positions"] == 3
    assert payload["summary"]["by_classification"] == {
        "derived_negative_risk_leg_from_external_no_fill": 2,
        "external_direct_fill_not_in_bot_ledger": 1,
    }
    assert payload["summary"]["derived_negative_risk_cost_basis_usd"] == 3.8918


def test_unknown_position_audit_writes_outputs(tmp_path: Path) -> None:
    account_json = tmp_path / "account.json"
    output_json = tmp_path / "audit.json"
    output_md = tmp_path / "audit.md"
    account_json.write_text(
        '{"status":"ok","positions":[{"icao":"ZSPD","side":"YES","contract_label":"16c","attribution":"account_position_not_in_local_ledger"}],"fills":[]}',
        encoding="utf-8",
    )

    payload = run_unknown_position_attribution_audit(
        account_import_json=account_json,
        output_json=output_json,
        output_md=output_md,
    )

    assert payload["summary"]["unknown_positions"] == 1
    assert output_json.exists()
    assert "unmatched_unknown_position" in output_md.read_text(encoding="utf-8")
