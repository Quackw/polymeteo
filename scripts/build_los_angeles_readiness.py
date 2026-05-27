#!/usr/bin/env python3
from __future__ import annotations

"""Build Los Angeles/KLAX shadow-readiness evidence artifacts."""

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

HOURLY_PATH = ANALYSIS_DIR / "KLAX_hourly_archive.csv"
DAILY_PATH = ANALYSIS_DIR / "KLAX_daily_max_series.csv"
MARKET_REFRESH_PATH = ANALYSIS_DIR / "los_angeles_market_history_refresh.csv"
WU_WEB_PROBE_PATH = ANALYSIS_DIR / "los_angeles_wu_web_settlement_probe.csv"
SHADOW_JOURNAL_PATH = ANALYSIS_DIR / "los_angeles_shadow_journal.csv"
PASSPORT_PATH = ANALYSIS_DIR / "los_angeles_readiness_passport.md"
NEARBY_CANDIDATES_PATH = ANALYSIS_DIR / "los_angeles_nearby_candidates.csv"
SHADOW_PLAN_PATH = ANALYSIS_DIR / "los_angeles_shadow_upgrade_plan.csv"

KLAX_LAT = 33.9425
KLAX_LON = -118.4081

CITY_ALIASES = {"LA", "Los Angeles"}

