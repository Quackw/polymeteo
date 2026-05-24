#!/usr/bin/env python3
"""Build read-only operator cards for thermal-core near-deals.

This is the "почти сделка" layer: it does not send orders and does not change
flags.  It collects the rows that are closest to action so the operator can see
what is missing: price, source freshness, quote, or exit proof.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BLOCKER_JSON = ANALYSIS_DIR / "thermal_core_blocker_audit.json"
READINESS_JSON = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_live_readiness_audit.json"
YES_LP_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_repricing_simulator.json"
YES_LP_EXIT_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_near_deal_watch.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_near_deal_watch.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_near_deal_watch.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def repriced_before_corridor(blockers: Sequence[str]) -> bool:
    return any("market_repriced_before_" in item for item in blockers)


def blocker_cards(blocker_rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    cards: list[Dict[str, Any]] = []
    for row in blocker_rows:
        urgency = str(row.get("urgency") or "")
        label = str(row.get("thermal_core_label") or "")
        if urgency not in {"now", "near_miss", "urgent_fix", "shadow", "normal", "tomorrow_earlier"}:
            continue
        if label not in {"post_peak_upper_NO", "pre_peak_stall_upper_NO", "yes_ladder_hot", "printed_bucket_market_lag"}:
            continue
        price = row.get("price")
        live_cap = row.get("live_cap")
        blocker_group = str(row.get("blocker_group") or "")
        blockers = [str(item) for item in (row.get("blockers") or [])]
        card_urgency = urgency if urgency in {"now", "near_miss", "urgent_fix"} else "watch"
        if label == "pre_peak_stall_upper_NO":
            cap = live_cap or 0.35
            if repriced_before_corridor(blockers):
                missing = "market already repriced before corridor"
            elif blocker_group == "pre_peak_stall_shadow_not_live":
                missing = "shadow closeout proof before live"
            elif blocker_group == "no_price_too_expensive":
                missing = f"price <= {cap}"
            elif blocker_group in {"mechanics_missing_token", "mechanics_missing_quote"}:
                missing = "fresh tradable quote/token"
            elif any(item.startswith("active_window_too_early") for item in blockers):
                missing = "wait for active warm window"
            elif any(item.startswith("active_window_too_late") for item in blockers):
                missing = "tomorrow: active window already passed"
            elif any(item.startswith("review_verdict_not_pre_peak_stall") for item in blockers):
                missing = "pre-peak stall review path"
            else:
                missing = blocker_group or "shadow review"
            cards.append(
                {
                    "card_type": "pre_peak_stall_upper_NO_watch",
                    "urgency": card_urgency,
                    "city": row.get("city"),
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "side": row.get("side"),
                    "bucket_c": row.get("bucket_c"),
                    "price": price,
                    "candidate_side_price": row.get("candidate_side_price"),
                    "candidate_market_price_timestamp_utc": row.get("candidate_market_price_timestamp_utc"),
                    "fresh_yes_price": row.get("fresh_yes_price"),
                    "fresh_no_price": row.get("fresh_no_price"),
                    "polymarket_url": row.get("polymarket_url"),
                    "corridor_reason": row.get("reason"),
                    "quote_status": row.get("quote_status"),
                    "quote_error": row.get("quote_error"),
                    "token_bridge_status": row.get("token_bridge_status"),
                    "token_bridge_error": row.get("token_bridge_error"),
                    "score": row.get("score"),
                    "missing": missing,
                    "blockers": blockers,
                    "message": f"{row.get('city')} early NO {row.get('bucket_c')}: осталось {missing}",
                    "source": "thermal_core_blocker_audit",
                }
            )
            continue
        if label == "yes_ladder_hot":
            if repriced_before_corridor(blockers):
                missing = "market already repriced before corridor"
            elif blocker_group == "yes_ladder_hot_shadow_not_live":
                missing = "exit proof before live"
            elif blocker_group in {"mechanics_missing_token", "mechanics_missing_quote"}:
                missing = "fresh tradable quote/token"
            elif blocker_group == "stale_actual_temperature":
                missing = "fresh actual temperature"
            elif any(item.startswith("active_window_too_early") for item in blockers):
                missing = "wait for active warm window"
            elif any(item.startswith("active_window_too_late") for item in blockers):
                missing = "tomorrow: active/lag window already passed"
            elif any(item.startswith("yes_ladder_hot_price_above_shadow_cap") for item in blockers):
                missing = "YES price <= 0.55"
            else:
                missing = blocker_group or "YES ladder review"
            cards.append(
                {
                    "card_type": "yes_ladder_hot_watch",
                    "urgency": card_urgency,
                    "city": row.get("city"),
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "side": row.get("side"),
                    "bucket_c": row.get("bucket_c"),
                    "price": price,
                    "candidate_side_price": row.get("candidate_side_price"),
                    "candidate_market_price_timestamp_utc": row.get("candidate_market_price_timestamp_utc"),
                    "fresh_yes_price": row.get("fresh_yes_price"),
                    "fresh_no_price": row.get("fresh_no_price"),
                    "polymarket_url": row.get("polymarket_url"),
                    "corridor_reason": row.get("reason"),
                    "quote_status": row.get("quote_status"),
                    "quote_error": row.get("quote_error"),
                    "token_bridge_status": row.get("token_bridge_status"),
                    "token_bridge_error": row.get("token_bridge_error"),
                    "score": row.get("score"),
                    "missing": missing,
                    "blockers": blockers,
                    "message": f"{row.get('city')} YES ladder {row.get('bucket_c')}: осталось {missing}",
                    "source": "thermal_core_blocker_audit",
                }
            )
            continue
        if label == "printed_bucket_market_lag":
            if repriced_before_corridor(blockers):
                missing = "market already repriced before corridor"
            elif blocker_group == "printed_bucket_market_lag_shadow_not_live":
                missing = "exit proof before live"
            elif blocker_group in {"mechanics_missing_token", "mechanics_missing_quote"}:
                missing = "fresh tradable quote/token"
            elif blocker_group == "stale_actual_temperature":
                missing = "fresh actual temperature"
            elif any(item.startswith("active_window_too_early") for item in blockers):
                missing = "wait for peak/plateau window"
            elif any(item.startswith("active_window_too_late") for item in blockers):
                missing = "tomorrow: printed-bucket lag window already passed"
            elif any(item.startswith("printed_bucket_market_lag_yes_price_above_shadow_cap") for item in blockers):
                missing = "YES price <= 0.35"
            else:
                missing = blocker_group or "printed bucket lag review"
            cards.append(
                {
                    "card_type": "printed_bucket_market_lag_watch",
                    "urgency": card_urgency,
                    "city": row.get("city"),
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "side": row.get("side"),
                    "bucket_c": row.get("bucket_c"),
                    "price": price,
                    "candidate_side_price": row.get("candidate_side_price"),
                    "candidate_market_price_timestamp_utc": row.get("candidate_market_price_timestamp_utc"),
                    "fresh_yes_price": row.get("fresh_yes_price"),
                    "fresh_no_price": row.get("fresh_no_price"),
                    "polymarket_url": row.get("polymarket_url"),
                    "corridor_reason": row.get("reason"),
                    "quote_status": row.get("quote_status"),
                    "quote_error": row.get("quote_error"),
                    "token_bridge_status": row.get("token_bridge_status"),
                    "token_bridge_error": row.get("token_bridge_error"),
                    "score": row.get("score"),
                    "missing": missing,
                    "blockers": blockers,
                    "message": f"{row.get('city')} printed bucket YES {row.get('bucket_c')}: осталось {missing}",
                    "source": "thermal_core_blocker_audit",
                }
            )
            continue
        if repriced_before_corridor(blockers):
            missing = "market already repriced before corridor"
        elif urgency == "now":
            missing = "manual/live guard review"
        elif blocker_group == "no_price_too_expensive":
            missing = f"price <= {live_cap}"
        elif blocker_group in {"mechanics_missing_token", "mechanics_missing_quote"}:
            missing = "fresh tradable quote/token"
        elif blocker_group == "stale_actual_temperature":
            missing = "fresh actual temperature"
        elif any(item.startswith("active_window_too_early") for item in blockers):
            missing = "wait for post-peak review window"
        elif any(item.startswith("active_window_too_late") for item in blockers):
            missing = "tomorrow: post-peak window already passed"
        elif any(item.startswith("post_peak_too_early_local") for item in blockers):
            missing = "wait for local afternoon"
        elif any(item.startswith("post_peak_stall_too_short") for item in blockers):
            missing = "longer confirmed plateau/stall"
        elif any(item.startswith("post_peak_stall_not_confirmed") for item in blockers):
            missing = "confirmed post-peak stall"
        elif any(item.startswith("model_spread_") for item in blockers):
            missing = "model spread pass"
        elif any(item.startswith("review_verdict_not_operator_review") for item in blockers):
            missing = "operator review path"
        elif blocker_group == "missed_repricing_too_late":
            missing = "tomorrow: market already repriced"
        else:
            missing = blocker_group or "operator review"
        cards.append(
            {
                "card_type": "post_peak_upper_NO_near_deal",
                "urgency": card_urgency,
                "city": row.get("city"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "price": price,
                "candidate_side_price": row.get("candidate_side_price"),
                "candidate_market_price_timestamp_utc": row.get("candidate_market_price_timestamp_utc"),
                "fresh_yes_price": row.get("fresh_yes_price"),
                "fresh_no_price": row.get("fresh_no_price"),
                "polymarket_url": row.get("polymarket_url"),
                "corridor_reason": row.get("reason"),
                "quote_status": row.get("quote_status"),
                "quote_error": row.get("quote_error"),
                "token_bridge_status": row.get("token_bridge_status"),
                "token_bridge_error": row.get("token_bridge_error"),
                "score": row.get("score"),
                "missing": missing,
                "blockers": blockers,
                "message": f"{row.get('city')} NO {row.get('bucket_c')}: осталось {missing}",
                "source": "thermal_core_blocker_audit",
            }
        )
    return cards


def readiness_cards(readiness_rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    cards: list[Dict[str, Any]] = []
    for row in readiness_rows:
        status = str(row.get("readiness_status") or "")
        if status not in {"current_live_review_candidate", "city_micro_review_candidate"}:
            continue
        cards.append(
            {
                "card_type": "post_peak_upper_NO_readiness",
                "urgency": "now" if status == "current_live_review_candidate" else "watch",
                "city": row.get("city"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "side": "NO",
                "bucket_c": row.get("actual_bucket") or row.get("current_bucket_c") or row.get("bucket_c"),
                "price": row.get("current_corridor_price") or row.get("current_price"),
                "score": row.get("current_corridor_score") or row.get("current_score"),
                "missing": "current clean candidate" if status != "current_live_review_candidate" else "manual/live guard review",
                "message": f"{row.get('city') or row.get('icao')} post-peak NO readiness: {status}",
                "source": "thermal_core_post_peak_upper_no_live_readiness_audit",
            }
        )
    return cards


def yes_lp_cards(yes_lp_rows: Sequence[Mapping[str, Any]], exit_rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    closed_keys = {
        str(row.get("plan_key"))
        for row in exit_rows
        if str(row.get("exit_status") or "") in {"target_hit", "stop_hit", "timeout"}
    }
    cards: list[Dict[str, Any]] = []
    for row in yes_lp_rows:
        if row.get("permission") not in {"paper_repricing_entry", "paper_touch_entry", "paper_ladder_entry"}:
            continue
        plan_key = str(row.get("plan_key") or "")
        if plan_key in closed_keys:
            continue
        cards.append(
            {
                "card_type": "yes_lp_paper_entry_watch",
                "urgency": "watch",
                "city": row.get("city"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "side": "YES",
                "bucket_c": row.get("bucket_c"),
                "price": row.get("entry_price"),
                "score": None,
                "missing": "exit target/stop/timeout result",
                "message": (
                    f"{row.get('city')} YES-LP {row.get('bucket_c')}: paper entry {row.get('entry_price')} "
                    f"target {row.get('target_exit_price')} stop {row.get('stop_price')}"
                ),
                "source": "thermal_core_yes_lp_repricing_simulator",
            }
        )
    return cards


def build_payload(
    *,
    blocker_json: Path = BLOCKER_JSON,
    readiness_json: Path = READINESS_JSON,
    yes_lp_json: Path = YES_LP_JSON,
    yes_lp_exit_json: Path = YES_LP_EXIT_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    blocker = read_json(blocker_json, {})
    readiness = read_json(readiness_json, {})
    yes_lp = read_json(yes_lp_json, {})
    yes_lp_exit = read_json(yes_lp_exit_json, {})
    cards = (
        blocker_cards(rows(blocker))
        + readiness_cards(rows(readiness))
        + yes_lp_cards(rows(yes_lp), rows(yes_lp_exit))
    )
    rank = {"now": 0, "urgent_fix": 1, "near_miss": 2, "watch": 3}
    cards.sort(key=lambda row: (rank.get(str(row.get("urgency")), 9), str(row.get("city") or "")))
    summary = {
        "cards": len(cards),
        "by_type": dict(Counter(str(row.get("card_type")) for row in cards)),
        "by_urgency": dict(Counter(str(row.get("urgency")) for row in cards)),
        "post_peak_near_deals": sum(1 for row in cards if str(row.get("card_type")).startswith("post_peak")),
        "pre_peak_stall_watch": sum(1 for row in cards if str(row.get("card_type")).startswith("pre_peak_stall")),
        "yes_ladder_hot_watch": sum(1 for row in cards if str(row.get("card_type")).startswith("yes_ladder_hot")),
        "printed_bucket_market_lag_watch": sum(
            1 for row in cards if str(row.get("card_type")).startswith("printed_bucket_market_lag")
        ),
        "yes_lp_watch": sum(1 for row in cards if str(row.get("card_type")).startswith("yes_lp")),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_near_deal_watch",
        "read_only": True,
        "source_paths": {
            "thermal_core_blocker_audit": str(blocker_json),
            "thermal_core_post_peak_upper_no_live_readiness_audit": str(readiness_json),
            "thermal_core_yes_lp_repricing_simulator": str(yes_lp_json),
            "thermal_core_yes_lp_exit_monitor": str(yes_lp_exit_json),
        },
        "summary": summary,
        "rows": cards,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Near-Deal Watch",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only near-deal watch**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cards: **{summary.get('cards')}**",
        f"- By type: `{summary.get('by_type')}`",
        f"- By urgency: `{summary.get('by_urgency')}`",
        "",
        "| Urgency | Type | City | Side | Bucket | Price | Missing | Message |",
        "|---|---|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('urgency')} | {row.get('card_type')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('side')} | {row.get('bucket_c')} | {row.get('price')} | {row.get('missing')} | "
            f"{row.get('message')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, cards: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "urgency",
        "card_type",
        "city",
        "icao",
        "local_date",
        "side",
        "bucket_c",
        "price",
        "score",
        "missing",
        "message",
        "source",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in cards:
            writer.writerow(dict(row))


def run_thermal_core_near_deal_watch(
    *,
    blocker_json: Path = BLOCKER_JSON,
    readiness_json: Path = READINESS_JSON,
    yes_lp_json: Path = YES_LP_JSON,
    yes_lp_exit_json: Path = YES_LP_EXIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        blocker_json=blocker_json,
        readiness_json=readiness_json,
        yes_lp_json=yes_lp_json,
        yes_lp_exit_json=yes_lp_exit_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_near_deal_watch()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_near_deal_watch "
        f"cards={summary.get('cards')} "
        f"post_peak={summary.get('post_peak_near_deals')} "
        f"yes_lp={summary.get('yes_lp_watch')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
