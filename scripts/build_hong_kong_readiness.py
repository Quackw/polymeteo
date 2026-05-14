#!/usr/bin/env python3
from __future__ import annotations

"""Build Hong Kong/HKO shadow-readiness evidence artifacts."""

import argparse
import csv
import json
import math
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


REPO_ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = REPO_ROOT / "reports" / "analysis"
BOT_PATH = REPO_ROOT / "polymeteo_unified.py"
MARKET_RESEARCH_PATH = REPO_ROOT / "data" / "weather_city_day_research.jsonl"

HKO_DAILY_PATH = ANALYSIS_DIR / "HKO_daily_max_series.csv"
HKA_DAILY_PATH = ANALYSIS_DIR / "HKA_daily_max_series.csv"
VHHH_HOURLY_PATH = ANALYSIS_DIR / "VHHH_hourly_archive.csv"
VHHH_DAILY_PATH = ANALYSIS_DIR / "VHHH_daily_max_series.csv"
SOURCE_COMPARISON_PATH = ANALYSIS_DIR / "hong_kong_hko_hka_source_comparison.csv"
SHADOW_JOURNAL_PATH = ANALYSIS_DIR / "hong_kong_shadow_journal.csv"
PASSPORT_PATH = ANALYSIS_DIR / "hong_kong_readiness_passport.md"
NEARBY_CANDIDATES_PATH = ANALYSIS_DIR / "hong_kong_nearby_candidates.csv"
SHADOW_PLAN_PATH = ANALYSIS_DIR / "hong_kong_shadow_upgrade_plan.csv"

HKO_LAT = 22.3022
HKO_LON = 114.1742

NEARBY_CANDIDATES: Sequence[Dict[str, Any]] = (
    {
        "station": "HKO",
        "name": "Hong Kong Observatory",
        "lat": 22.3022,
        "lon": 114.1742,
        "role": "settlement_truth",
        "status": "PRIMARY_SETTLEMENT_SOURCE",
        "caveat": "Use Daily Extract Absolute Daily Max for closeout.",
    },
    {
        "station": "HKA/VHHH",
        "name": "Hong Kong International Airport",
        "lat": 22.309,
        "lon": 113.915,
        "role": "airport_live_qm_support",
        "status": "SUPPORT_ONLY",
        "caveat": "Airport bucket can diverge from HKO; do not use as settlement truth.",
    },
    {
        "station": "ZGSZ",
        "name": "Shenzhen Bao'an",
        "lat": 22.6393,
        "lon": 113.8107,
        "role": "upstream_regional_heat_context",
        "status": "SPARSE_CONTEXT_ONLY",
        "caveat": "Useful for Pearl River Delta heat regime, not for Hong Kong closeout.",
    },
    {
        "station": "VMMC",
        "name": "Macau International Airport",
        "lat": 22.1496,
        "lon": 113.5916,
        "role": "marine_regional_context",
        "status": "SPARSE_CONTEXT_ONLY",
        "caveat": "Useful for regional marine air-mass checks, not for Hong Kong closeout.",
    },
)


def safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text.lower() in {"m", "nan", "none", "null"}:
        return None
    try:
        parsed = float(text)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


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
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def bool_rate(rows: Sequence[Dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return radius_km * 2 * math.asin(math.sqrt(a))


def summarize_daily(rows: Sequence[Dict[str, str]], *, min_rows: int = 30) -> Dict[str, Any]:
    dates = [str(row.get("local_date") or "") for row in rows if row.get("local_date")]
    usable = [row for row in rows if safe_float(row.get("daily_max_c")) is not None]
    return {
        "rows": len(rows),
        "usable_rows": len(usable),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "status": "OK" if len(usable) >= min_rows else "WATCH",
    }


def summarize_vhhh_history(hourly_rows: Sequence[Dict[str, str]], daily_rows: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    dates = [str(row.get("local_date") or "") for row in daily_rows if row.get("local_date")]
    full_days = [row for row in daily_rows if int(safe_float(row.get("observation_count")) or 0) >= 24]
    return {
        "hourly_rows": len(hourly_rows),
        "daily_rows": len(daily_rows),
        "full_days": len(full_days),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "latest_complete_date": full_days[-1].get("local_date", "") if full_days else "",
        "status": "OK" if len(full_days) >= 30 else "WATCH",
    }


def summarize_market(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    scoped = [row for row in rows if str(row.get("city") or row.get("raw_city") or "") == "Hong Kong"]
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
        "status": "OK" if len(scoped) >= 30 else "WATCH",
    }


def summarize_source_comparison(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    matches, sample, rate = bool_rate(rows, "bucket_match")
    deltas = [abs(float(row["delta_hko_minus_hka_c"])) for row in rows if str(row.get("delta_hko_minus_hka_c") or "")]
    return {
        "status": "AIRPORT_NOT_SETTLEMENT_SAFE" if sample and rate < 0.95 else "WATCH",
        "sample": sample,
        "hko_hka_matches": matches,
        "hko_hka_match_rate": rate,
        "max_abs_delta_c": round(max(deltas), 1) if deltas else 0.0,
        "mean_abs_delta_c": round(sum(deltas) / len(deltas), 2) if deltas else 0.0,
    }


def summarize_shadow_journal(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    dates = sorted(str(row.get("local_date") or "") for row in rows if row.get("local_date"))
    hko_matches, hko_sample, hko_rate = bool_rate(rows, "market_matches_hko_daily_extract")
    hka_matches, hka_sample, hka_rate = bool_rate(rows, "market_matches_hka_airport")
    hko_hka_matches, hko_hka_sample, hko_hka_rate = bool_rate(rows, "hko_matches_hka_airport")
    forward_entries = [
        row
        for row in rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    if hko_sample >= 30 and hko_rate >= 0.95 and len(forward_entries) >= 20:
        status = "READY_FOR_MANUAL_TRADE_REVIEW"
    elif hko_sample >= 20 and hko_rate >= 0.95:
        status = "SEEDED_COLLECTING_FORWARD"
    elif hko_sample:
        status = "COLLECTING_REVIEW_REQUIRED"
    else:
        status = "MISSING"
    return {
        "status": status,
        "entries": len(rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "market_hko_matches": hko_matches,
        "market_hko_sample": hko_sample,
        "market_hko_match_rate": hko_rate,
        "market_hka_matches": hka_matches,
        "market_hka_sample": hka_sample,
        "market_hka_match_rate": hka_rate,
        "hko_hka_matches": hko_hka_matches,
        "hko_hka_sample": hko_hka_sample,
        "hko_hka_match_rate": hko_hka_rate,
        "forward_snapshot_entries": len(forward_entries),
    }


def summarize_config() -> Dict[str, str]:
    text = BOT_PATH.read_text(encoding="utf-8") if BOT_PATH.exists() else ""
    alert_block = ""
    marker = "TELEGRAM_ALERT_ICAOS = ("
    if marker in text:
        after = text.split(marker, 1)[1]
        alert_block = after.split(")", 1)[0]
    active_block = ""
    active_marker = "TELEGRAM_ACTIVE_ICAOS = ("
    if active_marker in text:
        after = text.split(active_marker, 1)[1]
        active_block = after.split(")", 1)[0]
    return {
        "station_status": "SHADOW_CONFIGURED" if '"HKO": {' in text and '"shadow_mode":      True' in text else "MISSING",
        "alert_status": "GATED" if '"HKO"' not in alert_block else "ALERT_ENABLED",
        "ui_status": "ACTIVE_SHADOW_COLLECTION" if '"HKO"' in active_block and '"HKO"' not in alert_block else ("SUPPORT_COMMAND_ONLY" if '"HKO"' not in active_block else "UI_ACTIVE"),
        "support_airport": "VHHH" if '"support_hourly_icao": "VHHH"' in text else "MISSING",
    }


def build_nearby_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for candidate in NEARBY_CANDIDATES:
        row = dict(candidate)
        row["distance_km"] = round(haversine_km(HKO_LAT, HKO_LON, float(row["lat"]), float(row["lon"])), 1)
        rows.append(row)
    return rows


def build_shadow_plan_rows(shadow_journal: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    shadow_journal = shadow_journal or {}
    journal_entries = int(safe_float(shadow_journal.get("entries")) or 0)
    return [
        {
            "rank": "1",
            "workstream": "settlement_history",
            "status": "DONE" if HKO_DAILY_PATH.exists() else "TODO",
            "next_action": "Keep HKO Daily Extract refreshed; active Hong Kong day stays partial until HKO publishes finalized Daily Extract.",
        },
        {
            "rank": "2",
            "workstream": "airport_support_qm",
            "status": "DONE" if VHHH_HOURLY_PATH.exists() else "TODO",
            "next_action": "Use VHHH/HKA only for live context and Quant Memory features, not settlement closeout.",
        },
        {
            "rank": "3",
            "workstream": "source_conflict",
            "status": "DONE" if SOURCE_COMPARISON_PATH.exists() else "TODO",
            "next_action": "Monitor HKO-HKA bucket divergence; this is the guardrail against airport-source mistakes.",
        },
        {
            "rank": "4",
            "workstream": "market_history_refresh",
            "status": "DONE" if market_history_seeded() else "TODO",
            "next_action": "Keep Hong Kong Gamma market history current beyond stale local rows.",
        },
        {
            "rank": "5",
            "workstream": "shadow_journal",
            "status": "SEEDED" if journal_entries else "TODO",
            "next_action": (
                f"Journal seeded with {journal_entries} HKO closeout rows; now collect 20-50 forward forecast/live/market snapshots before manual-trade review."
                if journal_entries
                else "Join settled market buckets to HKO Daily Extract, then collect forward forecast/live/market snapshots."
            ),
        },
    ]


def market_history_seeded() -> bool:
    rows = [row for row in read_jsonl(MARKET_RESEARCH_PATH) if str(row.get("city") or row.get("raw_city") or "") == "Hong Kong"]
    return len(rows) >= 30


def fmt_counter(counter: Dict[str, Any]) -> str:
    if not counter:
        return "none"
    return ", ".join(f"{key}={value}" for key, value in counter.items())


def render_passport(
    *,
    hko_history: Dict[str, Any],
    hka_history: Dict[str, Any],
    vhhh_history: Dict[str, Any],
    market: Dict[str, Any],
    config: Dict[str, str],
    nearby_rows: Sequence[Dict[str, Any]],
    source_comparison: Dict[str, Any],
    shadow_journal: Dict[str, Any],
) -> str:
    nearby_line = "; ".join(f"{row['station']} {row['name']} {row['distance_km']} km ({row['status']})" for row in nearby_rows) or "none"
    if shadow_journal.get("status") == "READY_FOR_MANUAL_TRADE_REVIEW":
        final_status = "BLOCKED_MANUAL_REVIEW_REQUIRED"
    elif shadow_journal.get("status") == "SEEDED_COLLECTING_FORWARD":
        final_status = "BLOCKED_SHADOW_FORWARD_COLLECTION"
    elif shadow_journal.get("status") == "COLLECTING_REVIEW_REQUIRED":
        final_status = "BLOCKED_CLOSEOUT_REVIEW_REQUIRED"
    else:
        final_status = "BLOCKED_SHADOW_ONLY"

    return "\n".join(
        [
            "# Hong Kong / HKO Readiness Passport",
            "",
            f"- Generated: `{date.today().isoformat()}`.",
            f"- Final readiness status: `{final_status}`.",
            "- Trading posture: `shadow/research only`; do not enable execution or trade alerts.",
            "",
            "## Evidence Snapshot",
            "",
            f"- Config: station `{config['station_status']}`, alerts `{config['alert_status']}`, UI `{config['ui_status']}`, support airport `{config['support_airport']}`.",
            f"- HKO settlement history: `{hko_history['status']}`; rows `{hko_history['usable_rows']}`, range `{hko_history['first_date']}` to `{hko_history['latest_date']}`.",
            f"- HKA airport comparator: `{hka_history['status']}`; rows `{hka_history['usable_rows']}`, range `{hka_history['first_date']}` to `{hka_history['latest_date']}`.",
            f"- VHHH airport QM support: `{vhhh_history['status']}`; hourly rows `{vhhh_history['hourly_rows']}`, daily rows `{vhhh_history['daily_rows']}`, latest complete `{vhhh_history['latest_complete_date']}`.",
            f"- HKO vs HKA source comparison: `{source_comparison['status']}`; sample `{source_comparison['sample']}`, bucket match rate `{source_comparison['hko_hka_match_rate']}`, max abs delta `{source_comparison['max_abs_delta_c']} C`.",
            f"- Market research: `{market['status']}`; Hong Kong city-days `{market['city_days']}`, dated range `{market['first_date']}` to `{market['latest_date']}`.",
            f"- Winner positions: {fmt_counter(market['positions'])}; tail-like rate `{market['tail_like_rate']}`.",
            f"- Settlement source hints in market history: {fmt_counter(market['source_hints'])}.",
            f"- Nearby candidates: {nearby_line}.",
            f"- Shadow journal: `{shadow_journal.get('status')}`; entries `{shadow_journal.get('entries', 0)}`, range `{shadow_journal.get('first_date', '')}` to `{shadow_journal.get('latest_date', '')}`, market vs HKO `{shadow_journal.get('market_hko_match_rate', 0.0)}`, market vs HKA `{shadow_journal.get('market_hka_match_rate', 0.0)}`, forward snapshots `{shadow_journal.get('forward_snapshot_entries', 0)}`.",
            "",
            "## Readiness Gates",
            "",
            "| Gate | Status | Decision |",
            "| --- | --- | --- |",
            f"| Settlement source | `{hko_history['status']}` | HKO Daily Extract is the closeout truth. |",
            f"| Airport comparator | `{source_comparison['status']}` | VHHH/HKA cannot replace HKO for settlement. |",
            f"| QM support | `{vhhh_history['status']}` | VHHH can support intraday context once enough hourly rows exist. |",
            f"| Market history | `{market['status']}` | Use only after source hints and HKO closeout are joined. |",
            f"| Shadow journal | `{shadow_journal.get('status')}` | Forward forecast/live/market snapshots are required before manual-trade review. |",
            f"| Alert/execution | `{config['alert_status']}` | Keep Hong Kong out of trading alerts. |",
            "",
            "## Upgrade Plan",
            "",
            "1. Keep HKO Daily Extract refreshed after each Hong Kong day closes.",
            "2. Keep VHHH hourly history current for QM/support, while treating it as non-settlement.",
            "3. Refresh Hong Kong Gamma market history daily and join closed buckets to HKO truth.",
            "4. Record forward forecast/live/market snapshots for 20-50 Hong Kong days.",
            "5. Only after clean forward evidence, run a manual trade-permission review.",
            "",
        ]
    )


def build_outputs() -> Dict[str, Path]:
    hko_rows = read_csv(HKO_DAILY_PATH)
    hka_rows = read_csv(HKA_DAILY_PATH)
    vhhh_hourly_rows = read_csv(VHHH_HOURLY_PATH)
    vhhh_daily_rows = read_csv(VHHH_DAILY_PATH)
    market_rows = read_jsonl(MARKET_RESEARCH_PATH)
    comparison_rows = read_csv(SOURCE_COMPARISON_PATH)
    journal_rows = read_csv(SHADOW_JOURNAL_PATH)

    hko_history = summarize_daily(hko_rows)
    hka_history = summarize_daily(hka_rows)
    vhhh_history = summarize_vhhh_history(vhhh_hourly_rows, vhhh_daily_rows)
    market = summarize_market(market_rows)
    config = summarize_config()
    nearby_rows = build_nearby_rows()
    source_comparison = summarize_source_comparison(comparison_rows)
    shadow_journal = summarize_shadow_journal(journal_rows)
    shadow_plan_rows = build_shadow_plan_rows(shadow_journal)

    write_csv(NEARBY_CANDIDATES_PATH, nearby_rows, ["station", "name", "lat", "lon", "distance_km", "role", "status", "caveat"])
    write_csv(SHADOW_PLAN_PATH, shadow_plan_rows, ["rank", "workstream", "status", "next_action"])
    PASSPORT_PATH.write_text(
        render_passport(
            hko_history=hko_history,
            hka_history=hka_history,
            vhhh_history=vhhh_history,
            market=market,
            config=config,
            nearby_rows=nearby_rows,
            source_comparison=source_comparison,
            shadow_journal=shadow_journal,
        ),
        encoding="utf-8",
    )
    return {
        "passport": PASSPORT_PATH,
        "nearby_candidates": NEARBY_CANDIDATES_PATH,
        "shadow_plan": SHADOW_PLAN_PATH,
        "source_comparison": SOURCE_COMPARISON_PATH,
        "shadow_journal": SHADOW_JOURNAL_PATH,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Hong Kong/HKO readiness evidence artifacts.")
    parser.parse_args()
    outputs = build_outputs()
    for name, path in outputs.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
