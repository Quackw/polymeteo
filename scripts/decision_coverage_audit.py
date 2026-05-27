#!/usr/bin/env python3
"""Audit per-city decision coverage for Polymeteo cycles.

The audit is intentionally read-only. It answers one operational question after
each cycle: did every active city produce the expected data, market/decision
context, learning row, and closeout state?
"""

from __future__ import annotations

import ast
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, MutableMapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
RUNTIME_PATH = BASE_DIR / "polymeteo_unified.py"
TEMPERATURE_DASHBOARD_JSON = BASE_DIR / "runtime" / "temperature_safety_dashboard.json"
MINUTE_STATE_JSON = BASE_DIR / "runtime" / "polymeteo_minute_state.json"
POLYTRADE_SIGNALS_JSON = BASE_DIR / "runtime" / "polytrade_signals.json"
DAILY_SHORTLIST_JSON = ANALYSIS_DIR / "polymeteo_2_0_daily_shortlist.json"
PREVIEW_GATE_CSV = ANALYSIS_DIR / "preview_gate_log.csv"
MICRO_LIVE_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_micro_live_replay.json"
CLOSEOUT_RESOLVER_JSON = ANALYSIS_DIR / "micro_live_closeout_resolver.json"
SHADOW_LEARNING_JSONL = BASE_DIR / "data" / "shadow_learning_firehose.jsonl"

OUTPUT_JSON = ANALYSIS_DIR / "decision_coverage_audit.json"
OUTPUT_CSV = ANALYSIS_DIR / "decision_coverage_audit.csv"
OUTPUT_MD = ANALYSIS_DIR / "decision_coverage_audit.md"

