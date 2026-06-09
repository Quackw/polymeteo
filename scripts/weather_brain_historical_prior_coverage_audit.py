#!/usr/bin/env python3
"""Coverage audit for Historical Station Prior.

Read-only board. It explains which cities already have station-history support,
which are only city-history fallback, and what safe repair path should fill the
station prior. It does not fetch data, send Telegram, change live flags, change
risk limits, or place orders.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DATA_DIR = BASE_DIR / "data"
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PRIOR_JSON = ANALYSIS_DIR / "weather_brain_historical_station_prior.json"
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_historical_prior_coverage_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_historical_prior_coverage_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_historical_prior_coverage_audit.csv"

MIN_STRONG_STATION_N = 30
MIN_USABLE_STATION_N = 12

# Existing local workflows that already know how to build station shadow journals.
SHADOW_PACK_SCRIPTS = {
    "KAUS": "scripts/refresh_austin_shadow_pack.py --full-history",
    "KDAL": "scripts/refresh_dallas_shadow_pack.py --full-history",
    "HKO": "scripts/refresh_hong_kong_shadow_pack.py --full-history",
    "KLAX": "scripts/refresh_los_angeles_shadow_pack.py --full-history",
    "LIMC": "scripts/refresh_milan_shadow_pack.py --full-history",
    "KLGA": "scripts/refresh_nyc_shadow_pack.py --full-history",
    "KSEA": "scripts/refresh_seattle_shadow_pack.py --full-history",
    "ZGSZ": "scripts/refresh_shenzhen_shadow_pack.py --full-history",
}
UPDATE_JOURNAL_SCRIPTS = {
    "KATL": "scripts/update_atlanta_shadow_journal.py",
    "KBKF": "scripts/update_atlanta_shadow_journal.py",
    "RKPK": "scripts/update_busan_shadow_journal.py",
    "ZUCK": "scripts/update_chengdu_shadow_journal.py",
    "KORD": "scripts/update_chicago_shadow_journal.py",
    "KHOU": "scripts/update_houston_shadow_journal.py",
    "KMIA": "scripts/update_miami_shadow_journal.py",
    "RKSI": "scripts/update_seoul_shadow_journal.py",
    "NZWN": "scripts/update_wellington_shadow_journal.py",
}
IEM_BACKFILL_ICAOS = {
    "UUWW", "LLBG", "LTFM", "EGLC", "ZSPD", "RJTT", "RKPK", "EDDM",
    "LFPB", "LFPB", "EPWA", "EHAM", "LEMD", "LTAC", "EFHK", "LFPG",
    "CYYZ", "KBKF", "KSFO", "ZUCK",
}
THIN_BASE_BACKFILL_ICAOS = {"KATL", "KHOU", "KMIA", "KORD", "ZUUU"}
BASE_CONFIG_BACKFILL_ICAOS = {"CYYZ", "KBKF", "KSFO", "ZUCK"}
NEEDS_CONNECTOR = {
    "FACT": "Cape Town station-history connector/backfill needed",
    "OEJN": "Jeddah station-history connector/backfill needed",
    "OPKC": "Karachi station-history connector/backfill needed",
    "RPLL": "Manila station-history connector/backfill needed",
    "ZSQD": "Qingdao station-history connector/backfill needed",
    "RCSS": "Taipei CWA/historyAPI connector or station archive repair needed",
    "WMKK": "Kuala Lumpur station archive connector/backfill needed",
    "WSSS": "Singapore station archive connector/backfill needed",
    "VILK": "Lucknow station archive connector/backfill needed",
    "ZBAA": "Beijing station archive connector/backfill needed",
    "ZHHH": "Wuhan station archive connector/backfill needed",
}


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def shadow_journal_path(icao: str) -> str:
    for path in sorted(DATA_DIR.glob("*/*shadow_journal.jsonl")):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")[:5000]
        except OSError:
            continue
        if f'"station": "{icao}"' in text or f'"station":"{icao}"' in text:
            return str(path.relative_to(BASE_DIR))
    return ""


def classify_coverage(row: Mapping[str, Any]) -> tuple[str, str, str]:
    scope = str(row.get("source_scope") or "")
    prior = str(row.get("prior_verdict") or "")
    sample_n = int(row.get("sample_n") or 0)
    if scope == "station_season" and sample_n >= MIN_STRONG_STATION_N:
        return "station_prior_strong", "clean", "keep station-season prior as usable memory"
    if scope in {"station_season", "station_all_dates"} and sample_n >= MIN_USABLE_STATION_N:
        return "station_prior_usable", "clean", "increase station-season depth if directional caution remains"
    if scope.startswith("station"):
        return "station_prior_thin", "P1", "extend station history around the season window"
    if prior == "insufficient_history":
        return "missing_station_prior", "P1", "create or run station-history backfill"
    if scope == "city_season_fallback":
        return "city_season_fallback", "P1", "replace city fallback with station-level history"
    return "city_all_dates_context_only", "clean", "city-wide history is context only; station backfill improves trust"


def repair_path(icao: str, coverage_status: str) -> tuple[str, str, str]:
    if coverage_status in {"station_prior_strong", "station_prior_usable"}:
        return "observe", "station prior already usable", "low"
    if icao in BASE_CONFIG_BACKFILL_ICAOS:
        return "run_iem_asos_backfill", "scripts/asian_history_scraper.py --targets CYYZ,KBKF,KSFO,ZUCK", "high"
    if icao in SHADOW_PACK_SCRIPTS:
        return "run_existing_shadow_pack", SHADOW_PACK_SCRIPTS[icao], "high"
    if icao in UPDATE_JOURNAL_SCRIPTS:
        return "run_existing_update_journal", UPDATE_JOURNAL_SCRIPTS[icao], "medium"
    if icao in THIN_BASE_BACKFILL_ICAOS:
        return "run_thin_base_backfill", "scripts/run_thin_base_history_source_backfill.py", "high"
    if icao in IEM_BACKFILL_ICAOS:
        return "run_iem_asos_backfill", "scripts/iem_asos_backfill_audit.py then scripts/iem_asos_backfill_fetcher.py", "medium"
    if icao in NEEDS_CONNECTOR:
        return "needs_new_source_connector", NEEDS_CONNECTOR[icao], "high"
    return "needs_source_mapping", "map station source and add backfill workflow", "medium"


def build_payload(
    *,
    prior_json: Path = PRIOR_JSON,
    brain_json: Path = BRAIN_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    prior_rows = by_icao(read_json(prior_json))
    brain_rows = by_icao(read_json(brain_json))
    out_rows: list[dict[str, Any]] = []
    for icao in sorted(set(prior_rows) | set(brain_rows)):
        prior = prior_rows.get(icao, {})
        brain = brain_rows.get(icao, {})
        coverage_status, severity, coverage_action = classify_coverage(prior)
        method, command_or_note, priority = repair_path(icao, coverage_status)
        out_rows.append(
            {
                "icao": icao,
                "city": prior.get("city") or brain.get("city"),
                "local_date": prior.get("local_date") or brain.get("local_date"),
                "brain_verdict": brain.get("brain_verdict") or prior.get("brain_verdict"),
                "primary_bucket": prior.get("primary_bucket") or brain.get("primary_bucket"),
                "prior_verdict": prior.get("prior_verdict"),
                "source_scope": prior.get("source_scope"),
                "sample_n": prior.get("sample_n", 0),
                "coverage_status": coverage_status,
                "severity": severity,
                "fill_priority": priority if severity != "clean" else "low",
                "repair_method": method,
                "repair_command_or_note": command_or_note,
                "coverage_action": coverage_action,
                "shadow_journal_path": shadow_journal_path(icao),
                "read_only": True,
                "model_quality_only": True,
                "telegram_sent": 0,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    priority_order = {"high": 0, "medium": 1, "low": 2}
    severity_order = {"P1": 0, "clean": 1}
    out_rows.sort(key=lambda row: (severity_order.get(str(row.get("severity")), 9), priority_order.get(str(row.get("fill_priority")), 9), str(row.get("icao"))))
    by_status = Counter(str(row.get("coverage_status")) for row in out_rows)
    by_method = Counter(str(row.get("repair_method")) for row in out_rows)
    by_severity = Counter(str(row.get("severity")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_historical_prior_coverage_audit",
        "read_only": True,
        "model_quality_only": True,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "active_p0": 0,
            "active_p1": by_severity.get("P1", 0),
            "by_coverage_status": dict(by_status),
            "by_repair_method": dict(by_method),
            "by_severity": dict(by_severity),
            "high_priority_icaos": [row["icao"] for row in out_rows if row.get("severity") == "P1" and row.get("fill_priority") == "high"],
            "needs_connector_icaos": [row["icao"] for row in out_rows if row.get("repair_method") == "needs_new_source_connector"],
            "existing_shadow_pack_icaos": [row["icao"] for row in out_rows if row.get("repair_method") == "run_existing_shadow_pack"],
            "station_prior_usable_icaos": [row["icao"] for row in out_rows if row.get("coverage_status") in {"station_prior_strong", "station_prior_usable"}],
        },
        "rows": out_rows,
        "source_paths": {"prior_json": str(prior_json), "brain_json": str(brain_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Historical Prior Coverage Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only coverage plan**. No fetches, no Telegram sends, no live flags, no risk-limit changes, no orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Active P0: **{summary.get('active_p0')}**",
        f"- Active P1: **{summary.get('active_p1')}**",
        f"- Coverage: `{summary.get('by_coverage_status')}`",
        f"- Repair methods: `{summary.get('by_repair_method')}`",
        "",
        "| Severity | Priority | ICAO | City | Coverage | N | Method | Command / note |",
        "|---|---|---:|---|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {sev} | {prio} | `{icao}` | {city} | {coverage} | {n} | {method} | {note} |".format(
                sev=row.get("severity"),
                prio=row.get("fill_priority"),
                icao=row.get("icao"),
                city=row.get("city"),
                coverage=row.get("coverage_status"),
                n=row.get("sample_n"),
                method=row.get("repair_method"),
                note=row.get("repair_command_or_note"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "severity", "fill_priority", "icao", "city", "local_date", "brain_verdict",
    "primary_bucket", "prior_verdict", "source_scope", "sample_n", "coverage_status",
    "repair_method", "repair_command_or_note", "coverage_action", "shadow_journal_path",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) for field in CSV_FIELDS})


def run_weather_brain_historical_prior_coverage_audit() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_historical_prior_coverage_audit()
    print(f"weather_brain_historical_prior_coverage_audit {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
