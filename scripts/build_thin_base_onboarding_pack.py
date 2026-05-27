#!/usr/bin/env python3
from __future__ import annotations

"""Build onboarding artifacts for thin-base weather cities.

This is a report-only bootstrap. It uses local market research rows and local
station daily archives to create a consistent market history, proxy closeout
journal, and readiness passport. It does not treat the proxy as settlement
proof and it never changes alerting, execution, or trading permissions.
"""

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402
from scripts.sync_shadow_forward_snapshots import apply_runtime_forward_snapshots_to_rows  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"

THIN_BASE_CITIES = {
    "KATL": {"city": "Atlanta", "slug": "atlanta", "unit": "F", "station": "Hartsfield-Jackson"},
    "KHOU": {"city": "Houston", "slug": "houston", "unit": "F", "station": "Hobby"},
    "KMIA": {"city": "Miami", "slug": "miami", "unit": "F", "station": "International"},
    "KORD": {"city": "Chicago", "slug": "chicago", "unit": "F", "station": "O'Hare"},
    "ZUUU": {"city": "Chengdu", "slug": "chengdu", "unit": "C", "station": "Shuangliu"},
}

MARKET_FIELDS = [
    "local_date",
    "city",
    "station",
    "bucket_count",
    "winning_bucket",
    "winning_position",
    "winning_slug",
    "source_hints",
    "yes_count",
    "no_count",
    "unknown_count",
]

JOURNAL_FIELDS = [
    "local_date",
    "city",
    "station",
    "journal_phase",
    "trade_permission",
    "settlement_source",
    "market_winning_bucket",
    "winning_label_mode",
    "winning_slug",
    "winning_position",
    "daily_max_c",
    "daily_max_display_unit",
    "daily_max_display_bucket",
    "daily_observation_count",
    "wu_web_v1_bucket",
    "wu_web_v1_status",
    "wu_web_v1_obs_name",
    "market_matches_wu_web_v1",
    "wu_web_matches_iem",
    "market_matches_daily_proxy",
    "closeout_status",
    "forecast_snapshot_status",
    "live_snapshot_status",
    "market_snapshot_status",
    "manual_review_status",
    "endpoint_url_redacted",
    "updated_at_utc",
    "operator_notes",
]

