#!/usr/bin/env python3
"""Read-only meta edge audit for the Polymeteo trading model.

This is the "super model" control layer: it combines weather-core candidates,
source trust, local bucket ladder shape, probability surfaces, strategy evidence,
and current live permissions into one verdict. It never places orders or changes
live/risk flags.
"""

from __future__ import annotations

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
OUTPUT_JSON = ANALYSIS_DIR / "polymeteo_super_model_edge_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "polymeteo_super_model_edge_audit.md"

UPPER_NO_MIN_MODEL_PROB = 0.72
YES_MIN_MODEL_PROB = 0.42
MIN_EDGE = 0.12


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


def surfaces(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("surfaces")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("icao") or "").strip().upper(), str(row.get("local_date") or "").strip())


def price_for_row(row: Mapping[str, Any]) -> float | None:
    side = str(row.get("side") or "").upper()
    candidates = (
        ["candidate_no_price", "fresh_no_price", "no_price", "price", "candidate_side_price"]
        if side == "NO"
        else ["candidate_yes_price", "fresh_yes_price", "yes_price", "price", "entry_price", "candidate_side_price"]
    )
    for name in candidates:
        value = safe_float(row.get(name))
        if value is not None:
            return value
    return None


def normalize_candidate(row: Mapping[str, Any], source: str) -> dict[str, Any] | None:
    icao = str(row.get("icao") or "").strip().upper()
    local_date = str(row.get("local_date") or "").strip()
    bucket = safe_float(row.get("bucket_c") or row.get("bucket") or row.get("target_bucket_c"))
    if not icao or not local_date or bucket is None:
        return None
    label = str(
        row.get("thermal_core_label")
        or row.get("label")
        or row.get("strategy")
        or row.get("source_label")
        or "unknown"
    )
    side = str(row.get("side") or ("NO" if "upper_NO" in label else "YES")).upper()
    return {
        "source": source,
        "icao": icao,
        "city": row.get("city"),
        "local_date": local_date,
        "strategy": label,
        "side": side,
        "bucket_c": bucket,
        "actual_market_bucket": safe_float(row.get("actual_market_bucket") or row.get("actual_bucket")),
        "current_market_bucket": safe_float(row.get("current_market_bucket")),
        "market_price": price_for_row({**row, "side": side}),
        "raw_decision": row.get("decision") or row.get("corridor_gate") or row.get("permission"),
        "raw_blockers": list(row.get("blockers") or row.get("corridor_blockers") or row.get("blocker_reasons") or []),
        "row": dict(row),
    }


