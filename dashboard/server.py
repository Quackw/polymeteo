#!/usr/bin/env python3
"""Read-only web API for the Polymeteo operator dashboard."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"
OUTPUTS = Path(os.environ.get("POLYMETEO_OUTPUTS", ROOT / "outputs"))
MODEL_LAB_PUBLIC = Path(os.environ.get("REGIONAL_MODEL_LAB_PUBLIC", "/opt/regional-model-lab/public"))


def read_json(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def latest(pattern: str) -> Path | None:
    candidates = list(OUTPUTS.glob(pattern))
    return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None


def as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def market_temperature(value: Any, unit: str) -> float | None:
    number = as_float(value)
    if number is None:
        return None
    # US overnight rows can carry Celsius in observed_max_c while daytime
    # source-lag overrides are already expressed in Fahrenheit.
    if unit == "F" and number <= 60:
        return round(number * 9 / 5 + 32, 1)
    return number


def clean_city(value: Any) -> str:
    text = str(value or "Unknown")
    return " ".join(part for part in text.split() if not any(ord(char) > 0xFFFF for char in part))


def age_minutes(value: Any) -> float | None:
    try:
        observed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return round((datetime.now(timezone.utc) - observed).total_seconds() / 60, 1)
    except (TypeError, ValueError):
        return None


def registry() -> dict[str, dict[str, Any]]:
    plan = read_json(ROOT / "inputs" / "models" / "ifs_shadow_plan.json")
    return {
        str(row.get("icao")): {
            "lat": as_float(row.get("lat")),
            "lon": as_float(row.get("lon")),
            "tz": row.get("tz"),
        }
        for row in plan.get("cities", []) if isinstance(row, dict) and row.get("icao")
    }


def safe_rows(payload: dict[str, Any], key: str = "rows") -> list[dict[str, Any]]:
    rows = payload.get(key)
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def false_leader_history() -> dict[str, Any]:
    rows_by_key: dict[str, dict[str, Any]] = {}
    latest_summary: dict[str, Any] = {}
    for path in sorted(OUTPUTS.glob("false_leader_reentry_cohort_*.json")):
        payload = read_json(path)
        if isinstance(payload.get("summary"), dict):
            latest_summary = payload["summary"]
        for row in safe_rows(payload):
            key = str(row.get("signal_key") or "|".join((
                str(row.get("date")), str(row.get("station")),
                str(row.get("candidate_bucket")), str(row.get("opened_at_utc")),
            )))
            rows_by_key[key] = row
    rows = sorted(rows_by_key.values(), key=lambda row: str(row.get("opened_at_utc")))
    positions = [row.get("false_leader_strategy") for row in rows if isinstance(row.get("false_leader_strategy"), dict)]
    pnls = [as_float(position.get("realized_net_pnl_usd") or position.get("marked_net_pnl_usd")) for position in positions]
    pnls = [value for value in pnls if value is not None]
    ordered = sorted(pnls, reverse=True)
    required = int(as_float(latest_summary.get("minimum_cases_for_review")) or 20)
    summary = {
        **latest_summary,
        "scope": "all_available_dates",
        "cases": len(rows),
        "open_positions": sum(position.get("status") == "open" for position in positions),
        "closed_positions": sum(position.get("status") == "closed" for position in positions),
        "x2_reached": sum("take_profit_2x" in position.get("completed_stages", []) for position in positions),
        "x4_reached": sum("take_profit_4x" in position.get("completed_stages", []) for position in positions),
        "marked_net_pnl_usd": round(sum(pnls), 6),
        "realized_net_pnl_usd": round(sum(as_float(position.get("realized_net_pnl_usd")) or 0 for position in positions), 6),
        "marked_net_pnl_without_best_case_usd": round(sum(ordered[1:]), 6) if ordered else 0.0,
        "minimum_cases_for_review": required,
        "ready_for_live_review": len(rows) >= required,
    }
    return {"summary": summary, "rows": rows}


def arbiter_history() -> dict[str, Any]:
    rows_by_key: dict[str, dict[str, Any]] = {}
    for path in sorted(OUTPUTS.glob("weather_strategy_arbiter_*.json")):
        payload = read_json(path)
        for row in safe_rows(payload):
            key = str(row.get("signal_key") or "|".join((
                str(row.get("station")), str(row.get("date")), str(row.get("mode")),
                str(row.get("target_bucket_c")), str(row.get("opened_at_utc")),
            )))
            rows_by_key[key] = row
    rows = sorted(rows_by_key.values(), key=lambda row: str(row.get("opened_at_utc")))
    causal = [row for row in rows if row.get("shadow_permission") == "SHADOW_PAPER_ONLY"]
    replay = [row for row in rows if row.get("shadow_permission") == "SHADOW_REPLAY_ONLY"]
    mode_counts = {
        mode: sum(row.get("mode") == mode for row in rows)
        for mode in sorted({str(row.get("mode")) for row in rows if row.get("mode")})
    }
    summary = {
        "schema_version": "weather_strategy_arbiter_history_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "all_available_dates",
        "latest_date": max((str(row.get("date")) for row in rows), default=None),
        "signals": len(rows),
        "causal_signals": len(causal),
        "replay_only_signals": len(replay),
        "active_signals": sum(bool(row.get("active")) for row in causal),
        "paper_tp_closed": sum(row.get("status") == "paper_tp_closed" for row in causal),
        "tp_25_hits": sum(bool(row.get("tp_25_hit")) for row in causal),
        "causal_paper_realized_pnl_usd": round(sum(as_float(row.get("paper_realized_pnl_usd")) or 0 for row in causal), 6),
        "causal_latest_executable_pnl_usd": round(sum(as_float(row.get("latest_executable_pnl_usd")) or 0 for row in causal), 6),
        "mode_counts": mode_counts,
        "safety": "shadow/paper only; no Telegram and no orders",
    }
    return {"summary": summary, "rows": rows}


def normalize() -> dict[str, Any]:
    profit = read_json(latest("weather_profit_ops_board_*.json"))
    money = read_json(latest("weather_money_hunt_board_*.json"))
    hot = read_json(latest("weather_hot_city_watchlist_*.json"))
    pult = read_json(latest("weather_live_preprint_pult_*.json"))
    passports = read_json(latest("weather_city_passports_*.json"))
    control = read_json(latest("weather_system_control_board_*.json"))
    strategies = read_json(latest("weather_strategy_scorecard_*.json"))
    cohort = false_leader_history()
    radar = read_json(latest("weather_ladder_regime_radar_*.json"))
    blocked = read_json(latest("blocked_candidate_journal_*.json"))
    arbiter = arbiter_history()
    trajectory = read_json(OUTPUTS / "TRAJECTORY_EDGE_RADAR.json")
    ladder = read_json(OUTPUTS / "THREE_BUCKET_LADDER.json")
    ledger = read_json(OUTPUTS / "STRATEGY_LEDGER.json")
    coordinates = registry()

    passport_by_station = {str(row.get("station")): row for row in safe_rows(passports) if row.get("station")}
    pult_by_station = {str(row.get("station")): row for row in safe_rows(pult) if row.get("station")}
    hot_by_station = {str(row.get("station")): row for row in safe_rows(hot) if row.get("station")}
    profit_by_station: dict[str, dict[str, Any]] = {}
    for row in profit.get("items", []):
        if isinstance(row, dict) and row.get("station") and str(row.get("station")) not in profit_by_station:
            profit_by_station[str(row["station"])] = row

    stations = sorted(set(coordinates) | set(passport_by_station) | set(pult_by_station) | set(hot_by_station))
    cities = []
    for station in stations:
        passport = passport_by_station.get(station, {})
        current = pult_by_station.get(station, {})
        hot_row = hot_by_station.get(station, {})
        proof = profit_by_station.get(station, {})
        coord = coordinates.get(station, {})
        verdict = str(proof.get("verdict") or "")
        hot_status = str(hot_row.get("preprint_status") or current.get("preprint_status") or "")
        if verdict == "EXECUTION_PROOF_ONLY":
            level = "paper"
        elif hot_status == "WATCH_FAST" or proof:
            level = "watch"
        elif str(current.get("audit_status")) in {"red", "quarantine"}:
            level = "blocked"
        else:
            level = "quiet"
        city = clean_city(current.get("city") or hot_row.get("city") or passport.get("city"))
        market_unit = str(current.get("market_unit") or "C")
        cities.append({
            "station": station,
            "city": city,
            "lat": coord.get("lat"),
            "lon": coord.get("lon"),
            "timezone": coord.get("tz"),
            "level": level,
            "date": current.get("date") or passport.get("date"),
            "unit": market_unit,
            # The pult's observed_max_c field is already normalized to the market unit
            # for Fahrenheit contracts; observed_market is double-converted upstream.
            "observed": market_temperature(current.get("observed_max_c") or passport.get("observed_max_c"), market_unit),
            "forecast": as_float(current.get("forecast_market") or current.get("forecast_c") or passport.get("forecast_c")),
            "remaining": as_float(current.get("remaining_gain_market") or current.get("remaining_gain_c") or passport.get("remaining_gain_c")),
            "observed_age_min": as_float(current.get("observed_age_minutes_corrected") or passport.get("observed_age_minutes")),
            "source_status": current.get("official_source_status") or passport.get("official_source_status"),
            "source_grade": passport.get("source_quality_grade"),
            "alignment": current.get("weather_alignment") or passport.get("weather_alignment"),
            "weather_core": current.get("weather_core_direction") or passport.get("weather_core_direction"),
            "market_status": current.get("market_timing_status") or passport.get("market_price_status"),
            "candidate_bucket": proof.get("bucket") or hot_row.get("next_bucket") or current.get("next_bucket"),
            "candidate_price": as_float(proof.get("price") or hot_row.get("next_yes_price") or current.get("next_yes_price")),
            "candidate_price_cents": proof.get("price_cents") or hot_row.get("next_yes_cents"),
            "side": proof.get("side") or hot_row.get("side") or "WATCH",
            "verdict": verdict or hot_status or current.get("preprint_status") or "QUIET",
            "execution_proof": proof.get("execution_proof"),
            "quote_age_min": as_float(hot_row.get("quote_age_minutes") or current.get("quote_age_minutes")),
            "rank": int(as_float(proof.get("rank") or hot_row.get("hot_rank")) or 999),
            "reason": proof.get("reason") or hot_row.get("hot_reason") or current.get("reason") or passport.get("trust_reason"),
            "blockers": hot_row.get("weather_blockers") or current.get("weather_blockers") or passport.get("audit_issue"),
            "event_url": proof.get("event_url") or hot_row.get("event_url") or current.get("event_url") or passport.get("official_source_url"),
        })

    action_queue = [city for city in cities if city["level"] in {"paper", "watch", "blocked"}]
    level_order = {"paper": 0, "watch": 1, "blocked": 2}
    action_queue.sort(key=lambda row: (level_order.get(row["level"], 9), row["rank"], row["city"]))

    control_time = control.get("generated_at_utc")
    false_leader_summary = cohort.get("summary") if isinstance(cohort.get("summary"), dict) else {}
    false_leader_cases = []
    for row in safe_rows(cohort):
        position = row.get("false_leader_strategy") if isinstance(row.get("false_leader_strategy"), dict) else {}
        false_leader_cases.append({
            "city": clean_city(row.get("city")),
            "station": row.get("station"),
            "bucket": row.get("candidate_bucket"),
            "entry_price": as_float(row.get("entry_fill_1usd")),
            "leader_bid": as_float(row.get("leader_bid")),
            "prior_peak": as_float(row.get("prior_candidate_peak_bid")),
            "status": position.get("status"),
            "pnl": as_float(position.get("realized_net_pnl_usd") or position.get("marked_net_pnl_usd")),
            "stages": position.get("completed_stages", []),
            "event_url": row.get("event_url"),
        })

    return {
        "meta": {
            "generated_at_utc": control_time or datetime.now(timezone.utc).isoformat(),
            "age_minutes": age_minutes(control_time),
            "mode": "SHADOW / PAPER",
            "money_status": str(control.get("money_status") or "off").upper(),
            "decision": control.get("decision") or "paper only",
            "city_count": len(cities),
            "source": "server 68 read-only outputs",
        },
        "metrics": {
            "paper_ideas": sum(row["level"] == "paper" for row in cities),
            "fast_watch": sum(row["level"] == "watch" for row in cities),
            "blocked": sum(row["level"] == "blocked" for row in cities),
            "open_paper": control.get("open_paper_outcomes", 0),
            "execution_proof": ((control.get("execution_proof_capture") or {}).get("execution_proof_present", 0)),
            "safety": ((control.get("outcome_safety") or {}).get("status", "unknown")),
            "hot_loop_age": ((control.get("hot_loop") or {}).get("age_minutes")),
        },
        "cities": cities,
        "action_queue": action_queue,
        "strategies": safe_rows(strategies),
        "false_leader": {"summary": false_leader_summary, "cases": false_leader_cases},
        "radar": {
            "summary": radar.get("summary", {}),
            "rows": [{
                "city": clean_city(row.get("city")), "station": row.get("station"),
                "direction": row.get("direction"), "bucket": row.get("candidate_bucket"),
                "entry": row.get("entry_fill_1usd"), "latest_bid": row.get("latest_bid"),
                "mode": row.get("mode"), "permission": row.get("shadow_permission"),
                "pnl": row.get("latest_executable_pnl_usd"), "status": row.get("status"),
            } for row in safe_rows(radar)],
        },
        "arbiter": {
            "summary": arbiter.get("summary", {}),
            "rows": [{
                "city": clean_city(row.get("city")), "station": row.get("station"),
                "mode": row.get("mode"), "side": row.get("side"),
                "target": row.get("target_bucket_c"), "entry": row.get("entry_avg_price"),
                "pair_unit_cost": (row.get("entry_pair_10usd") or {}).get("unit_cost"),
                "opened_at_utc": row.get("opened_at_utc"),
                "permission": row.get("shadow_permission"),
                "realized_pnl": row.get("paper_realized_pnl_usd"),
                "latest_pnl": row.get("latest_executable_pnl_usd"),
                "max_pnl": row.get("max_executable_pnl_usd"), "tp_25_hit": row.get("tp_25_hit"),
                "status": row.get("status"), "active": row.get("active"),
                "reason": row.get("reason"), "event_url": row.get("event_url"),
            } for row in safe_rows(arbiter)],
        },
        "trajectory": {
            "summary": trajectory.get("summary", {}),
            "rows": [{
                "city": clean_city(row.get("city")), "station": row.get("station"),
                "bucket": row.get("bucket"), "entry": row.get("entry_fill"),
                "entry_local_time": row.get("entry_local_time"), "price_band": row.get("price_band"),
                "models": row.get("supporting_models"), "target_gap_c": row.get("target_gap_c"),
                "tp25_hit": row.get("tp25_hit"), "tp25_pnl": row.get("tp25_pnl_usd"),
                "latest_pnl": row.get("latest_depth_pnl_usd"), "status": row.get("status"),
                "event_url": row.get("event_url"),
            } for row in safe_rows(trajectory)],
        },
        "three_bucket_ladder": {
            "summary": ladder.get("summary", {}),
            "rows": [{
                "city": clean_city(row.get("city")), "station": row.get("station"),
                "entry_local_time": row.get("entry_local_time"),
                "buckets": [leg.get("bucket") for leg in row.get("legs", [])],
                "asks": [leg.get("entry_avg_ask") for leg in row.get("legs", [])],
                "portfolio_tp25_hit": row.get("portfolio_tp25_hit"),
                "single_leg_cover_tp25_hit": row.get("single_leg_cover_tp25_hit"),
                "latest_pnl": row.get("latest_portfolio_exit_pnl_usd"),
                "peak_pnl": row.get("peak_portfolio_exit_pnl_usd"),
                "settlement_status": row.get("settlement_status"),
                "settlement_pnl": row.get("settlement_pnl_usd"),
                "status": row.get("status"),
            } for row in safe_rows(ladder)],
        },
        "strategy_ledger": {
            "summary": ledger.get("summary", {}),
            "strategies": ledger.get("summary", {}).get("strategy_summary", {}),
            "overlaps": [row for row in safe_rows(ledger, "opportunities") if row.get("overlap")],
        },
        "blocked_journal": blocked.get("summary", {}),
        "system": {
            "money_allowed": bool(((control.get("micro_live_readiness") or {}).get("money_allowed"))),
            "next_action": ((control.get("micro_live_readiness") or {}).get("next_action")),
            "hot_loop": control.get("hot_loop", {}),
            "live_loop": control.get("live_loop", {}),
            "weather_protection": control.get("weather_protection", {}),
            "warnings": control.get("warnings", []),
        },
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/model-lab":
            try:
                payload = (MODEL_LAB_PUBLIC / "index.html").read_bytes()
                self.send_response(200)
            except OSError as exc:
                payload = f"Regional model lab is unavailable: {exc}".encode("utf-8")
                self.send_response(503)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/model-lab":
            try:
                payload = (MODEL_LAB_PUBLIC / "latest.json").read_bytes()
                self.send_response(200)
            except OSError as exc:
                payload = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_response(503)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/dashboard":
            try:
                payload = json.dumps(normalize(), ensure_ascii=False).encode("utf-8")
                self.send_response(200)
            except Exception as exc:  # Keep the UI alive while outputs rotate.
                payload = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_response(500)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/health":
            payload = json.dumps({"ok": True, "service": "polymeteo-dashboard", "mode": "read-only"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        super().do_GET()

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("POLYMETEO_DASHBOARD_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("POLYMETEO_DASHBOARD_PORT", "8787")))
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Polymeteo dashboard: http://{args.host}:{args.port}")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
