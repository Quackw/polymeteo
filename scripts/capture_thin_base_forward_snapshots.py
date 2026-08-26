#!/usr/bin/env python3
from __future__ import annotations

"""Capture shadow forward snapshots for thin-base cities.

Evidence-only: writes runtime-compatible rows into data/backtest_snapshots so
closeout journals can count forward evidence. No alerting/trading flags change.
"""

import argparse
import csv
import json
import subprocess
import sys
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from market.project_polymarket_client import fetch_weather_event_by_slug, fetch_weather_topology_by_slug, make_weather_slug  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from core.project_runtime import fetch_text  # noqa: E402
from scripts.build_thin_base_onboarding_pack import THIN_BASE_CITIES  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
EVENT_URL_PREFIX = "https://polymarket.com/event/"
CITY_TZ = {
    "KATL": "America/New_York",
    "KHOU": "America/Chicago",
    "KMIA": "America/New_York",
    "KORD": "America/Chicago",
    "ZUUU": "Asia/Shanghai",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def c_to_f(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    return None if parsed is None else parsed * 9.0 / 5.0 + 32.0


def whole(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    return None if parsed is None else int(round(parsed))


def latest_or_date(rows: Sequence[Mapping[str, Any]], target_date: str) -> Mapping[str, Any]:
    exact = [row for row in rows if str(row.get("local_date") or "") == target_date]
    if exact:
        return exact[-1]
    dated = [row for row in rows if row.get("local_date")]
    return sorted(dated, key=lambda row: str(row.get("local_date") or ""))[-1] if dated else {}


def gamma_fetch_text(url: str, *, timeout: int) -> Optional[str]:
    text = fetch_text(
        url,
        timeout=timeout,
        user_agent="PolymeteoThinForwardSnapshot/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="ThinForwardSnapshot",
        log_failures=False,
    )
    if text:
        return text
    try:
        completed = subprocess.run(
            ["curl", "-L", "--max-time", str(timeout), "-sS", url],
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout + 3,
        )
    except Exception:
        return None
    return completed.stdout if completed.returncode == 0 and completed.stdout else None


def normalized_market_odds(snapshot: Any) -> dict[str, float]:
    return {str(label): float(price) for label, price in sorted((snapshot.outcomes or {}).items())}


def market_leader(odds: Mapping[str, float]) -> dict[str, Any]:
    if not odds:
        return {}
    label, price = max(odds.items(), key=lambda item: float(item[1]))
    return {"label": label, "probability": round(float(price), 4), "bucket": whole(str(label).replace("≤", "").replace("≥", ""))}


def open_topology_children(topology: Any) -> list[dict[str, Any]]:
    children = []
    for child in list(getattr(topology, "child_markets", []) or []):
        payload = asdict(child)
        payload["child_market_open"] = bool(child.child_market_open)
        payload["tokenized"] = bool(child.tokenized)
        children.append(payload)
    return children


def snapshot_path(local_date: str) -> Path:
    return SNAPSHOT_DIR / f"{local_date}.jsonl"


def replace_snapshot_row(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                text = line.strip()
                if not text:
                    continue
                try:
                    payload = json.loads(text)
                except json.JSONDecodeError:
                    rows.append({"_raw_unparsed": text})
                    continue
                if not (
                    isinstance(payload, dict)
                    and payload.get("icao") == row.get("icao")
                    and payload.get("local_date") == row.get("local_date")
                    and payload.get("snapshot_kind") == row.get("snapshot_kind")
                ):
                    rows.append(payload)
    rows.append(dict(row))
    with path.open("w", encoding="utf-8") as handle:
        for item in rows:
            if "_raw_unparsed" in item:
                handle.write(str(item["_raw_unparsed"]) + "\n")
            else:
                handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")


def build_snapshot(icao: str, *, target_date: date, timeout: int) -> dict[str, Any]:
    meta = THIN_BASE_CITIES[icao]
    city = str(meta["city"])
    slug = make_weather_slug(str(meta["slug"]).replace("_", "-"), target_date)
    local_date = target_date.isoformat()
    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    tz = ZoneInfo(CITY_TZ[icao]) if ZoneInfo is not None else timezone.utc
    local_dt = now_utc.astimezone(tz)
    daily_row = latest_or_date(read_csv(ANALYSIS_DIR / f"{icao}_daily_max_series.csv"), local_date)
    forecast_row = latest_or_date(read_csv(ANALYSIS_DIR / f"{icao}_forecast_error_memory.csv"), local_date)
    fetcher = lambda url: gamma_fetch_text(url, timeout=timeout)
    market_snapshot = fetch_weather_event_by_slug(slug, timeout=timeout, fetcher=fetcher)
    topology = fetch_weather_topology_by_slug(slug, timeout=timeout, fetcher=fetcher)
    odds = normalized_market_odds(market_snapshot)
    children = open_topology_children(topology)
    unit = str(meta["unit"])
    day_max_c = safe_float(daily_row.get("daily_max_c"))
    display_max = c_to_f(day_max_c) if unit == "F" else day_max_c
    forecast_c = safe_float(forecast_row.get("anchor_tmax_c") or forecast_row.get("forecast_max_c"))
    forecast_display = c_to_f(forecast_c) if unit == "F" else forecast_c
    quotes_ok = bool(getattr(market_snapshot, "ok", False))
    topology_ok = bool(getattr(topology, "ok", False))
    blockers = []
    if not quotes_ok:
        blockers.append(f"market_quotes:{market_snapshot.error or 'missing'}")
    if not topology_ok:
        blockers.append(f"market_topology:{getattr(topology, 'error', None) or 'missing'}")
    if day_max_c is None:
        blockers.append("missing_observed_daymax")
    if forecast_c is None:
        blockers.append("missing_forecast_anchor")
    blockers.extend(["thin_base_closeout_review_required", "shadow_forward_sample_below_review_floor", "trade_alerts_gated"])
    return {
        "schema_version": 1,
        "snapshot_kind": "thin_base_shadow_forward_readiness",
        "timestamp_utc": now_utc.isoformat(),
        "event_slug": slug,
        "event_url": EVENT_URL_PREFIX + slug,
        "local_date": local_date,
        "local_time": local_dt.strftime("%H:%M"),
        "icao": icao,
        "city": city,
        "station_tz": CITY_TZ[icao],
        "metar": {"temp": day_max_c, "raw_temp": day_max_c, "source": "IEM_ASOS_METAR_daily_archive"},
        "observed": {
            "day_max": day_max_c,
            "day_max_display": display_max,
            "display_unit": unit,
            "day_max_time_local": daily_row.get("daily_max_time_local", ""),
            "current_outcome": "" if whole(display_max) is None else f"{whole(display_max)}°{unit}",
            "market_reference_max": display_max,
            "market_reference_bucket": whole(display_max),
            "temperature_truth_status": "daily_archive_shadow_not_closeout_final",
        },
        "forecast": {
            "final_max": forecast_display,
            "raw_forecast_c": forecast_c,
            "outcome": "" if whole(forecast_display) is None else f"{whole(forecast_display)}°{unit}",
            "source": forecast_row.get("anchor_source") or "open_meteo_previous_runs",
            "anchor_model": forecast_row.get("anchor_model") or "",
            "anchor_run": forecast_row.get("anchor_run") or "",
            "anchor_peak_hour_local": forecast_row.get("anchor_peak_hour_local") or "",
        },
        "models": {"avg": forecast_display, "range": [forecast_display, forecast_display] if forecast_display is not None else []},
        "market": {
            "odds": odds,
            "odds_updated_at": now_utc.isoformat(),
            "polymarket_url": EVENT_URL_PREFIX + slug,
            "market_leader": market_leader(odds),
            "event_title": getattr(market_snapshot, "title", ""),
            "event_active": getattr(market_snapshot, "active", None),
            "event_closed": getattr(market_snapshot, "closed", None),
            "volume": getattr(market_snapshot, "volume", None),
            "liquidity": getattr(market_snapshot, "liquidity", None),
        },
        "topology": {
            "ok": topology_ok,
            "error": getattr(topology, "error", None),
            "event_title": getattr(topology, "title", ""),
            "event_active": getattr(topology, "active", None),
            "event_closed": getattr(topology, "closed", None),
            "child_market_count": getattr(topology, "child_market_count", 0),
            "open_child_market_count": getattr(topology, "open_child_market_count", 0),
            "tokenized_child_market_count": getattr(topology, "tokenized_child_market_count", 0),
            "child_markets": children,
        },
        "signals": {"decision": "COLLECTOR_ONLY", "decision_reason": "thin-base shadow-only"},
        "readiness_gate": {"status": "BLOCKED_THIN_BASE_REVIEW_REQUIRED", "blockers": blockers, "trade_permission": "shadow_only", "micro_live_allowed": False},
    }


def write_topology_csv(path: Path, children: Sequence[Mapping[str, Any]]) -> None:
    fields = ["label", "yes_price", "no_price", "active", "closed", "accepting_orders", "tokenized", "child_market_open", "liquidity", "volume", "slug"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in children:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_outputs(row: Mapping[str, Any]) -> dict[str, str]:
    icao = str(row["icao"])
    slug = THIN_BASE_CITIES[icao]["slug"]
    local_date = str(row["local_date"])
    json_path = ANALYSIS_DIR / f"{slug}_forward_snapshot_{local_date}.json"
    md_path = ANALYSIS_DIR / f"{slug}_forward_snapshot_{local_date}.md"
    topology_csv = ANALYSIS_DIR / f"{slug}_market_topology_{local_date}.csv"
    write_json(json_path, row)
    market = row.get("market") if isinstance(row.get("market"), Mapping) else {}
    topology = row.get("topology") if isinstance(row.get("topology"), Mapping) else {}
    leader = market.get("market_leader") if isinstance(market.get("market_leader"), Mapping) else {}
    md_path.write_text(
        "\n".join(
            [
                f"# {row['city']} Forward Snapshot",
                "",
                f"- Generated: `{row['timestamp_utc']}`.",
                f"- Event: `{row['event_slug']}`.",
                f"- Market leader: `{leader.get('label')}` at `{leader.get('probability')}`.",
                f"- Topology: children `{topology.get('child_market_count')}`, open `{topology.get('open_child_market_count')}`.",
                f"- Gate: `{(row.get('readiness_gate') or {}).get('status')}`.",
                "- Evidence-only; city stays shadow-only.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    write_topology_csv(topology_csv, topology.get("child_markets") or [])
    runtime_path = snapshot_path(local_date)
    replace_snapshot_row(runtime_path, row)
    return {"json": str(json_path), "md": str(md_path), "topology_csv": str(topology_csv), "runtime": str(runtime_path)}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Capture thin-base forward snapshots.")
    parser.add_argument("--city", action="append", choices=sorted(THIN_BASE_CITIES))
    parser.add_argument("--all-thin-base", action="store_true")
    parser.add_argument("--date", default="2026-05-26")
    parser.add_argument("--timeout-sec", type=int, default=12)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cities = sorted(THIN_BASE_CITIES) if args.all_thin_base or not args.city else [item.upper() for item in args.city]
    target = date.fromisoformat(str(args.date))
    rows = []
    for icao in cities:
        row = build_snapshot(icao, target_date=target, timeout=int(args.timeout_sec))
        outputs = write_outputs(row)
        market = row.get("market") or {}
        topology = row.get("topology") or {}
        rows.append({"icao": icao, "outputs": outputs, "market_ok": bool(market.get("odds")), "topology_ok": bool(topology.get("ok"))})
        print(f"{icao} forward snapshot market={bool(market.get('odds'))} topology={bool(topology.get('ok'))} runtime={outputs['runtime']}")
    return 0 if all(row["market_ok"] or row["topology_ok"] for row in rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
