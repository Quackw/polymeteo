#!/usr/bin/env python3
"""Watch for blind spots between runtime, trade feed, feature log, and journals.

Read-only. This script never places orders and never changes live flags.  Its
job is to catch the exact failure mode where weather/runtime is fresh, but the
thermal-core trade/simulation layer is still reading an old feed.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file, runtime_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
RUNTIME_STATE_JSON = runtime_file("polymeteo_minute_state.json")
TRADE_FEED_JSON = runtime_file("polytrade_signals.json")
FEATURE_LOG_JSONL = data_file("dry_run_feature_log.jsonl")
PAPER_JOURNAL_JSONL = data_file("thermal_core_paper_decision_journal.jsonl")
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
SOURCE_AUDIT_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
PAPER_SIM_JSON = ANALYSIS_DIR / "thermal_core_paper_order_simulator.json"

OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_feed_freshness_watchdog.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_feed_freshness_watchdog.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_feed_freshness_watchdog.csv"

MAX_RUNTIME_AGE_MIN = 10.0
MAX_TRADE_FEED_AGE_MIN = 10.0
MAX_FEATURE_LOG_AGE_MIN = 15.0
MAX_TOPOLOGY_AGE_MIN = 20.0
MAX_SOURCE_AUDIT_AGE_MIN = 15.0
MAX_PAPER_SIM_AGE_MIN = 15.0
MIN_EXPECTED_CITIES = 24


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_minutes(value: Any, *, now: datetime) -> Optional[float]:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return round(max(0.0, (now - parsed).total_seconds() / 60.0), 2)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_last_jsonl(path: Path, *, max_scan_bytes: int = 262_144) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - max_scan_bytes))
            raw = handle.read().decode("utf-8", errors="ignore")
    except OSError:
        return {}
    for line in reversed([item for item in raw.splitlines() if item.strip()]):
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, Mapping):
            return payload
    return {}


def rows_from(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def generated_at(payload: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = payload.get(key)
        if value:
            return value
    return None


def status_from_issues(issues: list[str]) -> str:
    return "ok" if not issues else "critical"


def check_runtime(path: Path, now: datetime) -> Dict[str, Any]:
    payload = read_json(path, {})
    cycle = payload.get("cycle") if isinstance(payload.get("cycle"), Mapping) else {}
    generated = generated_at(payload, "generated_at", "generated_at_utc")
    age = age_minutes(generated, now=now)
    issues: list[str] = []
    if age is None:
        issues.append("runtime_generated_at_missing")
    elif age > MAX_RUNTIME_AGE_MIN:
        issues.append(f"runtime_stale:{age:.1f}m>{MAX_RUNTIME_AGE_MIN:.1f}m")
    if cycle.get("cycle_status") not in {"success", "running", "warming_up"}:
        issues.append(f"runtime_cycle_status:{cycle.get('cycle_status')}")
    return {
        "name": "runtime_state",
        "path": str(path),
        "generated_at_utc": generated,
        "age_min": age,
        "row_count": len(cycle.get("updated_cities") or []),
        "status": status_from_issues(issues),
        "issues": issues,
    }


def check_trade_feed(path: Path, now: datetime) -> Dict[str, Any]:
    payload = read_json(path, {})
    cities = payload.get("cities") if isinstance(payload.get("cities"), list) else []
    generated = generated_at(payload, "generated_at_utc", "generated_at")
    age = age_minutes(generated, now=now)
    issues: list[str] = []
    if age is None:
        issues.append("trade_feed_generated_at_missing")
    elif age > MAX_TRADE_FEED_AGE_MIN:
        issues.append(f"trade_feed_stale:{age:.1f}m>{MAX_TRADE_FEED_AGE_MIN:.1f}m")
    if len(cities) < MIN_EXPECTED_CITIES:
        issues.append(f"trade_feed_city_coverage:{len(cities)}<{MIN_EXPECTED_CITIES}")
    return {
        "name": "polytrade_signals",
        "path": str(path),
        "generated_at_utc": generated,
        "age_min": age,
        "row_count": len(cities),
        "status": status_from_issues(issues),
        "issues": issues,
    }


def check_json_report(path: Path, now: datetime, *, name: str, max_age_min: float) -> Dict[str, Any]:
    payload = read_json(path, {})
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    generated = generated_at(payload, "generated_at_utc", "generated_at")
    age = age_minutes(generated, now=now)
    rows = rows_from(payload)
    issues: list[str] = []
    if age is None:
        issues.append(f"{name}_generated_at_missing")
    elif age > max_age_min:
        issues.append(f"{name}_stale:{age:.1f}m>{max_age_min:.1f}m")
    if name == "source_response_integrity_audit" and int(summary.get("cities") or len(rows)) < MIN_EXPECTED_CITIES:
        issues.append(f"source_audit_city_coverage:{summary.get('cities') or len(rows)}<{MIN_EXPECTED_CITIES}")
    if name == "thermal_core_paper_order_simulator" and int(summary.get("runtime_city_count") or 0) < MIN_EXPECTED_CITIES:
        issues.append(f"paper_sim_runtime_coverage:{summary.get('runtime_city_count') or 0}<{MIN_EXPECTED_CITIES}")
    return {
        "name": name,
        "path": str(path),
        "generated_at_utc": generated,
        "age_min": age,
        "row_count": len(rows),
        "status": status_from_issues(issues),
        "issues": issues,
    }


def check_jsonl(path: Path, now: datetime, *, name: str, max_age_min: float) -> Dict[str, Any]:
    row = read_last_jsonl(path)
    generated = generated_at(row, "generated_at_utc", "timestamp_utc", "timestamp")
    age = age_minutes(generated, now=now)
    issues: list[str] = []
    if age is None:
        issues.append(f"{name}_last_timestamp_missing")
    elif age > max_age_min:
        issues.append(f"{name}_stale:{age:.1f}m>{max_age_min:.1f}m")
    return {
        "name": name,
        "path": str(path),
        "generated_at_utc": generated,
        "age_min": age,
        "row_count": None,
        "status": status_from_issues(issues),
        "issues": issues,
    }


def build_rows(*, now: datetime) -> list[Dict[str, Any]]:
    return [
        check_runtime(RUNTIME_STATE_JSON, now),
        check_trade_feed(TRADE_FEED_JSON, now),
        check_jsonl(FEATURE_LOG_JSONL, now, name="dry_run_feature_log", max_age_min=MAX_FEATURE_LOG_AGE_MIN),
        check_json_report(TOPOLOGY_JSON, now, name="polymarket_weather_topology_watchdog", max_age_min=MAX_TOPOLOGY_AGE_MIN),
        check_json_report(SOURCE_AUDIT_JSON, now, name="source_response_integrity_audit", max_age_min=MAX_SOURCE_AUDIT_AGE_MIN),
        check_json_report(PAPER_SIM_JSON, now, name="thermal_core_paper_order_simulator", max_age_min=MAX_PAPER_SIM_AGE_MIN),
        check_jsonl(PAPER_JOURNAL_JSONL, now, name="thermal_core_paper_decision_journal", max_age_min=MAX_PAPER_SIM_AGE_MIN),
    ]


def summarize(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    rows = list(rows)
    statuses = Counter(str(row.get("status")) for row in rows)
    issues = Counter(issue for row in rows for issue in (row.get("issues") or []))
    return {
        "rows": len(rows),
        "status_counts": dict(statuses),
        "issue_counts": dict(issues),
        "blind_spot_detected": statuses.get("critical", 0) > 0,
    }


def build_payload(*, generated_at_utc: Optional[str] = None) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    now = parse_dt(generated) or datetime.now(timezone.utc)
    rows = build_rows(now=now)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_feed_freshness_watchdog",
        "read_only": True,
        "policy": {
            "max_runtime_age_min": MAX_RUNTIME_AGE_MIN,
            "max_trade_feed_age_min": MAX_TRADE_FEED_AGE_MIN,
            "max_feature_log_age_min": MAX_FEATURE_LOG_AGE_MIN,
            "max_topology_age_min": MAX_TOPOLOGY_AGE_MIN,
            "max_source_audit_age_min": MAX_SOURCE_AUDIT_AGE_MIN,
            "max_paper_sim_age_min": MAX_PAPER_SIM_AGE_MIN,
            "min_expected_cities": MIN_EXPECTED_CITIES,
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["status", "name", "age_min", "row_count", "generated_at_utc", "issues", "path"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            item = dict(row)
            item["issues"] = "|".join(str(issue) for issue in (row.get("issues") or []))
            writer.writerow(item)


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Feed Freshness Watchdog",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only freshness watchdog**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Status counts: `{summary.get('status_counts')}`",
        f"- Blind spot detected: **{summary.get('blind_spot_detected')}**",
        f"- Issue counts: `{summary.get('issue_counts')}`",
        "",
        "| Status | Layer | Age min | Rows | Generated | Issues |",
        "|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| `{row.get('status')}` | `{row.get('name')}` | {row.get('age_min')} | "
            f"{row.get('row_count') if row.get('row_count') is not None else ''} | "
            f"`{row.get('generated_at_utc')}` | {'; '.join(row.get('issues') or [])} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_feed_freshness_watchdog(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> int:
    payload = run_thermal_core_feed_freshness_watchdog()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_feed_freshness_watchdog "
        f"status_counts={summary.get('status_counts')} "
        f"blind_spot={summary.get('blind_spot_detected')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
