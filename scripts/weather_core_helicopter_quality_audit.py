#!/usr/bin/env python3
"""Quality audit for weather-core helicopter cases.

This turns the raw evidence queue into a trade-quality table:
which helicopters had realistic entries, strong movement, enough quote path,
trusted weather/source context, and are worth paper-first/live-readiness work.

Read-only: no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EVIDENCE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
PROMOTION_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_helicopter_quality_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_helicopter_quality_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_helicopter_quality_audit.csv"

MAX_EXCELLENT_ENTRY = 0.20
MAX_REALISTIC_ENTRY = 0.25
MAX_WATCH_ENTRY = 0.35
MIN_REALISTIC_ENTRY = 0.01
MIN_STRONG_MOVE = 0.50
MIN_QUOTE_POINTS = 2
TRUSTED_SOURCE_GRADES = {"A", "B"}
SHADOW_SOURCE_GRADES = {"C"}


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


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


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


def passport_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    return {
        str(row.get("icao") or "").upper(): row
        for row in rows
        if isinstance(row, Mapping) and row.get("icao")
    }


def promotion_by_key(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    output: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("icao") or "").upper(),
            str(row.get("strategy") or ""),
            str(row.get("side") or "").upper(),
        )
        output[key] = row
    return output


def entry_band(entry: Optional[float]) -> str:
    if entry is None:
        return "missing_entry"
    if entry < MIN_REALISTIC_ENTRY:
        return "sub_tick_dust"
    if entry <= MAX_EXCELLENT_ENTRY:
        return "excellent_under_0_20"
    if entry <= MAX_REALISTIC_ENTRY:
        return "realistic_0_20_0_25"
    if entry <= MAX_WATCH_ENTRY:
        return "watch_0_25_0_35"
    return "late_or_expensive_over_0_35"


def quality_verdict(row: Mapping[str, Any]) -> tuple[str, list[str], int]:
    entry = safe_float(row.get("entry_price_used"), safe_float(row.get("entry_price")))
    move = safe_float(row.get("move_from_entry_to_max"))
    future_points = safe_int(row.get("future_quote_points"))
    source_grade = str(row.get("source_grade") or "").upper()
    readiness = str(row.get("city_readiness") or "")
    outcome = str(row.get("outcome") or "")

    blockers: list[str] = []
    score = 0
    if outcome != "helicopter":
        blockers.append(f"not_helicopter:{outcome}")
    else:
        score += 30
    band = entry_band(entry)
    if band == "excellent_under_0_20":
        score += 25
    elif band == "realistic_0_20_0_25":
        score += 18
    elif band == "watch_0_25_0_35":
        score += 8
        blockers.append("entry_watch_only_above_0_25")
    else:
        blockers.append(band)
    if move is not None and move >= MIN_STRONG_MOVE:
        score += 20
    else:
        blockers.append("weak_or_missing_move")
    if future_points >= MIN_QUOTE_POINTS:
        score += 10
    else:
        blockers.append("thin_quote_path")
    if source_grade in TRUSTED_SOURCE_GRADES:
        score += 15
    elif source_grade in SHADOW_SOURCE_GRADES:
        score += 5
        blockers.append("source_grade_C_shadow_first")
    else:
        blockers.append(f"source_grade_not_trusted:{source_grade or 'unknown'}")
    if readiness in {"shadow_candidate", "watch_shadow"}:
        score += 5
    elif readiness:
        blockers.append(f"city_readiness:{readiness}")

    shadow_first = "source_grade_C_shadow_first" in blockers or "entry_watch_only_above_0_25" in blockers
    training_only = any(
        blocker in {"sub_tick_dust", "missing_entry", "late_or_expensive_over_0_35", "free_or_zero_quote"}
        for blocker in blockers
    )
    if score >= 85 and not any(b.startswith("source_grade") or b.startswith("city_readiness") for b in blockers):
        return "paper_to_micro_live_candidate", blockers, score
    if score >= 70 and not shadow_first and not training_only:
        return "paper_first_candidate", blockers, score
    if score >= 55 and not training_only:
        return "watch_priority", blockers, score
    return "training_only", blockers, score


def enrich_row(
    row: Mapping[str, Any],
    *,
    passports: Mapping[str, Mapping[str, Any]],
    promotions: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    passport = passports.get(icao, {})
    promotion = promotions.get((icao, strategy, side), {})
    entry = safe_float(row.get("entry_price_used"), safe_float(row.get("entry_price")))
    max_price = safe_float(row.get("max_future_price"))
    move = safe_float(row.get("move_from_entry_to_max"))
    verdict, blockers, score = quality_verdict(row)
    return {
        "quality_verdict": verdict,
        "quality_score": score,
        "quality_blockers": blockers,
        "icao": icao,
        "city": row.get("city") or passport.get("city"),
        "local_date": row.get("local_date"),
        "strategy": strategy,
        "side": side,
        "bucket_c": row.get("bucket_c"),
        "source_grade": row.get("source_grade") or passport.get("source_grade"),
        "city_readiness": row.get("city_readiness") or passport.get("readiness"),
        "passport_rating": passport.get("rating"),
        "thermal_phase": passport.get("thermal_phase"),
        "promotion_bucket": promotion.get("promotion_bucket"),
        "entry_price": entry,
        "entry_band": entry_band(entry),
        "max_future_price": max_price,
        "last_future_price": safe_float(row.get("last_future_price")),
        "move_from_entry_to_max": move,
        "future_quote_points": safe_int(row.get("future_quote_points")),
        "model_probability": safe_float(row.get("model_probability")),
        "edge": safe_float(row.get("edge")),
        "evidence_id": row.get("evidence_id"),
        "next_action": row.get("next_action"),
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_verdict = Counter(str(row.get("quality_verdict")) for row in rows)
    by_strategy = Counter(str(row.get("strategy")) for row in rows)
    by_icao = Counter(str(row.get("icao")) for row in rows)
    realistic = [
        row
        for row in rows
        if str(row.get("entry_band")) in {"excellent_under_0_20", "realistic_0_20_0_25"}
    ]
    live_candidates = [row for row in rows if row.get("quality_verdict") == "paper_to_micro_live_candidate"]
    paper_candidates = [
        row
        for row in rows
        if row.get("quality_verdict") in {"paper_to_micro_live_candidate", "paper_first_candidate"}
    ]
    return {
        "helicopter_rows": len(rows),
        "by_quality_verdict": dict(by_verdict),
        "by_strategy": dict(by_strategy),
        "top_icaos": dict(by_icao.most_common(12)),
        "realistic_entry_rows": len(realistic),
        "paper_candidate_rows": len(paper_candidates),
        "paper_to_micro_live_candidate_rows": len(live_candidates),
        "top_quality": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "entry_price": row.get("entry_price"),
                "move": row.get("move_from_entry_to_max"),
                "score": row.get("quality_score"),
                "verdict": row.get("quality_verdict"),
            }
            for row in sorted(rows, key=lambda item: safe_float(item.get("quality_score"), 0.0) or 0.0, reverse=True)[:12]
        ],
    }


def build_payload(
    *,
    evidence_json: Path = EVIDENCE_JSON,
    passport_json: Path = PASSPORT_JSON,
    promotion_json: Path = PROMOTION_JSON,
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    evidence = read_json(evidence_json, {})
    passports = passport_by_icao(read_json(passport_json, {}))
    promotions = promotion_by_key(read_json(promotion_json, {}))
    rows = [
        enrich_row(row, passports=passports, promotions=promotions)
        for row in evidence.get("rows", [])
        if isinstance(row, Mapping) and row.get("outcome") == "helicopter"
    ]
    rows.sort(
        key=lambda row: (
            -(safe_float(row.get("quality_score"), 0.0) or 0.0),
            safe_float(row.get("entry_price"), 9.0) or 9.0,
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_helicopter_quality_audit",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "rows": rows,
        "thresholds": {
            "min_realistic_entry": MIN_REALISTIC_ENTRY,
            "max_excellent_entry": MAX_EXCELLENT_ENTRY,
            "max_realistic_entry": MAX_REALISTIC_ENTRY,
            "max_watch_entry": MAX_WATCH_ENTRY,
            "min_strong_move": MIN_STRONG_MOVE,
            "min_quote_points": MIN_QUOTE_POINTS,
            "trusted_source_grades": sorted(TRUSTED_SOURCE_GRADES),
        },
        "source_paths": {
            "evidence_json": str(evidence_json),
            "passport_json": str(passport_json),
            "promotion_json": str(promotion_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Helicopter Quality Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only quality audit**. No real orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Helicopter rows: **{s.get('helicopter_rows')}**",
        f"- Quality verdicts: `{s.get('by_quality_verdict')}`",
        f"- Realistic entry rows: **{s.get('realistic_entry_rows')}**",
        f"- Paper candidates: **{s.get('paper_candidate_rows')}**",
        f"- Paper→micro-live candidates: **{s.get('paper_to_micro_live_candidate_rows')}**",
        f"- Top cities: `{s.get('top_icaos')}`",
        "",
        "## Top Quality Rows",
        "",
        "| Verdict | Score | ICAO | Strategy | Side | Bucket | Entry | Max | Move | Source | Blockers |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in (payload.get("rows") or [])[:80]:
        blockers = ", ".join(str(item) for item in row.get("quality_blockers") or []) or "none"
        lines.append(
            "| {verdict} | {score} | `{icao}` | {strategy} | {side} | {bucket} | {entry} | {maxp} | {move} | {source} | {blockers} |".format(
                verdict=row.get("quality_verdict"),
                score=row.get("quality_score"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket_c"),
                entry=row.get("entry_price"),
                maxp=row.get("max_future_price"),
                move=row.get("move_from_entry_to_max"),
                source=row.get("source_grade"),
                blockers=blockers,
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "quality_verdict",
        "quality_score",
        "icao",
        "city",
        "local_date",
        "strategy",
        "side",
        "bucket_c",
        "entry_price",
        "entry_band",
        "max_future_price",
        "move_from_entry_to_max",
        "future_quote_points",
        "source_grade",
        "city_readiness",
        "passport_rating",
        "thermal_phase",
        "promotion_bucket",
        "quality_blockers",
        "evidence_id",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = dict(row)
            if isinstance(flat.get("quality_blockers"), list):
                flat["quality_blockers"] = "|".join(str(item) for item in flat["quality_blockers"])
            writer.writerow(flat)


def run_weather_core_helicopter_quality_audit(
    *,
    evidence_json: Path = EVIDENCE_JSON,
    passport_json: Path = PASSPORT_JSON,
    promotion_json: Path = PROMOTION_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(evidence_json=evidence_json, passport_json=passport_json, promotion_json=promotion_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_weather_core_helicopter_quality_audit()
    s = payload.get("summary") or {}
    print(
        "weather_core_helicopter_quality_audit "
        f"helicopters={s.get('helicopter_rows')} "
        f"realistic={s.get('realistic_entry_rows')} "
        f"paper={s.get('paper_candidate_rows')} "
        f"micro={s.get('paper_to_micro_live_candidate_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