NEARBY_CANDIDATES: Sequence[Dict[str, Any]] = (
    {
        "icao": "KLAX",
        "name": "Los Angeles International",
        "lat": 33.9425,
        "lon": -118.4081,
        "role": "settlement_truth_airport",
        "status": "PRIMARY_SETTLEMENT_SOURCE",
        "caveat": "Use WU KLAX whole-degree Fahrenheit historical max for closeout.",
    },
    {
        "icao": "KCQT",
        "name": "Los Angeles / USC Campus",
        "lat": 34.0236,
        "lon": -118.2912,
        "role": "urban_heat_support",
        "status": "SUPPORT_ONLY",
        "caveat": "Useful for LA basin heat, but not Polymarket settlement truth.",
    },
    {
        "icao": "KBUR",
        "name": "Burbank",
        "lat": 34.2007,
        "lon": -118.3587,
        "role": "valley_support_airport",
        "status": "SUPPORT_ONLY",
        "caveat": "Warmer inland/valley context; can overstate KLAX during marine layer days.",
    },
    {
        "icao": "KLGB",
        "name": "Long Beach",
        "lat": 33.8177,
        "lon": -118.1516,
        "role": "coastal_support_airport",
        "status": "SUPPORT_ONLY",
        "caveat": "Coastal support only; useful for marine-layer persistence checks.",
    },
    {
        "icao": "KVNY",
        "name": "Van Nuys",
        "lat": 34.2098,
        "lon": -118.4899,
        "role": "valley_heat_context",
        "status": "CONTEXT_ONLY",
        "caveat": "Valley heat context only; not settlement truth.",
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


def summarize_history(hourly_rows: Sequence[Dict[str, str]], daily_rows: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    dates = [str(row.get("local_date") or "") for row in daily_rows if row.get("local_date")]
    full_days = [row for row in daily_rows if int(safe_float(row.get("observation_count")) or 0) >= 24]
    return {
        "hourly_rows": len(hourly_rows),
        "daily_rows": len(daily_rows),
        "full_days": len(full_days),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "latest_complete_date": full_days[-1].get("local_date", "") if full_days else "",
        "status": "OK" if len(full_days) >= 365 else ("WATCH" if len(full_days) >= 30 else "MISSING"),
    }


def summarize_market(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    scoped = [row for row in rows if str(row.get("city") or row.get("raw_city") or "") in CITY_ALIASES]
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


def summarize_wu_web_probe(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    web_matches, web_sample, web_rate = bool_rate(rows, "market_matches_wu_web_v1")
    iem_matches, iem_sample, iem_rate = bool_rate(rows, "market_matches_iem_klax")
    web_iem_matches, web_iem_sample, web_iem_rate = bool_rate(rows, "wu_web_matches_iem")
    if not web_sample:
        status = "MISSING"
    elif web_sample >= 30 and web_rate >= 0.95:
        status = "WU_WEB_MARKET_ALIGNED"
    else:
        status = "WU_WEB_NEEDS_MORE_REVIEW"
    return {
        "status": status,
        "sample_size": web_sample,
        "market_wu_web_matches": web_matches,
        "market_wu_web_match_rate": web_rate,
        "market_iem_matches": iem_matches,
        "market_iem_sample": iem_sample,
        "market_iem_match_rate": iem_rate,
        "wu_web_iem_matches": web_iem_matches,
        "wu_web_iem_sample": web_iem_sample,
        "wu_web_iem_match_rate": web_iem_rate,
    }


def summarize_shadow_journal(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    dates = sorted(str(row.get("local_date") or "") for row in rows if row.get("local_date"))
    web_matches, web_sample, web_rate = bool_rate(rows, "market_matches_wu_web_v1")
    web_iem_matches, web_iem_sample, web_iem_rate = bool_rate(rows, "wu_web_matches_iem")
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
    if web_sample >= 30 and web_rate >= 0.95 and len(forward_entries) >= 20:
        status = "READY_FOR_MANUAL_TRADE_REVIEW"
    elif web_sample >= 30 and web_rate >= 0.95:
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
        "station_status": "SHADOW_CONFIGURED" if '"KLAX": {' in text and '"shadow_mode":      True' in text else "MISSING",
        "alert_status": "GATED" if '"KLAX"' not in alert_block else "ALERT_ENABLED",
        "ui_status": "ACTIVE_SHADOW_COLLECTION" if '"KLAX"' in active_block and '"KLAX"' not in alert_block else ("SUPPORT_COMMAND_ONLY" if '"KLAX"' not in active_block else "UI_ACTIVE"),
        "wu_location": "KLAX:9:US" if '"wu_location": "KLAX:9:US"' in text else "MISSING",
    }


def build_nearby_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for candidate in NEARBY_CANDIDATES:
        row = dict(candidate)
        row["distance_km"] = round(haversine_km(KLAX_LAT, KLAX_LON, float(row["lat"]), float(row["lon"])), 1)
        rows.append(row)
    return rows


def build_shadow_plan_rows(shadow_journal: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    shadow_journal = shadow_journal or {}
    journal_entries = int(safe_float(shadow_journal.get("entries")) or 0)
    return [
        {
            "rank": "1",
            "workstream": "klax_history",
            "status": "DONE" if DAILY_PATH.exists() else "TODO",
            "next_action": "Keep KLAX current-month IEM archive refreshed; use it as QM/support comparator.",
        },
        {
            "rank": "2",
            "workstream": "market_history_refresh",
            "status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",
            "next_action": "Keep LA Gamma series refresh current beyond stale local rows.",
        },
        {
            "rank": "3",
            "workstream": "wu_web_closeout",
            "status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",
            "next_action": "Use WU-web v1 KLAX whole-degree Fahrenheit endpoint for closeout research.",
        },
        {
            "rank": "4",
            "workstream": "shadow_journal",
            "status": "SEEDED" if journal_entries else "TODO",
            "next_action": (
                f"Journal seeded with {journal_entries} LA closeout rows; now collect 20-50 forward forecast/live/market snapshots before manual-trade review."
                if journal_entries
                else "Join settled market buckets to WU-web KLAX truth, then collect forward forecast/live/market snapshots."
            ),
        },
        {
            "rank": "5",
            "workstream": "americas_window",
            "status": "CANDIDATE",
            "next_action": "Use LA as the Pacific-window shadow candidate to cover late-night Kyiv hours.",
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
    elif wu_web_probe.get("status") == "WU_WEB_NEEDS_MORE_REVIEW":
        final_status = "BLOCKED_CLOSEOUT_REVIEW_REQUIRED"
    else:
        final_status = "BLOCKED_SHADOW_ONLY"
    return "\n".join(
        [
            "# LA / KLAX Readiness Passport",
            "",
            f"- Generated: `{date.today().isoformat()}`.",
            f"- Final readiness status: `{final_status}`.",
            "- Trading posture: `shadow/research only`; do not enable execution or trade alerts.",
            "- Portfolio role: `Pacific night-window shadow candidate` for late-night Kyiv coverage.",
            "",
            "## Evidence Snapshot",
            "",
            f"- Config: station `{config['station_status']}`, alerts `{config['alert_status']}`, UI `{config['ui_status']}`, WU location `{config['wu_location']}`.",
            f"- KLAX history: `{history['status']}`; hourly rows `{history['hourly_rows']}`, daily rows `{history['daily_rows']}`, range `{history['first_date']}` to `{history['latest_date']}`, latest complete `{history['latest_complete_date']}`.",
            f"- Market research: `{market['status']}`; LA city-days `{market['city_days']}`, dated range `{market['first_date']}` to `{market['latest_date']}`.",
            f"- Winner positions: {fmt_counter(market['positions'])}; tail-like rate `{market['tail_like_rate']}`.",
            f"- Settlement source hints in market history: {fmt_counter(market['source_hints'])}.",
            f"- Nearby candidates: {nearby_line}.",
            f"- WU-web endpoint probe: `{wu_web_probe.get('status')}`; sample `{wu_web_probe.get('sample_size', 0)}`, market vs WU-web v1 `{wu_web_probe.get('market_wu_web_match_rate', 0.0)}`, WU-web v1 vs IEM/KLAX `{wu_web_probe.get('wu_web_iem_match_rate', 0.0)}`.",
            f"- Shadow journal: `{shadow_journal.get('status')}`; entries `{shadow_journal.get('entries', 0)}`, range `{shadow_journal.get('first_date', '')}` to `{shadow_journal.get('latest_date', '')}`, market vs WU-web v1 `{shadow_journal.get('market_wu_web_match_rate', 0.0)}`, forward snapshots `{shadow_journal.get('forward_snapshot_entries', 0)}`.",
            "",
            "## Readiness Gates",
            "",
            "| Gate | Status | Decision |",
            "| --- | --- | --- |",
            f"| Historical archive | `{history['status']}` | KLAX archive is useful for QM/support and IEM sanity checks. |",
            "| Settlement source | `WU_WEB_KLAX_FAHRENHEIT` | Polymarket uses WU KLAX whole-degree Fahrenheit history. |",
            f"| WU-web historical endpoint | `{wu_web_probe.get('status')}` | Must remain aligned before LA can enter manual trade review. |",
            f"| Shadow journal | `{shadow_journal.get('status')}` | Forward forecast/live/market snapshots are required before manual-trade review. |",
            f"| Alert/execution | `{config['alert_status']}` | Keep LA out of trading alerts until shadow evidence matures. |",
            "",
            "## Upgrade Plan",
            "",
            "1. Keep KLAX IEM hourly/daily archive refreshed.",
            "2. Keep LA Gamma market history current.",
            "3. Use WU-web v1 KLAX whole-degree Fahrenheit endpoint as closeout truth.",
            "4. Treat KCQT/KBUR/KLGB/KVNY as support/context only.",
            "5. Collect 20-50 forward LA market days before manual-trade review.",
            "",
        ]
    )


def build_outputs() -> Dict[str, Path]:
    history = summarize_history(read_csv(HOURLY_PATH), read_csv(DAILY_PATH))
    market = summarize_market(read_jsonl(MARKET_RESEARCH_PATH))
    config = summarize_config()
    nearby_rows = build_nearby_rows()
    wu_web_probe = summarize_wu_web_probe(read_csv(WU_WEB_PROBE_PATH))
    shadow_journal = summarize_shadow_journal(read_csv(SHADOW_JOURNAL_PATH))
    shadow_plan_rows = build_shadow_plan_rows(shadow_journal)

    write_csv(NEARBY_CANDIDATES_PATH, nearby_rows, ["icao", "name", "lat", "lon", "distance_km", "role", "status", "caveat"])
    write_csv(SHADOW_PLAN_PATH, shadow_plan_rows, ["rank", "workstream", "status", "next_action"])
    PASSPORT_PATH.write_text(
        render_passport(
            history=history,
            market=market,
            config=config,
            nearby_rows=nearby_rows,
            wu_web_probe=wu_web_probe,
            shadow_journal=shadow_journal,
        ),
        encoding="utf-8",
    )
    return {
        "passport": PASSPORT_PATH,
        "nearby_candidates": NEARBY_CANDIDATES_PATH,
        "shadow_plan": SHADOW_PLAN_PATH,
        "wu_web_probe": WU_WEB_PROBE_PATH,
        "shadow_journal": SHADOW_JOURNAL_PATH,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Los Angeles/KLAX readiness evidence artifacts.")
    parser.parse_args()
    outputs = build_outputs()
    for name, path in outputs.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
