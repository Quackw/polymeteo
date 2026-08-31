#!/usr/bin/env python3
from __future__ import annotations

"""Build Busan/RKPK shadow-readiness evidence artifacts."""

import argparse
import csv
import json
import math
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

ANALYSIS_DIR = REPO_ROOT / "reports" / "analysis"
HOURLY_PATH = ANALYSIS_DIR / "RKPK_hourly_archive.csv"
DAILY_PATH = ANALYSIS_DIR / "RKPK_daily_max_series.csv"
MARKET_RESEARCH_PATH = REPO_ROOT / "data" / "weather_city_day_research.jsonl"
BOT_PATH = REPO_ROOT / "polymeteo_unified.py"
PASSPORT_PATH = ANALYSIS_DIR / "busan_readiness_passport.md"
NEARBY_CANDIDATES_PATH = ANALYSIS_DIR / "busan_nearby_candidates.csv"
SHADOW_PLAN_PATH = ANALYSIS_DIR / "busan_shadow_upgrade_plan.csv"
WU_IEM_COMPARISON_PATH = ANALYSIS_DIR / "busan_wu_iem_recent_comparison.csv"
SETTLEMENT_ALIGNMENT_PATH = ANALYSIS_DIR / "busan_settlement_alignment.csv"
WU_WEB_PROBE_PATH = ANALYSIS_DIR / "busan_wu_web_settlement_probe.csv"
SHADOW_JOURNAL_PATH = ANALYSIS_DIR / "busan_shadow_journal.csv"

RKPK_LAT = 35.1795
RKPK_LON = 128.9382

NEARBY_CANDIDATES: Sequence[Dict[str, Any]] = (
    {
        "icao": "RKTN",
        "name": "Daegu Airport",
        "lat": 35.894,
        "lon": 128.659,
        "role": "verified_wide_bbox_inland_heat_context",
        "status": "SPARSE_CONTEXT_ONLY",
        "caveat": "Inland and often warmer; useful for regional heating pressure, not as RKPK settlement truth.",
    },
    {
        "icao": "RJDT",
        "name": "Tsushima Airport",
        "lat": 34.288,
        "lon": 129.325,
        "role": "verified_wide_bbox_marine_airmass_context",
        "status": "SPARSE_CONTEXT_ONLY",
        "caveat": "Island/marine context across the strait; useful for air-mass checks, not as RKPK settlement truth.",
    },
)


def safe_float(value: Any) -> Optional[float]:
    try:
        text = str(value or "").strip()
        if not text or text.lower() in {"m", "nan", "none", "null"}:
            return None
        value_float = float(text)
    except (TypeError, ValueError):
        return None
    return value_float if math.isfinite(value_float) else None


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                rows.append(json.loads(text))
            except json.JSONDecodeError:
                continue
    return rows


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return radius_km * 2 * math.asin(math.sqrt(a))


def settlement_bucket(temp_c: Optional[float]) -> Optional[int]:
    if temp_c is None:
        return None
    return int(math.floor(float(temp_c) + 0.5))


def bucket_from_label(label: Any) -> Optional[int]:
    digits = ""
    for char in str(label or ""):
        if char == "-" or char.isdigit():
            digits += char
        elif digits:
            break
    try:
        return int(digits)
    except ValueError:
        return None


def bucket_label_mode(label: Any) -> str:
    text = str(label or "").lower()
    if "or higher" in text:
        return "or_higher"
    if "or below" in text:
        return "or_below"
    return "exact"


def bucket_matches_label(label: Any, source_bucket: Optional[float]) -> Optional[bool]:
    market_bucket = bucket_from_label(label)
    if market_bucket is None or source_bucket is None:
        return None
    source_int = int(source_bucket)
    mode = bucket_label_mode(label)
    if mode == "or_higher":
        return source_int >= market_bucket
    if mode == "or_below":
        return source_int <= market_bucket
    return source_int == market_bucket


