from pathlib import Path

from scripts.live_corridor_audit import build_payload, run_live_corridor_audit


def test_live_corridor_audit_finds_budget_free_strict_pass(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    auto_bot = tmp_path / "auto_bot.json"
    shortlist.write_text(
        """
        {
          "rows": [
            {
              "city": "Los Angeles",
              "icao": "KLAX",
              "side": "NO",
              "bucket_c": 72,
              "price": 0.018,
              "edge_pct": -97.25,
              "trust_level": "medium",
              "confidence": "medium",
              "quote_status": "ok",
              "source": "promotion_matrix_live_gate_audit",
              "strategy_code": "NO_UPPER_NEIGHBOR_OVERPRICED",
              "scanner_live_eligible": true,
              "no_token_id": "no-token"
            },
            {
              "city": "Helsinki",
              "icao": "EFHK",
              "side": "NO",
              "bucket_c": 16,
              "price": 0.177,
              "edge_pct": -69.88,
              "trust_level": "medium",
              "confidence": "medium",
              "quote_status": "ok",
              "source": "all_city_no_probe_scanner",
              "scanner_live_eligible": true,
              "no_token_id": "no-token-2"
            }
          ]
        }
        """,
        encoding="utf-8",
    )
    auto_bot.write_text(
        '{"summary":{"selected":1,"live_orders":0},"live_budget_usage":{"live_stake_today_usd":10.25},"config":{"live_daily_budget_usd":10}}',
        encoding="utf-8",
    )

    payload = build_payload(
        shortlist_json=shortlist,
        auto_bot_json=auto_bot,
        generated_at_utc="2026-05-20T12:00:00+00:00",
    )

    assert payload["summary"]["strict_pass_budget_free"] == 1
    assert payload["summary"]["blocked"] == 1
    assert payload["summary"]["budget_is_main_current_blocker"] is True
    assert payload["rows"][0]["icao"] == "KLAX"
    assert payload["rows"][0]["status"] == "strict_pass_budget_free"


def test_live_corridor_audit_writes_outputs(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    auto_bot = tmp_path / "auto_bot.json"
    output_json = tmp_path / "corridor.json"
    output_md = tmp_path / "corridor.md"
    shortlist.write_text('{"rows":[]}', encoding="utf-8")
    auto_bot.write_text("{}", encoding="utf-8")

    payload = run_live_corridor_audit(
        shortlist_json=shortlist,
        auto_bot_json=auto_bot,
        output_json=output_json,
        output_md=output_md,
    )

    assert payload["summary"]["shortlist_rows"] == 0
    assert output_json.exists()
    assert "Live Corridor Audit" in output_md.read_text(encoding="utf-8")


def test_live_corridor_audit_keeps_all_city_probe_shadow_only(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    auto_bot = tmp_path / "auto_bot.json"
    shortlist.write_text(
        """
        {
          "rows": [
            {
              "city": "Tel Aviv",
              "icao": "LLBG",
              "side": "NO",
              "bucket_c": 26,
              "price": 0.037,
              "edge_pct": -75.48,
              "trust_level": "medium",
              "confidence": "medium",
              "quote_status": "ok",
              "source": "all_city_no_probe_scanner",
              "strategy_code": "NO_ALL_CITY_PROBE",
              "scanner_live_eligible": true,
              "no_token_id": "no-token"
            }
          ]
        }
        """,
        encoding="utf-8",
    )
    auto_bot.write_text("{}", encoding="utf-8")

    payload = build_payload(
        shortlist_json=shortlist,
        auto_bot_json=auto_bot,
        generated_at_utc="2026-05-20T12:00:00+00:00",
    )

    assert payload["summary"]["strict_pass_budget_free"] == 0
    assert payload["summary"]["blocked"] == 1
    assert payload["rows"][0]["status"] == "block"
    assert "all_city_probe_shadow_only_until_closed_edge_review" in payload["rows"][0]["blockers"]
