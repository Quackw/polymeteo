from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow/support nuance pack for wind, moisture, city profiles,
backtest guardrails, alert timing, and confidence honesty.

This module is intentionally report-only. It does not alter live truth,
settlement contracts, alert routing, thresholds, or trading execution.
"""

import csv
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


WIND_ROLE_DOC_PATH = Path("reports/analysis/wind_role_classifier.md")
WIND_ROLE_CASES_PATH = Path("reports/analysis/wind_role_cases.csv")
MOISTURE_GATE_DOC_PATH = Path("reports/analysis/dewpoint_humidity_gate.md")
MOISTURE_GATE_CASES_PATH = Path("reports/analysis/moisture_gate_cases.csv")
CITY_PROFILES_DOC_PATH = Path("reports/analysis/city_weather_profiles.md")
BACKTEST_GUARDRAILS_DOC_PATH = Path("reports/analysis/backtest_guardrails.md")
ALERT_TIMING_CONTRACT_DOC_PATH = Path("reports/analysis/alert_timing_contract.md")
CONFIDENCE_HONESTY_DOC_PATH = Path("reports/analysis/confidence_honesty_calibration.md")
COMPLETION_AUDIT_DOC_PATH = Path("reports/analysis/weather_nuance_completion_audit.md")
COMPLETION_MATRIX_PATH = Path("reports/analysis/weather_nuance_completion_matrix.csv")
SYSTEM_HARDENING_AUDIT_DOC_PATH = Path("reports/analysis/system_hardening_10_block_audit.md")
SYSTEM_HARDENING_MATRIX_PATH = Path("reports/analysis/system_hardening_10_block_matrix.csv")


CITY_WEATHER_PROFILES: Dict[str, Dict[str, Any]] = {
    "LLBG": {
        "city": "Tel Aviv",
        "profile_type": "coastal_mediterranean_airport",
        "primary_risks": "sea_breeze_cap, airport_vs_city_drift, small_wind_shift",
        "onshore_wind_bands": [(240, 340)],
        "tmax_bias_watch": "dry inland-looking models can overstate airport Tmax when breeze arrives",
        "tmin_bias_watch": "marine layer and humidity can hold the night warmer than a dry radiative setup",
        "narrative_bias": "day can look clean but the coast often softens the final peak",
    },
    "LTFM": {
        "city": "Istanbul",
        "profile_type": "marine_mixed_airport",
        "primary_risks": "marine_flow, wind_switch, broken_cloud_timing",
        "onshore_wind_bands": [(10, 90), (260, 340)],
        "tmax_bias_watch": "wind and sea influence often cap otherwise plausible warm spikes",
        "tmin_bias_watch": "mixed marine air can block deep cooling even under partial clearing",
        "narrative_bias": "never treat a clean model spike as clean until wind direction agrees",
    },
    "UUWW": {
        "city": "Moscow",
        "profile_type": "continental_airport",
        "primary_risks": "seasonal_inertia, cloud_cap, late_transition",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "spring and autumn can look warmer in models than the air mass allows",
        "tmin_bias_watch": "clear calm nights can fall hard, but cloud holds winter/spring cold pools unevenly",
        "narrative_bias": "slow, inertial days should not sound like coastal quick flips",
    },
    "LTAC": {
        "city": "Ankara",
        "profile_type": "elevated_continental_airport",
        "primary_risks": "dry_jump, wind_cut, late_cloud_cap",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "dry elevation can jump fast, but wind/cloud can chop the top",
        "tmin_bias_watch": "radiative cooling can be sharp when wind drops after sunset",
        "narrative_bias": "watch the morning ramp; Ankara can turn from cold start to quick plateau",
    },
    "EGLC": {
        "city": "London",
        "profile_type": "maritime_urban_airport",
        "primary_risks": "cloud_cap, urban_station_delta, settlement_station_mismatch",
        "onshore_wind_bands": [(180, 290)],
        "tmax_bias_watch": "rare clean sun days matter, but most days are capped or softened",
        "tmin_bias_watch": "cloud and urban heat often prevent deep overnight lows",
        "narrative_bias": "London needs extra caution: archive can be useful while settlement remains gated",
    },
    "LFPG": {
        "city": "Paris Tmax",
        "profile_type": "urban_basin_support_airport",
        "primary_risks": "settlement_station_switch, urban_heat_island, cloud_cap",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "Tmax station routing must be read per market note before trust",
        "tmin_bias_watch": "not the primary Tmin settlement station; use LFPB for Paris lows",
        "narrative_bias": "Paris daytime support is useful only after station routing is explicit",
    },
    "LFPB": {
        "city": "Paris Tmin",
        "profile_type": "urban_edge_settlement_airport",
        "primary_risks": "radiative_cooling_depth, cloud_cap, WU_final_verification",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "support only until Tmax settlement notes confirm LFPB",
        "tmin_bias_watch": "primary night-low station, but still TRADING-PILOT until enough closeouts match",
        "narrative_bias": "night physics is separate from the warm daytime feel",
    },
}


def city_profile_for(city_key: str) -> Dict[str, Any]:
    return dict(CITY_WEATHER_PROFILES.get(str(city_key or "").upper(), _unknown_city_profile(city_key)))


def classify_day_wind_role(
    *,
    wind_mps: Optional[float],
    gust_mps: Optional[float] = None,
    wind_dir_deg: Optional[float] = None,
    city_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Classify whether wind helps, caps, or barely affects daytime Tmax."""
    speed = _effective_wind_speed(wind_mps, gust_mps)
    if speed is None:
        return _role("wind_unknown", "insufficient_data", "по ветру не хватает данных; не усиливаем вывод")

    profile = city_profile or {}
    if _is_onshore(wind_dir_deg, profile.get("onshore_wind_bands")) and speed >= 3.0:
        return _role(
            "sea_breeze_cap",
            "caps_tmax",
            "морской поток может срезать верхушку прогрева, даже если солнца достаточно",
        )
    if speed >= 8.0:
        return _role(
            "wind_suppresses_tmax",
            "suppresses_tmax",
            "сильный ветер перемешивает воздух и снимает часть дневного прогрева",
        )
    if speed >= 4.5:
        return _role(
            "breezy_mixing",
            "mixed_effect",
            "ветер держит воздух перемешанным; Tmax возможен, но без свободного рывка",
        )
    if speed <= 2.0:
        return _role(
            "calm_supports_heating",
            "supports_tmax",
            "слабый ветер не мешает воздуху собирать дневной прогрев",
        )
    return _role("light_wind_neutral", "neutral", "ветер слабый или умеренный; сам по себе max не решает")


