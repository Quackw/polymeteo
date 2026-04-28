from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv


QUALITY_PATH = Path("reports/analysis/polymeteo_city_quality_summary.csv")
TYPOLOGY_PATH = Path("reports/analysis/polymeteo_city_error_typology.csv")
CONFIDENCE_PATH = Path("reports/analysis/polymeteo_city_confidence_summary.csv")

REPORT_PATH = Path("reports/analysis/polymeteo_city_rollout_priority.md")
CSV_PATH = Path("reports/analysis/polymeteo_city_rollout_priority.csv")


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def load_csv(path: Path) -> List[Dict[str, str]]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def numeric(row: Dict[str, str], key: str) -> float | None:
    value = row.get(key)
    if value in (None, ""):
        return None
    return float(value)


def confidence_level(conf: Dict[str, str], quality: Dict[str, str]) -> str:
    if conf["recommendation"] in {"cap", "rebucket"} or quality["confidence_status"] == "miscalibrated":
        return "low"
    if conf["recommendation"] == "shrink":
        return "guarded"
    if conf["recommendation"] == "keep" and int(quality["station_day_n"]) >= 3:
        return "medium"
    return "low"


def risk_level(conf: Dict[str, str], quality: Dict[str, str], typology: Dict[str, str]) -> str:
    hit = numeric(quality, "contract_hit_rate") or 0.0
    n = int(quality["station_day_n"])
    if n < 3:
        return "medium"
    if (
        quality["promotability_status"] == "needs_gating"
        and (
            typology["policy_gating_candidate"] == "True"
            or conf["recommendation"] in {"cap", "rebucket"}
            or hit < 0.60
        )
    ):
        return "high"
    if conf["recommendation"] == "shrink" or quality["stability_status"] == "unstable":
        return "medium"
    return "low"


def stage_capability(bucket: str) -> Dict[str, bool]:
    if bucket == "ready":
        return {"shadow": True, "staging": True, "prod": False}
    if bucket == "caution":
        return {"shadow": True, "staging": True, "prod": False}
    return {"shadow": True, "staging": False, "prod": False}


def classify_bucket(conf: Dict[str, str], quality: Dict[str, str], typology: Dict[str, str]) -> str:
    n = int(quality["station_day_n"])
    hit = numeric(quality, "contract_hit_rate") or 0.0
    mae = numeric(quality, "mae") or 99.0
    bias = abs(numeric(quality, "bias") or 0.0)

    if n < 3:
        return "hold"
    if conf["recommendation"] in {"cap", "rebucket"}:
        return "hold"
    if typology["policy_gating_candidate"] == "True" and hit < 0.60:
        return "hold"
    if typology["dominant_error_type"] in {"high_confidence_overclaim", "systematic_overforecast"}:
        return "hold"
    if hit >= 0.60 and mae <= 0.50 and bias <= 0.30 and conf["recommendation"] == "keep":
        return "ready"
    return "caution"


def special_correction(conf: Dict[str, str], typology: Dict[str, str]) -> str:
    if conf["recommendation"] == "cap":
        return "confidence_cap"
    if conf["recommendation"] == "rebucket":
        return "confidence_rebucket"
    if conf["recommendation"] == "shrink":
        return "confidence_shrink"
    if typology["dominant_error_type"] == "systematic_overforecast":
        return "policy_gating_first"
    if typology["dominant_error_type"] == "late_day_deterioration":
        return "late_day_guardrails"
    if typology["dominant_error_type"] == "regime_sensitive_city":
        return "regime_gating"
    return "none"


def rollout_rank(row: Dict[str, object]) -> tuple:
    bucket_order = {"ready": 0, "caution": 1, "hold": 2}
    risk_order = {"low": 0, "medium": 1, "high": 2}
    return (
        bucket_order[row["rollout_bucket"]],
        risk_order[row["risk_level"]],
        -(float(row["contract_hit_rate"]) if row["contract_hit_rate"] is not None else -1.0),
        float(row["mae"]) if row["mae"] is not None else 99.0,
        abs(float(row["bias"]) if row["bias"] is not None else 99.0),
        -int(row["station_day_n"]),
    )


def monitor_flag(conf: Dict[str, str], quality: Dict[str, str], typology: Dict[str, str]) -> bool:
    return (
        conf["recommendation"] in {"cap", "rebucket", "shrink"}
        or quality["signal_status"] == "last_better"
        or quality["stability_status"] == "unstable"
        or typology["dominant_error_type"] in {"late_day_deterioration", "regime_sensitive_city", "high_confidence_overclaim"}
    )


def cannot_prove_alone(conf: Dict[str, str], quality: Dict[str, str], typology: Dict[str, str]) -> bool:
    return (
        int(quality["station_day_n"]) < 3
        or conf["recommendation"] in {"cap", "rebucket", "shrink"}
        or typology["dominant_error_type"] in {"high_confidence_overclaim", "late_day_deterioration", "regime_sensitive_city"}
        or quality["promotability_status"] != "promotable"
    )


