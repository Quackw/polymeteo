from __future__ import annotations

"""City/station source passports for forecast and intraday model selection.

This module is deliberately a contract layer, not a fetcher. It tells the
forecast stack which sources should be considered primary, regional, commercial
sanity, or shadow-expansion candidates for a station/regime.
"""

from dataclasses import asdict, dataclass
from typing import Dict, List, Mapping, Sequence


CORE_OPEN_METEO_MODELS: Sequence[str] = ("gfs_seamless", "ecmwf_ifs025", "icon_seamless")

AI_AND_ENSEMBLE_SHADOW_MODELS: Sequence[str] = (
    "ecmwf_aifs_single",
    "ecmwf_aifs_ens",
    "gefs",
    "ncep_hgefs025_ensemble_mean",
    "ncep_aigefs025",
    "ncep_gefs025",
    "ecmwf_aifs025_ensemble",
    "ecmwf_ifs025_ensemble",
)

COMMERCIAL_SANITY_SOURCES: Sequence[str] = (
    "meteoblue_multimodel",
    "meteomatics_mix",
    "foreca_blend",
    "visual_crossing_blend",
    "tomorrow_io_blend",
)

REGIONAL_MODEL_LIBRARY: Mapping[str, Sequence[str]] = {
    "europe": ("arpege_global", "arome_france", "ukmo_global", "dwd_icon_eu"),
    "europe_continental": ("arpege_global", "ukmo_global", "dwd_icon_eu"),
    "middle_east": ("ecmwf_ifs025", "ukmo_global", "arpege_global"),
    "east_asia": ("jma_msm", "cma_grapes_global", "kma_ldps"),
    "korea": ("kma_ldps", "jma_msm"),
    "china": ("cma_grapes_global", "jma_msm"),
    "japan": ("jma_msm",),
    "us": ("hrrr", "rap", "nam", "nbm"),
    "oceania": ("bom_access_global", "ecmwf_ifs025", "gfs_seamless"),
    "southern_africa": ("ecmwf_ifs025", "gfs_seamless", "icon_seamless"),
}

STATION_REGION_OVERRIDES: Mapping[str, str] = {
    "LFPB": "europe",
    "LFPG": "europe",
    "LEMD": "europe",
    "LIML": "europe",
    "EFHK": "europe_continental",
    "EPWA": "europe_continental",
    "UUWW": "europe_continental",
    "UUEE": "europe_continental",
    "LTAC": "middle_east",
    "LTFM": "middle_east",
    "LLBG": "middle_east",
    "RKSI": "korea",
    "RKSS": "korea",
    "RKPK": "korea",
    "ZSPD": "china",
    "ZSQD": "china",
    "ZGSZ": "china",
    "ZGGG": "china",
    "ZUUU": "china",
    "HKO": "china",
    "VHHH": "china",
    "RCSS": "east_asia",
    "RJTT": "japan",
    "NZWN": "oceania",
    "FACT": "southern_africa",
}

ACTUAL_SOURCE_OVERRIDES: Mapping[str, Sequence[str]] = {
    "LFPB": ("LFPB official station/METAR", "WU history if market note requires it"),
    "LFPG": ("LFPG official station/METAR", "WU history if market note requires it"),
    "HKO": ("HKO official actual/Daily Extract", "VHHH nearby aviation reference only"),
    "VHHH": ("VHHH METAR nearby aviation reference", "not HKO settlement truth"),
    "ZGGG": ("ZGGG official station/METAR actual", "ZGGG named-source closeout"),
    "ZGSZ": ("ZGSZ official station/METAR actual", "WU Shenzhen Baoan closeout"),
    "RKSI": ("KMA/METAR station actual", "WU history closeout"),
    "RKPK": ("KMA/METAR station actual", "WU history closeout"),
    "ZSPD": ("CMA/METAR station actual", "WU history closeout"),
    "ZSQD": ("ZSQD METAR/WU intraday actual", "WU Qingdao Jiaodong closeout"),
    "ZUUU": ("ZUUU METAR/WU intraday actual", "WU Chengdu Shuangliu closeout"),
    "RCSS": ("RCSS METAR/WU intraday actual", "WU Taipei Songshan closeout"),
    "KATL": ("KATL METAR/WU intraday actual", "WU Atlanta Hartsfield-Jackson closeout"),
    "KHOU": ("KHOU METAR/WU intraday actual", "WU Houston Hobby closeout"),
    "KORD": ("KORD METAR/WU intraday actual", "WU Chicago O'Hare closeout"),
    "KMIA": ("KMIA METAR/WU intraday actual", "WU Miami International closeout"),
    "FACT": ("FACT METAR/WU intraday actual", "WU Cape Town International closeout"),
}

REGIME_PRIORITY_MODELS: Mapping[str, Sequence[str]] = {
    "standard_warming": ("ecmwf_ifs025", "gfs_seamless", "icon_seamless"),
    "clear_warming": ("gfs_seamless", "icon_seamless", "ecmwf_aifs_single"),
    "fast_warm_breakout": ("hrrr", "rap", "arome_france", "icon_seamless", "gfs_seamless"),
    "post_peak": ("ecmwf_ifs025", "icon_seamless", "meteoblue_multimodel"),
    "peak_locked": ("ecmwf_ifs025", "icon_seamless", "meteoblue_multimodel"),
    "cloud_limited": ("ecmwf_ifs025", "ukmo_global", "arpege_global", "dwd_icon_eu"),
    "sea_breeze_limited": ("ecmwf_ifs025", "arome_france", "ukmo_global"),
    "convective_cap": ("ecmwf_ifs025", "ukmo_global", "gefs", "ecmwf_aifs_ens"),
}


