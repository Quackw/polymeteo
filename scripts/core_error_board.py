#!/usr/bin/env python3
"""Core error board for the weather-first temperature stack.

This report turns weak core outcomes into explicit learning/repair tasks. It
joins the current core confidence, bucket probability, core-vs-market bridge,
and forward-core evidence. It is read-only and never approves money.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CORE_CONFIDENCE_JSON = ANALYSIS_DIR / "core_confidence_board.json"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
CORE_VS_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
FORWARD_CORE_JSON = ANALYSIS_DIR / "forward_core_evidence_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "core_error_board.json"
OUTPUT_MD = ANALYSIS_DIR / "core_error_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "core_error_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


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


def latest_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        old = out.get(icao)
        if old is None:
            out[icao] = row
            continue
        old_score = safe_float(old.get("core_confidence_score") or old.get("best_probability") or old.get("core_probability"), 0.0) or 0.0
        new_score = safe_float(row.get("core_confidence_score") or row.get("best_probability") or row.get("core_probability"), 0.0) or 0.0
        if new_score >= old_score:
            out[icao] = row
    return out


def forward_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out.setdefault(icao, []).append(row)
    return out


def errors_from_core(
    *,
    icao: str,
    confidence: Mapping[str, Any],
    bucket: Mapping[str, Any],
    market_rows: list[Mapping[str, Any]],
    forward_rows: list[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    city = confidence.get("city") or bucket.get("city") or next((row.get("city") for row in market_rows if row.get("city")), None)
    core_conf = str(confidence.get("core_confidence") or "")
    core_score = safe_float(confidence.get("core_confidence_score"), 0.0) or 0.0
    bucket_posture = str(bucket.get("bucket_posture") or "")
    probability_method = str(bucket.get("probability_method") or "")
    herbie_surface_status = str(bucket.get("herbie_surface_status") or "")
    best_probability = safe_float(bucket.get("best_probability"))
    weather = str(confidence.get("weather_trust_verdict") or bucket.get("weather_trust_verdict") or "")
    heating = str(confidence.get("heating_path") or bucket.get("heating_path") or "")

    def add(error_type: str, severity: str, evidence: str, next_action: str, source_layer: str = "core") -> None:
        out.append(
            {
                "icao": icao,
                "city": city,
                "error_type": error_type,
                "severity": severity,
                "source_layer": source_layer,
                "evidence": evidence,
                "next_action": next_action,
                "core_confidence": core_conf,
                "core_confidence_score": core_score,
                "bucket_posture": bucket_posture,
                "probability_method": probability_method,
                "heating_path": heating,
                "weather_trust_verdict": weather,
                "money_allowed_by_this_report": False,
            }
        )

    if core_conf == "core_blocked_source":
        add("source_blocks_core", "high", "core_confidence=core_blocked_source", "repair/validate source before any market edge can count", "source")
    if core_conf == "core_blocked_late":
        add("late_core_context_only", "medium", "core_confidence=core_blocked_late", "use as closeout/context only; wait for next active window", "time")
    if core_conf in {"core_confidence_low", "core_watch_only"} and core_score < 45:
        add("low_core_confidence", "medium", f"score={core_score}", "collect more weather/trace evidence before promotion")
    if bucket_posture == "probability_missing":
        add("missing_bucket_probability", "high", "bucket_probability surface missing", "repair Herbie/probability surface or fallback inputs", "probability")
    elif probability_method == "fallback_forecast_bucket_normal":
        if herbie_surface_status == "stale_local_date_available":
            add(
                "stale_herbie_probability_surface",
                "medium",
                "Herbie surface exists only for older local_date; current row fell back",
                "refresh current-day Herbie probability surface before trusting bucket-quality improvements",
                "probability",
            )
        add("fallback_probability_surface", "low", "using fallback probability surface", "prefer fresh Herbie/model probability surface when available", "probability")
    if best_probability is not None and best_probability < 0.25:
        add("weak_bucket_focus", "medium", f"best_probability={best_probability:.3f}", "do not chase; wait for stronger local bucket focus", "probability")
    if weather == "weather_warns_against_bucket_chase":
        add("weather_contradicts_chase", "high", weather, "lower priority or block until weather variables stop contradicting")
    if weather == "insufficient_weather_variables":
        add("insufficient_weather_variables", "medium", weather, "collect cloud/wind/dewpoint/precip variables for this city")

    missing_quote = [row for row in market_rows if row.get("market_verdict") == "missing_market_quote"]
    if missing_quote:
        add("missing_market_quote_for_core_bucket", "medium", f"rows={len(missing_quote)}", "repair quote mapping/capture for core target bucket", "market")
    low_prob = [row for row in market_rows if row.get("market_verdict") == "core_probability_too_low"]
    if low_prob:
        add("market_seen_but_core_probability_too_low", "low", f"rows={len(low_prob)}", "keep as negative training; do not promote")
    richer = [row for row in market_rows if row.get("market_verdict") == "market_richer_than_core"]
    if richer:
        add("market_richer_than_core", "medium", f"rows={len(richer)}", "avoid entry; market already prices above core")

    died = [row for row in forward_rows if row.get("outcome") == "forward_core_died"]
    if died:
        worst = max(died, key=lambda row: safe_float(row.get("core_minus_yes_edge"), 0.0) or 0.0)
        add(
            "forward_core_false_positive",
            "high",
            f"signals={len(died)} edge={safe_float(worst.get('core_minus_yes_edge'), 0.0):.3f}",
            "tighten core-vs-market edge with ladder/lift/weather confirmation",
            "forward",
        )
    pending = [row for row in forward_rows if row.get("outcome") == "pending_quote_path"]
    if pending:
        add("forward_core_pending", "low", f"signals={len(pending)}", "wait for quote path before judging signal", "forward")
    developing = [row for row in forward_rows if row.get("outcome") == "forward_core_developing"]
    if developing:
        add("forward_core_developing", "low", f"signals={len(developing)}", "keep tracking until clean/died closeout", "forward")
    return out


def build_payload(
    *,
    core_confidence_json: Path = CORE_CONFIDENCE_JSON,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    core_vs_market_json: Path = CORE_VS_MARKET_JSON,
    forward_core_json: Path = FORWARD_CORE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    confidence_map = latest_by_icao(read_json(core_confidence_json))
    bucket_map = latest_by_icao(read_json(bucket_probability_json))
    market_map = forward_by_icao(read_json(core_vs_market_json))
    forward_map = forward_by_icao(read_json(forward_core_json))
    icaos = sorted(set(confidence_map) | set(bucket_map) | set(market_map) | set(forward_map))
    out_rows: list[dict[str, Any]] = []
    for icao in icaos:
        out_rows.extend(
            errors_from_core(
                icao=icao,
                confidence=confidence_map.get(icao, {}),
                bucket=bucket_map.get(icao, {}),
                market_rows=market_map.get(icao, []),
                forward_rows=forward_map.get(icao, []),
            )
        )
    severity_order = {"high": 0, "medium": 1, "low": 2}
    out_rows.sort(key=lambda row: (severity_order.get(str(row.get("severity")), 9), str(row.get("error_type")), str(row.get("icao"))))
    by_type = Counter(str(row.get("error_type")) for row in out_rows)
    by_severity = Counter(str(row.get("severity")) for row in out_rows)
    by_layer = Counter(str(row.get("source_layer")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "core_error_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_error_type": dict(by_type),
            "by_severity": dict(by_severity),
            "by_layer": dict(by_layer),
            "high_severity_icaos": sorted({row["icao"] for row in out_rows if row.get("severity") == "high"}),
            "top_repair_tasks": [
                {
                    "icao": row.get("icao"),
                    "error_type": row.get("error_type"),
                    "severity": row.get("severity"),
                    "next_action": row.get("next_action"),
                }
                for row in out_rows[:12]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "core_confidence_json": str(core_confidence_json),
            "bucket_probability_json": str(bucket_probability_json),
            "core_vs_market_json": str(core_vs_market_json),
            "forward_core_json": str(forward_core_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Core Error Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only core learning and repair board**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By severity: `{s.get('by_severity')}`",
        f"- By layer: `{s.get('by_layer')}`",
        f"- High severity ICAOs: `{s.get('high_severity_icaos')}`",
        "",
        "| Severity | ICAO | Error | Layer | Evidence | Next action |",
        "|---|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {severity} | `{icao}` | {error} | {layer} | {evidence} | {action} |".format(
                severity=row.get("severity"),
                icao=row.get("icao"),
                error=row.get("error_type"),
                layer=row.get("source_layer"),
                evidence=row.get("evidence"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "severity",
    "icao",
    "city",
    "error_type",
    "source_layer",
    "evidence",
    "next_action",
    "core_confidence",
    "core_confidence_score",
    "bucket_posture",
    "probability_method",
    "heating_path",
    "weather_trust_verdict",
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
                writer.writerow(dict(row))


def run_core_error_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_core_error_board()
    s = payload["summary"]
    print(
        "core_error_board "
        f"rows={s['rows']} high={s['by_severity'].get('high', 0)} "
        f"medium={s['by_severity'].get('medium', 0)} low={s['by_severity'].get('low', 0)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
