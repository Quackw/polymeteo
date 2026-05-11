#!/usr/bin/env python3
"""Build Herbie city/window/regime bias matrix."""

from __future__ import annotations

import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


T_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_matrix.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_matrix.md"
HIGHLIGHT_CITIES = {"LEMD", "LTFM", "UUWW"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def classify_bias(sample_size: int, bias: float, mae: float) -> Tuple[str, str]:
    if sample_size < 3:
        return "unstable", "reference_only"
    if abs(bias) <= 0.75 and mae <= 1.25:
        return "ok", "full"
    if abs(bias) <= 1.0 and mae <= 1.75:
        return "ok", "use_with_bias_correction"
    if bias >= 1.0:
        return "over", "use_with_bias_correction" if sample_size >= 5 and mae <= 3.0 else "reference_only"
    if bias <= -1.0:
        return "under", "use_with_bias_correction" if sample_size >= 5 and mae <= 3.0 else "reference_only"
    return "unstable", "reference_only"


def build_rows(scoreboard_rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, str], List[Mapping[str, Any]]] = defaultdict(list)
    city_names: Dict[str, str] = {}
    for row in scoreboard_rows:
        if "confirmed" not in str(row.get("truth_finality") or "").lower():
            continue
        error = safe_float(row.get("tmax_error_c"))
        if error is None:
            continue
        icao = str(row.get("icao") or "").upper()
        window = str(row.get("window_type") or "unknown")
        regime = str(row.get("regime") or "unknown")
        if not icao:
            continue
        grouped[(icao, window, regime)].append(row)
        city_names[icao] = str(row.get("city") or icao)

    output: List[Dict[str, Any]] = []
    for (icao, window, regime), values in grouped.items():
        errors = [float(row.get("tmax_error_c")) for row in values if safe_float(row.get("tmax_error_c")) is not None]
        if not errors:
            continue
        bias = statistics.fmean(errors)
        mae = statistics.fmean(abs(error) for error in errors)
        label, trust = classify_bias(len(errors), bias, mae)
        output.append(
            {
                "icao": icao,
                "city": city_names.get(icao, icao),
                "window_type": window,
                "regime": regime,
                "sample_size": len(errors),
                "bias_c": round(bias, 3),
                "mae_c": round(mae, 3),
                "bias_label": label,
                "trust_use": trust,
                "highlight": icao in HIGHLIGHT_CITIES,
            }
        )
    return sorted(
        output,
        key=lambda row: (
            0 if row.get("highlight") else 1,
            str(row.get("icao")),
            str(row.get("window_type")),
            str(row.get("regime")),
        ),
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_label: Dict[str, int] = defaultdict(int)
    by_trust: Dict[str, int] = defaultdict(int)
    by_city: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        by_label[str(row.get("bias_label"))] += 1
        by_trust[str(row.get("trust_use"))] += 1
        item = by_city.setdefault(
            str(row.get("icao")),
            {"icao": row.get("icao"), "city": row.get("city"), "rows": 0, "reference_only": 0, "usable": 0},
        )
        item["rows"] += 1
        if row.get("trust_use") == "reference_only":
            item["reference_only"] += 1
        else:
            item["usable"] += 1
    return {
        "rows": len(rows),
        "by_bias_label": dict(by_label),
        "by_trust_use": dict(by_trust),
        "highlight_rows": [row for row in rows if row.get("highlight")],
        "by_city": sorted(by_city.values(), key=lambda item: (-int(item["usable"]), str(item["icao"]))),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Herbie Bias Matrix",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. Matrix calibrates Herbie trust by city/window/regime.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Bias labels: `{summary.get('by_bias_label')}`",
        f"- Trust use: `{summary.get('by_trust_use')}`",
        "",
        "## Highlight Cities",
        "",
        "| City | Window | Regime | n | Bias | MAE | Label | Trust |",
        "|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in summary.get("highlight_rows") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('window_type')} | {row.get('regime')} | "
            f"{row.get('sample_size')} | {row.get('bias_c')} | {row.get('mae_c')} | "
            f"{row.get('bias_label')} | {row.get('trust_use')} |"
        )
    lines.extend(
        [
            "",
            "## All Rows",
            "",
            "| City | Window | Regime | n | Bias | MAE | Label | Trust |",
            "|---|---|---|---:|---:|---:|---|---|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('window_type')} | {row.get('regime')} | "
            f"{row.get('sample_size')} | {row.get('bias_c')} | {row.get('mae_c')} | "
            f"{row.get('bias_label')} | {row.get('trust_use')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_herbie_bias_matrix(
    *,
    t_window_json: Path = T_WINDOW_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload_in = read_json(t_window_json, {})
    rows_in = payload_in.get("rows") if isinstance(payload_in.get("rows"), list) else []
    rows = build_rows(rows_in)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {"t_window_scoreboard": str(t_window_json)},
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_herbie_bias_matrix()
    print(f"herbie_bias_matrix rows={payload.get('summary', {}).get('rows')} report={OUTPUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
