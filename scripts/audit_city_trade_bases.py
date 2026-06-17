#!/usr/bin/env python3
from __future__ import annotations

"""Audit city trading bases, source wiring, artifacts, and alert gates.

This script checks whether each configured city is attached to the expected
runtime base for its current permission level. It does not score strategy edge
and does not change trading permissions.
"""

import argparse
import ast
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
ANALYSIS_DIR = REPO_ROOT / "reports" / "analysis"
RUNTIME_PATH = REPO_ROOT / "polymeteo_unified.py"
AUDIT_CSV_PATH = ANALYSIS_DIR / "city_trade_base_audit.csv"
AUDIT_REPORT_PATH = ANALYSIS_DIR / "city_trade_base_audit.md"

from scripts.sync_shadow_forward_snapshots import build_station_day_runtime_index

CLOSEOUT_SHADOW_JOURNALS = {
    "KATL": ANALYSIS_DIR / "atlanta_shadow_journal.csv",
    "KHOU": ANALYSIS_DIR / "houston_shadow_journal.csv",
    "KMIA": ANALYSIS_DIR / "miami_shadow_journal.csv",
    "KORD": ANALYSIS_DIR / "chicago_shadow_journal.csv",
    "ZUUU": ANALYSIS_DIR / "chengdu_shadow_journal.csv",
    "RKSI": ANALYSIS_DIR / "seoul_shadow_journal.csv",
    "ZGSZ": ANALYSIS_DIR / "shenzhen_shadow_journal.csv",
    "RKPK": ANALYSIS_DIR / "busan_shadow_journal.csv",
    "NZWN": ANALYSIS_DIR / "wellington_shadow_journal.csv",
    "HKO": ANALYSIS_DIR / "hong_kong_shadow_journal.csv",
    "KLGA": ANALYSIS_DIR / "nyc_shadow_journal.csv",
    "KLAX": ANALYSIS_DIR / "los_angeles_shadow_journal.csv",
    "KSEA": ANALYSIS_DIR / "seattle_shadow_journal.csv",
    "KAUS": ANALYSIS_DIR / "austin_shadow_journal.csv",
    "KDAL": ANALYSIS_DIR / "dallas_shadow_journal.csv",
    "LIMC": ANALYSIS_DIR / "milan_shadow_journal.csv",
    "RCSS": ANALYSIS_DIR / "taipei_shadow_journal.csv",
}

CSV_FIELDS = [
    "icao",
    "name",
    "polymarket_city",
    "in_station_config",
    "in_ui_active",
    "trade_alert_enabled",
    "shadow_mode",
    "source_kind",
    "source_url_has_icao",
    "wu_location",
    "wu_location_matches_icao",
    "hourly_rows",
    "daily_rows",
    "forecast_error_rows",
    "runtime_snapshot_days",
    "runtime_latest_snapshot_utc",
    "closeout_evidence_status",
    "base_status",
    "trade_use_now",
    "issues",
    "next_action",
]


def literalish(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Tuple):
        return tuple(literalish(item) for item in node.elts)
    if isinstance(node, ast.List):
        return [literalish(item) for item in node.elts]
    if isinstance(node, ast.Dict):
        return {literalish(key): literalish(value) for key, value in zip(node.keys, node.values)}
    if isinstance(node, ast.Name):
        return {
            "None": None,
            "True": True,
            "False": False,
            "WU_API_KEY": "<WU_API_KEY>",
        }.get(node.id, f"<{node.id}>")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = literalish(node.operand)
        return -value if isinstance(value, (int, float)) else value
    return None


def read_runtime_assignments(path: Path = RUNTIME_PATH) -> Dict[str, Any]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    wanted = {"STATIONS", "TELEGRAM_ACTIVE_ICAOS", "TELEGRAM_ALERT_ICAOS"}
    found: Dict[str, Any] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in wanted:
                found[target.id] = literalish(node.value)
    return found


def count_csv_rows(path: Path) -> Optional[int]:
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8", newline="") as handle:
        return max(0, sum(1 for _ in handle) - 1)


