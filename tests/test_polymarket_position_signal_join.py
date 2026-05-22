from scripts.polymarket_position_signal_join import build_payload, run_position_signal_join


def test_position_signal_join_matches_bot_signal_and_classifies_probe() -> None:
    account_payload = {
        "status": "ok",
        "positions": [
            {
                "city": "Busan",
                "icao": "RKPK",
                "side": "NO",
                "contract_label": "19c",
                "event_slug": "highest-temperature-in-busan-on-may-20-2026",
                "token_id": "busan-no-token",
                "entry_price": 0.058,
                "mark_price": 0.003,
                "cost_basis_usd": 0.97,
                "current_value_usd": 0.05,
                "unrealized_pnl_usd": -0.92,
                "attribution": "bot_live_order",
            }
        ],
    }
    bot_rows = [
        {
            "real_polymarket_order_sent": True,
            "source": "auto_trading_bot",
            "mode": "auto_bot_live",
            "icao": "RKPK",
            "local_date": "2026-05-20",
            "bucket_c": 19,
            "side": "NO",
            "token_id": "busan-no-token",
            "rule_match": "dry_run_micro_probe",
            "city_status": "all_city_no_probe",
            "execution_status": "filled",
        }
    ]
    replay_payload = {
        "rows": [
            {
                "icao": "RKPK",
                "local_date": "2026-05-20",
                "bucket_c": 19,
                "side": "NO",
                "micro_outcome": "pending",
                "closeout_available": False,
            }
        ]
    }

    payload = build_payload(
        account_payload=account_payload,
        bot_rows=bot_rows,
        replay_payload=replay_payload,
        autopsy_payload={},
        generated_at_utc="2026-05-20T12:00:00+00:00",
    )

    lesson = payload["lessons"][0]
    assert payload["summary"]["matched_to_signal"] == 1
    assert lesson["match_type"] == "token_id"
    assert lesson["lesson_type"] == "live_micro_probe_needs_closeout"
    assert lesson["signal"]["rule_match"] == "dry_run_micro_probe"
    assert lesson["replay"]["micro_outcome"] == "pending"


def test_position_signal_join_flags_unknown_positions() -> None:
    payload = build_payload(
        account_payload={
            "status": "ok",
            "positions": [
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "YES",
                    "contract_label": "16c",
                    "event_slug": "highest-temperature-in-shanghai-on-may-20-2026",
                    "unrealized_pnl_usd": -1.95,
                    "attribution": "account_position_not_in_local_ledger",
                }
            ],
        },
        bot_rows=[],
        replay_payload={},
        autopsy_payload={},
        generated_at_utc="2026-05-20T12:00:00+00:00",
    )

    lesson = payload["lessons"][0]
    assert payload["summary"]["unmatched"] == 1
    assert payload["summary"]["unknown_positions"] == 1
    assert lesson["lesson_type"] == "unknown_position_needs_attribution"


def test_position_signal_join_refines_negative_risk_accounting_legs() -> None:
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
                    "unrealized_pnl_usd": -1.95,
                    "attribution": "account_position_not_in_local_ledger",
                },
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "NO",
                    "contract_label": "17c",
                    "event_slug": event_slug,
                    "token_id": "no-17",
                    "unrealized_pnl_usd": -0.23,
                    "attribution": "account_position_not_in_local_ledger",
                },
            ],
        },
        bot_rows=[],
        replay_payload={},
        autopsy_payload={},
        unknown_audit_payload={
            "classifications": [
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "YES",
                    "contract_label": "16c",
                    "event_slug": event_slug,
                    "token_id": "yes-16",
                    "classification": "derived_negative_risk_leg_from_external_no_fill",
                    "confidence": "high",
                },
                {
                    "city": "Shanghai",
                    "icao": "ZSPD",
                    "side": "NO",
                    "contract_label": "17c",
                    "event_slug": event_slug,
                    "token_id": "no-17",
                    "classification": "external_direct_fill_not_in_bot_ledger",
                    "confidence": "high",
                },
            ],
        },
        generated_at_utc="2026-05-20T12:00:00+00:00",
    )

    by_key = {lesson["contract_label"]: lesson for lesson in payload["lessons"]}
    assert by_key["16c"]["lesson_type"] == "derived_negative_risk_accounting_leg"
    assert by_key["17c"]["lesson_type"] == "external_direct_fill_not_in_bot_ledger"
    assert payload["summary"]["unknown_refined_positions"] == 2
    assert payload["summary"]["by_unknown_attribution_classification"] == {
        "derived_negative_risk_leg_from_external_no_fill": 1,
        "external_direct_fill_not_in_bot_ledger": 1,
    }


def test_position_signal_join_appends_deduped_lessons(tmp_path) -> None:
    account_json = tmp_path / "account.json"
    output_json = tmp_path / "join.json"
    output_md = tmp_path / "join.md"
    ledger = tmp_path / "lessons.jsonl"
    state = tmp_path / "state.json"
    account_json.write_text(
        '{"status":"ok","positions":[{"icao":"RKPK","city":"Busan","side":"YES","contract_label":"20c","unrealized_pnl_usd":-0.97,"attribution":"manual_operator_entered"}]}',
        encoding="utf-8",
    )

    first = run_position_signal_join(
        account_import_json=account_json,
        output_json=output_json,
        output_md=output_md,
        unknown_audit_json=tmp_path / "audit.json",
        unknown_audit_md=tmp_path / "audit.md",
        lesson_ledger_jsonl=ledger,
        lesson_state_json=state,
    )
    second = run_position_signal_join(
        account_import_json=account_json,
        output_json=output_json,
        output_md=output_md,
        unknown_audit_json=tmp_path / "audit.json",
        unknown_audit_md=tmp_path / "audit.md",
        lesson_ledger_jsonl=ledger,
        lesson_state_json=state,
    )

    assert first["summary"]["new_lessons_appended"] == 1
    assert second["summary"]["new_lessons_appended"] == 0
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1