def summarize_history(hourly_rows: Sequence[Dict[str, str]], daily_rows: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    dates = [str(row.get("local_date") or "") for row in daily_rows if row.get("local_date")]
    full_days = [row for row in daily_rows if int(safe_float(row.get("observation_count")) or 0) >= 24]
    short_days = [row for row in daily_rows if int(safe_float(row.get("observation_count")) or 0) < 24]
    complete_dates = [str(row.get("local_date") or "") for row in full_days if row.get("local_date")]
    latest_row = daily_rows[-1] if daily_rows else {}
    latest_complete = complete_dates[-1] if complete_dates else ""
    return {
        "hourly_rows": len(hourly_rows),
        "daily_rows": len(daily_rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "latest_complete_date": latest_complete,
        "latest_observation_count": int(safe_float(latest_row.get("observation_count")) or 0),
        "full_days": len(full_days),
        "short_days": len(short_days),
        "status": "OK" if len(full_days) >= 600 and latest_complete >= "2026-05-12" else "WATCH",
    }


def summarize_market(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    scoped = [row for row in rows if str(row.get("city") or row.get("raw_city") or "") == "Busan"]
    positions = Counter(str(row.get("winning_position") or "unknown") for row in scoped)
    sources = Counter(source for row in scoped for source in row.get("source_hints") or [])
    dates = sorted(str(row.get("contract_date_iso") or "") for row in scoped if row.get("contract_date_iso"))
    tail_like = int(positions.get("edge", 0) + positions.get("near_edge", 0))
    return {
        "city_days": len(scoped),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "positions": dict(sorted(positions.items())),
        "source_hints": dict(sorted(sources.items())),
        "tail_like_days": tail_like,
        "tail_like_rate": round(tail_like / len(scoped), 3) if scoped else 0.0,
        "status": "OK" if len(scoped) >= 30 and (dates[-1] if dates else "") >= "2026-05-12" else "WATCH",
    }


def build_wu_iem_comparison(daily_rows: Sequence[Dict[str, str]], wu_payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    iem_by_date = {str(row.get("local_date") or ""): row for row in daily_rows if row.get("local_date")}
    valid_times = list(wu_payload.get("validTimeLocal") or [])
    wu_maxes = list(wu_payload.get("temperatureMax") or [])
    rows: List[Dict[str, Any]] = []
    for idx, valid_time in enumerate(valid_times):
        local_date = str(valid_time or "")[:10]
        wu_max = safe_float(wu_maxes[idx] if idx < len(wu_maxes) else None)
        iem_row = iem_by_date.get(local_date) or {}
        iem_max = safe_float(iem_row.get("daily_max_c"))
        delta = None if wu_max is None or iem_max is None else round(wu_max - iem_max, 1)
        rows.append(
            {
                "local_date": local_date,
                "wu_max_c": "" if wu_max is None else f"{wu_max:.1f}",
                "iem_rkpk_max_c": "" if iem_max is None else f"{iem_max:.1f}",
                "delta_wu_minus_iem_c": "" if delta is None else f"{delta:.1f}",
                "wu_bucket": "" if wu_max is None else settlement_bucket(wu_max),
                "iem_bucket": "" if iem_max is None else settlement_bucket(iem_max),
                "bucket_match": "" if wu_max is None or iem_max is None else str(settlement_bucket(wu_max) == settlement_bucket(iem_max)).lower(),
                "iem_observation_count": iem_row.get("observation_count", ""),
            }
        )
    return rows


def summarize_wu_iem_comparison(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    usable = [row for row in rows if str(row.get("delta_wu_minus_iem_c") or "").strip()]
    deltas = [abs(float(row["delta_wu_minus_iem_c"])) for row in usable]
    exact_matches = sum(1 for delta in deltas if delta < 0.1)
    bucket_values = [str(row.get("bucket_match") or "") for row in usable if str(row.get("bucket_match") or "")]
    bucket_matches = sum(1 for value in bucket_values if value == "true")
    sample_size = len(usable)
    exact_rate = round(exact_matches / sample_size, 3) if sample_size else 0.0
    bucket_rate = round(bucket_matches / len(bucket_values), 3) if bucket_values else 0.0
    max_abs_delta = round(max(deltas), 1) if deltas else 0.0
    mean_abs_delta = round(sum(deltas) / len(deltas), 2) if deltas else 0.0
    if not sample_size:
        status = "MISSING"
    elif bucket_rate >= 0.85 and max_abs_delta <= 1.0:
        status = "WATCH_ALIGNMENT_OK"
    else:
        status = "BLOCKED_WU_IEM_DIVERGENCE"
    return {
        "status": status,
        "sample_size": sample_size,
        "exact_rate": exact_rate,
        "bucket_match_rate": bucket_rate,
        "max_abs_delta_c": max_abs_delta,
        "mean_abs_delta_c": mean_abs_delta,
    }


def build_market_settlement_alignment(
    market_rows: Sequence[Dict[str, Any]],
    wu_iem_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    wu_iem_by_date = {str(row.get("local_date") or ""): row for row in wu_iem_rows if row.get("local_date")}
    rows: List[Dict[str, Any]] = []
    scoped = sorted(
        [row for row in market_rows if str(row.get("city") or row.get("raw_city") or "") == "Busan"],
        key=lambda row: str(row.get("contract_date_iso") or ""),
    )
    for row in scoped:
        local_date = str(row.get("contract_date_iso") or "")
        comparison = wu_iem_by_date.get(local_date)
        winning_label = row.get("winning_bucket", "")
        market_bucket = bucket_from_label(winning_label)
        if comparison is None or market_bucket is None:
            continue
        wu_bucket = safe_float(comparison.get("wu_bucket"))
        iem_bucket = safe_float(comparison.get("iem_bucket"))
        wu_match = bucket_matches_label(winning_label, wu_bucket)
        iem_match = bucket_matches_label(winning_label, iem_bucket)
        rows.append(
            {
                "local_date": local_date,
                "market_winning_bucket": market_bucket,
                "winning_bucket_label": winning_label,
                "winning_label_mode": bucket_label_mode(winning_label),
                "wu_api_bucket": "" if wu_bucket is None else int(wu_bucket),
                "iem_rkpk_bucket": "" if iem_bucket is None else int(iem_bucket),
                "market_matches_wu_api": "" if wu_match is None else str(wu_match).lower(),
                "market_matches_iem_rkpk": "" if iem_match is None else str(iem_match).lower(),
                "iem_observation_count": comparison.get("iem_observation_count", ""),
            }
        )
    return rows


def summarize_market_settlement_alignment(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    def rate_for(key: str) -> tuple[int, int, float]:
        values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
        matches = sum(1 for value in values if value == "true")
        return matches, len(values), round(matches / len(values), 3) if values else 0.0

    wu_matches, wu_sample, wu_rate = rate_for("market_matches_wu_api")
    iem_matches, iem_sample, iem_rate = rate_for("market_matches_iem_rkpk")
    sample_size = min(wu_sample, iem_sample) if rows else 0
    if not sample_size:
        status = "MISSING"
    elif wu_rate >= 0.95:
        status = "MARKET_WU_API_ALIGNED"
    elif iem_rate >= 0.90 and iem_rate > wu_rate + 0.15:
        status = "BLOCKED_WU_API_CONFLICT_IEM_ALIGNED"
    else:
        status = "BLOCKED_MARKET_ALIGNMENT_CONFLICT"
    return {
        "status": status,
        "sample_size": sample_size,
        "market_wu_matches": wu_matches,
        "market_iem_matches": iem_matches,
        "market_wu_match_rate": wu_rate,
        "market_iem_match_rate": iem_rate,
    }


def summarize_wu_web_probe(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    def rate_for(key: str) -> tuple[int, int, float]:
        values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
        matches = sum(1 for value in values if value == "true")
        return matches, len(values), round(matches / len(values), 3) if values else 0.0

    web_matches, web_sample, web_rate = rate_for("market_matches_wu_web_v1")
    v3_matches, v3_sample, v3_rate = rate_for("market_matches_wu_v3_api")
    iem_matches, iem_sample, iem_rate = rate_for("market_matches_iem_rkpk")
    web_iem_matches, web_iem_sample, web_iem_rate = rate_for("wu_web_matches_iem")
    if not web_sample:
        status = "MISSING"
    elif web_sample >= 10 and web_rate >= 0.95:
        status = "WU_WEB_MARKET_ALIGNED"
    else:
        status = "WU_WEB_NEEDS_MORE_REVIEW"
    return {
        "status": status,
        "sample_size": web_sample,
        "market_wu_web_matches": web_matches,
        "market_wu_web_match_rate": web_rate,
        "market_wu_v3_matches": v3_matches,
        "market_wu_v3_sample": v3_sample,
        "market_wu_v3_match_rate": v3_rate,
        "market_iem_matches": iem_matches,
        "market_iem_sample": iem_sample,
        "market_iem_match_rate": iem_rate,
        "wu_web_iem_matches": web_iem_matches,
        "wu_web_iem_sample": web_iem_sample,
        "wu_web_iem_match_rate": web_iem_rate,
    }


def summarize_shadow_journal(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    def rate_for(key: str) -> tuple[int, int, float]:
        values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
        matches = sum(1 for value in values if value == "true")
        return matches, len(values), round(matches / len(values), 3) if values else 0.0

    dates = sorted(str(row.get("local_date") or "") for row in rows if row.get("local_date"))
    web_matches, web_sample, web_rate = rate_for("market_matches_wu_web_v1")
    web_iem_matches, web_iem_sample, web_iem_rate = rate_for("wu_web_matches_iem")
    forward_entries = [
        row
        for row in rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    mismatch_entries = [
        row
        for row in rows
        if str(row.get("closeout_status") or "") in {"closeout_mismatch_review", "missing_wu_web_closeout"}
    ]
    if web_sample >= 30 and web_rate >= 0.95 and web_iem_rate >= 0.95 and len(forward_entries) >= 20:
        status = "READY_FOR_MANUAL_TRADE_REVIEW"
    elif web_sample >= 30 and web_rate >= 0.95 and web_iem_rate >= 0.95:
        status = "SEEDED_COLLECTING_FORWARD"
    elif web_sample:
        status = "COLLECTING_REVIEW_REQUIRED"
    else:
        status = "MISSING"
    return {
        "status": status,
        "entries": len(rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "market_wu_web_matches": web_matches,
        "market_wu_web_sample": web_sample,
        "market_wu_web_match_rate": web_rate,
        "wu_web_iem_matches": web_iem_matches,
        "wu_web_iem_sample": web_iem_sample,
        "wu_web_iem_match_rate": web_iem_rate,
        "forward_snapshot_entries": len(forward_entries),
        "mismatch_review_entries": len(mismatch_entries),
        "remaining_forward_days_to_review": max(0, 20 - len(forward_entries)),
    }


def fetch_wu_payload() -> Dict[str, Any]:
    from sources.project_wu_history_confirm import fetch_wu_daily_history_summary

    return fetch_wu_daily_history_summary("RKPK", timeout=20.0)


def summarize_config() -> Dict[str, str]:
    text = BOT_PATH.read_text(encoding="utf-8") if BOT_PATH.exists() else ""
    alert_block = ""
    marker = "TELEGRAM_ALERT_ICAOS = ("
    if marker in text:
        after = text.split(marker, 1)[1]
        alert_block = after.split(")", 1)[0]
    return {
        "station_status": "SHADOW_CONFIGURED" if '"RKPK": {' in text and '"shadow_mode":      True' in text else "MISSING",
        "alert_status": "GATED" if '"RKPK"' not in alert_block else "ALERT_ENABLED",
        "nearby_radius": "1.0" if '"nearby_radius_deg": 1.0' in text else "DEFAULT_OR_MISSING",
    }


def build_nearby_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for candidate in NEARBY_CANDIDATES:
        row = dict(candidate)
        row["distance_km"] = round(haversine_km(RKPK_LAT, RKPK_LON, float(row["lat"]), float(row["lon"])), 1)
        rows.append(row)
    return rows


def build_shadow_plan_rows(shadow_journal: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    shadow_journal = shadow_journal or {}
    journal_entries = int(safe_float(shadow_journal.get("entries")) or 0)
    journal_status = "SEEDED" if journal_entries else "TODO"
    journal_next_action = (
        f"Journal seeded with {journal_entries} WU-web closeout rows; now collect 20-50 forward forecast/live/market snapshots before manual-trade review."
        if journal_entries
        else "Log forecast, live high, market buckets, nearby context, and WU-web closeout for 20-50 Busan shadow days before any trade review."
    )
    return [
        {
            "rank": "1",
            "workstream": "history_refresh",
            "status": "DONE",
            "next_action": "Keep RKPK daily archive refresh current; treat the active Korean local day as partial until at least 24 observations arrive.",
        },
        {
            "rank": "2",
            "workstream": "market_history_refresh",
            "status": "DONE",
            "next_action": "Keep Busan Gamma series refresh current; do not rely on the stale SQLite snapshot alone.",
        },
        {
            "rank": "3",
            "workstream": "settlement_passport",
            "status": "DONE_WU_WEB",
            "next_action": "Use WU-web v1 airport historical observations for Busan closeout; keep WU v3 daily-summary only as a mismatch comparator.",
        },
        {
            "rank": "4",
            "workstream": "nearby_qc",
            "status": "WATCH",
            "next_action": "Use RKTN and RJDT as regional context only; do not let either confirm RKPK settlement temperature.",
        },
        {
            "rank": "5",
            "workstream": "shadow_journal",
            "status": journal_status,
            "next_action": journal_next_action,
        },
    ]


def fmt_counter(counter: Dict[str, Any]) -> str:
    if not counter:
        return "none"
    return ", ".join(f"{key}={value}" for key, value in counter.items())


def render_passport(
    *,
    history: Dict[str, Any],
    market: Dict[str, Any],
    config: Dict[str, str],
    nearby_rows: Sequence[Dict[str, Any]],
    wu_iem_summary: Dict[str, Any],
    settlement_alignment: Dict[str, Any],
    wu_web_probe: Dict[str, Any],
    shadow_journal: Dict[str, Any],
) -> str:
    nearby_line = "; ".join(f"{row['icao']} {row['name']} {row['distance_km']} km ({row['status']})" for row in nearby_rows) or "none"
    if wu_web_probe.get("status") == "WU_WEB_MARKET_ALIGNED" and shadow_journal.get("status") in {
        "SEEDED_COLLECTING_FORWARD",
        "READY_FOR_MANUAL_TRADE_REVIEW",
    }:
        final_status = "BLOCKED_SHADOW_FORWARD_COLLECTION"
    elif wu_web_probe.get("status") == "WU_WEB_MARKET_ALIGNED":
        final_status = "BLOCKED_SHADOW_ONLY"
    elif str(settlement_alignment.get("status") or "").startswith("BLOCKED"):
        final_status = "BLOCKED_SOURCE_CONFLICT_SHADOW_ONLY"
    else:
        final_status = "BLOCKED_SHADOW_ONLY"
    return "\n".join(
        [
            "# Busan / RKPK Readiness Passport",
            "",
            f"- Generated: `{date.today().isoformat()}`.",
            f"- Final readiness status: `{final_status}`.",
            "- Trading posture: `shadow/research only`; do not enable execution or trade alerts.",
            "",
            "## Evidence Snapshot",
            "",
            f"- Config: station `{config['station_status']}`, alerts `{config['alert_status']}`, nearby radius `{config['nearby_radius']}`.",
            f"- History: `{history['status']}`; hourly rows `{history['hourly_rows']}`, daily rows `{history['daily_rows']}`, range `{history['first_date']}` to `{history['latest_date']}`.",
            f"- Complete local days: `{history['full_days']}`; short/partial days `{history['short_days']}`; latest complete local day `{history['latest_complete_date']}`.",
            f"- Market research: `{market['status']}`; Busan city-days `{market['city_days']}`, dated range `{market['first_date']}` to `{market['latest_date']}`.",
            f"- Winner positions: {fmt_counter(market['positions'])}; tail-like rate `{market['tail_like_rate']}`.",
            f"- Settlement source hints in market history: {fmt_counter(market['source_hints'])}.",
            f"- Nearby candidates: {nearby_line}.",
            f"- Legacy WU v3 vs IEM comparator: `{wu_iem_summary.get('status')}`; sample `{wu_iem_summary.get('sample_size', 0)}`, bucket match rate `{wu_iem_summary.get('bucket_match_rate', 0.0)}`, max abs delta `{wu_iem_summary.get('max_abs_delta_c', 0.0)}°C`.",
            f"- Legacy market closeout alignment: `{settlement_alignment.get('status')}`; sample `{settlement_alignment.get('sample_size', 0)}`, market vs WU v3 `{settlement_alignment.get('market_wu_match_rate', 0.0)}`, market vs IEM/RKPK `{settlement_alignment.get('market_iem_match_rate', 0.0)}`.",
            f"- WU-web endpoint probe: `{wu_web_probe.get('status')}`; sample `{wu_web_probe.get('sample_size', 0)}`, market vs WU-web v1 `{wu_web_probe.get('market_wu_web_match_rate', 0.0)}`, WU-web v1 vs IEM/RKPK `{wu_web_probe.get('wu_web_iem_match_rate', 0.0)}`.",
            f"- Shadow journal: `{shadow_journal.get('status')}`; entries `{shadow_journal.get('entries', 0)}`, range `{shadow_journal.get('first_date', '')}` to `{shadow_journal.get('latest_date', '')}`, market vs WU-web v1 `{shadow_journal.get('market_wu_web_match_rate', 0.0)}`, forward snapshots `{shadow_journal.get('forward_snapshot_entries', 0)}`.",
            "- Strategy edge: `NO_APPROVED_CITY_STRATEGY`; Busan shadow signals exist, but trust filters still block trade use.",
            "",
            "## Readiness Gates",
            "",
            "| Gate | Status | Decision |",
            "| --- | --- | --- |",
            f"| Historical archive | `{history['status']}` | Usable for research; keep refresh alive and ignore partial current Korean local day for settlement. |",
            "| Nearby / upstream | `SPARSE` | RKTN/RJDT are useful context but not truth sources for RKPK. |",
            f"| Legacy WU v3 comparator | `{wu_iem_summary.get('status')}` | Do not use this endpoint for Busan closeout; keep it only as a known mismatch monitor. |",
            f"| Legacy market closeout alignment | `{settlement_alignment.get('status')}` | Confirms the v3 daily-summary endpoint is the wrong closeout source for Busan. |",
            f"| WU-web historical endpoint | `{wu_web_probe.get('status')}` | Prefer the WU-web v1 airport historical endpoint over the v3 daily-summary API for Busan closeout research. |",
            f"| Shadow journal | `{shadow_journal.get('status')}` | Closeout seed is useful, but forward forecast/live/market snapshots are still required before manual-trade review. |",
            "| Strategy edge | `NO_APPROVED_CITY_STRATEGY` | Keep Busan as shadow until forward closeout and pricing evidence mature. |",
            f"| Alert/execution | `{config['alert_status']}` | Keep Busan out of trading alerts until shadow evidence matures. |",
            "",
            "## Upgrade Plan",
            "",
            "1. Keep daily RKPK archive refresh current; mark the active Korean local day as partial.",
            "2. Keep Busan Gamma market history refreshed beyond the local SQLite snapshot.",
            "3. Use the WU-web v1 airport historical endpoint as the Busan closeout pipeline; keep the v3 daily-summary API as a known mismatch comparator.",
            "4. Treat RKTN/RJDT as regional context only; require RKPK/WU to dominate closeout.",
            "5. Continue the shadow journal for 20-50 forward Busan market days before manual-trade review.",
            "",
        ]
    )


def build_outputs(*, fetch_wu: bool = False) -> Dict[str, Path]:
    hourly_rows = read_csv(HOURLY_PATH)
    daily_rows = read_csv(DAILY_PATH)
    market_rows = read_jsonl(MARKET_RESEARCH_PATH)
    history = summarize_history(hourly_rows, daily_rows)
    market = summarize_market(market_rows)
    config = summarize_config()
    nearby_rows = build_nearby_rows()
    if fetch_wu:
        wu_iem_rows = build_wu_iem_comparison(daily_rows, fetch_wu_payload())
    elif WU_IEM_COMPARISON_PATH.exists():
        wu_iem_rows = read_csv(WU_IEM_COMPARISON_PATH)
    else:
        wu_iem_rows = []
    wu_iem_summary = summarize_wu_iem_comparison(wu_iem_rows)
    settlement_alignment_rows = build_market_settlement_alignment(market_rows, wu_iem_rows)
    settlement_alignment = summarize_market_settlement_alignment(settlement_alignment_rows)
    wu_web_probe = summarize_wu_web_probe(read_csv(WU_WEB_PROBE_PATH))
    shadow_journal = summarize_shadow_journal(read_csv(SHADOW_JOURNAL_PATH))
    shadow_plan_rows = build_shadow_plan_rows(shadow_journal)

    write_csv(NEARBY_CANDIDATES_PATH, nearby_rows, ["icao", "name", "lat", "lon", "distance_km", "role", "status", "caveat"])
    write_csv(SHADOW_PLAN_PATH, shadow_plan_rows, ["rank", "workstream", "status", "next_action"])
    if wu_iem_rows:
        write_csv(
            WU_IEM_COMPARISON_PATH,
            wu_iem_rows,
            ["local_date", "wu_max_c", "iem_rkpk_max_c", "delta_wu_minus_iem_c", "wu_bucket", "iem_bucket", "bucket_match", "iem_observation_count"],
        )
    write_csv(
        SETTLEMENT_ALIGNMENT_PATH,
        settlement_alignment_rows,
        [
            "local_date",
            "market_winning_bucket",
            "winning_bucket_label",
            "winning_label_mode",
            "wu_api_bucket",
            "iem_rkpk_bucket",
            "market_matches_wu_api",
            "market_matches_iem_rkpk",
            "iem_observation_count",
        ],
    )
    PASSPORT_PATH.write_text(
        render_passport(
            history=history,
            market=market,
            config=config,
            nearby_rows=nearby_rows,
            wu_iem_summary=wu_iem_summary,
            settlement_alignment=settlement_alignment,
            wu_web_probe=wu_web_probe,
            shadow_journal=shadow_journal,
        ),
        encoding="utf-8",
    )
    return {
        "passport": PASSPORT_PATH,
        "nearby_candidates": NEARBY_CANDIDATES_PATH,
        "shadow_plan": SHADOW_PLAN_PATH,
        "wu_iem_comparison": WU_IEM_COMPARISON_PATH,
        "settlement_alignment": SETTLEMENT_ALIGNMENT_PATH,
        "wu_web_probe": WU_WEB_PROBE_PATH,
        "shadow_journal": SHADOW_JOURNAL_PATH,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Busan/RKPK readiness evidence artifacts.")
    parser.add_argument("--fetch-wu", action="store_true", help="Fetch live WU daily-summary payload before rendering.")
    args = parser.parse_args()
    outputs = build_outputs(fetch_wu=bool(args.fetch_wu))
    for name, path in outputs.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