CSV_FIELDS = [
    "icao",
    "city",
    "in_station_config",
    "active_roster",
    "trade_alert_enabled",
    "has_runtime_data",
    "runtime_status",
    "runtime_age_seconds",
    "has_safety_row",
    "has_polytrade_signal",
    "has_market",
    "market_contract_label",
    "has_decision",
    "decision",
    "preview_verdict",
    "preview_status",
    "has_learning_row",
    "learning_rows_total",
    "latest_learning_timestamp_utc",
    "open_closeout_gaps",
    "resolved_closeouts",
    "coverage_status",
    "issues",
    "next_action",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def read_jsonl_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    except OSError:
        return []
    return rows


def literalish(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [literalish(elt) for elt in node.elts]
    if isinstance(node, ast.Dict):
        return {literalish(k): literalish(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = literalish(node.operand)
        return -value if isinstance(value, (int, float)) else value
    raise ValueError(f"Unsupported literal node: {ast.dump(node, include_attributes=False)}")


def read_runtime_assignments(path: Path = RUNTIME_PATH) -> dict[str, Any]:
    source = path.read_text(encoding="utf-8")
    module = ast.parse(source)
    wanted = {"STATIONS", "TELEGRAM_ACTIVE_ICAOS", "TELEGRAM_ALERT_ICAOS"}
    values: dict[str, Any] = {}
    for node in module.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in wanted:
                try:
                    values[target.id] = literalish(node.value)
                except ValueError:
                    pass
    return values


def latest_by_icao(rows: Iterable[Mapping[str, Any]], timestamp_fields: Sequence[str]) -> dict[str, Mapping[str, Any]]:
    latest: dict[str, Mapping[str, Any]] = {}
    latest_ts: dict[str, str] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        ts = ""
        for field in timestamp_fields:
            value = row.get(field)
            if value:
                ts = str(value)
                break
        if icao not in latest or ts >= latest_ts.get(icao, ""):
            latest[icao] = row
            latest_ts[icao] = ts
    return latest


def index_runtime_cities(minute_state: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    cities = minute_state.get("cities") if isinstance(minute_state, Mapping) else {}
    if isinstance(cities, Mapping):
        return {str(k).upper(): v for k, v in cities.items() if isinstance(v, Mapping)}
    if isinstance(cities, list):
        return latest_by_icao(cities, ("last_processed_at", "last_success_at", "updated_at_utc"))
    return {}


def index_city_list(payload: Mapping[str, Any], *, timestamp_fields: Sequence[str]) -> dict[str, Mapping[str, Any]]:
    cities = payload.get("cities") if isinstance(payload, Mapping) else []
    if isinstance(cities, list):
        return latest_by_icao(cities, timestamp_fields)
    return {}


def station_city_name(station: Any) -> str:
    if isinstance(station, Mapping):
        return str(station.get("name") or station.get("city") or station.get("label") or "")
    return ""


def has_url(row: Mapping[str, Any] | None) -> bool:
    if not row:
        return False
    value = row.get("polymarket_url") or row.get("market_url") or row.get("url")
    return bool(str(value or "").strip())


def build_closeout_indexes(
    replay_payload: Mapping[str, Any],
    resolver_payload: Mapping[str, Any],
) -> tuple[Counter[str], Counter[str]]:
    unresolved: Counter[str] = Counter()
    resolved: Counter[str] = Counter()
    for row in resolver_payload.get("unresolved_rows") or []:
        if isinstance(row, Mapping) and row.get("icao"):
            unresolved[str(row["icao"]).upper()] += 1
    for row in resolver_payload.get("resolved_rows") or []:
        if isinstance(row, Mapping) and row.get("icao"):
            resolved[str(row["icao"]).upper()] += 1
    if unresolved or resolved:
        return unresolved, resolved

    for row in replay_payload.get("rows") or []:
        if not isinstance(row, Mapping) or not row.get("icao"):
            continue
        icao = str(row["icao"]).upper()
        outcome = str(row.get("micro_outcome") or row.get("closeout_status") or "").lower()
        if outcome in {"pending", "missing", "missing_closeout", "open"}:
            unresolved[icao] += 1
        elif outcome:
            resolved[icao] += 1
    return unresolved, resolved


def build_next_action(issues: Sequence[str], row: Mapping[str, Any]) -> str:
    if "not_active_roster" in issues:
        return "decide_add_to_active_roster_or_suppress_from_audit"
    if "no_runtime_data" in issues:
        return "check_runtime_station_or_source"
    if "no_market_context" in issues:
        return "check_market_mapping_or_polymarket_availability"
    if "no_decision_row" in issues:
        return "ensure_shortlist_or_preview_emits_city"
    if "no_learning_row" in issues:
        return "ensure_shadow_learning_firehose_records_city"
    if "open_closeout_gap" in issues:
        return "run_or_review_closeout_resolver"
    if "not_in_station_config" in issues:
        return "add_station_config_or_remove_from_roster"
    if row.get("trade_alert_enabled") and not row.get("has_market"):
        return "trade_alert_city_missing_market_context"
    return "ok"


def row_status(issues: Sequence[str]) -> str:
    if "not_in_station_config" in issues or "no_runtime_data" in issues:
        return "critical"
    if "not_active_roster" in issues:
        return "warning_roster_gap"
    if "no_learning_row" in issues or "no_decision_row" in issues:
        return "warning_learning_gap"
    if "open_closeout_gap" in issues:
        return "warning_closeout_gap"
    if "no_market_context" in issues:
        return "watch_no_market"
    return "ok"


def build_payload(
    *,
    runtime_path: Path = RUNTIME_PATH,
    temperature_dashboard_json: Path = TEMPERATURE_DASHBOARD_JSON,
    minute_state_json: Path = MINUTE_STATE_JSON,
    polytrade_signals_json: Path = POLYTRADE_SIGNALS_JSON,
    daily_shortlist_json: Path = DAILY_SHORTLIST_JSON,
    preview_gate_csv: Path = PREVIEW_GATE_CSV,
    micro_live_replay_json: Path = MICRO_LIVE_REPLAY_JSON,
    closeout_resolver_json: Path = CLOSEOUT_RESOLVER_JSON,
    shadow_learning_jsonl: Path = SHADOW_LEARNING_JSONL,
) -> dict[str, Any]:
    assignments = read_runtime_assignments(runtime_path)
    stations = assignments.get("STATIONS") if isinstance(assignments.get("STATIONS"), Mapping) else {}
    active_icaos = [str(x).upper() for x in assignments.get("TELEGRAM_ACTIVE_ICAOS", [])]
    alert_icaos = {str(x).upper() for x in assignments.get("TELEGRAM_ALERT_ICAOS", [])}

    minute_state = read_json(minute_state_json, {})
    safety = read_json(temperature_dashboard_json, {})
    signals = read_json(polytrade_signals_json, {})
    shortlist_payload = read_json(daily_shortlist_json, {})
    replay_payload = read_json(micro_live_replay_json, {})
    resolver_payload = read_json(closeout_resolver_json, {})

    runtime_by_icao = index_runtime_cities(minute_state)
    safety_by_icao = index_city_list(safety, timestamp_fields=("updated_at_utc", "generated_at_utc"))
    signals_by_icao = index_city_list(signals, timestamp_fields=("updated_at_utc", "generated_at_utc"))
    shortlist_rows = shortlist_payload.get("rows") if isinstance(shortlist_payload, Mapping) else []
    if not isinstance(shortlist_rows, list):
        shortlist_rows = []
    shortlist_by_icao = latest_by_icao(shortlist_rows, ("timestamp_utc", "generated_at_utc", "local_date"))
    preview_rows = read_csv_rows(preview_gate_csv)
    preview_by_icao = latest_by_icao(preview_rows, ("updated_at_utc", "preview_last_seen_at_utc"))

    learning_rows = read_jsonl_rows(shadow_learning_jsonl)
    learning_by_icao = latest_by_icao(learning_rows, ("timestamp_utc", "updated_at_utc"))
    learning_counts: Counter[str] = Counter()
    for learning_row in learning_rows:
        icao = str(learning_row.get("icao") or "").upper()
        if icao:
            learning_counts[icao] += 1

    unresolved_closeouts, resolved_closeouts = build_closeout_indexes(replay_payload, resolver_payload)

    all_icaos = list(dict.fromkeys(active_icaos + sorted(runtime_by_icao) + sorted(safety_by_icao)))
    rows: list[dict[str, Any]] = []
    for icao in all_icaos:
        station = stations.get(icao) if isinstance(stations, Mapping) else None
        runtime_row = runtime_by_icao.get(icao)
        safety_row = safety_by_icao.get(icao)
        signal_row = signals_by_icao.get(icao)
        shortlist_row = shortlist_by_icao.get(icao)
        preview_row = preview_by_icao.get(icao)
        learning_row = learning_by_icao.get(icao)

        has_market_context = bool(
            has_url(shortlist_row)
            or preview_row
            or signal_row
            or (shortlist_row and shortlist_row.get("contract_label"))
        )
        has_decision = bool(
            (shortlist_row and shortlist_row.get("side"))
            or (preview_row and preview_row.get("decision"))
            or (signal_row and signal_row.get("decision"))
        )
        city = (
            station_city_name(station)
            or str((runtime_row or {}).get("name") or "")
            or str((safety_row or {}).get("city") or "")
            or str((signal_row or {}).get("city") or "")
            or str((shortlist_row or {}).get("city") or "")
            or icao
        )

        issues: list[str] = []
        if station is None:
            issues.append("not_in_station_config")
        if icao not in active_icaos:
            issues.append("not_active_roster")
        if not runtime_row:
            issues.append("no_runtime_data")
        if not has_market_context:
            issues.append("no_market_context")
        if not has_decision:
            issues.append("no_decision_row")
        if not learning_row:
            issues.append("no_learning_row")
        if unresolved_closeouts.get(icao, 0) > 0:
            issues.append("open_closeout_gap")

        row: dict[str, Any] = {
            "icao": icao,
            "city": city,
            "in_station_config": station is not None,
            "active_roster": icao in active_icaos,
            "trade_alert_enabled": icao in alert_icaos,
            "has_runtime_data": bool(runtime_row),
            "runtime_status": (runtime_row or {}).get("status"),
            "runtime_age_seconds": (runtime_row or {}).get("age_seconds"),
            "has_safety_row": bool(safety_row),
            "has_polytrade_signal": bool(signal_row),
            "has_market": has_market_context,
            "market_contract_label": (preview_row or {}).get("contract_label")
            or (shortlist_row or {}).get("contract_label")
            or (shortlist_row or {}).get("bucket_c"),
            "has_decision": has_decision,
            "decision": (preview_row or {}).get("decision")
            or (shortlist_row or {}).get("side")
            or (signal_row or {}).get("decision"),
            "preview_verdict": (preview_row or {}).get("preview_verdict"),
            "preview_status": (preview_row or {}).get("preview_status"),
            "has_learning_row": bool(learning_row),
            "learning_rows_total": learning_counts.get(icao, 0),
            "latest_learning_timestamp_utc": (learning_row or {}).get("timestamp_utc"),
            "open_closeout_gaps": unresolved_closeouts.get(icao, 0),
            "resolved_closeouts": resolved_closeouts.get(icao, 0),
            "issues": issues,
        }
        row["coverage_status"] = row_status(issues)
        row["next_action"] = build_next_action(issues, row)
        rows.append(row)

    status_counts = Counter(str(row["coverage_status"]) for row in rows)
    issue_counts = Counter(issue for row in rows for issue in row["issues"])
    summary = {
        "active_city_count": len(active_icaos),
        "audited_city_count": len(rows),
        "ok_city_count": status_counts.get("ok", 0),
        "warning_city_count": sum(count for status, count in status_counts.items() if status.startswith("warning")),
        "critical_city_count": status_counts.get("critical", 0),
        "watch_no_market_count": status_counts.get("watch_no_market", 0),
        "inactive_audited_city_count": issue_counts.get("not_active_roster", 0),
        "status_counts": dict(sorted(status_counts.items())),
        "issue_counts": dict(sorted(issue_counts.items())),
        "missing_runtime_data": issue_counts.get("no_runtime_data", 0),
        "missing_market_context": issue_counts.get("no_market_context", 0),
        "missing_decision_rows": issue_counts.get("no_decision_row", 0),
        "missing_learning_rows": issue_counts.get("no_learning_row", 0),
        "open_closeout_gaps": sum(unresolved_closeouts.values()),
        "resolved_closeouts": sum(resolved_closeouts.values()),
        "source_paths": {
            "runtime": str(runtime_path),
            "temperature_dashboard": str(temperature_dashboard_json),
            "minute_state": str(minute_state_json),
            "polytrade_signals": str(polytrade_signals_json),
            "daily_shortlist": str(daily_shortlist_json),
            "preview_gate": str(preview_gate_csv),
            "shadow_learning": str(shadow_learning_jsonl),
            "micro_live_replay": str(micro_live_replay_json),
            "closeout_resolver": str(closeout_resolver_json),
        },
    }
    return {
        "generated_at_utc": now_utc(),
        "mode": "read_only_decision_coverage_audit",
        "schema_version": 1,
        "summary": summary,
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    lines = [
        "# Decision Coverage Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit: data, market context, decision rows, learning rows, and closeout gaps by city.",
        "",
        "## Summary",
        "",
        f"- Active cities: **{summary.get('active_city_count')}**",
        f"- Audited cities: **{summary.get('audited_city_count')}**",
        f"- OK: **{summary.get('ok_city_count')}**",
        f"- Warnings: **{summary.get('warning_city_count')}**",
        f"- Critical: **{summary.get('critical_city_count')}**",
        f"- Watch/no market: **{summary.get('watch_no_market_count')}**",
        f"- Inactive audited cities: **{summary.get('inactive_audited_city_count')}**",
        f"- Open closeout gaps: **{summary.get('open_closeout_gaps')}**",
        "",
        "## City Coverage",
        "",
        "| City | Data | Market | Decision | Learning | Closeout | Status | Next action |",
        "|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {city} `{icao}` | {data} | {market} | {decision} | {learning} | {closeout} | {status} | {next_action} |".format(
                city=row.get("city") or "",
                icao=row.get("icao") or "",
                data="yes" if row.get("has_runtime_data") else "NO",
                market="yes" if row.get("has_market") else "NO",
                decision="yes" if row.get("has_decision") else "NO",
                learning="yes" if row.get("has_learning_row") else "NO",
                closeout=row.get("open_closeout_gaps") or 0,
                status=row.get("coverage_status") or "",
                next_action=row.get("next_action") or "",
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_csv: Path, output_md: Path) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            flat = {field: row.get(field) for field in CSV_FIELDS}
            flat["issues"] = "|".join(str(x) for x in (row.get("issues") or []))
            writer.writerow(flat)
    output_md.write_text(render_markdown(payload), encoding="utf-8")


def run_decision_coverage_audit(
    *,
    runtime_path: Path = RUNTIME_PATH,
    temperature_dashboard_json: Path = TEMPERATURE_DASHBOARD_JSON,
    minute_state_json: Path = MINUTE_STATE_JSON,
    polytrade_signals_json: Path = POLYTRADE_SIGNALS_JSON,
    daily_shortlist_json: Path = DAILY_SHORTLIST_JSON,
    preview_gate_csv: Path = PREVIEW_GATE_CSV,
    micro_live_replay_json: Path = MICRO_LIVE_REPLAY_JSON,
    closeout_resolver_json: Path = CLOSEOUT_RESOLVER_JSON,
    shadow_learning_jsonl: Path = SHADOW_LEARNING_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload = build_payload(
        runtime_path=runtime_path,
        temperature_dashboard_json=temperature_dashboard_json,
        minute_state_json=minute_state_json,
        polytrade_signals_json=polytrade_signals_json,
        daily_shortlist_json=daily_shortlist_json,
        preview_gate_csv=preview_gate_csv,
        micro_live_replay_json=micro_live_replay_json,
        closeout_resolver_json=closeout_resolver_json,
        shadow_learning_jsonl=shadow_learning_jsonl,
    )
    write_outputs(payload, output_json=output_json, output_csv=output_csv, output_md=output_md)
    return payload


def main() -> int:
    payload = run_decision_coverage_audit()
    summary = payload.get("summary") or {}
    print(
        "decision_coverage_audit "
        f"active={summary.get('active_city_count')} "
        f"audited={summary.get('audited_city_count')} "
        f"ok={summary.get('ok_city_count')} "
        f"critical={summary.get('critical_city_count')} "
        f"learning_gaps={summary.get('missing_learning_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