def build_rows() -> List[Dict[str, object]]:
    quality_rows = load_csv(REPO_ROOT / QUALITY_PATH)
    typology_rows = load_csv(REPO_ROOT / TYPOLOGY_PATH)
    confidence_rows = load_csv(REPO_ROOT / CONFIDENCE_PATH)
    by = {row["icao"]: {"quality": row} for row in quality_rows}
    for row in typology_rows:
        by[row["icao"]]["typology"] = row
    for row in confidence_rows:
        by[row["icao"]]["confidence"] = row

    result: List[Dict[str, object]] = []
    for icao in sorted(by):
        quality = by[icao]["quality"]
        typology = by[icao]["typology"]
        confidence = by[icao]["confidence"]
        bucket = classify_bucket(confidence, quality, typology)
        stages = stage_capability(bucket)
        result.append(
            {
                "city": quality["city"],
                "icao": icao,
                "station_day_n": int(quality["station_day_n"]),
                "mae": numeric(quality, "mae"),
                "bias": numeric(quality, "bias"),
                "contract_hit_rate": numeric(quality, "contract_hit_rate"),
                "overforecast_share": numeric(quality, "overforecast_share"),
                "confidence_level": confidence_level(confidence, quality),
                "risk_level": risk_level(confidence, quality, typology),
                "rollout_bucket": bucket,
                "rollout_readiness": (
                    "shadow+staging_candidate"
                    if bucket == "ready"
                    else "shadow/staging_with_guardrails"
                    if bucket == "caution"
                    else "hold_on_baseline"
                ),
                "special_correction": special_correction(confidence, typology),
                "usable_in_shadow": stages["shadow"],
                "usable_in_staging": stages["staging"],
                "usable_in_prod": stages["prod"],
                "needs_extra_monitoring": monitor_flag(confidence, quality, typology),
                "cannot_be_proof_alone": cannot_prove_alone(confidence, quality, typology),
                "confidence_recommendation": confidence["recommendation"],
                "signal_status": quality["signal_status"],
                "stability_status": quality["stability_status"],
                "dominant_error_type": typology["dominant_error_type"],
                "dominant_error_type_label": typology["dominant_error_type_label"],
                "rollout_note": (
                    confidence["recommendation_reason"]
                    if confidence["recommendation"] not in {"keep", "insufficient_data"}
                    else quality["promotability_reason"]
                ),
            }
        )

    result.sort(key=rollout_rank)
    return result


def build_report(rows: Sequence[Dict[str, object]]) -> str:
    ready = [row for row in rows if row["rollout_bucket"] == "ready"]
    caution = [row for row in rows if row["rollout_bucket"] == "caution"]
    hold = [row for row in rows if row["rollout_bucket"] == "hold"]
    monitoring = [row for row in rows if row["needs_extra_monitoring"]]
    cannot_prove = [row for row in rows if row["cannot_be_proof_alone"]]

    def section(title: str, subset: Sequence[Dict[str, object]]) -> List[str]:
        return [
            f"## {title}",
            "",
            render_table(
                ["City", "ICAO", "n", "Confidence", "Risk", "Readiness", "Special correction", "Note"],
                [
                    [
                        row["city"],
                        row["icao"],
                        row["station_day_n"],
                        row["confidence_level"],
                        row["risk_level"],
                        row["rollout_readiness"],
                        row["special_correction"],
                        row["rollout_note"],
                    ]
                    for row in subset
                ],
            ),
            "",
        ]

    lines = [
        "# Polymeteo City Rollout Prioritization",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Recommended rollout order",
        "",
        render_table(
            ["Rank", "City", "ICAO", "Bucket", "Readiness", "Why"],
            [
                [idx, row["city"], row["icao"], row["rollout_bucket"], row["rollout_readiness"], row["rollout_note"]]
                for idx, row in enumerate(rows, start=1)
            ],
        ),
        "",
    ]
    lines.extend(section("READY", ready))
    lines.extend(section("CAUTION", caution))
    lines.extend(section("HOLD", hold))
    lines.extend(
        [
            "## Cities that need extra monitoring",
            "",
            render_table(
                ["City", "ICAO", "Why monitor"],
                [[row["city"], row["icao"], row["rollout_note"]] for row in monitoring],
            ),
            "",
            "## Cities that should never be used as proof of improvement alone",
            "",
            render_table(
                ["City", "ICAO", "Why not alone"],
                [[row["city"], row["icao"], row["rollout_note"]] for row in cannot_prove],
            ),
            "",
            "## Notes",
            "",
            "- `ready` here means first candidates for controlled shadow/staging progression, not direct prod rollout.",
            "- `caution` means city can participate in shadow/staging, but only with explicit guardrails and not as the sole success signal.",
            "- `hold` means baseline only: no city-level rollout evidence should rely on it yet.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    rows = build_rows()
    write_csv(REPO_ROOT / CSV_PATH, rows)
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
