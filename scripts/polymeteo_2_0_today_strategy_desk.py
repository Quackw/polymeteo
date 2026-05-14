#!/usr/bin/env python3
"""Build today's compact Strategy/Risk desk from shadow artifacts.

The desk answers one practical question: which pending NO/avoid cases deserve
operator attention today, and which should stay watch-only. It is shadow-only
and does not place or recommend automatic orders.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.time_oracle import TimeOracle  # noqa: E402


CASE_STUDIES_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_case_studies.json"
CITY_RADAR_JSON = BASE_DIR / "reports" / "analysis" / "city_radar_today.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def current_market_local_date(icao: Any, *, now: Optional[datetime] = None) -> Optional[str]:
    code = str(icao or "").strip().upper()
    if not code:
        return None
    current = now or datetime.now(timezone.utc)
    try:
        return TimeOracle.get_local_time(code, now_utc=current).date().isoformat()
    except Exception:
        return None


def is_current_market_day(row: Mapping[str, Any], *, now: Optional[datetime] = None) -> bool:
    icao = row.get("icao")
    local_date = str(row.get("local_date") or "").strip()
    current_date = current_market_local_date(icao, now=now)
    return bool(local_date and current_date and local_date == current_date)


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1.0:
        parsed *= 100.0
    return f"{parsed:.1f}%"


def radar_index(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def classify_priority(case: Mapping[str, Any], radar: Mapping[str, Any]) -> Dict[str, Any]:
    market = case.get("what_market_said") or {}
    model = case.get("model_context") or {}
    yes_probability = safe_float(market.get("yes_probability"))
    no_price = safe_float(market.get("no_price"))
    edge = safe_float(market.get("edge_pct")) or 0.0
    no_wins = int(radar.get("no_wins") or 0)
    no_losses = int(radar.get("no_losses") or 0)

    score = abs(edge)
    if no_wins > no_losses:
        score += 8.0
    if no_price is not None and 0.2 <= no_price <= 0.85:
        score += 5.0
    if yes_probability is not None and 0.15 <= yes_probability <= 0.45:
        score += 4.0
    if str(model.get("bias_gate_status") or "") == "observe_only":
        score -= 3.0

    reason = str(case.get("why_model_no") or "")
    if "конфликт" in reason or "расход" in reason:
        score -= 2.0

    if score >= 30:
        priority = "high"
        desk_action = "NO review first"
        battle_side = "NO"
        battle_label = "NO"
    elif score >= 18:
        priority = "medium"
        desk_action = "NO watch"
        battle_side = "NO"
        battle_label = "NO"
    else:
        priority = "low"
        desk_action = "watch only"
        battle_side = "WATCH"
        battle_label = "только наблюдать"

    return {
        "priority": priority,
        "priority_score": round(score, 2),
        "desk_action": desk_action,
        "battle_side": battle_side,
        "battle_label": battle_label,
    }


def watch_instruction(case: Mapping[str, Any], radar: Mapping[str, Any]) -> str:
    market = case.get("what_market_said") or {}
    model = case.get("model_context") or {}
    parts: List[str] = []
    if radar.get("no_wins"):
        parts.append(f"у города есть закрытые NO wins {radar.get('no_wins')}/{int(radar.get('no_wins') or 0) + int(radar.get('no_losses') or 0)}")
    edge = safe_float(market.get("edge_pct"))
    if edge is not None:
        parts.append(f"edge {edge:.1f}pp против YES")
    if model.get("model_disagreement_status"):
        parts.append(f"модельный конфликт: {model.get('model_disagreement_status')}")
    if model.get("bias_gate_status"):
        parts.append(f"bias gate: {model.get('bias_gate_status')}")
    if not parts:
        parts.append("ждать подтверждённого факта и рынка")
    return "; ".join(parts[:3])


def build_rows(
    *,
    cases: Sequence[Mapping[str, Any]],
    radar_rows: Sequence[Mapping[str, Any]],
    current_only: bool = False,
) -> List[Dict[str, Any]]:
    radar = radar_index(radar_rows)
    output: List[Dict[str, Any]] = []
    for case in cases:
        if case.get("status") != "pending":
            continue
        if case.get("final_outcome") not in {"pending", None}:
            continue
        if current_only and not is_current_market_day(case):
            continue
        icao = str(case.get("icao") or "").upper()
        city_radar = radar.get(icao, {})
        priority = classify_priority(case, city_radar)
        market = case.get("what_market_said") or {}
        model = case.get("model_context") or {}
        output.append(
            {
                "icao": icao,
                "city": case.get("city"),
                "local_date": case.get("local_date"),
                "bucket_c": case.get("bucket_c"),
                "desk_action": priority["desk_action"],
                "priority": priority["priority"],
                "priority_score": priority["priority_score"],
                "battle_side": priority["battle_side"],
                "battle_label": priority["battle_label"],
                "yes_probability": market.get("yes_probability"),
                "no_price": market.get("no_price"),
                "edge_pct": market.get("edge_pct"),
                "city_status": city_radar.get("city_status"),
                "trust_level": city_radar.get("trust_level"),
                "no_wins": city_radar.get("no_wins", 0),
                "no_losses": city_radar.get("no_losses", 0),
                "model_context": model,
                "why_model_no": case.get("why_model_no"),
                "watch_instruction": watch_instruction(case, city_radar),
                "polymarket_url": case.get("polymarket_url"),
            }
        )
    return sorted(
        output,
        key=lambda row: (
            {"high": 0, "medium": 1, "low": 2}.get(str(row.get("priority")), 3),
            -float(row.get("priority_score") or 0.0),
            str(row.get("icao") or ""),
            float(row.get("bucket_c") or 0.0),
        ),
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "rows": len(rows),
        "by_priority": {
            priority: sum(1 for row in rows if row.get("priority") == priority)
            for priority in ["high", "medium", "low"]
        },
        "by_city": {
            icao: sum(1 for row in rows if row.get("icao") == icao)
            for icao in sorted({str(row.get("icao") or "") for row in rows})
            if icao
        },
        "top": [
            {
                "icao": row.get("icao"),
                "bucket_c": row.get("bucket_c"),
                "priority": row.get("priority"),
                "desk_action": row.get("desk_action"),
                "edge_pct": row.get("edge_pct"),
            }
            for row in rows[:5]
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Today Strategy Desk",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This is an operator focus table, not execution.",
        "",
        "## Summary",
        "",
        f"- Pending NO cases: **{summary.get('rows')}**",
        f"- By priority: `{summary.get('by_priority')}`",
        f"- By city: `{summary.get('by_city')}`",
        "",
        "## Focus Table",
        "",
        "| Priority | City | Bucket | Деньги | Action | YES | NO | Edge | Score | Watch |",
        "|---|---|---:|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('priority')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('battle_label')} | {row.get('desk_action')} | {pct(row.get('yes_probability'))} | {pct(row.get('no_price'))} | "
            f"{row.get('edge_pct')}pp | {row.get('priority_score')} | {row.get('watch_instruction')} |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `NO review first`: first manual inspection queue; still shadow-only.",
            "- `NO watch`: useful case, but wait for stronger source/market confirmation.",
            "- `watch only`: training data unless the market/pogoda setup changes.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_today_strategy_desk(
    *,
    case_studies_json: Path = CASE_STUDIES_JSON,
    city_radar_json: Path = CITY_RADAR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    cases_payload = read_json(case_studies_json, {})
    radar_payload = read_json(city_radar_json, {})
    rows = build_rows(
        cases=cases_payload.get("rows") if isinstance(cases_payload.get("rows"), list) else [],
        radar_rows=radar_payload.get("rows") if isinstance(radar_payload.get("rows"), list) else [],
        current_only=True,
    )
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "case_studies": str(case_studies_json),
            "city_radar": str(city_radar_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_today_strategy_desk()
    summary = payload.get("summary") or {}
    print(
        "today_strategy_desk "
        f"rows={summary.get('rows')} "
        f"priority={summary.get('by_priority')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
