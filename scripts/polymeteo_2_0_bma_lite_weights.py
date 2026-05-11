#!/usr/bin/env python3
"""Export shadow-only BMA-lite source weights from the Herbie trust table.

Bias-correction scoring can optionally gate these weights. A city can be
statistically "trustworthy" in the raw Herbie table but still fail the practical
correction gate when the offset improves exact hits while hurting +/-1 safety.
"""

from __future__ import annotations

import argparse
import csv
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


DEFAULT_TRUST_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_trust_table.json"
DEFAULT_BIAS_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_correction.json"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bma_lite_weights.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bma_lite_weights.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bma_lite_weights.md"
DEFAULT_RUNS_JSONL = BASE_DIR / "data" / "polymeteo2_bma_lite_weight_runs.jsonl"


def generated_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def fmt_number(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number:.{digits}f}"


def read_trust(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"trust_table": [], "summary": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"trust_table": [], "summary": {}}
    return payload if isinstance(payload, dict) else {"trust_table": [], "summary": {}}


def read_bias(path: Optional[Path]) -> Dict[str, Any]:
    if path is None or not path.exists():
        return {"summary": {"by_city": []}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"summary": {"by_city": []}}
    return payload if isinstance(payload, dict) else {"summary": {"by_city": []}}


def _gate_key(city_id: str, window_type: str, regime: str) -> str:
    return f"{str(city_id).upper()}|{window_type}|{regime}"