def classify_night_wind_role(
    *,
    wind_mps: Optional[float],
    gust_mps: Optional[float] = None,
    wind_dir_deg: Optional[float] = None,
    city_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Classify whether wind allows radiative cooling or keeps Tmin higher."""
    speed = _effective_wind_speed(wind_mps, gust_mps)
    if speed is None:
        return _role("night_wind_unknown", "insufficient_data", "по ночному ветру не хватает данных")

    profile = city_profile or {}
    if _is_onshore(wind_dir_deg, profile.get("onshore_wind_bands")) and speed >= 3.0:
        return _role(
            "marine_mixing_holds_tmin",
            "keeps_tmin_higher",
            "морской поток удерживает перемешивание и не даёт ночи провалиться слишком глубоко",
        )
    if speed <= 1.8:
        return _role(
            "calm_radiative_cooling",
            "supports_lower_tmin",
            "штиль даёт радиационному охлаждению работать почти без помех",
        )
    if speed >= 5.0:
        return _role(
            "night_mixing_blocks_cooling",
            "keeps_tmin_higher",
            "ветер ломает приземную инверсию и держит ночной минимум выше",
        )
    return _role(
        "light_night_mixing",
        "limited_cooling",
        "ветер не сильный, но часть глубокого охлаждения он всё равно снимает",
    )


def dewpoint_deficit(temp_c: Optional[float], dewpoint_c: Optional[float]) -> Optional[float]:
    temp = _safe_float(temp_c)
    dew = _safe_float(dewpoint_c)
    if temp is None or dew is None:
        return None
    return round(temp - dew, 2)


def classify_moisture_gate(
    *,
    temp_c: Optional[float] = None,
    dewpoint_c: Optional[float] = None,
    humidity_pct: Optional[float] = None,
    market: str = "tmax",
) -> Dict[str, Any]:
    """Classify humidity/dew point as a support, cap, or uncertainty gate."""
    deficit = dewpoint_deficit(temp_c, dewpoint_c)
    humidity = _safe_float(humidity_pct)
    market = str(market or "tmax").lower()

    if deficit is None and humidity is None:
        return {
            **_role("moisture_unknown", "insufficient_data", "по влаге и точке росы данных недостаточно"),
            "dewpoint_deficit_c": "",
        }

    near_saturation = (deficit is not None and deficit <= 2.0) or (humidity is not None and humidity >= 88.0)
    dry_air = (deficit is not None and deficit >= 8.0) or (humidity is not None and humidity <= 45.0)

    if market == "tmin":
        if near_saturation:
            result = _role(
                "dewpoint_floor_limits_tmin",
                "keeps_tmin_higher",
                "точка росы близко; ниже неё ночь уходит тяжело, Tmin лучше не занижать",
            )
        elif dry_air:
            result = _role(
                "dry_air_supports_cooling",
                "supports_lower_tmin",
                "сухой воздух оставляет запас для ночного охлаждения",
            )
        else:
            result = _role("moisture_neutral_tmin", "neutral", "влага не даёт сильного отдельного сигнала по Tmin")
    else:
        if near_saturation:
            result = _role(
                "humid_heavy_cap",
                "caps_tmax",
                "влажный тяжёлый воздух делает прогрев вязким и режет свободный рывок",
            )
        elif dry_air:
            result = _role(
                "dry_air_supports_heating",
                "supports_tmax",
                "сухой воздух не душит прогрев и помогает собрать дневной максимум",
            )
        else:
            result = _role("moisture_neutral_tmax", "neutral", "влага не является главным ограничителем Tmax")
    return {**result, "dewpoint_deficit_c": "" if deficit is None else deficit}


def classify_history_signal(
    *,
    sample_size: int,
    hit_rate: Optional[float],
    conflict_rate: Optional[float],
    missing_rate: Optional[float] = None,
) -> Dict[str, Any]:
    """Guardrail for backtest/history signals before they influence live wording."""
    hit = _safe_float(hit_rate)
    conflict = _safe_float(conflict_rate) or 0.0
    missing = _safe_float(missing_rate) or 0.0

    if sample_size < 7 or missing > 0.35:
        status = "insufficient_history"
        use = "shadow_only"
        reason = "слишком мало закрытых дней или много дыр; историю нельзя использовать как support"
    elif conflict >= 0.25:
        status = "noisy_history_hold"
        use = "audit_only"
        reason = "история часто спорит с live truth; держим в audit, не в карточке"
    elif hit is not None and hit >= 0.70 and conflict <= 0.10:
        status = "usable_support"
        use = "support_reasoning"
        reason = "паттерн достаточно устойчивый, можно аккуратно усиливать reasoning"
    else:
        status = "neutral_history"
        use = "shadow_or_light_support"
        reason = "история полезна как фон, но не должна повышать уверенность"
    return {
        "history_status": status,
        "allowed_use": use,
        "reason": reason,
        "sample_size": sample_size,
        "hit_rate": "" if hit is None else round(hit, 3),
        "conflict_rate": round(conflict, 3),
        "missing_rate": round(missing, 3),
    }


def classify_alert_timing_state(
    *,
    has_pre_signal: bool = False,
    truth_confirmed: bool = False,
    confirmed_max: bool = False,
    stale: bool = False,
    already_sent: bool = False,
) -> Dict[str, str]:
    """Separate pre-alert, confirmed alert, confirmed max, and stale/blocked states."""
    if stale:
        return {
            "alert_state": "stale_blocked",
            "delivery": "blocked",
            "reason": "источник stale; нельзя отправлять ни pre-alert, ни confirmed alert",
        }
    if confirmed_max:
        state = "market_confirmed_max_repeat_blocked" if already_sent else "market_confirmed_max"
        delivery = "suppress_duplicate" if already_sent else "send_confirmed_max"
        return {"alert_state": state, "delivery": delivery, "reason": "max подтверждён, но дубликаты запрещены"}
    if truth_confirmed:
        state = "market_confirmed_repeat_blocked" if already_sent else "market_confirmed"
        delivery = "suppress_duplicate" if already_sent else "send_confirmed"
        return {"alert_state": state, "delivery": delivery, "reason": "truth подтверждён, но состояние отделено от pre-alert"}
    if has_pre_signal:
        return {
            "alert_state": "pre_alert",
            "delivery": "send_cautious_prealert",
            "reason": "есть ранний риск смены состояния, но финальной truth ещё нет",
        }
    return {"alert_state": "no_alert", "delivery": "none", "reason": "нет достаточного сигнала"}


def should_allow_confirmed_alert(
    *,
    settlement_status: str,
    truth_confirmed: bool,
    already_sent: bool = False,
) -> bool:
    if already_sent or not truth_confirmed:
        return False
    return str(settlement_status or "").lower() in {
        "pass",
        "confirmed",
        "market_confirmed",
        "verified_direct",
        "verified_finalized",
    }


def calibrate_confidence_bucket(
    *,
    source_alignment: str = "unknown",
    settlement_status: str = "unknown",
    model_agreement: str = "unknown",
    support_noise: str = "medium",
    history_maturity: str = "unknown",
) -> Dict[str, Any]:
    """Calibrate operator/card confidence without allowing support layers to overrule truth."""
    score = 50
    reasons: List[str] = []

    alignment = str(source_alignment or "unknown").lower()
    settlement = str(settlement_status or "unknown").lower()
    models = str(model_agreement or "unknown").lower()
    noise = str(support_noise or "medium").lower()
    history = str(history_maturity or "unknown").lower()

    if alignment in {"aligned", "pass", "clean"}:
        score += 18
        reasons.append("sources aligned")
    elif alignment in {"divergent", "mismatch", "blocked"}:
        score -= 28
        reasons.append("source divergence")

    if settlement in {"pass", "confirmed", "verified"}:
        score += 14
        reasons.append("settlement supports")
    elif settlement in {"watch", "pending", "gate"}:
        score -= 8
        reasons.append("settlement not final")
    elif settlement in {"fail", "mismatch", "blocked"}:
        score -= 30
        reasons.append("settlement conflict")

    if models in {"agree", "aligned", "tight"}:
        score += 8
    elif models in {"diverge", "wide", "conflict"}:
        score -= 12
        reasons.append("model spread")

    if noise in {"low", "clean"}:
        score += 6
    elif noise in {"high", "noisy"}:
        score -= 14
        reasons.append("support noise")

    if history in {"usable_support", "stable", "mature"}:
        score += 6
    elif history in {"insufficient_history", "noisy_history_hold", "weak"}:
        score -= 8
        reasons.append("history not mature")

    cap_reason = ""
    if alignment in {"divergent", "mismatch", "blocked"} or settlement in {"fail", "mismatch", "blocked"}:
        score = min(score, 35)
        cap_reason = "hard cap: truth/settlement conflict"
    elif settlement in {"watch", "pending", "gate"}:
        score = min(score, 60)
        cap_reason = "cap: settlement still watch/gate"
    elif noise in {"high", "noisy"}:
        score = min(score, 55)
        cap_reason = "cap: support noise high"

    score = max(0, min(100, score))
    if score >= 75:
        bucket = "high"
    elif score >= 55:
        bucket = "medium"
    elif score >= 35:
        bucket = "low"
    else:
        bucket = "caution"

    return {
        "confidence_score": score,
        "confidence_bucket": bucket,
        "cap_reason": cap_reason,
        "reasons": ", ".join(reasons) if reasons else "balanced/unknown inputs",
    }


def build_wind_role_cases() -> List[Dict[str, Any]]:
    llbg = city_profile_for("LLBG")
    return [
        {"case": "calm_day", **classify_day_wind_role(wind_mps=1.2)},
        {"case": "strong_day_wind", **classify_day_wind_role(wind_mps=8.5)},
        {"case": "tel_aviv_sea_breeze", **classify_day_wind_role(wind_mps=4.0, wind_dir_deg=280, city_profile=llbg)},
        {"case": "calm_night", **classify_night_wind_role(wind_mps=1.0)},
        {"case": "mixed_night", **classify_night_wind_role(wind_mps=5.5)},
    ]


def build_moisture_gate_cases() -> List[Dict[str, Any]]:
    return [
        {"case": "dry_tmax", **classify_moisture_gate(temp_c=25, dewpoint_c=10, humidity_pct=38, market="tmax")},
        {"case": "humid_tmax", **classify_moisture_gate(temp_c=20, dewpoint_c=19, humidity_pct=91, market="tmax")},
        {"case": "dry_tmin", **classify_moisture_gate(temp_c=13, dewpoint_c=1, humidity_pct=40, market="tmin")},
        {"case": "dewpoint_floor_tmin", **classify_moisture_gate(temp_c=8, dewpoint_c=7, humidity_pct=92, market="tmin")},
        {"case": "missing", **classify_moisture_gate(market="tmin")},
    ]


def build_completion_matrix() -> List[Dict[str, str]]:
    return [
        _matrix_row("wind_role_classifier", "done", "shadow/support", "does not alter live max"),
        _matrix_row("dewpoint_humidity_gate", "done", "shadow/support", "keeps Tmin dewpoint floor separate from Tmax humidity cap"),
        _matrix_row("city_climate_profiles", "done", "operator/narrative support", "city-specific wording and risk map only"),
        _matrix_row("backtest_guardrails", "done", "shadow/support", "history cannot promote confidence when sample is weak"),
        _matrix_row("alert_timing_contract", "done", "diagnostic contract", "pre-alert and confirmed states are separated"),
        _matrix_row("confidence_honesty_calibration", "done", "support shaping", "confidence is capped by mismatch/gate/noise"),
        _matrix_row("live_truth_contract", "untouched", "protected", "no thresholds or settlement rules changed"),
    ]


def build_system_hardening_matrix() -> List[Dict[str, str]]:
    return [
        _ten_block_row(
            "1",
            "truth_state_hardening_recovery",
            "done",
            "runtime safety",
            "day_max floor, restart recovery, prevented_regression audit",
            "forecast and settlement rules unchanged",
        ),
        _ten_block_row(
            "2",
            "tmax_tmin_truth_split",
            "done",
            "truth contract",
            "Tmax monotonic floor separated from Tmin low-floor semantics",
            "Tmin remains separate from daytime max logic",
        ),
        _ten_block_row(
            "3",
            "settlement_passports",
            "done",
            "operator readiness",
            "city-level settlement status: CONFIRMED/WATCH/GATE/BLOCKED",
            "promotion still requires evidence",
        ),
        _ten_block_row(
            "4",
            "cloud_timing_layer",
            "done",
            "weather support",
            "cloud timing now separated for daytime peak and pre-dawn Tmin windows",
            "support diagnostic only",
        ),
        _ten_block_row(
            "5",
            "wind_role_classifier",
            "done",
            "weather support",
            "wind now classified as heating support, cap, mixing, or night cooling blocker",
            "not wired to live decisions",
        ),
        _ten_block_row(
            "6",
            "dewpoint_humidity_gate",
            "done",
            "weather support",
            "dew point deficit separates Tmax humidity cap from Tmin dewpoint floor",
            "missing data stays insufficient",
        ),
        _ten_block_row(
            "7",
            "city_climate_profiles",
            "done",
            "narrative/operator support",
            "city-specific profile memory for LLBG, LTFM, UUWW, LTAC, EGLC, LFPG/LFPB",
            "profile cannot promote readiness",
        ),
        _ten_block_row(
            "8",
            "backtest_guardrails",
            "done",
            "backtest safety",
            "weak/noisy history cannot raise confidence or retune live thresholds",
            "walk-forward still required before tuning",
        ),
        _ten_block_row(
            "9",
            "alert_timing_contract",
            "done",
            "alert safety",
            "pre-alert, confirmed, confirmed max, stale, and duplicate recovery states separated",
            "no routing changed",
        ),
        _ten_block_row(
            "10",
            "confidence_honesty_calibration",
            "done",
            "confidence safety",
            "confidence capped by source mismatch, settlement gate, and support noise",
            "support layers cannot override truth",
        ),
    ]


def write_weather_nuance_pack_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = Path(repo_root) if repo_root is not None else BASE_DIR
    outputs = {
        "wind_doc": root / WIND_ROLE_DOC_PATH,
        "wind_cases": root / WIND_ROLE_CASES_PATH,
        "moisture_doc": root / MOISTURE_GATE_DOC_PATH,
        "moisture_cases": root / MOISTURE_GATE_CASES_PATH,
        "city_profiles": root / CITY_PROFILES_DOC_PATH,
        "backtest_guardrails": root / BACKTEST_GUARDRAILS_DOC_PATH,
        "alert_timing": root / ALERT_TIMING_CONTRACT_DOC_PATH,
        "confidence_honesty": root / CONFIDENCE_HONESTY_DOC_PATH,
        "audit_doc": root / COMPLETION_AUDIT_DOC_PATH,
        "audit_matrix": root / COMPLETION_MATRIX_PATH,
        "system_audit_doc": root / SYSTEM_HARDENING_AUDIT_DOC_PATH,
        "system_audit_matrix": root / SYSTEM_HARDENING_MATRIX_PATH,
    }

    _write_text(outputs["wind_doc"], render_wind_role_doc())
    _write_csv(outputs["wind_cases"], build_wind_role_cases())
    _write_text(outputs["moisture_doc"], render_moisture_gate_doc())
    _write_csv(outputs["moisture_cases"], build_moisture_gate_cases())
    _write_text(outputs["city_profiles"], render_city_profiles_doc())
    _write_text(outputs["backtest_guardrails"], render_backtest_guardrails_doc())
    _write_text(outputs["alert_timing"], render_alert_timing_contract_doc())
    _write_text(outputs["confidence_honesty"], render_confidence_honesty_doc())
    _write_text(outputs["audit_doc"], render_completion_audit_doc())
    _write_csv(outputs["audit_matrix"], build_completion_matrix())
    _write_text(outputs["system_audit_doc"], render_system_hardening_audit_doc())
    _write_csv(outputs["system_audit_matrix"], build_system_hardening_matrix())
    return outputs


def render_wind_role_doc() -> str:
    return "\n".join(
        [
            "# Wind Role Classifier",
            "",
            "Status: shadow/support-only.",
            "",
            "The wind layer answers one question: does wind help the temperature scenario, cap it, or stay neutral?",
            "",
            "## Tmax roles",
            "",
            "- `calm_supports_heating`: weak wind lets daytime heating build.",
            "- `breezy_mixing`: wind mixes the air; the top is possible but less free.",
            "- `wind_suppresses_tmax`: strong wind removes part of the heat buildup.",
            "- `sea_breeze_cap`: coastal/onshore wind caps the peak even when sun looks good.",
            "",
            "## Tmin roles",
            "",
            "- `calm_radiative_cooling`: calm night supports lower Tmin.",
            "- `light_night_mixing`: limited cooling, no aggressive low.",
            "- `night_mixing_blocks_cooling`: wind breaks the inversion and keeps Tmin higher.",
            "- `marine_mixing_holds_tmin`: coastal flow holds the night warmer.",
            "",
            "Rule: this layer can shape reasoning and confidence, but it cannot override settlement truth.",
        ]
    ) + "\n"


def render_moisture_gate_doc() -> str:
    return "\n".join(
        [
            "# Dew Point / Humidity Gate",
            "",
            "Status: shadow/support-only.",
            "",
            "Moisture is split by market type. For Tmax it can make heating heavy. For Tmin the dew point can become a floor.",
            "",
            "## Tmax",
            "",
            "- Dry deficit >= 8C or humidity <= 45%: `dry_air_supports_heating`.",
            "- Deficit <= 2C or humidity >= 88%: `humid_heavy_cap`.",
            "",
            "## Tmin",
            "",
            "- Dry deficit >= 8C or humidity <= 45%: `dry_air_supports_cooling`.",
            "- Deficit <= 2C or humidity >= 88%: `dewpoint_floor_limits_tmin`.",
            "",
            "Rule: if dew point is missing, write insufficient data instead of inventing a night floor.",
        ]
    ) + "\n"


def render_city_profiles_doc() -> str:
    lines = [
        "# City Weather Profiles",
        "",
        "Status: operator/narrative support-only.",
        "",
        "These profiles keep similar weather regimes from sounding identical across very different cities.",
        "",
    ]
    for key, profile in sorted(CITY_WEATHER_PROFILES.items()):
        lines.extend(
            [
                f"## {key} - {profile['city']}",
                "",
                f"- Type: `{profile['profile_type']}`",
                f"- Main risks: {profile['primary_risks']}",
                f"- Tmax watch: {profile['tmax_bias_watch']}",
                f"- Tmin watch: {profile['tmin_bias_watch']}",
                f"- Narrative bias: {profile['narrative_bias']}",
                "",
            ]
        )
    return "\n".join(lines)


def render_backtest_guardrails_doc() -> str:
    cases = [
        classify_history_signal(sample_size=3, hit_rate=0.8, conflict_rate=0.0),
        classify_history_signal(sample_size=20, hit_rate=0.75, conflict_rate=0.05),
        classify_history_signal(sample_size=20, hit_rate=0.72, conflict_rate=0.3),
        classify_history_signal(sample_size=20, hit_rate=0.55, conflict_rate=0.1),
    ]
    lines = [
        "# Backtest Guardrails",
        "",
        "Status: shadow/support-only.",
        "",
        "History can support a live scenario only when it is mature, low-conflict, and not missing too many rows.",
        "",
        "## Decision rules",
        "",
        "- Fewer than 7 matched days: `insufficient_history`.",
        "- Missing rate above 35%: `insufficient_history`.",
        "- Conflict rate >= 25%: `noisy_history_hold`.",
        "- Hit rate >= 70% and conflict <= 10%: `usable_support`.",
        "- Everything else: `neutral_history`.",
        "",
        "## Example classifications",
        "",
    ]
    for case in cases:
        lines.append(f"- `{case['history_status']}` -> {case['allowed_use']}: {case['reason']}")
    lines.extend(
        [
            "",
            "Rule: backtest output must not retune live max, alert thresholds, or settlement truth without a separate approved rollout.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_alert_timing_contract_doc() -> str:
    lines = [
        "# Alert Timing Contract",
        "",
        "Status: diagnostic contract. No live routing changed.",
        "",
        "Alert states must stay separate so the bot can warn early without calling a speculative move final truth.",
        "",
        "## States",
        "",
        "- `pre_alert`: early risk, explicitly cautious.",
        "- `market_confirmed`: truth confirmed, not necessarily final max.",
        "- `market_confirmed_max`: confirmed max-level event.",
        "- `stale_blocked`: source stale, no alert.",
        "- `*_repeat_blocked`: recovery saw a known alert; do not resend hard alert.",
        "",
        "## Gate",
        "",
        "`should_allow_confirmed_alert` only allows confirmed alert when truth is confirmed, settlement status is pass/confirmed/verified, and the alert was not already sent.",
    ]
    return "\n".join(lines) + "\n"


def render_confidence_honesty_doc() -> str:
    examples = [
        calibrate_confidence_bucket(
            source_alignment="aligned",
            settlement_status="pass",
            model_agreement="agree",
            support_noise="low",
            history_maturity="usable_support",
        ),
        calibrate_confidence_bucket(
            source_alignment="aligned",
            settlement_status="watch",
            model_agreement="agree",
            support_noise="low",
            history_maturity="usable_support",
        ),
        calibrate_confidence_bucket(
            source_alignment="mismatch",
            settlement_status="fail",
            model_agreement="agree",
            support_noise="low",
            history_maturity="usable_support",
        ),
        calibrate_confidence_bucket(
            source_alignment="aligned",
            settlement_status="pass",
            model_agreement="wide",
            support_noise="high",
            history_maturity="weak",
        ),
    ]
    lines = [
        "# Confidence Honesty Calibration",
        "",
        "Status: support shaping only.",
        "",
        "Confidence must reflect the weakest meaningful link, not the nicest wording.",
        "",
        "## Hard caps",
        "",
        "- Source mismatch or settlement fail: score capped at 35.",
        "- Settlement watch/pending/gate: score capped at 60.",
        "- High support noise: score capped at 55.",
        "",
        "## Example buckets",
        "",
    ]
    for item in examples:
        cap = f" ({item['cap_reason']})" if item["cap_reason"] else ""
        lines.append(f"- {item['confidence_bucket']} / {item['confidence_score']}{cap}: {item['reasons']}")
    lines.extend(
        [
            "",
            "Rule: support layers may lower confidence or explain it; they cannot promote a city above settlement evidence.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_completion_audit_doc() -> str:
    lines = [
        "# Weather Nuance Pack Completion Audit",
        "",
        "Date: 2026-04-26",
        "",
        "Scope completed: wind role, dew point/humidity gate, city profiles, backtest guardrails, alert timing contract, confidence honesty.",
        "",
        "## What changed",
        "",
        "- Added pure support classifiers for wind and moisture.",
        "- Added city-specific profile memory for active/trading cities.",
        "- Added history maturity guardrails so weak backtest evidence cannot raise confidence.",
        "- Added alert-state separation for pre-alert vs confirmed vs confirmed max.",
        "- Added confidence caps for mismatch, settlement gate, and support noise.",
        "",
        "## What did not change",
        "",
        "- No live max logic changed.",
        "- No settlement contract changed.",
        "- No production thresholds changed.",
        "- No Telegram auto-alert routing changed.",
        "",
        "## Rollout recommendation",
        "",
        "Keep this pack in shadow/support. Next safe rollout is to let card/report layers read the labels, while keeping all decisions gated by existing truth and settlement contracts.",
    ]
    return "\n".join(lines) + "\n"


def render_system_hardening_audit_doc() -> str:
    lines = [
        "# System Hardening 10-Block Audit",
        "",
        "Date: 2026-04-26",
        "",
        "This audit consolidates the full safety/hardening route. The first four blocks were completed as runtime/truth and settlement diagnostics. The last six blocks are implemented in the weather nuance support pack.",
        "",
        "## Status",
        "",
    ]
    for row in build_system_hardening_matrix():
        lines.append(
            f"- {row['block']}. `{row['task']}`: {row['status']} - {row['completed_artifact']}"
        )
    lines.extend(
        [
            "",
            "## Safety result",
            "",
            "- Live max logic was not retuned.",
            "- Settlement truth was not rewritten.",
            "- Production thresholds and market-confirmed alerts were not made more aggressive.",
            "- New factor layers are shadow/support unless a later rollout explicitly wires them into cards or operator surfaces.",
            "",
            "## Remaining gate",
            "",
            "The next safe step is not more core rewrites. It is a controlled read-only integration where Telegram/operator cards can display these labels while all decisions remain gated by existing truth and settlement contracts.",
        ]
    )
    return "\n".join(lines) + "\n"


def _matrix_row(block: str, status: str, layer: str, note: str) -> Dict[str, str]:
    return {"block": block, "status": status, "layer": layer, "note": note}


def _ten_block_row(
    block: str,
    task: str,
    status: str,
    layer: str,
    completed_artifact: str,
    safety_note: str,
) -> Dict[str, str]:
    return {
        "block": block,
        "task": task,
        "status": status,
        "layer": layer,
        "completed_artifact": completed_artifact,
        "safety_note": safety_note,
    }


def _role(role: str, effect: str, reasoning_hint: str) -> Dict[str, str]:
    return {"role": role, "effect": effect, "reasoning_hint": reasoning_hint}


def _effective_wind_speed(wind_mps: Optional[float], gust_mps: Optional[float]) -> Optional[float]:
    wind = _safe_float(wind_mps)
    gust = _safe_float(gust_mps)
    if wind is None and gust is None:
        return None
    if wind is None:
        return gust
    if gust is None:
        return wind
    return max(wind, gust * 0.65)


def _is_onshore(direction: Optional[float], bands: Optional[Sequence[Tuple[float, float]]]) -> bool:
    deg = _safe_float(direction)
    if deg is None or not bands:
        return False
    deg = deg % 360.0
    for start, end in bands:
        start = float(start) % 360.0
        end = float(end) % 360.0
        if start <= end:
            if start <= deg <= end:
                return True
        elif deg >= start or deg <= end:
            return True
    return False


def _safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _unknown_city_profile(city_key: str) -> Dict[str, Any]:
    return {
        "city": str(city_key or "unknown"),
        "profile_type": "unknown",
        "primary_risks": "profile_missing",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "profile missing; do not use city adaptation",
        "tmin_bias_watch": "profile missing; do not use city adaptation",
        "narrative_bias": "keep generic and cautious",
    }


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    write_weather_nuance_pack_outputs(Path("."))