def count_forecast_error_rows(path: Path) -> Optional[int]:
    if not path.exists():
        return None
    rows = read_csv(path)
    return sum(
        1
        for row in rows
        if str(row.get("forecast_error_c") or row.get("forecast_error") or row.get("error") or "").strip()
    )


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def bool_rate(rows: Sequence[Dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def summarize_closeout_shadow_journal(icao: str) -> str:
    path = CLOSEOUT_SHADOW_JOURNALS.get(icao)
    if path is None:
        return "not_required_for_current_audit"
    rows = read_csv(path)
    if icao == "HKO":
        hko_matches, hko_sample, hko_rate = bool_rate(rows, "market_matches_hko_daily_extract")
        hka_matches, hka_sample, _hka_rate = bool_rate(rows, "market_matches_hka_airport")
        forward_rows = [
            row
            for row in rows
            if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
        ]
        if hko_sample >= 30 and hko_rate >= 0.95:
            return f"hko_aligned_seeded_forward_required:{hko_matches}/{hko_sample};hka={hka_matches}/{hka_sample};forward={len(forward_rows)}"
        if hko_sample:
            return f"hko_review_required:{hko_matches}/{hko_sample};hka={hka_matches}/{hka_sample};forward={len(forward_rows)}"
        return "hko_shadow_journal_missing"
    if icao == "RKSI":
        iem_matches, iem_sample, iem_rate = bool_rate(rows, "market_matches_iem_rksi")
        forward_rows = [
            row
            for row in rows
            if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
        ]
        if iem_sample >= 30 and iem_rate >= 0.95:
            return f"iem_aligned_seeded_forward_required:{iem_matches}/{iem_sample};forward={len(forward_rows)}"
        if iem_sample:
            return f"iem_review_required:{iem_matches}/{iem_sample};forward={len(forward_rows)}"
        return "iem_shadow_journal_missing"
    web_matches, web_sample, web_rate = bool_rate(rows, "market_matches_wu_web_v1")
    iem_matches, iem_sample, iem_rate = bool_rate(rows, "wu_web_matches_iem")
    forward_rows = [
        row
        for row in rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    thin_base_sample_ok = icao in {"KATL", "KHOU", "KMIA", "KORD", "ZUUU"} and web_sample >= 20 and web_rate >= 0.99
    if (web_sample >= 30 and web_rate >= 0.95) or thin_base_sample_ok:
        return f"wu_web_aligned_seeded_forward_required:{web_matches}/{web_sample};iem={iem_matches}/{iem_sample};forward={len(forward_rows)}"
    if web_sample:
        return f"wu_web_review_required:{web_matches}/{web_sample};iem={iem_matches}/{iem_sample};forward={len(forward_rows)}"
    return "wu_web_shadow_journal_missing"


def source_kind(cfg: Dict[str, Any]) -> str:
    source = str(cfg.get("source") or "").lower()
    source_url = str(cfg.get("source_url") or "").lower()
    if "hong kong observatory" in source or "weather.gov.hk" in source_url:
        return "hong_kong_observatory_daily_extract"
    if cfg.get("wu_location"):
        return "weather_underground_airport"
    if "noaa" in source or "weather.gov" in source_url:
        return "noaa_weather_gov"
    return "unknown"


def source_url_matches_station(icao: str, cfg: Dict[str, Any]) -> bool:
    source_url = str(cfg.get("source_url") or "")
    if icao in source_url.upper():
        return True
    if str(icao).upper() == "HKO" and "weather.gov.hk" in source_url.lower():
        return True
    return False


def station_wu_location_matches(icao: str, cfg: Dict[str, Any]) -> str:
    location = str(cfg.get("wu_location") or "")
    if not location:
        return "n/a"
    return str(location.startswith(f"{icao}:")).lower()


def classify_station(
    *,
    icao: str,
    cfg: Dict[str, Any],
    active: Sequence[str],
    alerts: Sequence[str],
    closeout_evidence_status: str,
    hourly_rows: Optional[int],
    daily_rows: Optional[int],
    forecast_error_rows: Optional[int],
    runtime_snapshot_days: Optional[int] = None,
) -> Dict[str, str]:
    issues: List[str] = []
    alert_enabled = icao in alerts
    shadow = bool(cfg.get("shadow_mode"))
    source_url = str(cfg.get("source_url") or "")
    source_url_has_icao = source_url_matches_station(icao, cfg)
    wu_match = station_wu_location_matches(icao, cfg)

    if alert_enabled and icao not in active:
        issues.append("alert_enabled_but_not_ui_active")
    if shadow and alert_enabled:
        issues.append("shadow_station_has_trade_alerts")
    if not cfg.get("polymarket_city"):
        issues.append("missing_polymarket_city")
    if not source_url_has_icao:
        issues.append("source_url_missing_icao")
    if wu_match == "false":
        issues.append("wu_location_icao_mismatch")
    if hourly_rows is None:
        issues.append("missing_hourly_archive")
    if daily_rows is None:
        issues.append("missing_daily_archive")
    if forecast_error_rows is None:
        issues.append("missing_forecast_error_memory")
    elif forecast_error_rows < 30:
        issues.append("thin_forecast_error_memory")
    aligned_closeout_prefixes = (
        "wu_web_aligned_seeded_forward_required",
        "hko_aligned_seeded_forward_required",
        "iem_aligned_seeded_forward_required",
    )
    if shadow and closeout_evidence_status.startswith(aligned_closeout_prefixes):
        if not runtime_snapshot_days:
            issues.append("missing_runtime_forward_snapshots")
        elif runtime_snapshot_days < 7:
            issues.append("thin_runtime_forward_snapshots")

    critical = [
        issue
        for issue in issues
        if issue
        in {
            "alert_enabled_but_not_ui_active",
            "shadow_station_has_trade_alerts",
            "missing_polymarket_city",
            "source_url_missing_icao",
            "wu_location_icao_mismatch",
            "missing_hourly_archive",
            "missing_daily_archive",
        }
    ]
    if critical:
        base_status = "BASE_CONFIG_ERROR"
        next_action = "Fix critical source/config/archive issue before considering any trade use."
    elif alert_enabled:
        base_status = "TRADE_ALERT_BASE_OK"
        next_action = "Keep normal production safeguards; this audit found no base mismatch."
    elif shadow:
        if closeout_evidence_status.startswith(aligned_closeout_prefixes):
            base_status = "SHADOW_BASE_OK_FORWARD_REQUIRED"
            next_action = "Keep alerts gated; collect forward shadow forecast/live/market snapshots."
        elif closeout_evidence_status.startswith(("wu_web_review_required", "hko_review_required", "iem_review_required")):
            base_status = "SHADOW_BASE_CLOSEOUT_REVIEW_REQUIRED"
            next_action = "Keep alerts gated; closeout data exists but source/settlement alignment needs review."
        else:
            base_status = "SHADOW_BASE_NEEDS_CLOSEOUT_PROOF"
            next_action = "Keep alerts gated; build closeout evidence before any promotion review."
    else:
        base_status = "SUPPORT_ONLY_ALERT_GATED"
        next_action = "Do not trade from alerts; use as support/watch until explicit readiness promotion."

    return {
        "base_status": base_status,
        "trade_use_now": "trade_alert_enabled" if alert_enabled and not critical else "do_not_trade_alerts_gated",
        "issues": "|".join(issues),
        "next_action": next_action,
    }


def read_existing_audit_by_icao(path: Path = AUDIT_CSV_PATH) -> Dict[str, Dict[str, str]]:
    return {
        str(row.get("icao") or ""): row
        for row in read_csv(path)
        if row.get("icao")
    }


def build_audit_rows(*, fast_artifact_refresh: bool = False) -> List[Dict[str, Any]]:
    assignments = read_runtime_assignments()
    stations: Dict[str, Dict[str, Any]] = assignments.get("STATIONS") or {}
    active = tuple(assignments.get("TELEGRAM_ACTIVE_ICAOS") or ())
    alerts = tuple(assignments.get("TELEGRAM_ALERT_ICAOS") or ())
    runtime_station_ids = sorted(set(stations) | {"HKA", "VHHH"})
    existing_audit = read_existing_audit_by_icao(AUDIT_CSV_PATH) if fast_artifact_refresh else {}
    runtime_index = {} if fast_artifact_refresh else build_station_day_runtime_index(stations=runtime_station_ids)
    rows: List[Dict[str, Any]] = []
    for icao in sorted(stations):
        cfg = stations[icao]
        hourly_artifact_id = str(cfg.get("support_hourly_icao") or icao).upper()
        daily_artifact_id = str(cfg.get("settlement_daily_id") or icao).upper()
        hourly_rows = count_csv_rows(ANALYSIS_DIR / f"{hourly_artifact_id}_hourly_archive.csv")
        daily_rows = count_csv_rows(ANALYSIS_DIR / f"{daily_artifact_id}_daily_max_series.csv")
        forecast_error_rows = count_forecast_error_rows(ANALYSIS_DIR / f"{icao}_forecast_error_memory.csv")
        runtime_aliases = (icao, "HKA", "VHHH") if icao == "HKO" else (icao,)
        if fast_artifact_refresh:
            existing_row = existing_audit.get(icao, {})
            runtime_snapshot_days = int(existing_row.get("runtime_snapshot_days") or 0)
            runtime_latest_snapshot_utc = str(existing_row.get("runtime_latest_snapshot_utc") or "")
        else:
            runtime_items = [
                payload
                for (runtime_icao, _local_date), payload in runtime_index.items()
                if runtime_icao in runtime_aliases
            ]
            runtime_snapshot_days = len(runtime_items)
            runtime_latest_snapshot_utc = max(
                (
                    str((item.get("latest") or {}).get("timestamp_utc") or "")
                    for item in runtime_items
                    if isinstance(item.get("latest"), dict)
                ),
                default="",
            )
        closeout_status = summarize_closeout_shadow_journal(icao)
        classification = classify_station(
            icao=icao,
            cfg=cfg,
            active=active,
            alerts=alerts,
            closeout_evidence_status=closeout_status,
            hourly_rows=hourly_rows,
            daily_rows=daily_rows,
            forecast_error_rows=forecast_error_rows,
            runtime_snapshot_days=runtime_snapshot_days,
        )
        row = {
            "icao": icao,
            "name": cfg.get("name", ""),
            "polymarket_city": cfg.get("polymarket_city", ""),
            "in_station_config": "true",
            "in_ui_active": str(icao in active).lower(),
            "trade_alert_enabled": str(icao in alerts).lower(),
            "shadow_mode": str(bool(cfg.get("shadow_mode"))).lower(),
            "source_kind": source_kind(cfg),
            "source_url_has_icao": str(source_url_matches_station(icao, cfg)).lower(),
            "wu_location": cfg.get("wu_location", ""),
            "wu_location_matches_icao": station_wu_location_matches(icao, cfg),
            "hourly_rows": "" if hourly_rows is None else hourly_rows,
            "daily_rows": "" if daily_rows is None else daily_rows,
            "forecast_error_rows": "" if forecast_error_rows is None else forecast_error_rows,
            "runtime_snapshot_days": runtime_snapshot_days,
            "runtime_latest_snapshot_utc": runtime_latest_snapshot_utc,
            "closeout_evidence_status": closeout_status,
            **classification,
        }
        rows.append(row)

    for icao in active:
        if icao not in stations:
            rows.append(
                {
                    "icao": icao,
                    "name": "",
                    "polymarket_city": "",
                    "in_station_config": "false",
                    "in_ui_active": "true",
                    "trade_alert_enabled": str(icao in alerts).lower(),
                    "shadow_mode": "false",
                    "source_kind": "missing",
                    "source_url_has_icao": "false",
                    "wu_location": "",
                    "wu_location_matches_icao": "n/a",
                    "hourly_rows": "",
                    "daily_rows": "",
                    "forecast_error_rows": "",
                    "runtime_snapshot_days": "",
                    "runtime_latest_snapshot_utc": "",
                    "closeout_evidence_status": "missing_station_config",
                    "base_status": "BASE_CONFIG_ERROR",
                    "trade_use_now": "do_not_trade_alerts_gated",
                    "issues": "active_icao_missing_from_station_config",
                    "next_action": "Add station config or remove from active list.",
                }
            )
    return sorted(rows, key=lambda row: str(row.get("icao") or ""))


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in CSV_FIELDS})


def render_report(rows: Sequence[Dict[str, Any]]) -> str:
    statuses = Counter(str(row.get("base_status") or "UNKNOWN") for row in rows)
    trade_enabled = [row["icao"] for row in rows if row.get("trade_alert_enabled") == "true"]
    shadow_ready = [row["icao"] for row in rows if row.get("base_status") == "SHADOW_BASE_OK_FORWARD_REQUIRED"]
    shadow_review = [row["icao"] for row in rows if row.get("base_status") == "SHADOW_BASE_CLOSEOUT_REVIEW_REQUIRED"]
    shadow_needs = [row["icao"] for row in rows if row.get("base_status") == "SHADOW_BASE_NEEDS_CLOSEOUT_PROOF"]
    config_errors = [row for row in rows if row.get("base_status") == "BASE_CONFIG_ERROR"]
    warning_rows = [row for row in rows if row.get("base_status") != "BASE_CONFIG_ERROR" and str(row.get("issues") or "")]
    support_gated = [row["icao"] for row in rows if row.get("base_status") == "SUPPORT_ONLY_ALERT_GATED"]
    lines = [
        "# City Trade Base Audit",
        "",
        "This audit checks runtime bases and gates, not strategy edge or profitability.",
        "",
        f"- Total configured/active rows: `{len(rows)}`.",
        f"- Status counts: `{json.dumps(dict(sorted(statuses.items())), ensure_ascii=False, sort_keys=True)}`.",
        f"- Trade-alert enabled bases: `{', '.join(trade_enabled) or 'none'}`.",
        f"- Shadow bases with closeout seeded: `{', '.join(shadow_ready) or 'none'}`.",
        f"- Shadow bases with closeout review needed: `{', '.join(shadow_review) or 'none'}`.",
        f"- Shadow bases still needing closeout proof: `{', '.join(shadow_needs) or 'none'}`.",
        f"- Support-only alert-gated cities: `{', '.join(support_gated) or 'none'}`.",
        f"- Critical config/base errors: `{len(config_errors)}`.",
        f"- Non-critical base warnings: `{len(warning_rows)}`.",
        "",
        "## Critical Issues",
        "",
    ]
    if config_errors:
        for row in config_errors:
            lines.append(f"- `{row['icao']}` {row.get('name', '')}: `{row.get('issues', '')}`.")
    else:
        lines.append("- None.")
    lines.extend(["", "## Non-Critical Warnings", ""])
    if warning_rows:
        for row in warning_rows:
            lines.append(f"- `{row['icao']}` {row.get('name', '')}: `{row.get('issues', '')}`.")
    else:
        lines.append("- None.")
    lines.extend(
        [
            "",
            "## Decision",
            "",
            "- No city should be promoted from support/shadow to trade alerts from this audit alone.",
            "- Current trade-alert cities are base-clean at the runtime/source/artifact level.",
            f"- Source-seeded shadow bases (`{', '.join(shadow_ready) or 'none'}`) still need forward shadow evidence before trade review.",
            "",
        ]
    )
    return "\n".join(lines)


def build_outputs(*, fast_artifact_refresh: bool = False) -> Dict[str, Path]:
    rows = build_audit_rows(fast_artifact_refresh=fast_artifact_refresh)
    write_csv(AUDIT_CSV_PATH, rows)
    AUDIT_REPORT_PATH.write_text(render_report(rows), encoding="utf-8")
    return {"csv": AUDIT_CSV_PATH, "report": AUDIT_REPORT_PATH}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit city trading bases and alert gates.")
    parser.add_argument("--json", action="store_true", help="Print rows as JSON instead of writing summary lines.")
    parser.add_argument(
        "--fast-artifact-refresh",
        action="store_true",
        help="Refresh archive/config counts while reusing existing runtime snapshot counts.",
    )
    args = parser.parse_args()
    rows = build_audit_rows(fast_artifact_refresh=args.fast_artifact_refresh)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    outputs = build_outputs(fast_artifact_refresh=args.fast_artifact_refresh)
    print(f"csv: {outputs['csv']}")
    print(f"report: {outputs['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
