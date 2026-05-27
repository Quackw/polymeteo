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
US_TRADING_PASSPORT_JSON = BASE_DIR / "reports" / "analysis" / "us_trading_passport.json"
DRY_RUN_SIGNAL_AUDIT_JSONL = BASE_DIR / "data" / "dry_run_signal_audit.jsonl"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.md"
US_ICAOS = {"KAUS", "KATL", "KDAL", "KHOU", "KLAX", "KLGA", "KMIA", "KORD", "KSEA"}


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


def as_probability(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if parsed > 1.0 and parsed <= 100.0:
        parsed /= 100.0
    if not (0.0 <= parsed <= 1.0):
        return None
    return parsed


def edge_to_pp(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return parsed * 100.0 if abs(parsed) <= 1.0 else parsed


def read_jsonl_rows(path: Path, *, limit: int = 2500) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows: List[Dict[str, Any]] = []
    for line in lines[-limit:]:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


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


def dry_run_probe_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("target_local_date") or row.get("local_date") or ""),
        str(row.get("contract_label") or row.get("bucket_c") or ""),
    )


def latest_dry_run_rows(rows: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    latest: Dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows:
        key = dry_run_probe_key(row)
        if not all(key):
            continue
        previous = latest.get(key)
        if previous is None or str(row.get("timestamp_utc") or "") >= str(previous.get("timestamp_utc") or ""):
            latest[key] = row
    return list(latest.values())


def dry_run_probe_candidate(
    row: Mapping[str, Any],
    *,
    radar: Mapping[str, Mapping[str, Any]],
    us_passport: Mapping[str, Mapping[str, Any]],
    current_only: bool,
) -> Optional[Dict[str, Any]]:
    """Convert a fresh dry-run row into a small live-probe candidate.

    This is deliberately narrower than the normal dry-run logic: it only
    considers live-quoted current-day rows with usable source quality and a
    sizeable market/model mismatch. It exists so the live bot can learn from
    small real-money probes when the older NO case-study desk is empty.
    """
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("target_local_date") or row.get("local_date") or "").strip()
    bucket = safe_float(row.get("contract_label") or row.get("bucket_c"))
    market_prob = as_probability(row.get("market_prob"))
    our_prob = as_probability(row.get("our_prob"))
    edge_pp = edge_to_pp(row.get("edge_pct"))
    if not icao or not local_date or bucket is None or market_prob is None or edge_pp is None:
        return None
    probe_identity = {"icao": icao, "local_date": local_date}
    if current_only and not is_current_market_day(probe_identity):
        return None
    if str(row.get("odds_status") or "") != "live_quotes":
        return None
    if bool(row.get("resolution_guard_blocked")):
        return None
    if bool(row.get("market_reference_finalized")):
        return None
    if str(row.get("temperature_truth_status") or "") == "direct_observation":
        return None
    if str(row.get("source_quality_grade") or "").upper() not in {"A", "B"}:
        return None
    confidence = safe_float(row.get("confidence")) or 0.0
    if confidence < 60.0:
        return None

    # Allow only true policy/shadow blockers for probe mode. Freshness,
    # regime, source, and market-sanity blockers remain fail-closed.
    blocking_gates = {
        gate.strip()
        for gate in str(row.get("preview_blocking_gates") or "").split(",")
        if gate.strip()
    }
    allowed_gates = {"policy_missing", "shadow_only_policy"}
    if blocking_gates and not blocking_gates.issubset(allowed_gates):
        return None

    side: Optional[str] = None
    price: Optional[float] = None
    operator_action = ""
    priority = "medium"
    if edge_pp <= -18.0 and 0.20 <= market_prob <= 0.88:
        side = "NO"
        price = round(1.0 - market_prob, 6)
        operator_action = "NO micro-probe"
        if abs(edge_pp) >= 28.0 and confidence >= 65.0:
            priority = "high"
    elif edge_pp >= 18.0 and 0.02 <= market_prob <= 0.35:
        side = "YES"
        price = round(market_prob, 6)
        operator_action = "YES LR micro-probe"
        if edge_pp >= 28.0 and confidence >= 60.0:
            priority = "high"
    else:
        return None
    if price is None or not (0.01 <= price <= 0.95):
        return None
    passport_row = us_passport.get(icao)
    if icao in US_ICAOS:
        if not passport_row:
            return None
        if side == "NO" and not bool(passport_row.get("live_no_micro_allowed")):
            return None
        if side == "YES" and not bool(passport_row.get("live_yes_lr_allowed")):
            return None

    city_radar = radar.get(icao, {})
    radar_trust = str(city_radar.get("trust_level") or "").lower()
    probe_trust = radar_trust if radar_trust in {"high", "medium"} else "medium"
    return {
        "icao": icao,
        "city": row.get("city") or city_radar.get("city") or icao,
        "local_date": local_date,
        "bucket_c": bucket,
        "desk_action": operator_action,
        "strategy": "YES LR" if side == "YES" else "NO micro-probe",
        "strategy_code": "YES_LR" if side == "YES" else "NO_MICRO_PROBE",
        "yes_lr_state": "YES_HOT" if side == "YES" else None,
        "yes_lr_micro_allowed": side == "YES",
        "priority": priority,
        "priority_score": round(abs(edge_pp), 2),
        "battle_side": side,
        "battle_label": side,
        "yes_probability": market_prob if side == "YES" else market_prob,
        "no_price": price if side == "NO" else None,
        "edge_pct": round(edge_pp, 2),
        "city_status": city_radar.get("city_status") or "micro_probe",
        "trust_level": probe_trust,
        "no_wins": city_radar.get("no_wins", 0),
        "no_losses": city_radar.get("no_losses", 0),
        "model_context": {
            "source": "dry_run_signal_audit",
            "source_quality_grade": row.get("source_quality_grade"),
            "temperature_decision_ladder": row.get("temperature_decision_ladder"),
            "temperature_truth_status": row.get("temperature_truth_status"),
            "preview_blocking_gates": sorted(blocking_gates),
            "our_prob": our_prob,
            "market_prob": market_prob,
            "us_trading_passport": passport_row.get("posture") if passport_row else None,
        },
        "why_model_no": row.get("decision_reason"),
        "watch_instruction": (
            f"micro-probe: model {pct(our_prob)}, market {pct(market_prob)}, "
            f"edge {edge_pp:.1f}pp, source {row.get('source_quality_grade')}"
        ),
        "polymarket_url": row.get("polymarket_url"),
    }


