#!/usr/bin/env python3
"""Audit whether the weather/temperature core is understandable per city.

Read-only. This report is the operator-facing invariant check for the thermal
core: warming phase, peak/stall interpretation, source quality, market ladder
coverage, and the specific variables that can distort the core.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
ACTIVE_WINDOW_JSON = ANALYSIS_DIR / "thermal_core_active_window_audit.json"
SOURCE_MOVEMENT_JSON = ANALYSIS_DIR / "source_thermal_movement_audit.json"
ROUTER_JSON = ANALYSIS_DIR / "thermal_core_strategy_router.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_invariant_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_invariant_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_invariant_audit.csv"

SOURCE_HARD_FLAGS = {
    "source_conflict",
    "source_divergence",
    "wu_metar_divergence",
    "pws_metar_divergence",
    "settlement_source_conflict",
    "temperature_delta_gt_1c",
}
FORECAST_DISTORTION_FLAGS = {
    "forecast_conflict",
    "taf_conflict",
    "nowcast_conflict",
    "model_too_hot",
    "model_too_cold",
}
MISSING_MARKET_FLAGS = {
    "actual_bucket_not_scanned",
    "missing_actual_bucket",
    "missing_actual_bucket_quote_scan",
    "market_topology_unavailable",
    "missing_no_token_or_open_topology",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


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


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "core_grade",
        "core_status",
        "icao",
        "city",
        "thermal_phase",
        "profile",
        "source_grade",
        "source_status",
        "temperature_phase",
        "warm30_c_h",
        "warm60_c_h",
        "warm120_c_h",
        "stall_h",
        "expected_remaining_gain_c",
        "peak_local",
        "active_warm_window_local",
        "peak_plateau_window_local",
        "post_peak_review_window_local",
        "router_strategy",
        "router_permission",
        "invariant_blockers",
        "distortion_risks",
        "next_core_action",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = dict(row)
            for key in ("invariant_blockers", "distortion_risks"):
                if isinstance(flat.get(key), list):
                    flat[key] = "|".join(str(item) for item in flat[key])
            writer.writerow(flat)


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    output: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            output[icao] = row
    return output


def risk_tokens(*values: Any) -> set[str]:
    tokens: set[str] = set()
    for value in values:
        if isinstance(value, list):
            tokens.update(str(item) for item in value)
        elif isinstance(value, str):
            normalized = value.replace(",", "|").replace(";", "|")
            tokens.update(token.strip() for token in normalized.split("|") if token.strip())
        elif value:
            tokens.add(str(value))
    return tokens


def status_from_blockers(blockers: Sequence[str]) -> tuple[str, str]:
    hard = {
        "missing_thermal_phase",
        "missing_temperature_trace",
        "source_conflict",
        "settlement_source_conflict",
        "missing_actual_bucket",
        "actual_temp_stale_for_live",
    }
    if any(blocker in hard or blocker.startswith("source_conflict") for blocker in blockers):
        return "D", "core_degraded"
    if blockers:
        return "C", "core_watch"
    return "B", "core_understood"


def next_action(blockers: Sequence[str], risks: Sequence[str]) -> str:
    blocker_set = set(blockers)
    risk_set = set(risks)
    if "missing_temperature_trace" in blocker_set:
        return "restore fresh feature trace before strategy decisions"
    if "missing_active_windows" in blocker_set or "low_window_confidence" in blocker_set:
        return "backfill same-season warming history and recompute city windows"
    if blocker_set & {"source_conflict", "settlement_source_conflict", "weak_source_grade"}:
        return "fix settlement/source passport before live promotion"
    if blocker_set & {"missing_actual_bucket", "actual_bucket_not_scanned", "market_ladder_gap"}:
        return "repair topology/quote ladder around actual and neighbor buckets"
    if "wide_model_spread" in blocker_set or risk_set & FORECAST_DISTORTION_FLAGS:
        return "keep shadow until model spread and forecast conflict are explained"
    if "no_closeout_proof" in blocker_set:
        return "collect closeout proof for selected strategy and city window"
    return "core is readable; continue evidence collection and strategy-specific gating"


def classify_city(
    passport: Mapping[str, Any],
    active: Mapping[str, Any],
    movement: Mapping[str, Any],
    router: Mapping[str, Any],
) -> dict[str, Any]:
    icao = str(passport.get("icao") or movement.get("icao") or router.get("icao") or "").strip().upper()
    source_grade = str(passport.get("source_grade") or movement.get("source_grade") or "unknown").upper()
    thermal_phase = str(passport.get("thermal_phase") or router.get("phase") or movement.get("movement_status") or "unknown")
    temperature_phase = str(passport.get("temperature_phase") or movement.get("temperature_phase") or "")
    warm30 = safe_float(passport.get("warm30_c_h") or movement.get("warm30_c_h"))
    warm60 = safe_float(passport.get("warm60_c_h") or movement.get("warm60_c_h"))
    warm120 = safe_float(passport.get("warm120_c_h") or movement.get("warm120_c_h"))
    stall_h = safe_float(passport.get("stall_h") or movement.get("stall_h"))
    remaining = safe_float(passport.get("expected_remaining_gain_c") or movement.get("expected_remaining_gain_c"))
    quote_rows = safe_float(passport.get("hub_quote_rows"), 0.0) or 0.0
    model_spread = safe_float(passport.get("model_spread_c") or router.get("model_spread_c"))

    flags = risk_tokens(
        passport.get("source_issues"),
        passport.get("source_blockers"),
        movement.get("source_flags"),
        movement.get("issues"),
        router.get("corridor_blockers"),
    )

    blockers: list[str] = []
    risks: list[str] = []
    if thermal_phase in {"", "unknown", "none"}:
        blockers.append("missing_thermal_phase")
    if safe_float(movement.get("thermal_points")) is not None and safe_float(movement.get("thermal_points"), 0.0) < 3:
        blockers.append("missing_temperature_trace")
    if source_grade in {"D", "F", "UNKNOWN"}:
        blockers.append("weak_source_grade")
    if flags & SOURCE_HARD_FLAGS:
        blockers.append("source_conflict")
    if flags & MISSING_MARKET_FLAGS:
        blockers.append("market_ladder_gap")
    if str(passport.get("actual_bucket") or movement.get("actual_bucket") or "") in {"", "None", "none"}:
        blockers.append("missing_actual_bucket")
    if quote_rows <= 0:
        blockers.append("missing_quote_ladder")
    if active and active.get("confidence") == "low":
        blockers.append("low_window_confidence")
    if not active:
        blockers.append("missing_active_windows")
    if router and str(router.get("permission") or "") in {"blocked", "none"}:
        risks.append("no_trade_permission_now")
    if model_spread is not None and model_spread > 2.5:
        blockers.append("wide_model_spread")

    if flags & FORECAST_DISTORTION_FLAGS:
        risks.append("forecast_or_nowcast_conflict")
    if warm60 is not None and warm60 >= 3.0:
        risks.append("fast_warm_can_overshoot_exact_bucket")
    if warm60 is not None and warm60 <= 0.6 and remaining is not None and remaining > 1.5:
        risks.append("slow_warm_but_model_still_expects_gain")
    if stall_h is not None and stall_h >= 0.5 and remaining is not None and remaining > 1.2:
        risks.append("stall_vs_remaining_gain_disagreement")
    if temperature_phase == "past_peak" and remaining is not None and remaining > 1.2:
        risks.append("past_peak_but_forecast_has_room")
    if source_grade == "C":
        risks.append("source_grade_C_requires_shadow_evidence")

    core_grade, core_status = status_from_blockers(blockers)
    return {
        "icao": icao,
        "city": passport.get("city") or movement.get("city") or router.get("city") or icao,
        "core_grade": core_grade,
        "core_status": core_status,
        "profile": passport.get("profile"),
        "thermal_phase": thermal_phase,
        "temperature_phase": temperature_phase,
        "source_grade": source_grade,
        "source_status": passport.get("source_status"),
        "warm30_c_h": warm30,
        "warm60_c_h": warm60,
        "warm120_c_h": warm120,
        "stall_h": stall_h,
        "expected_remaining_gain_c": remaining,
        "peak_local": passport.get("peak_local") or movement.get("peak_local"),
        "actual_bucket": passport.get("actual_bucket") or movement.get("actual_bucket"),
        "current_bucket": movement.get("current_bucket"),
        "active_warm_window_local": active.get("active_warm_window_local"),
        "peak_plateau_window_local": active.get("peak_plateau_window_local"),
        "post_peak_review_window_local": active.get("post_peak_review_window_local"),
        "active_window_confidence": active.get("confidence"),
        "router_strategy": passport.get("router_strategy") or router.get("selected_strategy"),
        "router_permission": passport.get("router_permission") or router.get("permission"),
        "router_phase": router.get("phase"),
        "invariant_blockers": blockers,
        "distortion_risks": risks,
        "next_core_action": next_action(blockers, risks),
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_grade = Counter(str(row.get("core_grade")) for row in rows)
    blockers = Counter(
        blocker
        for row in rows
        for blocker in (row.get("invariant_blockers") if isinstance(row.get("invariant_blockers"), list) else [])
    )
    risks = Counter(
        risk
        for row in rows
        for risk in (row.get("distortion_risks") if isinstance(row.get("distortion_risks"), list) else [])
    )
    understood = [row.get("icao") for row in rows if row.get("core_status") == "core_understood"]
    return {
        "cities": len(rows),
        "by_core_grade": dict(by_grade),
        "understood_cities": understood,
        "understood_count": len(understood),
        "top_blockers": dict(blockers.most_common(8)),
        "top_distortion_risks": dict(risks.most_common(8)),
    }


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    active_window_json: Path = ACTIVE_WINDOW_JSON,
    source_movement_json: Path = SOURCE_MOVEMENT_JSON,
    router_json: Path = ROUTER_JSON,
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    passport_payload = read_json(passport_json, {})
    active_payload = read_json(active_window_json, {})
    movement_payload = read_json(source_movement_json, {})
    router_payload = read_json(router_json, {})
    passport_rows = by_icao(passport_payload)
    active_rows = by_icao(active_payload)
    movement_rows = by_icao(movement_payload)
    router_rows = by_icao(router_payload)
    icaos = sorted(set(passport_rows) | set(active_rows) | set(movement_rows) | set(router_rows))
    rows = [
        classify_city(
            passport_rows.get(icao, {}),
            active_rows.get(icao, {}),
            movement_rows.get(icao, {}),
            router_rows.get(icao, {}),
        )
        for icao in icaos
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_invariant_audit",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "city_passport_matrix": str(passport_json),
            "thermal_core_active_window_audit": str(active_window_json),
            "source_thermal_movement_audit": str(source_movement_json),
            "thermal_core_strategy_router": str(router_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Invariant Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit. No orders, no live flags.",
        "",
        "## What The Core Must Understand",
        "",
        "- Time: active warm-up, peak/plateau, post-peak review window.",
        "- Temperature movement: warm30/warm60/warm120, stall, remaining gain.",
        "- Weather distortion: source conflict, forecast/model disagreement, stale actuals, cloud/nowcast conflict.",
        "- Market mapping: actual bucket, neighbor buckets, quote ladder, settlement station.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Core grades: `{summary.get('by_core_grade')}`",
        f"- Understood cities: **{summary.get('understood_count')}**",
        f"- Top blockers: `{summary.get('top_blockers')}`",
        f"- Top distortion risks: `{summary.get('top_distortion_risks')}`",
        "",
        "## City Invariants",
        "",
        "| Core | ICAO | City | Phase | Warm/Stall | Windows | Source | Strategy | Blockers | Next action |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        warm = (
            f"w30={row.get('warm30_c_h')}, w60={row.get('warm60_c_h')}, "
            f"stall={row.get('stall_h')}, rem={row.get('expected_remaining_gain_c')}"
        )
        windows = (
            f"warm {row.get('active_warm_window_local')}; "
            f"peak {row.get('peak_plateau_window_local')}; "
            f"post {row.get('post_peak_review_window_local')}"
        )
        blockers = ", ".join(str(item) for item in row.get("invariant_blockers") or []) or "none"
        strategy = f"{row.get('router_strategy')} / {row.get('router_permission')}"
        source = f"{row.get('source_grade')} {row.get('source_status') or ''}"
        lines.append(
            f"| {row.get('core_grade')} | `{row.get('icao')}` | {row.get('city')} | "
            f"{row.get('thermal_phase')} | {warm} | {windows} | {source} | "
            f"{strategy} | {blockers} | {row.get('next_core_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_invariant_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_invariant_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_invariant_audit "
        f"cities={summary.get('cities')} "
        f"grades={summary.get('by_core_grade')} "
        f"understood={summary.get('understood_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