SUMMARY_FIELDS = [
    "icao",
    "city",
    "market_rows",
    "journal_rows",
    "proxy_matches",
    "proxy_sample",
    "proxy_match_rate",
    "forward_snapshot_entries",
    "status",
    "readiness_passport",
]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text.lower() in {"m", "nan", "none", "null"}:
        return None
    try:
        parsed = float(text)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def c_to_f(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    return None if parsed is None else parsed * 9.0 / 5.0 + 32.0


def whole(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    return None if parsed is None else int(round(parsed))


def label_bounds(label: Any) -> tuple[Optional[int], Optional[int], str]:
    text = str(label or "").lower().replace("°", "").replace("degrees", "")
    unit = "F" if "f" in text else "C" if "c" in text else ""
    numbers = [int(item) for item in re.findall(r"\d+", text)]
    if not numbers:
        return None, None, unit
    if "or below" in text or "below" in text or "or lower" in text:
        return None, numbers[0], unit
    if "or higher" in text or "higher" in text or "or above" in text:
        return numbers[0], None, unit
    if len(numbers) >= 2:
        return min(numbers[0], numbers[1]), max(numbers[0], numbers[1]), unit
    return numbers[0], numbers[0], unit


def bucket_matches_label(label: Any, bucket: Optional[int]) -> Optional[bool]:
    if bucket is None:
        return None
    low, high, _unit = label_bounds(label)
    if low is None and high is None:
        return None
    if low is None:
        return bucket <= int(high)
    if high is None:
        return bucket >= int(low)
    return int(low) <= bucket <= int(high)


def label_mode(label: Any) -> str:
    low, high, _unit = label_bounds(label)
    if low is None and high is None:
        return "unknown"
    if low is None:
        return "lower_boundary"
    if high is None:
        return "upper_boundary"
    return "exact" if low == high else "range"


def city_market_rows(city: str) -> list[dict[str, Any]]:
    rows = [
        row
        for row in read_jsonl(RESEARCH_PATH)
        if str(row.get("city") or row.get("raw_city") or "").strip().lower() == city.lower()
        and row.get("contract_date_iso")
    ]
    return sorted(rows, key=lambda row: str(row.get("contract_date_iso") or ""))


def daily_rows_by_date(icao: str) -> dict[str, dict[str, str]]:
    path = ANALYSIS_DIR / f"{icao}_daily_max_series.csv"
    return {str(row.get("local_date") or ""): row for row in read_csv(path) if row.get("local_date")}


def wu_probe_rows_by_date(slug: str) -> dict[str, dict[str, str]]:
    path = ANALYSIS_DIR / f"{slug}_wu_web_settlement_probe.csv"
    return {str(row.get("local_date") or ""): row for row in read_csv(path) if row.get("local_date")}


def market_history_rows(icao: str, meta: Mapping[str, str]) -> list[dict[str, Any]]:
    rows = []
    for row in city_market_rows(str(meta["city"])):
        rows.append(
            {
                "local_date": row.get("contract_date_iso", ""),
                "city": meta["city"],
                "station": icao,
                "bucket_count": row.get("bucket_count", ""),
                "winning_bucket": row.get("winning_bucket", ""),
                "winning_position": row.get("winning_position", ""),
                "winning_slug": row.get("winning_slug", ""),
                "source_hints": "|".join(str(item) for item in row.get("source_hints") or []),
                "yes_count": row.get("yes_count", ""),
                "no_count": row.get("no_count", ""),
                "unknown_count": row.get("unknown_count", ""),
            }
        )
    return rows


def build_journal_rows(icao: str, meta: Mapping[str, str]) -> list[dict[str, Any]]:
    daily = daily_rows_by_date(icao)
    wu_probe = wu_probe_rows_by_date(str(meta["slug"]))
    unit = str(meta["unit"])
    updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows: list[dict[str, Any]] = []
    for market in market_history_rows(icao, meta):
        local_date = str(market.get("local_date") or "")
        daily_row = daily.get(local_date, {})
        wu_row = wu_probe.get(local_date, {})
        daily_max_c = safe_float(daily_row.get("daily_max_c"))
        display_value = c_to_f(daily_max_c) if unit == "F" else daily_max_c
        display_bucket = whole(display_value)
        market_match = bucket_matches_label(market.get("winning_bucket"), display_bucket)
        market_wu = str(wu_row.get("market_matches_wu_web_v1") or "")
        wu_daily = str(wu_row.get("wu_web_matches_daily_archive") or "")
        if market_match is True:
            closeout_status = "proxy_daily_archive_match_source_proof_required"
        elif display_bucket is None:
            closeout_status = "missing_daily_archive_proxy"
        elif market_match is False:
            closeout_status = "proxy_daily_archive_mismatch_review"
        else:
            closeout_status = "proxy_daily_archive_unknown_review"
        rows.append(
            {
                "local_date": local_date,
                "city": meta["city"],
                "station": icao,
                "journal_phase": "thin_base_proxy_seed",
                "trade_permission": "shadow_only",
                "settlement_source": "LOCAL_DAILY_ARCHIVE_PROXY_NOT_CLOSEOUT_PROOF",
                "market_winning_bucket": market.get("winning_bucket", ""),
                "winning_label_mode": label_mode(market.get("winning_bucket")),
                "winning_slug": market.get("winning_slug", ""),
                "winning_position": market.get("winning_position", ""),
                "daily_max_c": "" if daily_max_c is None else f"{daily_max_c:.1f}",
                "daily_max_display_unit": unit,
                "daily_max_display_bucket": "" if display_bucket is None else str(display_bucket),
                "daily_observation_count": daily_row.get("observation_count", ""),
                "wu_web_v1_bucket": wu_row.get("wu_web_v1_bucket", ""),
                "wu_web_v1_status": wu_row.get("wu_web_v1_status", ""),
                "wu_web_v1_obs_name": wu_row.get("wu_web_v1_obs_name", ""),
                "market_matches_wu_web_v1": market_wu,
                "wu_web_matches_iem": wu_daily,
                "market_matches_daily_proxy": "" if market_match is None else str(bool(market_match)).lower(),
                "closeout_status": closeout_status,
                "forecast_snapshot_status": "missing_forward_runtime_snapshot",
                "live_snapshot_status": "missing_forward_runtime_snapshot",
                "market_snapshot_status": "settled_market_backfill",
                "manual_review_status": "not_reviewed",
                "endpoint_url_redacted": f"local://reports/analysis/{icao}_daily_max_series.csv",
                "updated_at_utc": updated_at,
                "operator_notes": "Proxy seed only; requires WU/source closeout proof before promotion.",
            }
        )
    merged, _runtime = apply_runtime_forward_snapshots_to_rows(
        rows,
        station=icao,
        city=str(meta["city"]),
        fields=JOURNAL_FIELDS,
        settlement_source="LOCAL_DAILY_ARCHIVE_PROXY_NOT_CLOSEOUT_PROOF",
    )
    return merged


def bool_rate(rows: Sequence[Mapping[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def summarize(icao: str, meta: Mapping[str, str], market_rows: Sequence[Mapping[str, Any]], journal_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    matches, sample, rate = bool_rate(journal_rows, "market_matches_daily_proxy")
    forward = [
        row
        for row in journal_rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    daily_count = len(daily_rows_by_date(icao))
    if not market_rows:
        status = "MISSING_MARKET_HISTORY"
    elif sample < 20 or daily_count < 30:
        status = "THIN_BASE_HISTORY_REQUIRED"
    elif rate < 0.9:
        status = "SOURCE_PROXY_MISMATCH_REVIEW"
    else:
        status = "SOURCE_PROOF_REQUIRED"
    return {
        "icao": icao,
        "city": meta["city"],
        "market_rows": len(market_rows),
        "journal_rows": len(journal_rows),
        "proxy_matches": matches,
        "proxy_sample": sample,
        "proxy_match_rate": rate,
        "forward_snapshot_entries": len(forward),
        "daily_archive_rows": daily_count,
        "status": status,
    }


def render_passport(summary: Mapping[str, Any], *, meta: Mapping[str, str]) -> str:
    return "\n".join(
        [
            f"# {meta['city']} Thin-Base Readiness Passport",
            "",
            "- Scope: onboarding seed for thin-base city; no live permission changes.",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Station: `{summary['icao']}` / {meta['station']}.",
            f"- Market rows: `{summary['market_rows']}`.",
            f"- Proxy journal rows: `{summary['journal_rows']}`.",
            f"- Local daily archive rows: `{summary['daily_archive_rows']}`.",
            f"- Market vs local daily proxy: `{summary['proxy_matches']}/{summary['proxy_sample']}` (`{summary['proxy_match_rate']}`).",
            f"- Forward runtime entries: `{summary['forward_snapshot_entries']}`.",
            f"- Status: `{summary['status']}`.",
            "",
            "## Decision",
            "",
            "- Keep `shadow_only`; this is not closeout proof.",
            "- Required before promotion: WU/source probe, closeout proof, 7+ forward snapshots, liquidity/topology review, and manual promotion decision.",
            "",
        ]
    )


def render_city_report(summary: Mapping[str, Any], *, meta: Mapping[str, str]) -> str:
    return "\n".join(
        [
            f"# {meta['city']} Thin-Base Onboarding Pack",
            "",
            f"- Station: `{summary['icao']}`.",
            f"- Status: `{summary['status']}`.",
            f"- Market history rows: `{summary['market_rows']}`.",
            f"- Shadow journal rows: `{summary['journal_rows']}`.",
            f"- Proxy match rate: `{summary['proxy_match_rate']}`.",
            "",
            "Artifacts:",
            "",
            f"- `{ANALYSIS_DIR / (meta['slug'] + '_market_history_refresh.csv')}`",
            f"- `{ANALYSIS_DIR / (meta['slug'] + '_shadow_journal.csv')}`",
            f"- `{ANALYSIS_DIR / (meta['slug'] + '_readiness_passport.md')}`",
            "",
        ]
    )


def build_city_pack(icao: str) -> dict[str, Any]:
    icao = icao.upper()
    meta = THIN_BASE_CITIES[icao]
    slug = str(meta["slug"])
    market_rows = market_history_rows(icao, meta)
    journal_rows = build_journal_rows(icao, meta)
    summary = summarize(icao, meta, market_rows, journal_rows)
    market_path = ANALYSIS_DIR / f"{slug}_market_history_refresh.csv"
    journal_path = ANALYSIS_DIR / f"{slug}_shadow_journal.csv"
    journal_jsonl_path = BASE_DIR / "data" / slug / f"{slug}_shadow_journal.jsonl"
    passport_path = ANALYSIS_DIR / f"{slug}_readiness_passport.md"
    report_path = ANALYSIS_DIR / f"{slug}_thin_base_onboarding_pack.md"
    json_path = ANALYSIS_DIR / f"{slug}_thin_base_onboarding_pack.json"
    write_csv(market_path, market_rows, MARKET_FIELDS)
    write_csv(journal_path, journal_rows, JOURNAL_FIELDS)
    write_jsonl(journal_jsonl_path, journal_rows)
    passport_path.write_text(render_passport(summary, meta=meta), encoding="utf-8")
    report_path.write_text(render_city_report(summary, meta=meta), encoding="utf-8")
    write_json(json_path, {"summary": summary, "paths": [str(market_path), str(journal_path), str(journal_jsonl_path), str(passport_path), str(report_path)]})
    return {**summary, "readiness_passport": str(passport_path)}


def build_all(cities: Sequence[str]) -> dict[str, Any]:
    rows = [build_city_pack(icao) for icao in cities]
    summary_path = ANALYSIS_DIR / "thin_base_onboarding_pack_summary.csv"
    report_path = ANALYSIS_DIR / "thin_base_onboarding_pack_summary.md"
    json_path = ANALYSIS_DIR / "thin_base_onboarding_pack_summary.json"
    write_csv(summary_path, rows, SUMMARY_FIELDS)
    write_json(json_path, {"generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": rows})
    lines = [
        "# Thin-Base Onboarding Pack Summary",
        "",
        "- Scope: KATL/KHOU/KMIA/KORD/ZUUU report-only onboarding artifacts.",
        "",
        "| ICAO | City | Market rows | Proxy match | Forward | Status |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row['icao']}` | {row['city']} | `{row['market_rows']}` | "
            f"`{row['proxy_matches']}/{row['proxy_sample']} ({row['proxy_match_rate']})` | "
            f"`{row['forward_snapshot_entries']}` | `{row['status']}` |"
        )
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"rows": rows, "paths": [str(summary_path), str(report_path), str(json_path)]}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build thin-base onboarding artifacts.")
    parser.add_argument("--city", action="append", choices=sorted(THIN_BASE_CITIES), help="ICAO to build. Repeatable.")
    parser.add_argument("--all-thin-base", action="store_true", help="Build all thin-base cities.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cities = sorted(THIN_BASE_CITIES) if args.all_thin_base or not args.city else [item.upper() for item in args.city]
    payload = build_all(cities)
    print(
        "thin_base_onboarding_pack "
        f"cities={','.join(row['icao'] for row in payload['rows'])} "
        f"report={payload['paths'][1]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