@dataclass(frozen=True)
class SourcePassport:
    station: str
    region: str
    actual_sources: List[str]
    required_forecast_models: List[str]
    regional_priority_models: List[str]
    open_meteo_expansion_models: List[str]
    commercial_sanity_sources: List[str]
    ai_ensemble_shadow_models: List[str]
    intraday_priority_models: List[str]
    final_max_priority_models: List[str]
    source_policy: str
    status: str
    notes: List[str]

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _unique(items: Sequence[str]) -> List[str]:
    seen: set[str] = set()
    result: List[str] = []
    for item in items:
        clean = str(item or "").strip()
        if clean and clean not in seen:
            result.append(clean)
            seen.add(clean)
    return result


def station_region(station: str) -> str:
    code = str(station or "").strip().upper()
    if code in STATION_REGION_OVERRIDES:
        return STATION_REGION_OVERRIDES[code]
    if code.startswith("K"):
        return "us"
    if code.startswith(("RJ",)):
        return "japan"
    if code.startswith(("RK",)):
        return "korea"
    if code.startswith(("Z", "VHH")):
        return "china"
    if code.startswith(("Y", "N")):
        return "oceania"
    if code.startswith(("E", "L")):
        return "europe"
    return "global"


def source_passport_for_station(station: str) -> SourcePassport:
    code = str(station or "").strip().upper()
    region = station_region(code)
    regional = list(REGIONAL_MODEL_LIBRARY.get(region, ()))
    required = list(CORE_OPEN_METEO_MODELS)
    if region in {"japan", "korea", "china"}:
        required.extend(regional[:1])
    actual_sources = list(ACTUAL_SOURCE_OVERRIDES.get(code, (f"{code or 'station'} official actual", "WU closeout")))
    open_meteo_expansion = _unique([*regional, *AI_AND_ENSEMBLE_SHADOW_MODELS])
    intraday = _unique([*regional[:2], "gfs_seamless", "icon_seamless"])
    if region == "us":
        intraday = _unique(["hrrr", "rap", "nbm", "nam", "gfs_seamless"])
    final_max = _unique(["ecmwf_ifs025", "ecmwf_aifs_single", "gfs_seamless", "icon_seamless", *regional[:2]])
    status = "degraded_passport" if code == "VHHH" else "active_passport"
    notes = [
        "Use actual source freshness before any trade decision.",
        "Commercial blends are sanity checks, not independent settlement truth.",
    ]
    if region == "us":
        notes.append("US intraday needs HRRR/RAP/NBM before wider live promotion.")
    if region in {"korea", "china", "japan"}:
        notes.append("Asia markets need regional model shadow review before live promotion.")
    if code == "VHHH":
        notes.append("VHHH is nearby aviation context and must not settle or physically pass an HKO bucket.")
    return SourcePassport(
        station=code,
        region=region,
        actual_sources=_unique(actual_sources),
        required_forecast_models=_unique(required),
        regional_priority_models=_unique(regional),
        open_meteo_expansion_models=open_meteo_expansion,
        commercial_sanity_sources=list(COMMERCIAL_SANITY_SOURCES),
        ai_ensemble_shadow_models=list(AI_AND_ENSEMBLE_SHADOW_MODELS),
        intraday_priority_models=intraday,
        final_max_priority_models=final_max,
        source_policy="actual_first_then_model_then_market",
        status=status,
        notes=notes,
    )


def regime_priority_models(regime: str) -> List[str]:
    key = str(regime or "").strip().lower()
    return list(REGIME_PRIORITY_MODELS.get(key, REGIME_PRIORITY_MODELS["standard_warming"]))


def source_weight_multipliers(station: str, regime: str = "") -> Dict[str, float]:
    passport = source_passport_for_station(station)
    multipliers: Dict[str, float] = {}
    for model_id in passport.required_forecast_models:
        multipliers[model_id] = max(multipliers.get(model_id, 1.0), 1.05)
    for model_id in passport.regional_priority_models:
        multipliers[model_id] = max(multipliers.get(model_id, 1.0), 1.12)
    for model_id in passport.final_max_priority_models:
        multipliers[model_id] = max(multipliers.get(model_id, 1.0), 1.08)
    for model_id in passport.intraday_priority_models:
        multipliers[model_id] = max(multipliers.get(model_id, 1.0), 1.10)
    for model_id in regime_priority_models(regime):
        multipliers[model_id] = max(multipliers.get(model_id, 1.0), 1.15)
    for model_id in passport.commercial_sanity_sources:
        multipliers.setdefault(model_id, 0.90)
    return multipliers


__all__ = [
    "AI_AND_ENSEMBLE_SHADOW_MODELS",
    "COMMERCIAL_SANITY_SOURCES",
    "CORE_OPEN_METEO_MODELS",
    "SourcePassport",
    "REGIONAL_MODEL_LIBRARY",
    "regime_priority_models",
    "source_passport_for_station",
    "source_weight_multipliers",
    "station_region",
]
