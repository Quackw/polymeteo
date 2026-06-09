from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow-only model blending / champion lab.

This is our local "WeatherMaker-like" layer without vendor keys. It blends the
models we already have (GFS/ECMWF/ICON/regional), applies city/regime/source
guards, and explains whether a blend is useful. It never overrides settlement
truth, direct observations, live max, or alerts.
"""

import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


MODEL_BLENDING_SPEC_PATH = Path("reports/analysis/model_blending_lab.md")
MODEL_BLENDING_CITY_MATRIX_PATH = Path("reports/analysis/model_blending_city_matrix.csv")
MODEL_BLENDING_CASES_PATH = Path("reports/analysis/model_blending_cases.csv")
MODEL_BLENDING_AUDIT_PATH = Path("reports/analysis/model_blending_shadow_audit.md")


BASE_MODEL_WEIGHTS: Dict[str, float] = {
    "ecmwf_ifs025": 1.35,
    "gfs_seamless": 1.10,
    "icon_seamless": 1.00,
    "jma_msm": 1.15,
    "cma_grapes_global": 1.05,
    "aifs_single": 0.85,
    "aifs_ens": 0.90,
}

REGIONAL_MODEL_BONUS: Dict[str, Dict[str, float]] = {
    "RJTT": {"jma_msm": 0.45},
    "ZSPD": {"cma_grapes_global": 0.35},
    "ZSQD": {"cma_grapes_global": 0.35},
    "LTAC": {"icon_seamless": 0.10},
    "LTFM": {"ecmwf_ifs025": 0.10, "icon_seamless": 0.10},
    "LLBG": {"ecmwf_ifs025": 0.10},
    "EGLC": {"ecmwf_ifs025": 0.15},
    "LFPB": {"ecmwf_ifs025": 0.15},
    "LFPG": {"ecmwf_ifs025": 0.15},
}

REGIME_WEIGHT_MODIFIERS: Dict[str, Dict[str, float]] = {
    "clean_warming": {"gfs_seamless": 0.10, "icon_seamless": 0.05},
    "cloud_capped": {"ecmwf_ifs025": 0.10, "gfs_seamless": -0.10},
    "marine_cap": {"ecmwf_ifs025": 0.15, "gfs_seamless": -0.10},
    "late_release": {"icon_seamless": 0.10, "ecmwf_ifs025": 0.05},
    "windy_mixed": {"ecmwf_ifs025": 0.10, "icon_seamless": 0.05},
    "radiative_night": {"ecmwf_ifs025": 0.10, "gfs_seamless": -0.05},
}


def build_weighted_model_blend(
    model_values: Dict[str, Any],
    *,
    city_key: str = "",
    regime: str = "",
    source_quality: str = "normal",
    manual_weights: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    pairs = _normalize_model_values(model_values)
    if not pairs:
        return {
            "blend_status": "insufficient_models",
            "blend_value_c": None,
            "model_count": 0,
            "model_spread_c": None,
            "uncertainty_c": None,
            "confidence_hint": "insufficient",
            "models_used": "",
            "weight_notes": "no usable model values",
        }

    weights: List[Tuple[str, float, float]] = []
    notes: List[str] = []
    for model_name, value in pairs:
        weight = model_weight(
            model_name,
            city_key=city_key,
            regime=regime,
            source_quality=source_quality,
            manual_weights=manual_weights,
        )
        weights.append((model_name, value, weight))

    total_weight = sum(weight for _, _, weight in weights)
    blend = sum(value * weight for _, value, weight in weights) / total_weight if total_weight > 0 else None
    values = [value for _, value, _ in weights]
    spread = max(values) - min(values) if values else None
    uncertainty = blend_uncertainty_c(spread, len(weights), source_quality=source_quality)
    status = classify_blend_status(spread, len(weights), source_quality=source_quality)
    confidence_hint = confidence_hint_for_blend(status)

    if city_key in REGIONAL_MODEL_BONUS:
        notes.append(f"city modifiers: {city_key}")
    if regime in REGIME_WEIGHT_MODIFIERS:
        notes.append(f"regime modifiers: {regime}")
    if manual_weights:
        notes.append("manual weights applied")
    if source_quality != "normal":
        notes.append(f"source quality: {source_quality}")

    return {
        "blend_status": status,
        "blend_value_c": _round(blend, 2),
        "model_count": len(weights),
        "model_spread_c": _round(spread, 2),
        "uncertainty_c": uncertainty,
        "confidence_hint": confidence_hint,
        "models_used": ",".join(name for name, _, _ in weights),
        "weight_notes": "; ".join(notes) if notes else "base weights",
        "weighted_models": [
            {"model": name, "value_c": value, "weight": round(weight, 3)}
            for name, value, weight in weights
        ],
    }


def model_weight(
    model_name: str,
    *,
    city_key: str = "",
    regime: str = "",
    source_quality: str = "normal",
    manual_weights: Optional[Dict[str, float]] = None,
) -> float:
    model_name = str(model_name or "").strip()
    weight = float(BASE_MODEL_WEIGHTS.get(model_name, 0.65))
    weight += float(REGIONAL_MODEL_BONUS.get(str(city_key or "").upper(), {}).get(model_name, 0.0))
    weight += float(REGIME_WEIGHT_MODIFIERS.get(str(regime or "").lower(), {}).get(model_name, 0.0))
    if manual_weights and model_name in manual_weights:
        weight *= max(0.1, float(manual_weights[model_name]))
    if source_quality == "stale":
        weight *= 0.70
    elif source_quality == "degraded":
        weight *= 0.55
    return max(0.05, round(weight, 3))


def blend_uncertainty_c(spread: Optional[float], model_count: int, *, source_quality: str = "normal") -> Optional[float]:
    if spread is None:
        return None
    base = max(0.35, spread * 0.45)
    if model_count < 3:
        base += 0.35
    if source_quality == "stale":
        base += 0.35
    elif source_quality == "degraded":
        base += 0.60
    return round(base, 2)


def classify_blend_status(
    spread: Optional[float],
    model_count: int,
    *,
    source_quality: str = "normal",
) -> str:
    if model_count < 2 or spread is None:
        return "insufficient_models"
    if source_quality in {"degraded", "stale"}:
        return "shadow_only_source_quality"
    if spread >= 2.5:
        return "wide_spread_shadow_only"
    if spread >= 1.5:
        return "use_with_caution"
    return "usable_support"


def confidence_hint_for_blend(status: str) -> str:
    return {
        "usable_support": "can_support_reasoning",
        "use_with_caution": "light_caution",
        "wide_spread_shadow_only": "do_not_raise_confidence",
        "shadow_only_source_quality": "do_not_raise_confidence",
        "insufficient_models": "insufficient",
    }.get(status, "unknown")


def blend_non_interference_guard(
    *,
    truth_status: str,
    settlement_status: str,
    blend_status: str,
) -> Dict[str, str]:
    truth = str(truth_status or "").lower()
    settlement = str(settlement_status or "").lower()
    if settlement in {"fail", "blocked", "mismatch"} or truth == "blocked_by_source_mismatch":
        return {
            "allowed_use": "audit_only",
            "reason": "truth/settlement conflict blocks model-blend influence",
        }
    if settlement in {"watch", "pending", "gate"}:
        return {
            "allowed_use": "shadow_or_card_caution",
            "reason": "settlement not final; blend can explain but cannot confirm",
        }
    if blend_status != "usable_support":
        return {
            "allowed_use": "shadow_only",
            "reason": "blend is not stable enough to support confidence",
        }
    return {
        "allowed_use": "support_reasoning",
        "reason": "blend is stable and truth gate does not block support use",
    }


def build_blend_rows_from_trade_feed(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for city in payload.get("cities") or []:
        if not isinstance(city, dict):
            continue
        icao = str(city.get("icao") or "")
        blend = build_weighted_model_blend(
            city.get("model_maxes") or {},
            city_key=icao,
            regime=str(city.get("range_state") or city.get("temperature_phase") or ""),
            source_quality="normal",
        )
        guard = blend_non_interference_guard(
            truth_status=str(city.get("temperature_truth_status") or ""),
            settlement_status=str(city.get("settlement_truth_check") or ""),
            blend_status=str(blend.get("blend_status") or ""),
        )
        rows.append(
            {
                "icao": icao,
                "city": city.get("city") or city.get("name") or icao,
                "blend_value_c": _fmt(blend.get("blend_value_c")),
                "runtime_model_avg_c": _fmt(city.get("model_max_avg")),
                "predicted_max_c": _fmt(city.get("predicted_max")),
                "model_count": blend.get("model_count"),
                "model_spread_c": _fmt(blend.get("model_spread_c")),
                "uncertainty_c": _fmt(blend.get("uncertainty_c")),
                "blend_status": blend.get("blend_status"),
                "confidence_hint": blend.get("confidence_hint"),
                "allowed_use": guard["allowed_use"],
                "guard_reason": guard["reason"],
                "models_used": blend.get("models_used"),
                "weight_notes": blend.get("weight_notes"),
                "settlement_truth_check": city.get("settlement_truth_check") or "",
                "truth_contract_status": city.get("temperature_truth_contract_status") or "",
            }
        )
    rows.sort(key=lambda row: (str(row.get("allowed_use")), str(row.get("icao"))))
    return rows


def build_model_blending_case_rows() -> List[Dict[str, Any]]:
    cases = [
        {
            "case": "tight_tel_aviv_support",
            "city_key": "LLBG",
            "regime": "marine_cap",
            "models": {"gfs_seamless": 28.6, "ecmwf_ifs025": 27.8, "icon_seamless": 28.1},
            "truth_status": "direct_observation",
            "settlement_status": "pass",
        },
        {
            "case": "wide_london_shadow",
            "city_key": "EGLC",
            "regime": "cloud_capped",
            "models": {"gfs_seamless": 18.8, "ecmwf_ifs025": 16.0, "icon_seamless": 17.1},
            "truth_status": "wu_source_open_day",
            "settlement_status": "fail",
        },
        {
            "case": "tokyo_regional_bonus",
            "city_key": "RJTT",
            "regime": "windy_mixed",
            "models": {"gfs_seamless": 20.0, "ecmwf_ifs025": 20.6, "jma_msm": 20.4},
            "truth_status": "proxy_only_open_day",
            "settlement_status": "watch",
        },
        {
            "case": "degraded_source_hold",
            "city_key": "UUWW",
            "regime": "cloud_capped",
            "source_quality": "degraded",
            "models": {"gfs_seamless": 10.0, "ecmwf_ifs025": 10.4, "icon_seamless": 9.8},
            "truth_status": "direct_observation",
            "settlement_status": "pass",
        },
    ]
    rows: List[Dict[str, Any]] = []
    for case in cases:
        blend = build_weighted_model_blend(
            case["models"],
            city_key=case["city_key"],
            regime=case["regime"],
            source_quality=case.get("source_quality", "normal"),
        )
        guard = blend_non_interference_guard(
            truth_status=case["truth_status"],
            settlement_status=case["settlement_status"],
            blend_status=str(blend.get("blend_status")),
        )
        rows.append(
            {
                "case": case["case"],
                "city_key": case["city_key"],
                "regime": case["regime"],
                "blend_value_c": _fmt(blend.get("blend_value_c")),
                "model_spread_c": _fmt(blend.get("model_spread_c")),
                "blend_status": blend.get("blend_status"),
                "allowed_use": guard["allowed_use"],
                "confidence_hint": blend.get("confidence_hint"),
                "reason": guard["reason"],
            }
        )
    return rows


def render_model_blending_spec() -> str:
    lines = [
        "# Model Blending Lab",
        "",
        "Status: shadow/support-only.",
        "",
        "This is our local WeatherMaker-like layer without vendor keys. It blends already available forecast layers, then applies city, regime, source-quality, and truth-contract guards.",
        "",
        "## Inputs",
        "",
        "- GFS seamless",
        "- ECMWF IFS",
        "- ICON seamless",
        "- Regional models where present: JMA MSM for Tokyo, CMA GRAPES for Shanghai",
        "- Optional shadow models: AIFS single/ensemble when present",
        "",
        "## Weight logic",
        "",
        "- Start from base model weights.",
        "- Apply city-specific regional bonuses.",
        "- Apply regime modifiers: marine cap, cloud cap, clean warming, late release, windy mixed, radiative night.",
        "- Apply source-quality penalty for stale/degraded feeds.",
        "- Optional manual weights can scale a model, but only inside shadow/support analysis.",
        "",
        "## Safety",
        "",
        "- The blend never overrides direct observations.",
        "- The blend never overrides settlement-aware max.",
        "- If settlement is watch/pending/gate, blend can only explain caution.",
        "- If settlement is fail/blocked/mismatch, blend is audit-only.",
    ]
    return "\n".join(lines) + "\n"


def render_model_blending_audit(rows: Sequence[Dict[str, Any]]) -> str:
    support = len([row for row in rows if row.get("allowed_use") == "support_reasoning"])
    shadow = len([row for row in rows if "shadow" in str(row.get("allowed_use"))])
    audit = len([row for row in rows if row.get("allowed_use") == "audit_only"])
    lines = [
        "# Model Blending Shadow Audit",
        "",
        f"- City rows: {len(rows)}",
        f"- Support reasoning allowed: {support}",
        f"- Shadow/caution rows: {shadow}",
        f"- Audit-only rows: {audit}",
        "",
        "Interpretation:",
        "",
        "- A useful blend is a diagnostic, not a truth source.",
        "- The strongest next use is in operator/card explanation, not in live max or alerts.",
        "- Promotion requires date-matched walk-forward evidence that the blend beats the best single layer.",
    ]
    return "\n".join(lines) + "\n"


def write_model_blending_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = Path(repo_root) if repo_root is not None else BASE_DIR
    payload = _load_json(root / "runtime" / "polytrade_signals.json")
    city_rows = build_blend_rows_from_trade_feed(payload)
    case_rows = build_model_blending_case_rows()

    outputs = {
        "spec": root / MODEL_BLENDING_SPEC_PATH,
        "city_matrix": root / MODEL_BLENDING_CITY_MATRIX_PATH,
        "cases": root / MODEL_BLENDING_CASES_PATH,
        "audit": root / MODEL_BLENDING_AUDIT_PATH,
    }
    _write_text(outputs["spec"], render_model_blending_spec())
    _write_csv(outputs["city_matrix"], city_rows)
    _write_csv(outputs["cases"], case_rows)
    _write_text(outputs["audit"], render_model_blending_audit(city_rows))
    return outputs


def _normalize_model_values(model_values: Dict[str, Any]) -> List[Tuple[str, float]]:
    if not isinstance(model_values, dict):
        return []
    pairs: List[Tuple[str, float]] = []
    for name, value in model_values.items():
        number = _safe_float(value)
        if number is None:
            continue
        pairs.append((str(name), round(number, 2)))
    pairs.sort(key=lambda item: item[0])
    return pairs


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _round(value: Optional[float], digits: int) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), digits)


def _fmt(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{number:.3f}".rstrip("0").rstrip(".")


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    write_model_blending_outputs(Path("."))
