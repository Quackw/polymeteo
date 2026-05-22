#!/usr/bin/env python3
from __future__ import annotations

"""Summarize Shenzhen WU source identity conflicts from local closeout evidence."""

import csv
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
POLYMARKET_EVENTS_PATH = BASE_DIR / "data" / "shenzhen" / "raw" / "polymarket_shenzhen_series_events.json"
WU_PROBE_PATH = ANALYSIS_DIR / "shenzhen_wu_web_settlement_probe.csv"
RAW_WU_SAMPLE_PATH = BASE_DIR / "data" / "shenzhen" / "raw" / "wu_web_zgsz_2026-05-14.json"
REPORT_PATH = ANALYSIS_DIR / "shenzhen_wu_source_conflict.md"


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def read_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def bool_rate(rows: Sequence[Dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def dominant(rows: Sequence[Dict[str, Any]], key: str) -> tuple[str, int, float]:
    values = [str(row.get(key) or "").strip() for row in rows if str(row.get(key) or "").strip()]
    if not values:
        return "", 0, 0.0
    value, count = Counter(values).most_common(1)[0]
    return value, count, round(count / len(values), 3)


def market_resolution_source() -> Dict[str, str]:
    payload = read_json(POLYMARKET_EVENTS_PATH)
    events = [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []
    event = max(events, key=lambda item: str(item.get("eventDate") or item.get("endDate") or item.get("createdAt") or "")) if events else {}
    description = str(event.get("description") or "")
    return {
        "title": str(event.get("title") or "Highest temperature in Shenzhen"),
        "resolution_source": str(event.get("resolutionSource") or ""),
        "description_excerpt": " ".join(description.split())[:600],
    }


def raw_wu_sample() -> Dict[str, Any]:
    payload = read_json(RAW_WU_SAMPLE_PATH)
    if not isinstance(payload, dict):
        return {}
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    names = Counter(str(item.get("obs_name") or "") for item in observations if item.get("obs_name"))
    ids = Counter(str(item.get("obs_id") or item.get("key") or "") for item in observations if item.get("obs_id") or item.get("key"))
    temps = [item.get("temp") for item in observations if isinstance(item.get("temp"), (int, float))]
    return {
        "metadata_location_id": metadata.get("location_id", ""),
        "metadata_status_code": metadata.get("status_code", ""),
        "observation_count": len(observations),
        "dominant_obs_name": names.most_common(1)[0][0] if names else "",
        "dominant_obs_id": ids.most_common(1)[0][0] if ids else "",
        "max_temp_c": max(temps) if temps else "",
    }


def recent_examples(rows: Sequence[Dict[str, str]], limit: int = 12) -> List[Dict[str, str]]:
    dated = sorted([row for row in rows if row.get("local_date")], key=lambda row: row["local_date"])
    return [
        {
            "date": row.get("local_date", ""),
            "market": row.get("market_winning_bucket", ""),
            "wu_bucket_c": row.get("wu_web_v1_bucket_c", ""),
            "wu_v3_icao_c": row.get("wu_v3_icao_zgsz_bucket_c", ""),
            "iem_bucket_c": row.get("iem_bucket_c", ""),
            "market_wu": row.get("market_matches_wu_web_v1", ""),
            "market_v3": row.get("market_matches_wu_v3_icao_zgsz", ""),
            "market_iem": row.get("market_matches_iem_zgsz", ""),
            "wu_iem": row.get("wu_web_matches_iem", ""),
        }
        for row in dated[-limit:]
    ]


def render_table(rows: Sequence[Dict[str, str]], fields: Sequence[str]) -> List[str]:
    lines = ["| " + " | ".join(fields) + " |", "| " + " | ".join("---" for _ in fields) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(field, "")) for field in fields) + " |")
    return lines


def build_report() -> Path:
    rows = read_csv(WU_PROBE_PATH)
    source = market_resolution_source()
    sample = raw_wu_sample()
    dominant_obs_name, dominant_count, dominant_rate = dominant(rows, "wu_web_v1_obs_name")
    market_wu_matches, market_wu_sample, market_wu_rate = bool_rate(rows, "market_matches_wu_web_v1")
    market_v3_matches, market_v3_sample, market_v3_rate = bool_rate(rows, "market_matches_wu_v3_icao_zgsz")
    market_iem_matches, market_iem_sample, market_iem_rate = bool_rate(rows, "market_matches_iem_zgsz")
    wu_iem_matches, wu_iem_sample, wu_iem_rate = bool_rate(rows, "wu_web_matches_iem")
    wu_v3_matches, wu_v3_sample, wu_v3_rate = bool_rate(rows, "wu_web_matches_wu_v3_icao_zgsz")
    status = "BLOCKED_SOURCE_ID_CONFLICT" if dominant_obs_name and "shenzhen" not in dominant_obs_name.lower() and "bao" not in dominant_obs_name.lower() else "REVIEW"

    lines = [
        "# Shenzhen WU Source Conflict",
        "",
        f"- Generated: `{date.today().isoformat()}`.",
        f"- Status: `{status}`.",
        "- Trading decision: keep Shenzhen `shadow/research only`; do not enable alerts or execution.",
        "",
        "## Declared Market Source",
        "",
        f"- Polymarket title: `{source['title']}`.",
        f"- Resolution source URL: `{source['resolution_source']}`.",
        f"- Description excerpt: {source['description_excerpt']}",
        "",
        "## Endpoint Identity Evidence",
        "",
        f"- Sample WU v1 metadata location id: `{sample.get('metadata_location_id', '')}`.",
        f"- Sample WU v1 dominant obs: `{sample.get('dominant_obs_name', '')}` / `{sample.get('dominant_obs_id', '')}`.",
        f"- Probe dominant obs across settled sample: `{dominant_obs_name}` in `{dominant_count}/{len(rows)}` rows (`{dominant_rate}`).",
        "",
        "## Settlement Alignment",
        "",
        f"- Market vs WU v1: `{market_wu_matches}/{market_wu_sample}` (`{market_wu_rate}`).",
        f"- Market vs WU v3 ICAO/ZGSZ: `{market_v3_matches}/{market_v3_sample}` (`{market_v3_rate}`).",
        f"- Market vs IEM ZGSZ: `{market_iem_matches}/{market_iem_sample}` (`{market_iem_rate}`).",
        f"- WU v1 vs IEM ZGSZ: `{wu_iem_matches}/{wu_iem_sample}` (`{wu_iem_rate}`).",
        f"- WU v1 vs WU v3 ICAO/ZGSZ: `{wu_v3_matches}/{wu_v3_sample}` (`{wu_v3_rate}`).",
        "",
        "## Recent Probe Rows",
        "",
        *render_table(recent_examples(rows), ["date", "market", "wu_bucket_c", "wu_v3_icao_c", "iem_bucket_c", "market_wu", "market_v3", "market_iem", "wu_iem"]),
        "",
        "## Read",
        "",
        "- Polymarket declares Shenzhen Bao'an/ZGSZ on Wunderground.",
        "- The local WU v1 historical endpoint currently used for `ZGSZ:9:CN` resolves to `Lau Fau Shan`, not Shenzhen Bao'an.",
        "- The market aligns with that WU v1 feed more often than with WU v3 ICAO/ZGSZ or IEM/ZGSZ, so it is the closest current Polymarket closeout proxy.",
        "- The source identity conflict is still too large for trading permission; use WU v1 only for shadow closeout research until rendered WU-page capture proves the same table.",
        "",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    return REPORT_PATH


def main() -> None:
    print(build_report())


if __name__ == "__main__":
    main()