def build_rows(
    *,
    cases: Sequence[Mapping[str, Any]],
    radar_rows: Sequence[Mapping[str, Any]],
    dry_run_rows: Sequence[Mapping[str, Any]] = (),
    us_passport_rows: Sequence[Mapping[str, Any]] = (),
    current_only: bool = False,
) -> List[Dict[str, Any]]:
    radar = radar_index(radar_rows)
    us_passport = radar_index(us_passport_rows)
    output: List[Dict[str, Any]] = []
    seen_trade_keys = set()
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
        seen_trade_keys.add((icao, case.get("local_date"), case.get("bucket_c"), priority["battle_side"]))
    for row in latest_dry_run_rows(dry_run_rows):
        candidate = dry_run_probe_candidate(
            row,
            radar=radar,
            us_passport=us_passport,
            current_only=current_only,
        )
        if candidate is None:
            continue
        key = (
            candidate.get("icao"),
            candidate.get("local_date"),
            candidate.get("bucket_c"),
            candidate.get("battle_side"),
        )
        if key in seen_trade_keys:
            continue
        seen_trade_keys.add(key)
        output.append(candidate)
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
    us_trading_passport_json: Path = US_TRADING_PASSPORT_JSON,
    dry_run_signal_audit_jsonl: Path = DRY_RUN_SIGNAL_AUDIT_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    cases_payload = read_json(case_studies_json, {})
    radar_payload = read_json(city_radar_json, {})
    us_passport_payload = read_json(us_trading_passport_json, {})
    dry_run_rows = read_jsonl_rows(dry_run_signal_audit_jsonl)
    rows = build_rows(
        cases=cases_payload.get("rows") if isinstance(cases_payload.get("rows"), list) else [],
        radar_rows=radar_payload.get("rows") if isinstance(radar_payload.get("rows"), list) else [],
        dry_run_rows=dry_run_rows,
        us_passport_rows=(
            us_passport_payload.get("rows")
            if isinstance(us_passport_payload.get("rows"), list)
            else []
        ),
        current_only=True,
    )
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "case_studies": str(case_studies_json),
            "city_radar": str(city_radar_json),
            "us_trading_passport": str(us_trading_passport_json),
            "dry_run_signal_audit": str(dry_run_signal_audit_jsonl),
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
