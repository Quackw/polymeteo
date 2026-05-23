from __future__ import annotations

from scripts.conditional_live_promotion_audit import build_payload


def test_conditional_audit_with_synthetic_files(tmp_path) -> None:
    import json

    promotion = tmp_path / "promotion.json"
    corridor = tmp_path / "corridor.json"
    source = tmp_path / "source.json"
    feed = tmp_path / "feed.json"
    promotion.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LLBG",
                        "city": "Tel Aviv",
                        "trade_readiness": "live_micro_allowed_by_current_guardrails",
                        "decision": "KEEP_LIVE_BASE",
                    },
                    {
                        "icao": "LFPB",
                        "city": "Paris",
                        "trade_readiness": "shadow_only",
                        "decision": "PROMOTION_REVIEW",
                    },
                    {
                        "icao": "RKSI",
                        "city": "Seoul",
                        "trade_readiness": "shadow_only",
                        "decision": "BLOCK_SOURCE_PROOF",
                    },
                    {
                        "icao": "ZSPD",
                        "city": "Shanghai",
                        "trade_readiness": "shadow_only",
                        "decision": "HOLD",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    source.write_text(
        json.dumps(
            {
                "rows": [
                    {"icao": "LLBG", "status": "warning", "source_grade": "B", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                    {"icao": "LFPB", "status": "warning", "source_grade": "B", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                    {"icao": "RKSI", "status": "critical", "source_grade": "D", "actual_bucket_scanned": False, "topology_status": "missing"},
                    {"icao": "ZSPD", "status": "warning", "source_grade": "B", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                ]
            }
        ),
        encoding="utf-8",
    )
    corridor.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LFPB",
                        "thermal_core_label": "post_peak_upper_NO",
                        "side": "NO",
                        "no_token_id": "no-token",
                        "quote_status": "ok",
                        "thermal_core_fresh_for_live": True,
                        "model_spread_gate_status": "pass",
                        "opportunity_timing": "too_expensive_now",
                        "thermal_core_corridor_score": 41,
                    },
                    {
                        "icao": "ZSPD",
                        "thermal_core_label": "fast_warm_breakout",
                        "side": "YES",
                        "yes_token_id": "yes-token",
                        "quote_status": "ok",
                        "thermal_core_fresh_for_live": True,
                        "model_spread_gate_status": "pass",
                        "opportunity_timing": "tradable_now",
                        "thermal_core_corridor_score": 55,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    feed.write_text(json.dumps({"summary": {"ready_to_trade": 0, "topology_status": "available"}}), encoding="utf-8")

    payload = build_payload(
        promotion_json=promotion,
        corridor_json=corridor,
        source_json=source,
        feed_json=feed,
        generated_at_utc="2026-05-23T00:00:00+00:00",
    )

    assert payload["summary"]["base_live_icaos"] == ["LLBG"]
    assert payload["summary"]["conditional_live_candidate_icaos"] == ["LFPB"]
    rows = {row["icao"]: row for row in payload["rows"]}
    assert rows["LFPB"]["conditional_allowed_classes"] == ["post_peak_upper_NO"]
    assert rows["ZSPD"]["promotion_bucket"] == "shadow_only_candidate"
    assert rows["RKSI"]["promotion_bucket"] == "blocked_source_or_scan"


def test_operator_city_class_policy_filters_the_six_review_cities(tmp_path) -> None:
    import json

    promotion = tmp_path / "promotion.json"
    corridor = tmp_path / "corridor.json"
    source = tmp_path / "source.json"
    feed = tmp_path / "feed.json"
    promotion.write_text(
        json.dumps(
            {
                "rows": [
                    {"icao": "EFHK", "city": "Helsinki", "trade_readiness": "shadow_only", "decision": "PROMOTION_REVIEW"},
                    {"icao": "EPWA", "city": "Warsaw", "trade_readiness": "shadow_only", "decision": "PROMOTION_REVIEW"},
                    {"icao": "LEMD", "city": "Madrid", "trade_readiness": "shadow_only", "decision": "PROMOTION_REVIEW"},
                    {"icao": "LTAC", "city": "Ankara", "trade_readiness": "shadow_only", "decision": "PROMOTION_REVIEW"},
                    {"icao": "ZGSZ", "city": "Shenzhen", "trade_readiness": "shadow_only_source_scan", "decision": "HOLD_FORWARD"},
                ]
            }
        ),
        encoding="utf-8",
    )
    source.write_text(
        json.dumps(
            {
                "rows": [
                    {"icao": "EFHK", "status": "warning", "source_grade": "B", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                    {"icao": "EPWA", "status": "warning", "source_grade": "B", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                    {"icao": "LEMD", "status": "warning", "source_grade": "B", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                    {"icao": "LTAC", "status": "warning", "source_grade": "B", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                    {"icao": "ZGSZ", "status": "warning", "source_grade": "C", "actual_bucket_scanned": True, "topology_status": "quote_rows_present"},
                ]
            }
        ),
        encoding="utf-8",
    )

    def candidate(icao: str, label: str, side: str) -> dict:
        token_field = "no_token_id" if side == "NO" else "yes_token_id"
        return {
            "icao": icao,
            "thermal_core_label": label,
            "side": side,
            token_field: f"{icao}-{side}",
            "quote_status": "ok",
            "thermal_core_fresh_for_live": True,
            "model_spread_gate_status": "pass",
            "opportunity_timing": "tradable_now",
            "thermal_core_corridor_score": 70,
        }

    corridor.write_text(
        json.dumps(
            {
                "rows": [
                    candidate("EFHK", "confirmed_bucket_lag", "YES"),
                    candidate("EPWA", "post_peak_upper_NO", "NO"),
                    candidate("EPWA", "confirmed_bucket_lag", "YES"),
                    candidate("LEMD", "post_peak_upper_NO", "NO"),
                    candidate("LEMD", "confirmed_bucket_lag", "YES"),
                    candidate("LTAC", "post_peak_upper_NO", "NO"),
                    candidate("LTAC", "confirmed_bucket_lag", "YES"),
                    candidate("ZGSZ", "post_peak_upper_NO", "NO"),
                ]
            }
        ),
        encoding="utf-8",
    )
    feed.write_text(json.dumps({"summary": {"ready_to_trade": 0, "topology_status": "available"}}), encoding="utf-8")

    payload = build_payload(
        promotion_json=promotion,
        corridor_json=corridor,
        source_json=source,
        feed_json=feed,
        generated_at_utc="2026-05-23T00:00:00+00:00",
    )

    rows = {row["icao"]: row for row in payload["rows"]}
    assert rows["EFHK"]["promotion_bucket"] == "shadow_only_candidate"
    assert rows["EFHK"]["conditional_allowed_classes"] == []
    assert rows["EPWA"]["conditional_allowed_classes"] == ["post_peak_upper_NO"]
    assert rows["LEMD"]["conditional_allowed_classes"] == ["post_peak_upper_NO"]
    assert rows["LTAC"]["conditional_allowed_classes"] == ["confirmed_bucket_lag"]
    assert rows["ZGSZ"]["promotion_bucket"] == "shadow_only_candidate"
    assert rows["ZGSZ"]["conditional_allowed_classes"] == []
