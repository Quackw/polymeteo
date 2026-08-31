#!/usr/bin/env python3
"""Build the daily YES/NO/WAIT/do-not-touch shortlist.

This is the human-facing Strategy/Risk shortlist. It condenses today's shadow
desk, city radar, and historical validation rulebook into a compact operator
queue. It does not place orders, size trades, or alter live BUY/WAIT/NO.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.project_thermal_core import DAY_STATE_JSON, DRY_RUN_FEATURE_LOG_JSONL, annotate_rows  # noqa: E402
from scripts.polymeteo_2_0_daily_shortlist_outputs import pct, render_markdown, write_outputs  # noqa: E402,F401
from scripts.polymeteo_2_0_daily_shortlist_io import (  # noqa: E402,F401
    current_market_local_date,
    is_current_market_day,
    now_utc,
    read_json,
)
from scripts.polymeteo_2_0_daily_shortlist_rules import (  # noqa: E402
    apply_edge_radar_watchlist,
    city_anti_bad_yes_memory,
    classify_desk_row,
    edge_radar_watchlist_index,
    format_entry_command,
    radar_index,
    row_window_regime,
    rule_contexts,
    yes_lr_shortlist_row,
)


TODAY_DESK_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.json"
CITY_RADAR_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_city_trust_radar.json"
VALIDATION_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_validation.json"
ANTI_BAD_YES_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_anti_bad_yes_performance.json"
YES_LR_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_lr_radar.json"
ALL_CITY_NO_PROBE_JSON = BASE_DIR / "reports" / "analysis" / "all_city_no_probe_scanner.json"
EDGE_RADAR_REGIME_JSON = BASE_DIR / "reports" / "analysis" / "edge_radar_regime_miner.json"
EDGE_RADAR_WATCHLIST_JSON = BASE_DIR / "reports" / "analysis" / "edge_radar_watchlist_candidates.json"
THERMAL_CORE_CANDIDATES_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_candidate_generator.json"
THERMAL_CORE_LIVE_REVIEW_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_live_review.json"
THERMAL_CORE_LIVE_CORRIDOR_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_live_corridor.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_daily_shortlist.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_daily_shortlist.md"


def build_rows(
    *,
    desk_rows: Sequence[Mapping[str, Any]],
    radar_rows: Sequence[Mapping[str, Any]],
    validation_payload: Mapping[str, Any],
    anti_bad_yes_payload: Optional[Mapping[str, Any]] = None,
    yes_lr_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    all_city_no_probe_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    edge_radar_watchlist_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    thermal_core_candidate_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    thermal_core_live_review_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    thermal_core_live_corridor_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    edge_radar_regime_payload: Optional[Mapping[str, Any]] = None,
    current_only: bool = False,
) -> List[Dict[str, Any]]:
    radar = radar_index(radar_rows)
    rules = rule_contexts(validation_payload)
    memory_by_city = city_anti_bad_yes_memory(anti_bad_yes_payload or {})
    edge_radar_index = edge_radar_watchlist_index(edge_radar_regime_payload or {})
    output: List[Dict[str, Any]] = []
    seen_cities = set()
    seen_trade_keys = set()
    for row in desk_rows:
        if current_only and not is_current_market_day(row):
            continue
        icao = str(row.get("icao") or "").upper()
        city_radar = radar.get(icao, {})
        klass = classify_desk_row(row, city_radar=city_radar, rules=rules, memory_by_city=memory_by_city)
        window, regime = row_window_regime(row)
        is_micro_probe = str(row.get("desk_action") or row.get("operator_action") or "") in {
            "NO micro-probe",
            "YES LR micro-probe",
        }
        seen_cities.add(icao)
        if klass["side"] in {"NO", "YES", "WAIT"}:
            seen_trade_keys.add((icao, row.get("local_date"), row.get("bucket_c"), klass["side"]))
        item = {
                "icao": icao,
                "city": row.get("city") or city_radar.get("city") or icao,
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "side": klass["side"],
                "operator_action": klass["operator_action"],
                "confidence": klass["confidence"],
                "priority": row.get("priority"),
                "priority_score": row.get("priority_score"),
                "rule_match": klass["rule_match"],
                "rule_beneficial_rate": klass["rule_beneficial_rate"],
                "memory_mode": klass["memory_mode"],
                "memory_confidence": klass["memory_confidence"],
                "memory_saved": klass["memory_saved"],
                "memory_wrong": klass["memory_wrong"],
                "memory_saved_rate": klass["memory_saved_rate"],
                "window_type": window,
                "regime": regime,
                "yes_probability": klass["yes_probability"],
                "no_price": klass["no_price"],
                "edge_pct": row.get("edge_pct"),
                "city_status": city_radar.get("city_status") or row.get("city_status"),
                "trust_level": (
                    row.get("trust_level")
                    if is_micro_probe and row.get("trust_level")
                    else city_radar.get("trust_level") or row.get("trust_level")
                ),
                "strategy": row.get("strategy"),
                "strategy_code": row.get("strategy_code"),
                "yes_lr_state": row.get("yes_lr_state"),
                "yes_lr_micro_allowed": row.get("yes_lr_micro_allowed"),
                "reason": klass["reason"],
                "polymarket_url": row.get("polymarket_url"),
            }
        item["entry_command"] = format_entry_command(item)
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in yes_lr_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        item = yes_lr_shortlist_row(row, current_only=current_only)
        if item is None:
            continue
        trade_key = (
            item.get("icao"),
            item.get("local_date"),
            item.get("bucket_c"),
            item.get("side"),
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(item.get("icao") or "").upper())
        output.append(item)

    for row in all_city_no_probe_rows or []:
        if not row.get("scanner_live_eligible"):
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            "NO",
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(row.get("icao") or "").upper())
        item = dict(row)
        item["source"] = "all_city_no_probe_scanner"
        item["entry_command"] = format_entry_command(item)
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in thermal_core_candidate_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        side = str(row.get("side") or "").upper()
        if side not in {"YES", "NO", "WAIT"}:
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            side,
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(row.get("icao") or "").upper())
        item = dict(row)
        item["source"] = "thermal_core_candidate_generator"
        item.setdefault("no_auto_execution", True)
        item["entry_command"] = format_entry_command(item)
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in thermal_core_live_review_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        if row.get("thermal_core_live_review_verdict") != "operator_review":
            continue
        side = str(row.get("side") or "").upper()
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            side,
        )
        previous_index = next(
            (
                index
                for index, existing in enumerate(output)
                if (
                    str(existing.get("icao") or "").upper(),
                    existing.get("local_date"),
                    existing.get("bucket_c"),
                    str(existing.get("side") or "").upper(),
                )
                == trade_key
            ),
            None,
        )
        item = dict(row)
        item["source"] = "thermal_core_live_review"
        item["confidence"] = "high"
        item["priority"] = "high"
        item["operator_action"] = "THERMAL CORE OPERATOR REVIEW"
        item.setdefault("no_auto_execution", True)
        item["entry_command"] = format_entry_command(item)
        item = apply_edge_radar_watchlist(item, edge_radar_index)
        if previous_index is not None:
            output[previous_index] = item
        elif trade_key not in seen_trade_keys:
            seen_trade_keys.add(trade_key)
            seen_cities.add(str(row.get("icao") or "").upper())
            output.append(item)

    for row in thermal_core_live_corridor_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        if row.get("thermal_core_corridor_decision") != "pass_live_corridor":
            continue
        if not row.get("scanner_live_eligible"):
            continue
        side = str(row.get("side") or "").upper()
        if side not in {"NO", "YES"}:
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            side,
        )
        previous_index = next(
            (
                index
                for index, existing in enumerate(output)
                if (
                    str(existing.get("icao") or "").upper(),
                    existing.get("local_date"),
                    existing.get("bucket_c"),
                    str(existing.get("side") or "").upper(),
                )
                == trade_key
            ),
            None,
        )
        item = dict(row)
        label = str(item.get("thermal_core_label") or "")
        item["source"] = "thermal_core_live_corridor"
        item["confidence"] = "high"
        item["priority"] = "high"
        item["operator_action"] = "THERMAL CORE live corridor: post-peak upper NO"
        item["rule_match"] = "thermal_core_live_corridor_post_peak_upper_NO"
        item["city_status"] = item.get("city_status") or "thermal_core_live_corridor"
        item["trust_level"] = item.get("trust_level") or "medium"
        item["reason"] = item.get("thermal_core_corridor_reason") or item.get("reason")
        item["no_price"] = item.get("no_price") or item.get("thermal_core_corridor_price")
        item["yes_price"] = item.get("yes_price") or item.get("thermal_core_corridor_price")
        item["price"] = item.get("price") or item.get("thermal_core_corridor_price")
        item["entry_command"] = format_entry_command(item)
        item = apply_edge_radar_watchlist(item, edge_radar_index)
        if previous_index is not None:
            output[previous_index] = item
        elif trade_key not in seen_trade_keys:
            seen_trade_keys.add(trade_key)
            seen_cities.add(str(row.get("icao") or "").upper())
            output.append(item)

    for row in edge_radar_watchlist_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            "WAIT",
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(row.get("icao") or "").upper())
        item = dict(row)
        item["side"] = "WAIT"
        item["operator_action"] = item.get("operator_action") or "EDGE RADAR bucket watch"
        item["entry_command"] = None
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in radar_rows:
        icao = str(row.get("icao") or "").upper()
        if not icao or icao in seen_cities:
            continue
        if row.get("city_status") == "search_yes":
            side = "YES"
            action = "YES watch"
        elif row.get("city_status") == "herbie_dangerous":
            side = "DO_NOT_TOUCH"
            action = "не трогать: Herbie опасен"
        else:
            side = "WAIT"
            action = "ждать"
        item = {
                "icao": icao,
                "city": row.get("city") or icao,
                "local_date": None,
                "bucket_c": None,
                "side": side,
                "operator_action": action,
                "confidence": row.get("trust_level") or "low",
                "priority": "radar",
                "priority_score": None,
                "rule_match": "none",
                "rule_beneficial_rate": None,
                "window_type": None,
                "regime": None,
                "yes_probability": None,
                "no_price": None,
                "edge_pct": None,
                "city_status": row.get("city_status"),
                "trust_level": row.get("trust_level"),
                "reason": row.get("comment") or "нет текущего desk-кандидата",
                "polymarket_url": None,
                "entry_command": None,
            }
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    side_rank = {"NO": 0, "YES": 1, "WAIT": 2, "DO_NOT_TOUCH": 3}
    confidence_rank = {"high": 0, "medium": 1, "low": 2}
    priority_rank = {"high": 0, "medium": 1, "low": 2, "radar": 3}
    return sorted(
        output,
        key=lambda item: (
            side_rank.get(str(item.get("side")), 9),
            confidence_rank.get(str(item.get("confidence")), 9),
            priority_rank.get(str(item.get("priority")), 9),
            -float(item.get("priority_score") or 0.0),
            str(item.get("icao") or ""),
            float(item.get("bucket_c") or -999),
        ),
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_side = {
        side: sum(1 for row in rows if row.get("side") == side)
        for side in ["NO", "YES", "WAIT", "DO_NOT_TOUCH"]
    }
    top = [
        {
            "side": row.get("side"),
            "icao": row.get("icao"),
            "bucket_c": row.get("bucket_c"),
            "confidence": row.get("confidence"),
            "action": row.get("operator_action"),
            "entry_command": row.get("entry_command"),
        }
        for row in rows[:8]
    ]
    return {
        "rows": len(rows),
        "by_side": by_side,
        "edge_radar_watchlist": sum(1 for row in rows if row.get("edge_radar_watchlist")),
        "thermal_core_labels": {
            label: sum(1 for row in rows if row.get("thermal_core_label") == label)
            for label in sorted({str(row.get("thermal_core_label") or "unknown") for row in rows})
        },
        "thermal_core_permissions": {
            permission: sum(1 for row in rows if row.get("thermal_core_trade_permission") == permission)
            for permission in sorted(
                {str(row.get("thermal_core_trade_permission") or "unknown") for row in rows}
            )
        },
        "no_count": by_side.get("NO", 0),
        "yes_count": by_side.get("YES", 0),
        "wait_count": by_side.get("WAIT", 0),
        "do_not_touch_count": by_side.get("DO_NOT_TOUCH", 0),
        "top": top,
    }


def run_daily_shortlist(
    *,
    today_desk_json: Path = TODAY_DESK_JSON,
    city_radar_json: Path = CITY_RADAR_JSON,
    validation_json: Path = VALIDATION_JSON,
    anti_bad_yes_json: Path = ANTI_BAD_YES_JSON,
    yes_lr_json: Path = YES_LR_JSON,
    all_city_no_probe_json: Path = ALL_CITY_NO_PROBE_JSON,
    edge_radar_regime_json: Path = EDGE_RADAR_REGIME_JSON,
    edge_radar_watchlist_json: Path = EDGE_RADAR_WATCHLIST_JSON,
    thermal_core_candidates_json: Path = THERMAL_CORE_CANDIDATES_JSON,
    thermal_core_live_review_json: Path = THERMAL_CORE_LIVE_REVIEW_JSON,
    thermal_core_live_corridor_json: Path = THERMAL_CORE_LIVE_CORRIDOR_JSON,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    desk_payload = read_json(today_desk_json, {})
    radar_payload = read_json(city_radar_json, {})
    validation_payload = read_json(validation_json, {})
    anti_bad_yes_payload = read_json(anti_bad_yes_json, {})
    yes_lr_payload = read_json(yes_lr_json, {})
    all_city_no_probe_payload = read_json(all_city_no_probe_json, {})
    edge_radar_regime_payload = read_json(edge_radar_regime_json, {})
    edge_radar_watchlist_payload = read_json(edge_radar_watchlist_json, {})
    thermal_core_candidates_payload = read_json(thermal_core_candidates_json, {})
    thermal_core_live_review_payload = read_json(thermal_core_live_review_json, {})
    thermal_core_live_corridor_payload = read_json(thermal_core_live_corridor_json, {})
    rows = build_rows(
        desk_rows=desk_payload.get("rows") if isinstance(desk_payload.get("rows"), list) else [],
        radar_rows=radar_payload.get("rows") if isinstance(radar_payload.get("rows"), list) else [],
        validation_payload=validation_payload,
        anti_bad_yes_payload=anti_bad_yes_payload,
        yes_lr_rows=yes_lr_payload.get("rows") if isinstance(yes_lr_payload.get("rows"), list) else [],
        all_city_no_probe_rows=(
            all_city_no_probe_payload.get("rows")
            if isinstance(all_city_no_probe_payload.get("rows"), list)
            else []
        ),
        edge_radar_watchlist_rows=(
            edge_radar_watchlist_payload.get("rows")
            if isinstance(edge_radar_watchlist_payload.get("rows"), list)
            else []
        ),
        thermal_core_candidate_rows=(
            thermal_core_candidates_payload.get("rows")
            if isinstance(thermal_core_candidates_payload.get("rows"), list)
            else []
        ),
        thermal_core_live_review_rows=(
            thermal_core_live_review_payload.get("rows")
            if isinstance(thermal_core_live_review_payload.get("rows"), list)
            else []
        ),
        thermal_core_live_corridor_rows=(
            thermal_core_live_corridor_payload.get("rows")
            if isinstance(thermal_core_live_corridor_payload.get("rows"), list)
            else []
        ),
        edge_radar_regime_payload=edge_radar_regime_payload,
        current_only=True,
    )
    rows = annotate_rows(rows, feature_log_jsonl=feature_log_jsonl, day_state_json=day_state_json)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "today_strategy_desk": str(today_desk_json),
            "city_trust_radar": str(city_radar_json),
            "historical_no_avoid_validation": str(validation_json),
            "anti_bad_yes_performance": str(anti_bad_yes_json),
            "yes_lr_radar": str(yes_lr_json),
            "all_city_no_probe_scanner": str(all_city_no_probe_json),
            "edge_radar_regime_miner": str(edge_radar_regime_json),
            "edge_radar_watchlist_candidates": str(edge_radar_watchlist_json),
            "thermal_core_candidate_generator": str(thermal_core_candidates_json),
            "thermal_core_live_review": str(thermal_core_live_review_json),
            "thermal_core_live_corridor": str(thermal_core_live_corridor_json),
            "thermal_core_feature_log": str(feature_log_jsonl),
            "thermal_core_day_state": str(day_state_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    write_outputs(payload, output_json=output_json, output_md=output_md)
    return payload


def main() -> int:
    payload = run_daily_shortlist()
    summary = payload.get("summary") or {}
    print(
        "daily_shortlist "
        f"rows={summary.get('rows')} "
        f"sides={summary.get('by_side')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
