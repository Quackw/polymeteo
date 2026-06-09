#!/usr/bin/env python3
"""City-by-city settlement verification board for weather brain QA.

Separates live weather truth from official market settlement source alignment.
Read-only: no forecast, trading, Telegram, live, or risk changes.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SETTLEMENT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_settlement_city_verification_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_settlement_city_verification_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_settlement_city_verification_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped[icao].append(row)
    return grouped


def source_conflict_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def status_for(counts: Counter[str], *, truth_rows: int, official_closeouts: int) -> tuple[str, str]:
    if not counts:
        return "missing_settlement_audit", "settlement source not audited for city"
    if counts.get("mismatch"):
        return "blocked_settlement_mismatch", "configured truth source differs from official market source"
    if counts.get("event_missing"):
        return "blocked_event_missing", "market event/rules missing from settlement audit"
    if counts.get("needs_manual_review"):
        return "conditional_manual_review", "settlement source needs manual review"
    if counts.get("match") and counts.get("match") == sum(counts.values()):
        if official_closeouts <= 0:
            return "trusted_source_pending_closeout_sample", "source matches but official closeout sample is still thin"
        return "trusted_settlement_alignment", "source and official market settlement alignment look consistent"
    if truth_rows <= 0:
        return "conditional_no_truth_sample", "settlement source exists but no scored truth rows yet"
    return "conditional_mixed_settlement_status", "mixed settlement status"


def build_payload(
    *,
    settlement_json: Path = SETTLEMENT_JSON,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    closeout_json: Path = CLOSEOUT_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    settlement_by_city = by_icao(read_json(settlement_json))
    truth_by_city = by_icao(read_json(truth_audit_json))
    closeout_by_city = by_icao(read_json(closeout_json))
    conflict_by_city = source_conflict_by_icao(read_json(source_conflict_json))
    icaos = sorted(set(settlement_by_city) | set(truth_by_city) | set(closeout_by_city) | set(conflict_by_city))
    out_rows: list[dict[str, Any]] = []
    for icao in icaos:
        settlement_rows = settlement_by_city.get(icao, [])
        truth_rows = truth_by_city.get(icao, [])
        closeout_rows = closeout_by_city.get(icao, [])
        counts = Counter(str(row.get("source_match_status") or "unknown") for row in settlement_rows)
        official = [row for row in closeout_rows if row.get("official_settlement")]
        status, issue = status_for(counts, truth_rows=len(truth_rows), official_closeouts=len(official))
        issues = sorted({issue for row in settlement_rows for issue in listify(row.get("issues"))})
        conflict = conflict_by_city.get(icao, {})
        out_rows.append(
            {
                "icao": icao,
                "city": (settlement_rows[0] if settlement_rows else conflict).get("city") if (settlement_rows or conflict) else icao,
                "settlement_verification_status": status,
                "main_issue": issue,
                "settlement_rows": len(settlement_rows),
                "truth_rows": len(truth_rows),
                "official_closeout_rows": len(official),
                "source_match_counts": dict(counts),
                "polymarket_resolution_families": sorted({str(row.get("polymarket_resolution_family") or "") for row in settlement_rows if row.get("polymarket_resolution_family")}),
                "configured_source_families": sorted({str(row.get("configured_source_family") or "") for row in settlement_rows if row.get("configured_source_family")}),
                "settlement_issues": issues,
                "source_role": conflict.get("source_role"),
                "primary_observed_source": conflict.get("primary_observed_source"),
                "settlement_reference_source": conflict.get("settlement_reference_source"),
                "candidate_safety_rule": "block or downgrade candidates if settlement status is blocked/mismatch",
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    priority = {"blocked_settlement_mismatch": 0, "blocked_event_missing": 1, "conditional_manual_review": 2}
    out_rows.sort(key=lambda row: (priority.get(str(row.get("settlement_verification_status")), 9), str(row.get("icao"))))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_settlement_city_verification_board",
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_settlement_verification_status": dict(Counter(str(row.get("settlement_verification_status")) for row in out_rows)),
            "blocked_icaos": [
                row.get("icao")
                for row in out_rows
                if str(row.get("settlement_verification_status") or "").startswith("blocked")
            ],
            "next_action": "verify blocked/missing settlement sources before judging official-market edge",
        },
        "rows": out_rows,
        "source_paths": {
            "settlement_json": str(settlement_json),
            "truth_audit_json": str(truth_audit_json),
            "closeout_json": str(closeout_json),
            "source_conflict_json": str(source_conflict_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Settlement City Verification Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only settlement-source verification by city.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By status: `{summary.get('by_settlement_verification_status')}`",
        f"- Blocked ICAO: `{summary.get('blocked_icaos')}`",
        "",
        "| ICAO | Status | Settlement rows | Truth rows | Official closeout | Issue |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| `{row.get('icao')}` | {row.get('settlement_verification_status')} | "
                f"{row.get('settlement_rows')} | {row.get('truth_rows')} | {row.get('official_closeout_rows')} | "
                f"{row.get('main_issue')} |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "settlement_verification_status",
    "main_issue",
    "settlement_rows",
    "truth_rows",
    "official_closeout_rows",
    "source_match_counts",
    "polymarket_resolution_families",
    "configured_source_families",
    "settlement_issues",
    "source_role",
    "primary_observed_source",
    "settlement_reference_source",
    "candidate_safety_rule",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_settlement_city_verification_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_settlement_city_verification_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
