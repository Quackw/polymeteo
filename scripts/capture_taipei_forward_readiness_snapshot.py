#!/usr/bin/env python3
from __future__ import annotations

"""Capture a Taipei/RCSS shadow forward snapshot plus market topology.

This is evidence-only. It writes a runtime-compatible snapshot so the existing
shadow journal/readiness gate can count Taipei forward evidence, but it never
changes alert routing, execution flags, or trading permissions.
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

from market.project_polymarket_client import (  # noqa: E402
    fetch_weather_event_by_slug,
    fetch_weather_topology_by_slug,
    make_weather_slug,
)
from project_paths import BASE_DIR  # noqa: E402
from core.project_runtime import fetch_text  # noqa: E402
from scripts.build_taipei_onboarding_pack import DAILY_PATH  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
FORECAST_ERROR_PATH = ANALYSIS_DIR / "RCSS_forecast_error_memory.csv"
ICAO = "RCSS"
CITY = "Taipei"
CITY_SLUG = "taipei"
TIMEZONE = "Asia/Taipei"
EVENT_URL_PREFIX = "https://polymarket.com/event/"


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "nan", "NaN"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def whole_c(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    return None if parsed is None else int(round(parsed))


def latest_or_date(rows: Sequence[Mapping[str, Any]], target_date: str) -> Mapping[str, Any]:
    exact = [row for row in rows if str(row.get("local_date") or "") == target_date]
    if exact:
        return exact[-1]
    dated = [row for row in rows if row.get("local_date")]
    return sorted(dated, key=lambda row: str(row.get("local_date") or ""))[-1] if dated else {}


def local_now(now_utc: datetime) -> datetime:
    if ZoneInfo is None:
        return now_utc
    return now_utc.astimezone(ZoneInfo(TIMEZONE))


def normalized_market_odds(snapshot: Any) -> dict[str, float]:
    return {str(label): float(price) for label, price in sorted((snapshot.outcomes or {}).items())}


def market_leader(odds: Mapping[str, float]) -> dict[str, Any]:
    if not odds:
        return {}
    label, price = max(odds.items(), key=lambda item: float(item[1]))
    return {
        "label": label,
        "probability": round(float(price), 4),
        "bucket": whole_c(str(label).replace("≤", "").replace("≥", "")),
    }


def open_topology_children(topology: Any) -> list[dict[str, Any]]:
    children = []
    for child in list(getattr(topology, "child_markets", []) or []):
        payload = asdict(child)
        payload["child_market_open"] = bool(child.child_market_open)
        payload["tokenized"] = bool(child.tokenized)
        children.append(payload)
    return children


def write_topology_csv(path: Path, children: Sequence[Mapping[str, Any]]) -> None:
    fields = [
        "label",
        "yes_price",
        "no_price",
        "active",
        "closed",
        "accepting_orders",
        "tokenized",
        "child_market_open",
        "liquidity",
        "volume",
        "slug",
        "condition_id",
        "yes_token_id",
        "no_token_id",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in children:
            writer.writerow({field: row.get(field, "") for field in fields})


def gamma_fetch_text(url: str, *, timeout: int) -> Optional[str]:
    """Fetch Gamma JSON with a curl fallback for local urllib DNS failures."""
    text = fetch_text(
        url,
        timeout=timeout,
        user_agent="PolymeteoTaipeiForwardSnapshot/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="TaipeiForwardSnapshot",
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
    if completed.returncode != 0:
        return None
    return completed.stdout or None


def render_report(payload: Mapping[str, Any]) -> str:
    market = payload.get("market") if isinstance(payload.get("market"), Mapping) else {}
    topology = payload.get("topology") if isinstance(payload.get("topology"), Mapping) else {}
    observed = payload.get("observed") if isinstance(payload.get("observed"), Mapping) else {}
    forecast = payload.get("forecast") if isinstance(payload.get("forecast"), Mapping) else {}
    gate = payload.get("readiness_gate") if isinstance(payload.get("readiness_gate"), Mapping) else {}
    leader = market.get("market_leader") if isinstance(market.get("market_leader"), Mapping) else {}
    lines = [
        "# Taipei Forward Snapshot / Market Topology",
        "",
        f"- Generated: `{payload.get('timestamp_utc')}`.",
        f"- Event: `{payload.get('event_slug')}`.",
        f"- Event URL: {payload.get('event_url')}.",
        f"- Local date: `{payload.get('local_date')}`; local time `{payload.get('local_time')}`.",
        f"- Observed RCSS max: `{observed.get('day_max')}` at `{observed.get('day_max_time_local')}`.",
        f"- Forecast prior: `{forecast.get('final_max')}` from `{forecast.get('source')}`.",
        f"- Market leader: `{leader.get('label')}` at `{leader.get('probability')}`.",
        f"- Topology: event active `{topology.get('event_active')}`, event closed `{topology.get('event_closed')}`, children `{topology.get('child_market_count')}`, open `{topology.get('open_child_market_count')}`, tokenized `{topology.get('tokenized_child_market_count')}`.",
        f"- Readiness gate: `{gate.get('status')}`; blockers `{gate.get('blockers')}`.",
        "- Evidence-only; Taipei stays shadow-only.",
        "",
        "## Quotes",
        "",
        "| Bucket | YES |",
        "| --- | ---: |",
    ]
    for label, price in (market.get("odds") or {}).items():
        lines.append(f"| `{label}` | `{price}` |")
    return "\n".join(lines) + "\n"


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
                    and payload.get("icao") == ICAO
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


def build_snapshot(*, target_date: date, slug: str, timeout: int) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    local_dt = local_now(now_utc)
    local_date = target_date.isoformat()
    event_url = EVENT_URL_PREFIX + slug

    daily_row = latest_or_date(read_csv(DAILY_PATH), local_date)
    forecast_row = latest_or_date(read_csv(FORECAST_ERROR_PATH), local_date)
    fetcher = lambda url: gamma_fetch_text(url, timeout=timeout)
    market_snapshot = fetch_weather_event_by_slug(slug, timeout=timeout, fetcher=fetcher)
    topology = fetch_weather_topology_by_slug(slug, timeout=timeout, fetcher=fetcher)

    odds = normalized_market_odds(market_snapshot)
    leader = market_leader(odds)
    children = open_topology_children(topology)
    day_max = safe_float(daily_row.get("daily_max_c"))
    day_max_bucket = whole_c(day_max)
    forecast_max = safe_float(forecast_row.get("forecast_max_c"))
    if forecast_max is None:
        forecast_max = safe_float(forecast_row.get("anchor_tmax_c"))
    topology_ok = bool(getattr(topology, "ok", False))
    quotes_ok = bool(getattr(market_snapshot, "ok", False))
    blockers = []
    if not quotes_ok:
        blockers.append(f"market_quotes:{market_snapshot.error or 'missing'}")
    if not topology_ok:
        blockers.append(f"market_topology:{getattr(topology, 'error', None) or 'missing'}")
    if day_max is None:
        blockers.append("missing_rcss_observed_daymax")
    if forecast_max is None:
        blockers.append("missing_previous_run_forecast")
    blockers.extend(
        [
            "taipei_closeout_review_required",
            "shadow_forward_sample_below_review_floor",
            "trade_alerts_gated",
        ]
    )
    gate_status = "BLOCKED_CLOSEOUT_REVIEW_REQUIRED" if blockers else "READY_FOR_MANUAL_REVIEW"

    row = {
        "schema_version": 1,
        "snapshot_kind": "taipei_shadow_forward_readiness",
        "timestamp_utc": now_utc.isoformat(),
        "event_slug": slug,
        "event_url": event_url,
        "local_date": local_date,
        "local_time": local_dt.strftime("%H:%M"),
        "icao": ICAO,
        "city": CITY,
        "station_tz": TIMEZONE,
        "metar": {
            "temp": day_max,
            "raw_temp": day_max,
            "age_min": None,
            "time_utc": "",
            "source": "IEM_ASOS_METAR_daily_archive",
        },
        "observed": {
            "day_max": day_max,
            "day_max_time_local": str(daily_row.get("daily_max_timestamp_local") or daily_row.get("daily_max_time_local") or ""),
            "current_outcome": "" if day_max_bucket is None else f"{day_max_bucket}°C",
            "market_reference_max": day_max,
            "market_reference_bucket": day_max_bucket,
            "market_reference_source": "RCSS_daily_max_series",
            "market_reference_status": "archive_daymax_shadow",
            "temperature_truth_max": day_max,
            "temperature_truth_status": "iem_archive_shadow_not_closeout_final",
            "temperature_truth_contract_status": "display_only",
            "temperature_decision_ladder": "shadow_readiness",
            "temperature_source_divergence_status": "closeout_review_required",
        },
        "forecast": {
            "final_max": forecast_max,
            "outcome": "" if whole_c(forecast_max) is None else f"{whole_c(forecast_max)}°C",
            "confidence": safe_float(forecast_row.get("peak_probability")),
            "source": forecast_row.get("model_source") or forecast_row.get("anchor_source") or "open_meteo_previous_runs",
            "locked": False,
            "resolution_mode": "wu_daily_history_finalized_pending_review",
            "resolution_status": "shadow_readiness_only",
            "resolution_guard_blocked": True,
            "resolution_guard_reason": "Taipei closeout/source proof is still under review.",
            "raw_forecast": forecast_max,
            "model_ref": forecast_max,
            "anchor_model": forecast_row.get("anchor_model") or "",
            "anchor_run": forecast_row.get("anchor_run") or "",
            "anchor_peak_hour_local": forecast_row.get("anchor_peak_hour_local") or "",
        },
        "models": {
            "avg": forecast_max,
            "range": [forecast_max, forecast_max] if forecast_max is not None else [],
            "maxes": {str(forecast_row.get("model_source") or forecast_row.get("anchor_model") or "open_meteo_previous_runs"): forecast_max}
            if forecast_max is not None
            else {},
        },
        "market": {
            "odds": odds,
            "odds_updated_at": now_utc.isoformat(),
            "predicted_contract": "" if whole_c(forecast_max) is None else str(whole_c(forecast_max)),
            "predicted_contract_price": odds.get(str(whole_c(forecast_max))) if whole_c(forecast_max) is not None else None,
            "polymarket_url": event_url,
            "market_leader": leader,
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
            "tokenized_child_market_count": getattr(topology, "tokenized_child_market_count", 0),
            "open_child_market_count": getattr(topology, "open_child_market_count", 0),
            "zero_liquidity_shell_count": getattr(topology, "zero_liquidity_shell_count", 0),
            "child_markets": children,
        },
        "signals": {
            "decision": "COLLECTOR_ONLY",
            "decision_reason": "Taipei shadow-only; readiness gate blocks promotion.",
            "decision_score": None,
            "edge_pct": None,
            "contract_label": None,
        },
        "readiness_gate": {
            "status": gate_status,
            "blockers": blockers,
            "trade_permission": "shadow_only",
            "micro_live_allowed": False,
        },
    }
    return row


def write_outputs(row: Mapping[str, Any]) -> dict[str, str]:
    local_date = str(row["local_date"])
    json_path = ANALYSIS_DIR / f"taipei_forward_snapshot_{local_date}.json"
    md_path = ANALYSIS_DIR / f"taipei_forward_snapshot_{local_date}.md"
    topology_json_path = ANALYSIS_DIR / f"taipei_market_topology_{local_date}.json"
    topology_csv_path = ANALYSIS_DIR / f"taipei_market_topology_{local_date}.csv"
    runtime_path = snapshot_path(local_date)

    write_json(json_path, row)
    md_path.write_text(render_report(row), encoding="utf-8")
    write_json(topology_json_path, row.get("topology") or {})
    write_topology_csv(topology_csv_path, (row.get("topology") or {}).get("child_markets") or [])
    replace_snapshot_row(runtime_path, row)
    return {
        "snapshot_json": str(json_path),
        "snapshot_md": str(md_path),
        "topology_json": str(topology_json_path),
        "topology_csv": str(topology_csv_path),
        "runtime_jsonl": str(runtime_path),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Capture Taipei/RCSS shadow forward readiness evidence.")
    parser.add_argument("--date", default="2026-05-26", help="Local market date YYYY-MM-DD.")
    parser.add_argument("--slug", default="", help="Polymarket event slug; defaults from city/date.")
    parser.add_argument("--timeout-sec", type=int, default=12)
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Return success even when market quotes/topology could not be fetched.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    target_date = date.fromisoformat(str(args.date))
    slug = str(args.slug or make_weather_slug(CITY_SLUG, target_date))
    row = build_snapshot(target_date=target_date, slug=slug, timeout=int(args.timeout_sec))
    outputs = write_outputs(row)
    market = row.get("market") or {}
    topology = row.get("topology") or {}
    gate = row.get("readiness_gate") or {}
    print(
        "Taipei forward readiness snapshot OK: "
        f"date={row['local_date']} leader={market.get('market_leader', {}).get('label')}@{market.get('market_leader', {}).get('probability')} "
        f"open_children={topology.get('open_child_market_count')} gate={gate.get('status')} "
        f"runtime={outputs['runtime_jsonl']}"
    )
    if not args.allow_partial and (
        str(market.get("event_title") or "") == ""
        or not (market.get("odds") or {})
        or not bool(topology.get("ok"))
    ):
        print(
            "Taipei forward readiness snapshot PARTIAL: "
            f"market_quotes={bool(market.get('odds') or {})} topology_ok={bool(topology.get('ok'))} "
            f"blockers={gate.get('blockers')}",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
