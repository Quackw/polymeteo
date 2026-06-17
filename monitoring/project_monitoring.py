from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: shared monitoring writer for the canonical live and nightly contours.

import csv
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence


LIVE_STATUS_JSON_PATH = Path("monitoring/live_status.json")
LIVE_STATUS_CSV_PATH = Path("monitoring/live_status.csv")
NIGHTLY_STATUS_JSON_PATH = Path("monitoring/nightly_status.json")
NIGHTLY_STATUS_CSV_PATH = Path("monitoring/nightly_status.csv")
SUMMARY_PATH = Path("monitoring/summary.md")


def _iso_now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _load_json(path: Path) -> Dict[str, object]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_json(path: Path, payload: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_single_row_csv(path: Path, row: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row.keys()))
        writer.writeheader()
        writer.writerow(row)


def _tail_text(path: Path, max_bytes: int = 262144) -> str:
    if not path.exists():
        return ""
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        handle.seek(max(0, size - max_bytes))
        return handle.read().decode("utf-8", errors="replace")


def _parse_log_timestamp(line: str) -> Optional[datetime]:
    if not line.startswith("[") or "]" not in line:
        return None
    ts_text = line[1 : line.find("]")]
    try:
        return datetime.strptime(ts_text, "%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _scan_runtime_log(repo_root: Path) -> Dict[str, object]:
    log_path = repo_root / "logs" / "runtime.log"
    text = _tail_text(log_path)
    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.strftime("%Y-%m-%d")
    recent_lines = [line for line in text.splitlines() if f"[{today_utc} " in line]
    error_lines = [line for line in recent_lines if "[ERROR]" in line]
    warning_lines = [line for line in recent_lines if "[WARNING]" in line]
    traceback_count = sum(1 for line in recent_lines if "Traceback" in line)
    nameerror_count = sum(1 for line in recent_lines if "NameError" in line)
    error_lines_15m = 0
    warning_lines_15m = 0
    traceback_count_60m = 0
    nameerror_count_60m = 0
    window_15m = now_utc - timedelta(minutes=15)
    window_60m = now_utc - timedelta(minutes=60)
    for line in recent_lines:
        line_dt = _parse_log_timestamp(line)
        if line_dt is None:
            continue
        if line_dt >= window_15m:
            if "[ERROR]" in line:
                error_lines_15m += 1
            if "[WARNING]" in line:
                warning_lines_15m += 1
        if line_dt >= window_60m:
            if "Traceback" in line:
                traceback_count_60m += 1
            if "NameError" in line:
                nameerror_count_60m += 1
    last_error_line = error_lines[-1] if error_lines else ""
    return {
        "log_path": str(log_path),
        "today_error_lines": len(error_lines),
        "today_warning_lines": len(warning_lines),
        "warning_lines_today_raw": len(warning_lines),
        "today_traceback_count": traceback_count,
        "today_nameerror_count": nameerror_count,
        "error_lines_15m": error_lines_15m,
        "warning_lines_15m": warning_lines_15m,
        "warning_lines_15m_raw": warning_lines_15m,
        "traceback_count_60m": traceback_count_60m,
        "nameerror_count_60m": nameerror_count_60m,
        "last_error_line": last_error_line,
        "warning_lines_today_list": warning_lines,
        "recent_lines_today": recent_lines,
    }


def _short_reason(text: str) -> str:
    if not text:
        return ""
    stripped = str(text).strip()
    if len(stripped) <= 140:
        return stripped
    return stripped[:137] + "..."


def _is_recovered_watchdog_source_error_reason(
    *,
    runtime_snapshot: Dict[str, object],
    log_metrics: Dict[str, object],
) -> bool:
    issues = runtime_snapshot.get("issues") or {}
    sources = runtime_snapshot.get("sources") or {}
    metar_pipeline = sources.get("metar_pipeline") or {}
    last_error_line = str(log_metrics.get("last_error_line") or "").strip()
    if "[MinuteRuntime] [ERROR] WATCHDOG ERROR:" not in last_error_line:
        return False
    if "(source)" not in last_error_line:
        return False
    if bool(issues.get("listener_stale")):
        return False
    if list(issues.get("failed_sources") or []) or list(issues.get("stale_sources") or []):
        return False
    if metar_pipeline.get("health_state") == "degraded" or metar_pipeline.get("status") == "failed":
        return False
    if _safe_int(log_metrics.get("traceback_count_60m")) > 0:
        return False
    if _safe_int(log_metrics.get("nameerror_count_60m")) > 0:
        return False
    return True


def _warning_line_is_suppressed_runtime_noise(
    *,
    line: str,
    runtime_snapshot: Dict[str, object],
) -> bool:
    issues = runtime_snapshot.get("issues") or {}
    sources = runtime_snapshot.get("sources") or {}
    metar_pipeline = sources.get("metar_pipeline") or {}
    failed_sources = list(issues.get("failed_sources") or [])
    stale_sources = list(issues.get("stale_sources") or [])
    stale_cities = list(issues.get("stale_cities") or [])
    has_active_source_degradation = bool(failed_sources or stale_sources or stale_cities)

    if "WATCHDOG WARNING: station data issues active:" in line:
        return not has_active_source_degradation
    if "WATCHDOG WARNING: network degraded for " in line:
        return (
            not has_active_source_degradation
            and str(metar_pipeline.get("status") or "") == "fresh"
            and str(metar_pipeline.get("health_state") or "") == "healthy"
        )
    if "WATCHDOG WARNING: metar_pipeline partial" in line:
        return (
            not has_active_source_degradation
            and str(metar_pipeline.get("status") or "") == "fresh"
            and str(metar_pipeline.get("health_state") or "") == "healthy"
        )
    if "WATCHDOG WARNING: HKO publish failed because metar_unavailable" in line:
        return (
            not has_active_source_degradation
            and not bool(issues.get("listener_stale"))
            and str(metar_pipeline.get("status") or "") == "fresh"
            and str(metar_pipeline.get("health_state") or "") == "healthy"
        )
    if "WATCHDOG WARNING: telegram listener stale for " in line:
        return not bool(issues.get("listener_stale"))
    if "[LTACProvider] [WARNING] event=ltac_read" in line:
        ltac_surface = sources.get("ltac_published_surface") or {}
        ltac_status = str(ltac_surface.get("status") or "")
        ltac_mode = str(ltac_surface.get("current_mode") or "")
        return ltac_status == "standby" and ltac_mode.startswith("inactive_")
    return False


def _normalized_warning_metrics(
    *,
    runtime_snapshot: Dict[str, object],
    log_metrics: Dict[str, object],
) -> Dict[str, int]:
    now_utc = datetime.now(timezone.utc)
    window_15m = now_utc - timedelta(minutes=15)
    warning_lines = list(log_metrics.get("warning_lines_today_list") or [])
    filtered_today = 0
    filtered_15m = 0
    for line in warning_lines:
        if _warning_line_is_suppressed_runtime_noise(line=line, runtime_snapshot=runtime_snapshot):
            continue
        filtered_today += 1
        line_dt = _parse_log_timestamp(line)
        if line_dt is not None and line_dt >= window_15m:
            filtered_15m += 1
    return {
        "warning_lines_today": filtered_today,
        "warning_lines_15m": filtered_15m,
        "warning_lines_today_raw": _safe_int(log_metrics.get("warning_lines_today_raw")),
        "warning_lines_15m_raw": _safe_int(log_metrics.get("warning_lines_15m_raw")),
    }


def _build_live_reasons(
    *,
    runtime_snapshot: Dict[str, object],
    log_metrics: Dict[str, object],
) -> List[str]:
    reasons: List[str] = []
    sources = runtime_snapshot.get("sources") or {}
    issues = runtime_snapshot.get("issues") or {}
    non_critical_source_issues = list(issues.get("non_critical_source_issues") or [])
    metar_pipeline = sources.get("metar_pipeline") or {}
    warming_up = bool((runtime_snapshot.get("cycle") or {}).get("startup_warming_up") or issues.get("startup_warming_up"))
    if metar_pipeline.get("status") != "fresh" and not warming_up:
        reasons.append(f"metar_pipeline={metar_pipeline.get('status') or 'unknown'}")
    elif metar_pipeline.get("health_state") == "degraded":
        reasons.append("metar_pipeline degraded")
    elif warming_up:
        reasons.append("startup warmup")
    failed_sources = list(issues.get("failed_sources") or [])
    if failed_sources:
        reasons.append("failed_sources=" + ", ".join(str(item) for item in failed_sources[:3]))
    stale_sources = list(issues.get("stale_sources") or [])
    if stale_sources:
        reasons.append("stale_sources=" + ", ".join(str(item) for item in stale_sources[:3]))
    if bool(issues.get("listener_stale")) and not warming_up:
        reasons.append("telegram listener stale")
    if _safe_int(log_metrics.get("traceback_count_60m")) > 0:
        reasons.append(f"tracebacks_60m={log_metrics.get('traceback_count_60m')}")
    if _safe_int(log_metrics.get("nameerror_count_60m")) > 0:
        reasons.append(f"nameerrors_60m={log_metrics.get('nameerror_count_60m')}")
    if (
        not reasons
        and _safe_int(log_metrics.get("error_lines_15m")) > 0
        and not _is_recovered_watchdog_source_error_reason(
            runtime_snapshot=runtime_snapshot,
            log_metrics=log_metrics,
        )
    ):
        reasons.append(f"error_lines_15m={log_metrics.get('error_lines_15m')}")
    if not reasons and non_critical_source_issues:
        reasons.append("non_critical_source_issues=" + ", ".join(str(item) for item in non_critical_source_issues[:3]))
    return reasons[:3]


def _normalized_live_overall_status(
    *,
    runtime_snapshot: Dict[str, object],
    issues: Dict[str, object],
    metar_pipeline: Dict[str, object],
    log_metrics: Dict[str, object],
    warming_up: bool,
) -> str:
    raw_overall_status = str(runtime_snapshot.get("overall_status") or "").strip().lower()
    has_actionable_degradation = bool(
        metar_pipeline.get("health_state") == "degraded"
        or metar_pipeline.get("status") == "failed"
        or warming_up
        or (bool(issues.get("listener_stale")) and not warming_up)
        or list(issues.get("failed_sources") or [])
        or list(issues.get("stale_sources") or [])
        or _safe_int(log_metrics.get("traceback_count_60m")) > 0
        or _safe_int(log_metrics.get("nameerror_count_60m")) > 0
    )
    if raw_overall_status == "failed":
        return "failed"
    if raw_overall_status == "degraded" and not has_actionable_degradation:
        return "ok"
    if has_actionable_degradation:
        return "degraded"
    return "ok"


def _derive_odds_source_from_trade_feed(trade_feed_payload: Dict[str, object]) -> Optional[Dict[str, object]]:
    cities = list(trade_feed_payload.get("cities") or [])
    if not cities:
        return None
    statuses = [str(row.get("odds_status") or "") for row in cities if row.get("odds_status")]
    if not statuses:
        return None
    counter = Counter(statuses)
    checked_times = [str(row.get("odds_last_checked_at") or "") for row in cities if row.get("odds_last_checked_at")]
    live_count = counter.get("live_quotes", 0)
    context_count = counter.get("cached_context_only", 0)
    inactive_count = counter.get("inactive_market", 0)
    failed_count = sum(counter.get(key, 0) for key in ("fetch_failed", "needs_verification"))
    last_checked_at = max(checked_times) if checked_times else None
    if live_count:
        return {
            "status": "fresh",
            "health_state": "healthy",
            "current_mode": "live_quotes",
            "last_success_at": last_checked_at,
            "last_error": None,
        }
    if context_count:
        return {
            "status": "partial",
            "health_state": "degraded",
            "current_mode": "cached_context_only",
            "last_success_at": last_checked_at,
            "last_error": None,
        }
    if inactive_count and not failed_count:
        return {
            "status": "standby",
            "health_state": "healthy",
            "current_mode": "inactive_market",
            "last_success_at": last_checked_at,
            "last_error": None,
        }
    if failed_count:
        return {
            "status": "stale",
            "health_state": "degraded",
            "current_mode": "needs_verification",
            "last_success_at": last_checked_at,
            "last_error": None,
        }
    return None


def _build_live_status_payload(
    *,
    repo_root: Path,
    runtime_snapshot: Optional[Dict[str, object]] = None,
    preview_rows: Optional[Sequence[Dict[str, object]]] = None,
    trade_feed_payload: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    runtime_snapshot = runtime_snapshot or _load_json(repo_root / "runtime" / "polymeteo_minute_state.json")
    preview_rows = list(preview_rows or _load_csv_rows(repo_root / "reports" / "analysis" / "preview_gate_log.csv"))
    trade_feed_payload = trade_feed_payload or {}
    sources = runtime_snapshot.get("sources") or {}
    issues = runtime_snapshot.get("issues") or {}
    cycle = runtime_snapshot.get("cycle") or {}
    odds_source_from_feed = _derive_odds_source_from_trade_feed(trade_feed_payload)
    current_odds_source = sources.get("odds") or {}
    current_odds_status = str(current_odds_source.get("status") or "")
    if odds_source_from_feed and (
        not current_odds_source
        or current_odds_status in {"", "unknown", "blocked", "stale", "failed"}
        or (
            str(odds_source_from_feed.get("status") or "") == "fresh"
            and current_odds_status != "fresh"
        )
    ):
        sources = dict(sources)
        sources["odds"] = odds_source_from_feed
    if str((sources.get("odds") or {}).get("status") or "") == "fresh":
        non_critical_source_issues = [
            str(item).strip()
            for item in (issues.get("non_critical_source_issues") or [])
            if str(item).strip() and str(item).strip() != "odds"
        ]
        if len(non_critical_source_issues) != len(list(issues.get("non_critical_source_issues") or [])):
            issues = dict(issues)
            issues["non_critical_source_issues"] = non_critical_source_issues
    metar_pipeline = sources.get("metar_pipeline") or {}
    log_metrics = _scan_runtime_log(repo_root)

    preview_counter = Counter(str(row.get("preview_verdict") or "") for row in preview_rows)
    warming_up = bool(cycle.get("startup_warming_up") or issues.get("startup_warming_up"))
    normalized_overall_status = _normalized_live_overall_status(
        runtime_snapshot=runtime_snapshot,
        issues=issues,
        metar_pipeline=metar_pipeline,
        log_metrics=log_metrics,
        warming_up=warming_up,
    )

    status = "ok"
    if (
        normalized_overall_status == "failed"
        or cycle.get("cycle_status") in {"failed", "error"}
        or metar_pipeline.get("health_state") == "down"
        or metar_pipeline.get("status") == "failed"
        or (bool(issues.get("listener_stale")) and not warming_up)
    ):
        status = "failed"
    elif normalized_overall_status == "degraded":
        status = "degraded"

    normalized_runtime_snapshot = dict(runtime_snapshot)
    normalized_runtime_snapshot["sources"] = sources
    normalized_runtime_snapshot["issues"] = issues
    normalized_runtime_snapshot["cycle"] = cycle
    warning_metrics = _normalized_warning_metrics(
        runtime_snapshot=normalized_runtime_snapshot,
        log_metrics=log_metrics,
    )
    reasons = _build_live_reasons(runtime_snapshot=normalized_runtime_snapshot, log_metrics=log_metrics)
    non_critical_source_issues = list(issues.get("non_critical_source_issues") or [])
    payload = {
        "generated_at_utc": _iso_now_utc(),
        "generated_at": None,
        "updated_at": None,
        "status": status,
        "overall_status": normalized_overall_status,
        "runtime_overall_status_raw": runtime_snapshot.get("overall_status") or "",
        "cycle_status": cycle.get("cycle_status") or "",
        "cycle_last_success_at": cycle.get("last_successful_cycle_at") or "",
        "cycle_duration_sec": cycle.get("cycle_duration_sec") or "",
        "startup_warming_up": bool(cycle.get("startup_warming_up") or issues.get("startup_warming_up")),
        "metar_pipeline_status": metar_pipeline.get("status") or "",
        "metar_pipeline_health": metar_pipeline.get("health_state") or "",
        "metar_pipeline_mode": metar_pipeline.get("current_mode") or "",
        "metar_pipeline_last_success_at": metar_pipeline.get("last_success_at") or "",
        "failed_sources_count": len(list(issues.get("failed_sources") or [])),
        "stale_sources_count": len(list(issues.get("stale_sources") or [])),
        "non_critical_source_issues_count": len(non_critical_source_issues),
        "stale_cities_count": len(list(issues.get("stale_cities") or [])),
        "updated_cities_count": len(list(cycle.get("updated_cities") or [])),
        "city_count": _safe_int(trade_feed_payload.get("city_count")) or len(list(cycle.get("updated_cities") or [])),
        "preview_allow_count": preview_counter.get("allow_preview", 0),
        "preview_review_count": preview_counter.get("needs_review", 0),
        "preview_block_count": preview_counter.get("block_preview", 0),
        "tracebacks_today": log_metrics.get("today_traceback_count") or 0,
        "nameerrors_today": log_metrics.get("today_nameerror_count") or 0,
        "error_lines_today": log_metrics.get("today_error_lines") or 0,
        "warning_lines_today": warning_metrics["warning_lines_today"],
        "tracebacks_60m": log_metrics.get("traceback_count_60m") or 0,
        "nameerrors_60m": log_metrics.get("nameerror_count_60m") or 0,
        "error_lines_15m": log_metrics.get("error_lines_15m") or 0,
        "warning_lines_15m": warning_metrics["warning_lines_15m"],
        "warning_lines_today_raw": warning_metrics["warning_lines_today_raw"],
        "warning_lines_15m_raw": warning_metrics["warning_lines_15m_raw"],
        # Backward-compatible aliases for older readers and quick one-off probes.
        "today_traceback_count": log_metrics.get("today_traceback_count") or 0,
        "today_nameerror_count": log_metrics.get("today_nameerror_count") or 0,
        "today_error_lines": log_metrics.get("today_error_lines") or 0,
        "today_warning_lines": warning_metrics["warning_lines_today"],
        "traceback_count_60m": log_metrics.get("traceback_count_60m") or 0,
        "nameerror_count_60m": log_metrics.get("nameerror_count_60m") or 0,
        "last_error_line": log_metrics.get("last_error_line") or "",
        "reasons": reasons,
        "non_critical_source_issues": non_critical_source_issues,
        "odds_source": {
            "status": (sources.get("odds") or {}).get("status"),
            "health_state": (sources.get("odds") or {}).get("health_state"),
            "current_mode": (sources.get("odds") or {}).get("current_mode"),
            "last_success_at": (sources.get("odds") or {}).get("last_success_at"),
            "last_error": (sources.get("odds") or {}).get("last_error"),
        }
        if sources.get("odds")
        else None,
        "sources": {
            key: {
                "status": value.get("status"),
                "health_state": value.get("health_state"),
                "current_mode": value.get("current_mode"),
                "last_success_at": value.get("last_success_at"),
                "last_error": value.get("last_error"),
            }
            for key, value in sources.items()
        },
    }
    payload["generated_at"] = payload["generated_at_utc"]
    payload["updated_at"] = payload["generated_at_utc"]
    return payload


def _build_nightly_status_payload(
    *,
    module_status_rows: Sequence[Dict[str, object]],
    integrity_rows: Sequence[Dict[str, object]],
    summary_status: str,
    repo_root: Path,
) -> Dict[str, object]:
    ok_modules = [row for row in module_status_rows if str(row.get("status") or "") == "ok"]
    failed_modules = [row for row in module_status_rows if str(row.get("status") or "") != "ok"]
    present_artifacts = [row for row in integrity_rows if str(row.get("status") or "") == "ok"]
    missing_artifacts = [row for row in integrity_rows if str(row.get("status") or "") != "ok"]

    status = "ok"
    if summary_status not in {"ok", "complete"}:
        status = "partial"
    if module_status_rows and len(ok_modules) == 0:
        status = "failed"
    if missing_artifacts and len(present_artifacts) == 0:
        status = "failed"

    city_status_rows = 0
    city_status_path = repo_root / "reports" / "analysis" / "city_status_matrix.csv"
    if city_status_path.exists():
        with city_status_path.open(encoding="utf-8") as handle:
            city_status_rows = max(0, sum(1 for _ in handle) - 1)

    reasons: List[str] = []
    if failed_modules:
        reasons.append("failed modules: " + ", ".join(str(row.get("block_name") or "") for row in failed_modules[:3]))
    if missing_artifacts:
        reasons.append(f"missing artifacts: {len(missing_artifacts)}")
    if not reasons:
        reasons.append(f"covered cities: {city_status_rows}")

    payload = {
        "generated_at_utc": _iso_now_utc(),
        "status": status,
        "nightly_summary_status": summary_status,
        "module_total": len(module_status_rows),
        "module_ok_count": len(ok_modules),
        "module_failed_count": len(failed_modules),
        "artifact_total": len(integrity_rows),
        "artifact_present_count": len(present_artifacts),
        "artifact_missing_count": len(missing_artifacts),
        "covered_city_count": city_status_rows,
        "failed_blocks": [str(row.get("block_name") or "") for row in failed_modules],
        "reasons": reasons[:3],
    }
    return payload


def _render_summary(live_status: Optional[Dict[str, object]], nightly_status: Optional[Dict[str, object]]) -> str:
    live_status = live_status or {}
    nightly_status = nightly_status or {}

    live_label = str(live_status.get("status") or "unknown").upper()
    nightly_label = str(nightly_status.get("status") or "unknown").upper()
    live_reasons = list(live_status.get("reasons") or [])
    nightly_reasons = list(nightly_status.get("reasons") or [])

    return "\n".join(
        [
            "# Monitoring summary",
            "",
            "## Live contour",
            f"- Status: **{live_label}**.",
            f"- METAR pipeline: `{live_status.get('metar_pipeline_status') or '?'}` / `{live_status.get('metar_pipeline_health') or '?'}` / `{live_status.get('metar_pipeline_mode') or '?'}`.",
            f"- Non-critical source issues: `{live_status.get('non_critical_source_issues_count', 0)}`.",
            f"- Preview gate: allow `{live_status.get('preview_allow_count', 0)}`, review `{live_status.get('preview_review_count', 0)}`, blocked `{live_status.get('preview_block_count', 0)}`.",
            f"- Recent log pressure: errors 15m `{live_status.get('error_lines_15m', 0)}`, tracebacks 60m `{live_status.get('tracebacks_60m', 0)}`, nameerrors 60m `{live_status.get('nameerrors_60m', 0)}`.",
            f"- Reasons: {', '.join(str(item) for item in live_reasons[:2]) if live_reasons else 'none'}.",
            "",
            "## Nightly contour",
            f"- Status: **{nightly_label}**.",
            f"- Modules: `{nightly_status.get('module_ok_count', 0)}` ok / `{nightly_status.get('module_failed_count', 0)}` failed.",
            f"- Artifact completeness: `{nightly_status.get('artifact_present_count', 0)}` / `{nightly_status.get('artifact_total', 0)}` present.",
            f"- Reasons: {', '.join(str(item) for item in nightly_reasons[:2]) if nightly_reasons else 'none'}.",
            "",
        ]
    )


def write_monitoring_summary(repo_root: Path) -> Path:
    live_status = _load_json(repo_root / LIVE_STATUS_JSON_PATH)
    nightly_status = _load_json(repo_root / NIGHTLY_STATUS_JSON_PATH)
    summary_path = repo_root / SUMMARY_PATH
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(_render_summary(live_status, nightly_status), encoding="utf-8")
    return summary_path


def write_live_monitoring_outputs(
    *,
    repo_root: Path,
    runtime_snapshot: Optional[Dict[str, object]] = None,
    preview_rows: Optional[Sequence[Dict[str, object]]] = None,
    trade_feed_payload: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    payload = _build_live_status_payload(
        repo_root=repo_root,
        runtime_snapshot=runtime_snapshot,
        preview_rows=preview_rows,
        trade_feed_payload=trade_feed_payload,
    )
    json_path = repo_root / LIVE_STATUS_JSON_PATH
    csv_path = repo_root / LIVE_STATUS_CSV_PATH
    _write_json(json_path, payload)
    _write_single_row_csv(
        csv_path,
        {
            key: value
            for key, value in payload.items()
            if key not in {"sources", "reasons"}
        }
        | {
            "reasons": " | ".join(str(item) for item in payload.get("reasons") or []),
        },
    )
    summary_path = write_monitoring_summary(repo_root)
    return {
        "json_path": json_path,
        "csv_path": csv_path,
        "summary_path": summary_path,
        "payload": payload,
    }


def write_nightly_monitoring_outputs(
    *,
    repo_root: Path,
    module_status_rows: Sequence[Dict[str, object]],
    integrity_rows: Sequence[Dict[str, object]],
    summary_status: str,
) -> Dict[str, object]:
    payload = _build_nightly_status_payload(
        module_status_rows=module_status_rows,
        integrity_rows=integrity_rows,
        summary_status=summary_status,
        repo_root=repo_root,
    )
    json_path = repo_root / NIGHTLY_STATUS_JSON_PATH
    csv_path = repo_root / NIGHTLY_STATUS_CSV_PATH
    _write_json(json_path, payload)
    _write_single_row_csv(
        csv_path,
        {
            **payload,
            "failed_blocks": " | ".join(str(item) for item in payload.get("failed_blocks") or []),
            "reasons": " | ".join(str(item) for item in payload.get("reasons") or []),
        },
    )
    summary_path = write_monitoring_summary(repo_root)
    return {
        "json_path": json_path,
        "csv_path": csv_path,
        "summary_path": summary_path,
        "payload": payload,
    }