def bias_gate_map(payload: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    by_city = summary.get("by_city") if isinstance(summary.get("by_city"), list) else []
    by_detail = summary.get("by_detail") if isinstance(summary.get("by_detail"), list) else []
    gates: Dict[str, Mapping[str, Any]] = {}
    for item in by_city:
        if not isinstance(item, dict):
            continue
        city_id = str(item.get("icao") or item.get("city_id") or "").upper()
        if city_id:
            gates[_gate_key(city_id, str(item.get("window_type") or "all_cycles"), str(item.get("regime") or "all_regimes"))] = item
            gates[_gate_key(city_id, "*", "*")] = item
    for item in by_detail:
        if not isinstance(item, dict):
            continue
        city_id = str(item.get("icao") or item.get("city_id") or "").upper()
        window_type = str(item.get("window_type") or "")
        regime = str(item.get("regime") or "")
        if city_id and window_type and regime:
            gates[_gate_key(city_id, window_type, regime)] = item
    return gates


def gate_for_trust_row(trust: Mapping[str, Any], gates: Optional[Mapping[str, Mapping[str, Any]]]) -> Optional[Mapping[str, Any]]:
    if not gates:
        return None
    city_id = str(trust.get("city_id") or "").upper()
    window_type = str(trust.get("window_type") or "unknown")
    regime = str(trust.get("regime") or "unknown")
    for key in (
        _gate_key(city_id, window_type, regime),
        _gate_key(city_id, "all_cycles", "all_regimes"),
        _gate_key(city_id, "*", "*"),
    ):
        gate = gates.get(key)
        if gate:
            return gate
    return None


def apply_bias_gate(weight: float, gate: Optional[Mapping[str, Any]]) -> float:
    if not gate:
        return min(weight, 0.20)
    if gate.get("use_correction_candidate"):
        return weight
    return min(weight, 0.10)


def bias_gate_status(gate: Optional[Mapping[str, Any]]) -> str:
    if not gate:
        return "no_bias_gate_yet"
    if gate.get("use_correction_candidate"):
        return "candidate_for_bma_weight"
    return "observe_only"


def bma_status(row: Mapping[str, Any]) -> str:
    sample_size = int(row.get("sample_size") or 0)
    weight = safe_float(row.get("recommended_weight")) or 0.0
    if row.get("bias_gate_status") == "observe_only":
        return "observe_only_bias_gate"
    if sample_size < 5:
        return "reference_only"
    if weight >= 0.35:
        return "weighted_voice"
    if weight >= 0.20:
        return "low_weight_voice"
    return "caution_only"


def bma_comment(row: Mapping[str, Any]) -> str:
    status = bma_status(row)
    if row.get("bias_gate_status") == "no_bias_gate_yet":
        return "Bias-gate ещё не посчитан: вес ограничен и остаётся только shadow-наблюдением."
    direction = str(row.get("bias_direction") or row.get("herbie_bias_direction") or "unknown")
    offset = safe_float(row.get("bias_correction_offset_c"))
    if offset is None:
        offset = safe_float(row.get("constant_correction_c"))
    if status == "observe_only_bias_gate":
        return "Bias-gate не прошёл: поправка пока ухудшает практическую надёжность, вес не усиливаем."
    if status == "reference_only":
        return "Мало фактов: показываем как справочный голос, без усиления решений."
    if direction == "under":
        return f"Herbie холодит: в shadow-слое применяем поправку +{fmt_number(offset, 1)}C перед весованием."
    if direction == "over":
        return f"Herbie жарит: в shadow-слое применяем поправку {fmt_number(offset, 1)}C перед весованием."
    return "Смещение нейтральное: вес можно использовать осторожно, только в ансамбле."


def build_weight_rows(
    trust_rows: Sequence[Mapping[str, Any]],
    *,
    bias_gates: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for trust in trust_rows:
        city_id = str(trust.get("city_id") or "").upper()
        if not city_id:
            continue
        gate = gate_for_trust_row(trust, bias_gates)
        raw_weight = safe_float(trust.get("recommended_weight")) or 0.0
        gated_weight = apply_bias_gate(raw_weight, gate)
        row = {
            "source": "herbie_gefs_gfs",
            "city_id": city_id,
            "city": trust.get("city") or city_id,
            "window_type": trust.get("window_type") or "unknown",
            "regime": trust.get("regime") or "unknown",
            "sample_size": int(trust.get("sample_size") or 0),
            "reliability_score": trust.get("herbie_reliability_score"),
            "raw_recommended_weight": round(raw_weight, 3),
            "recommended_weight": round(gated_weight, 3),
            "bias_direction": trust.get("herbie_bias_direction"),
            "bias_correction_type": "constant",
            "bias_correction_offset_c": trust.get("constant_correction_c"),
            "bias_gate_status": bias_gate_status(gate),
            "bias_gate_recommendation": gate.get("recommendation") if gate else None,
            "bias_gate_raw_exact_rate": gate.get("raw_exact_rate") if gate else None,
            "bias_gate_corrected_exact_rate": gate.get("corrected_exact_rate") if gate else None,
            "bias_gate_raw_within_one_rate": gate.get("raw_within_one_rate") if gate else None,
            "bias_gate_corrected_within_one_rate": gate.get("corrected_within_one_rate") if gate else None,
            "shadow_only": True,
        }
        row["bma_status"] = bma_status(row)
        row["comments"] = bma_comment(row)
        rows.append(
            row
        )
    return sorted(rows, key=lambda row: (str(row.get("city_id")), str(row.get("window_type")), str(row.get("regime"))))


def summarize(rows: Sequence[Mapping[str, Any]], trust_summary: Mapping[str, Any]) -> Dict[str, Any]:
    city_level = [row for row in rows if row.get("window_type") == "all_cycles" and row.get("regime") == "all_regimes"]
    weighted = [row for row in rows if row.get("bma_status") == "weighted_voice"]
    reference = [row for row in rows if row.get("bma_status") == "reference_only"]
    bias_gated = [row for row in rows if row.get("bma_status") == "observe_only_bias_gate"]
    bias_candidates = [row for row in rows if row.get("bias_gate_status") == "candidate_for_bma_weight"]
    return {
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "weight_rows": len(rows),
        "city_level_rows": len(city_level),
        "weighted_voice_rows": len(weighted),
        "reference_only_rows": len(reference),
        "bias_gated_rows": len(bias_gated),
        "bias_candidate_rows": len(bias_candidates),
        "trust_rows": trust_summary.get("trust_rows"),
        "replay_confirmed_scored": trust_summary.get("replay_confirmed_scored"),
    }


def write_json(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "source_trust_json": str(source_path),
        "summary": dict(summary),
        "weights": list(rows),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "source",
        "city_id",
        "city",
        "window_type",
        "regime",
        "sample_size",
        "reliability_score",
        "raw_recommended_weight",
        "recommended_weight",
        "bias_direction",
        "bias_correction_type",
        "bias_correction_offset_c",
        "bias_gate_status",
        "bias_gate_recommendation",
        "bias_gate_raw_exact_rate",
        "bias_gate_corrected_exact_rate",
        "bias_gate_raw_within_one_rate",
        "bias_gate_corrected_within_one_rate",
        "bma_status",
        "shadow_only",
        "comments",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_markdown(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    city_rows = [row for row in rows if row.get("window_type") == "all_cycles" and row.get("regime") == "all_regimes"]
    detail_rows = [row for row in rows if row not in city_rows]
    lines = [
        "# Polymeteo 2.0 BMA-lite Weights",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: **shadow-only**. These weights do not change live BUY/WAIT/NO.",
        "",
        f"Source trust table: `{source_path}`",
        "",
        "## Summary",
        "",
        f"- Weight rows: `{summary.get('weight_rows')}`",
        f"- City-level rows: `{summary.get('city_level_rows')}`",
        f"- Weighted voice rows: `{summary.get('weighted_voice_rows')}`",
        f"- Reference-only rows: `{summary.get('reference_only_rows')}`",
        f"- Bias-gated observe-only rows: `{summary.get('bias_gated_rows')}`",
        f"- Bias candidate rows: `{summary.get('bias_candidate_rows')}`",
        f"- Confirmed Herbie facts behind table: `{summary.get('replay_confirmed_scored')}`",
        "",
        "## City Weights",
        "",
        "| City | n | Raw weight | Gated weight | Bias | Offset | Gate | Status | Comment |",
        "|---|---:|---:|---:|---|---:|---|---|---|",
    ]
    for row in city_rows:
        lines.append(
            "| {city} / {icao} | {n} | {raw_weight} | {weight} | {bias} | {offset}C | {gate} | {status} | {comment} |".format(
                city=row.get("city"),
                icao=row.get("city_id"),
                n=row.get("sample_size"),
                raw_weight=fmt_number(row.get("raw_recommended_weight")),
                weight=fmt_number(row.get("recommended_weight")),
                bias=row.get("bias_direction"),
                offset=fmt_number(row.get("bias_correction_offset_c")),
                gate=row.get("bias_gate_status"),
                status=row.get("bma_status"),
                comment=row.get("comments"),
            )
        )
    lines.extend(
        [
            "",
            "## Window/Regime Weights",
            "",
            "| City | Window | Regime | n | Raw weight | Gated weight | Offset | Gate | Status |",
            "|---|---|---|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in detail_rows:
        lines.append(
            "| {city} / {icao} | {window} | {regime} | {n} | {raw_weight} | {weight} | {offset}C | {gate} | {status} |".format(
                city=row.get("city"),
                icao=row.get("city_id"),
                window=row.get("window_type"),
                regime=row.get("regime"),
                n=row.get("sample_size"),
                raw_weight=fmt_number(row.get("raw_recommended_weight")),
                weight=fmt_number(row.get("recommended_weight")),
                offset=fmt_number(row.get("bias_correction_offset_c")),
                gate=row.get("bias_gate_status"),
                status=row.get("bma_status"),
            )
        )
    lines.extend(
        [
            "",
            "## Rule",
            "",
            "- Weather core still calculates without market price.",
            "- BMA-lite uses these weights only to combine weather voices.",
            "- Market price is compared only after the weather probability exists.",
            "",
        ]
    )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_run(path: Path, summary: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"generated_at_utc": generated_now(), "summary": dict(summary)}, ensure_ascii=False, sort_keys=True) + "\n")


def run_bma_lite_weights(
    *,
    trust_json: Path = DEFAULT_TRUST_JSON,
    bias_json: Optional[Path] = DEFAULT_BIAS_JSON,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    md_path: Path = DEFAULT_MD_PATH,
    runs_jsonl: Path = DEFAULT_RUNS_JSONL,
) -> Dict[str, Any]:
    trust_payload = read_trust(trust_json)
    bias_payload = read_bias(bias_json)
    trust_rows = trust_payload.get("trust_table") if isinstance(trust_payload.get("trust_table"), list) else []
    trust_summary = trust_payload.get("summary") if isinstance(trust_payload.get("summary"), dict) else {}
    weights = build_weight_rows(trust_rows, bias_gates=bias_gate_map(bias_payload))
    summary = summarize(weights, trust_summary)
    write_json(json_path, weights, summary, trust_json)
    write_csv(csv_path, weights)
    write_markdown(md_path, weights, summary, trust_json)
    write_run(runs_jsonl, summary)
    return {"status": "ok", "weight_rows": len(weights), "md_path": str(md_path), "json_path": str(json_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trust-json", type=Path, default=DEFAULT_TRUST_JSON)
    parser.add_argument("--bias-json", type=Path, default=DEFAULT_BIAS_JSON)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--md", type=Path, default=DEFAULT_MD_PATH)
    parser.add_argument("--runs-jsonl", type=Path, default=DEFAULT_RUNS_JSONL)
    args = parser.parse_args()
    result = run_bma_lite_weights(
        trust_json=args.trust_json,
        bias_json=args.bias_json,
        json_path=args.json,
        csv_path=args.csv,
        md_path=args.md,
        runs_jsonl=args.runs_jsonl,
    )
    print(f"bma_lite_weights status={result['status']} rows={result['weight_rows']} report={result['md_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