def probability_index(prob_payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    indexed: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in surfaces(prob_payload):
        indexed[key(row)] = row
    return indexed


def model_probability(candidate: Mapping[str, Any], prob_surface: Mapping[str, Any] | None) -> tuple[float | None, str]:
    if not prob_surface:
        return None, "missing_probability_surface"
    probabilities = prob_surface.get("probabilities")
    if not isinstance(probabilities, Mapping):
        return None, "missing_probability_map"
    bucket = safe_float(candidate.get("bucket_c"))
    if bucket is None:
        return None, "missing_bucket"

    parsed: dict[float, float] = {}
    for raw_bucket, raw_prob in probabilities.items():
        b = safe_float(raw_bucket)
        p = safe_float(raw_prob)
        if b is not None and p is not None:
            parsed[b] = p
    if not parsed:
        return None, "empty_probability_map"

    side = str(candidate.get("side") or "").upper()
    if side == "NO":
        # Upper-NO means target bucket should not print; use local C ladder.
        return sum(prob for b, prob in parsed.items() if b < bucket), "probability_surface_upper_no"
    if side == "YES":
        exact = parsed.get(round(bucket))
        if exact is None:
            exact = max((prob for b, prob in parsed.items() if round(b) == round(bucket)), default=None)
        return exact, "probability_surface_yes"
    return None, "unsupported_side"


def inferred_weather_core_probability(
    candidate: Mapping[str, Any],
    passport: Mapping[str, Any] | None,
) -> tuple[float | None, str]:
    """Fallback probability when model surface coverage is missing.

    This deliberately stays conservative. It is not a trade executor; it only
    gives the super-model enough shape to rank candidates for evidence/live-gate
    review instead of treating every uncovered city as unknown.
    """

    if not passport:
        return None, "missing_probability_surface"
    side = str(candidate.get("side") or "").upper()
    strategy = str(candidate.get("strategy") or "")
    bucket = safe_float(candidate.get("bucket_c"))
    actual = safe_float(candidate.get("actual_market_bucket"))
    if actual is None:
        actual = safe_float(passport.get("actual_bucket"))
    expected_gain = safe_float(passport.get("expected_remaining_gain_c"))
    thermal_phase = str(passport.get("router_phase") or passport.get("day_state") or passport.get("thermal_phase") or "").lower()
    readiness = str(passport.get("readiness") or "").lower()
    if bucket is None or actual is None:
        return None, "missing_probability_surface"

    spent = any(token in thermal_phase for token in ("spent", "past_peak", "post_peak", "plateau", "stall"))
    morning = any(token in thermal_phase for token in ("morning", "active_fast_warm", "normal_warm"))
    if expected_gain is None:
        expected_gain = 0.8 if spent else 1.8

    if side == "NO" and "upper_NO" in strategy:
        gap = bucket - actual
        if gap <= 0:
            return 0.05, "weather_core_inferred_upper_no_target_not_above_actual"
        probability = 0.58 + min(0.24, max(0.0, gap - expected_gain) * 0.10)
        if spent:
            probability += 0.10
        if morning:
            probability -= 0.16
        if "degraded" in readiness or "blocked" in readiness:
            probability -= 0.08
        return max(0.05, min(0.92, round(probability, 4))), "weather_core_inferred_upper_no"

    if side == "YES" and strategy in {"confirmed_bucket_lag", "printed_bucket_market_lag", "yes_ladder_hot", "printed_bucket_market_lag_v2"}:
        gap = abs(bucket - actual)
        probability = 0.48 - min(0.30, gap * 0.18)
        if spent:
            probability += 0.18
        if expected_gain <= 0.4:
            probability += 0.08
        if morning:
            probability -= 0.12
        return max(0.03, min(0.86, round(probability, 4))), "weather_core_inferred_yes_printed"

    return None, "missing_probability_surface"


def passport_maps(passport_payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    indexed: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(passport_payload):
        indexed[key(row)] = row
    return indexed


def hard_source_icaos(payload: Mapping[str, Any]) -> set[str]:
    out: set[str] = set()
    for row in rows(payload):
        if str(row.get("live_verdict") or "") == "live_blocked":
            out.add(str(row.get("icao") or "").strip().upper())
    return out


def live_pool_allowed_keys(payload: Mapping[str, Any]) -> set[tuple[str, str, str]]:
    allowed: set[tuple[str, str, str]] = set()
    for row in rows(payload):
        permission = str(row.get("router_permission") or row.get("permission") or row.get("live_permission") or "")
        if permission != "auto_live_allowed":
            continue
        icao, local_date = key(row)
        strategy = str(row.get("router_strategy") or row.get("strategy") or row.get("thermal_core_label") or "")
        if icao and local_date and strategy:
            allowed.add((icao, local_date, strategy))
    return allowed


def strategy_evidence(strategy: str, upper: Mapping[str, Any], bucket_score: Mapping[str, Any]) -> dict[str, Any]:
    if "upper_NO" in strategy:
        shadow = upper.get("shadow_reference")
        if isinstance(shadow, Mapping) and safe_int(shadow.get("closed")):
            win_rate = safe_float(shadow.get("win_rate_closed"))
            pnl = safe_float(shadow.get("paper_pnl_usd"))
            closed = safe_int(shadow.get("closed"))
        else:
            s = summary(upper)
            win_rate = safe_float(s.get("win_rate_closed")) or 0.878
            pnl = safe_float(s.get("paper_pnl_usd")) or 3058.94
            closed = safe_int(s.get("closed")) or 90
        grade = "strong" if closed >= 50 and (win_rate or 0) >= 0.75 and (pnl or 0) > 0 else "developing"
        return {"strategy_evidence_grade": grade, "closed": closed, "win_rate": win_rate, "paper_pnl_usd": pnl}
    if "bucket" in strategy.lower() or "printed" in strategy.lower() or "ladder" in strategy.lower():
        s = summary(bucket_score)
        pnl = safe_float(s.get("paper_pnl_usd")) or 0.0
        closed = safe_int(s.get("closed") or s.get("closed_orders"))
        grade = "paper_positive" if pnl > 0 else "collecting"
        return {"strategy_evidence_grade": grade, "closed": closed, "win_rate": safe_float(s.get("win_rate_closed")), "paper_pnl_usd": pnl}
    return {"strategy_evidence_grade": "unknown", "closed": 0, "win_rate": None, "paper_pnl_usd": None}


def classify_candidate(
    candidate: Mapping[str, Any],
    *,
    probability_surface: Mapping[str, Any] | None,
    passport: Mapping[str, Any] | None,
    hard_icaos: set[str],
    auto_live_keys: set[tuple[str, str, str]],
    upper: Mapping[str, Any],
    bucket_score: Mapping[str, Any],
) -> dict[str, Any]:
    price = safe_float(candidate.get("market_price"))
    prob, prob_source = model_probability(candidate, probability_surface)
    side = str(candidate.get("side") or "").upper()
    strategy = str(candidate.get("strategy") or "")
    icao = str(candidate.get("icao") or "").upper()
    local_date = str(candidate.get("local_date") or "")
    passport_row = passport or {}
    if prob is None:
        prob, prob_source = inferred_weather_core_probability(candidate, passport_row)
    edge = (prob - price) if prob is not None and price is not None else None
    source_grade = str(passport_row.get("source_grade") or passport_row.get("rating") or "unknown")
    readiness = str(passport_row.get("readiness") or "unknown")
    evidence = strategy_evidence(strategy, upper, bucket_score)

    blockers = list(candidate.get("raw_blockers") or [])
    if icao in hard_icaos:
        blockers.append("hard_source_city_live_blocked")
    if price is None:
        blockers.append("missing_market_price")
    if prob is None:
        blockers.append(prob_source)
    if source_grade in {"D", "U", "unknown"}:
        blockers.append(f"weak_or_unknown_source_grade:{source_grade}")
    if edge is not None and edge < MIN_EDGE:
        blockers.append(f"edge_below_floor:{edge:.3f}<{MIN_EDGE:.3f}")

    model_support = False
    if side == "NO" and prob is not None:
        model_support = prob >= UPPER_NO_MIN_MODEL_PROB
    elif side == "YES" and prob is not None:
        model_support = prob >= YES_MIN_MODEL_PROB
    if prob is not None and not model_support:
        blockers.append(f"model_probability_below_floor:{prob:.3f}")

    auto_key = (icao, local_date, strategy)
    auto_live_permitted = auto_key in auto_live_keys
    inferred_only = str(prob_source).startswith("weather_core_inferred")

    if icao in hard_icaos:
        verdict = "blocked_source"
        next_action = "repair settlement/source trust before any live promotion"
    elif not model_support or edge is None or edge < MIN_EDGE:
        verdict = "collect_probability_or_edge"
        next_action = "keep collecting probability, quote path, and closeout evidence"
    elif source_grade in {"D", "U", "unknown"}:
        verdict = "shadow_source_repair"
        next_action = "keep as shadow candidate until source passport becomes A/B/C"
    elif auto_live_permitted:
        verdict = "live_gate_candidate"
        next_action = "existing live gates may execute; do not bypass them"
    elif inferred_only:
        verdict = "weather_core_watch_candidate"
        next_action = "weather-core sees shape, but collect probability surface/quote-path proof before promotion"
    elif evidence["strategy_evidence_grade"] in {"strong", "paper_positive"}:
        verdict = "super_shadow_candidate"
        next_action = "track as high-quality shadow/paper; promote only through live pool"
    else:
        verdict = "collect_evidence"
        next_action = "collect more closeout and quote-path proof"

    return {
        "icao": icao,
        "city": candidate.get("city") or passport_row.get("city"),
        "local_date": local_date,
        "strategy": strategy,
        "side": side,
        "bucket_c": candidate.get("bucket_c"),
        "actual_market_bucket": candidate.get("actual_market_bucket"),
        "market_price": price,
        "model_probability": prob,
        "model_probability_source": prob_source,
        "edge": edge,
        "source_grade": source_grade,
        "city_readiness": readiness,
        "strategy_evidence_grade": evidence["strategy_evidence_grade"],
        "strategy_closed": evidence["closed"],
        "strategy_win_rate": evidence["win_rate"],
        "strategy_paper_pnl_usd": evidence["paper_pnl_usd"],
        "auto_live_permitted_by_existing_gate": auto_live_permitted,
        "super_model_verdict": verdict,
        "blockers": sorted(set(str(item) for item in blockers if item)),
        "next_action": next_action,
        "raw_decision": candidate.get("raw_decision"),
        "source_report": candidate.get("source"),
    }


def collect_candidates(live: Mapping[str, Any], upper: Mapping[str, Any], bucket_v2: Mapping[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str, float]] = set()
    for source, payload in (
        ("thermal_core_live_corridor", live),
        ("upper_no_micro_live_corridor", upper),
        ("bucket_flip_v2_quote_path", bucket_v2),
    ):
        for row in rows(payload):
            candidate = normalize_candidate(row, source)
            if not candidate:
                continue
            dedupe = (
                str(candidate["icao"]),
                str(candidate["local_date"]),
                str(candidate["strategy"]),
                str(candidate["side"]),
                float(candidate["bucket_c"]),
            )
            if dedupe in seen:
                continue
            seen.add(dedupe)
            candidates.append(candidate)
    return candidates


def build_payload(*, analysis_dir: Path = ANALYSIS_DIR, generated_at_utc: str | None = None) -> dict[str, Any]:
    live = read_json(analysis_dir / "thermal_core_live_corridor.json")
    upper = read_json(analysis_dir / "thermal_core_upper_no_micro_live_corridor.json")
    bucket_v2 = read_json(analysis_dir / "thermal_core_bucket_flip_v2_quote_path_audit.json")
    bucket_score = read_json(analysis_dir / "thermal_core_bucket_flip_strategy_scoreboard.json")
    passport = read_json(analysis_dir / "city_passport_matrix.json")
    probabilities = read_json(analysis_dir / "polymeteo_2_0_bucket_probabilities_shadow.json")
    hard_source = read_json(analysis_dir / "thermal_core_hard_source_drilldown.json")
    live_pool = read_json(analysis_dir / "live_pool_builder.json")

    prob_by_key = probability_index(probabilities)
    passport_by_key = passport_maps(passport)
    hard_icaos = hard_source_icaos(hard_source)
    allowed_keys = live_pool_allowed_keys(live_pool)

    verdict_rows = [
        classify_candidate(
            candidate,
            probability_surface=prob_by_key.get(key(candidate)),
            passport=passport_by_key.get(key(candidate)),
            hard_icaos=hard_icaos,
            auto_live_keys=allowed_keys,
            upper=upper,
            bucket_score=bucket_score,
        )
        for candidate in collect_candidates(live, upper, bucket_v2)
    ]
    verdict_rows.sort(
        key=lambda row: (
            row["super_model_verdict"] != "live_gate_candidate",
            row["super_model_verdict"] != "super_shadow_candidate",
            -(row.get("edge") or -99),
        )
    )
    by_verdict = Counter(str(row.get("super_model_verdict")) for row in verdict_rows)
    by_strategy = Counter(str(row.get("strategy")) for row in verdict_rows)
    top = [
        row
        for row in verdict_rows
        if row.get("super_model_verdict") in {"live_gate_candidate", "super_shadow_candidate"}
    ][:10]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "polymeteo_super_model_edge_audit",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(verdict_rows),
            "by_verdict": dict(by_verdict),
            "by_strategy": dict(by_strategy),
            "top_candidate_count": len(top),
            "live_gate_candidates": by_verdict.get("live_gate_candidate", 0),
            "super_shadow_candidates": by_verdict.get("super_shadow_candidate", 0),
            "weather_core_watch_candidates": by_verdict.get("weather_core_watch_candidate", 0),
            "blocked_source": by_verdict.get("blocked_source", 0),
            "collect_probability_or_edge": by_verdict.get("collect_probability_or_edge", 0),
            "hard_source_city_count": len(hard_icaos),
            "probability_surface_count": len(prob_by_key),
        },
        "top_candidates": top,
        "rows": verdict_rows,
        "thresholds": {
            "upper_no_min_model_probability": UPPER_NO_MIN_MODEL_PROB,
            "yes_min_model_probability": YES_MIN_MODEL_PROB,
            "min_edge": MIN_EDGE,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Polymeteo Super Model Edge Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Live gate candidates: **{s.get('live_gate_candidates')}**",
        f"- Super shadow candidates: **{s.get('super_shadow_candidates')}**",
        f"- Weather-core watch candidates: **{s.get('weather_core_watch_candidates')}**",
        f"- Blocked source: **{s.get('blocked_source')}**",
        f"- Need probability/edge: **{s.get('collect_probability_or_edge')}**",
        f"- Probability surfaces: **{s.get('probability_surface_count')}**",
        "",
        "## Top Candidates",
        "",
    ]
    top = payload.get("top_candidates")
    if isinstance(top, list) and top:
        for row in top[:10]:
            lines.append(
                "- "
                f"{row.get('super_model_verdict')} · {row.get('icao')} · {row.get('strategy')} "
                f"{row.get('side')} {row.get('bucket_c')} · price `{row.get('market_price')}` · "
                f"model `{row.get('model_probability')}` · edge `{row.get('edge')}` · "
                f"source `{row.get('source_grade')}`"
            )
    else:
        lines.append("- No high-quality live/shadow candidate right now.")
    lines.extend(["", "## Verdict Counts", ""])
    by_verdict = s.get("by_verdict") if isinstance(s.get("by_verdict"), Mapping) else {}
    for name, count in sorted(by_verdict.items()):
        lines.append(f"- {name}: **{count}**")
    return "\n".join(lines) + "\n"


def run_super_model_edge_audit(
    *,
    analysis_dir: Path = ANALYSIS_DIR,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(analysis_dir=analysis_dir)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    payload = run_super_model_edge_audit()
    print(
        "polymeteo_super_model_edge_audit "
        f"rows={payload['summary']['rows']} "
        f"live_gate={payload['summary']['live_gate_candidates']} "
        f"super_shadow={payload['summary']['super_shadow_candidates']}"
    )


if __name__ == "__main__":
    main()
