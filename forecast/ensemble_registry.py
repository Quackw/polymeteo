from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence

from forecast.source_passports import (
    COMMERCIAL_SANITY_SOURCES,
    source_passport_for_station,
)

ACTIVE_GLOBAL_MODELS = ("gfs_seamless", "ecmwf_ifs025", "icon_seamless")

ACTIVE_REGIONAL_MODELS: Mapping[str, Sequence[str]] = {
    "RJTT": ("jma_msm",),
    "ZSPD": ("cma_grapes_global",),
    "ZSQD": ("cma_grapes_global",),
    "RKSI": ("kma_ldps",),
    "RKPK": ("kma_ldps",),
}

CANDIDATE_MODELS = (
    "gefs",
    "ecmwf_aifs_single",
    "ecmwf_aifs_ens",
    "ncep_hgefs025_ensemble_mean",
    "ncep_aigefs025",
    "ncep_gefs025",
    "ecmwf_aifs025_ensemble",
    "ecmwf_ifs025_ensemble",
    "hrrr",
    "rap",
    "nam",
    "nbm",
    "arpege_global",
    "arome_france",
    "ukmo_global",
    "dwd_icon_eu",
    "jma_msm",
    "kma_ldps",
    "cma_grapes_global",
    "bom_access_global",
    *COMMERCIAL_SANITY_SOURCES,
)

MODEL_DISPLAY_NAMES: Mapping[str, str] = {
    "gfs_seamless": "GFS",
    "ecmwf_ifs025": "ECMWF IFS",
    "icon_seamless": "ICON",
    "jma_msm": "JMA MSM",
    "cma_grapes_global": "CMA GRAPES",
    "gefs": "GEFS",
    "ecmwf_aifs_single": "ECMWF AIFS single",
    "ecmwf_aifs_ens": "ECMWF AIFS ensemble",
    "ncep_hgefs025_ensemble_mean": "NOAA HGEFS ensemble mean",
    "ncep_aigefs025": "NOAA AIGEFS ensemble",
    "ncep_gefs025": "NOAA GEFS ensemble",
    "ecmwf_aifs025_ensemble": "ECMWF AIFS ENS v2",
    "ecmwf_ifs025_ensemble": "ECMWF IFS ensemble",
    "hrrr": "HRRR",
    "rap": "RAP",
    "nam": "NAM",
    "nbm": "NBM",
    "arpege_global": "ARPEGE",
    "arome_france": "AROME",
    "ukmo_global": "UKMO",
    "dwd_icon_eu": "DWD ICON-EU",
    "kma_ldps": "KMA LDPS",
    "bom_access_global": "BOM ACCESS",
    "meteoblue_multimodel": "Meteoblue multimodel",
    "meteomatics_mix": "Meteomatics mix",
    "foreca_blend": "Foreca blend",
    "visual_crossing_blend": "Visual Crossing blend",
    "tomorrow_io_blend": "Tomorrow.io blend",
}


@dataclass(frozen=True)
class EnsembleRegistryEntry:
    model_id: str
    display_name: str
    role: str
    status: str
    source_stack: str


def expected_active_models(icao: str) -> List[str]:
    station = str(icao or "").upper()
    passport = source_passport_for_station(station)
    models = list(passport.required_forecast_models or ACTIVE_GLOBAL_MODELS)
    models.extend(ACTIVE_REGIONAL_MODELS.get(station, ()))
    if station in {"RKSI", "RKPK"} and "kma_ldps" not in models:
        models.append("kma_ldps")
    seen = set()
    result: List[str] = []
    for model in models:
        if model not in seen:
            result.append(model)
            seen.add(model)
    return result


def source_passport_summary(icao: str) -> Dict[str, object]:
    passport = source_passport_for_station(icao)
    return passport.to_dict()


def model_display_name(model_id: str) -> str:
    return MODEL_DISPLAY_NAMES.get(str(model_id), str(model_id))


def registry_entries_for_station(icao: str) -> List[EnsembleRegistryEntry]:
    station = str(icao or "").upper()
    entries: List[EnsembleRegistryEntry] = []
    for model_id in expected_active_models(station):
        role = "regional" if model_id in ACTIVE_REGIONAL_MODELS.get(station, ()) else "global"
        entries.append(
            EnsembleRegistryEntry(
                model_id=model_id,
                display_name=model_display_name(model_id),
                role=role,
                status="active",
                source_stack="open_meteo",
            )
        )
    for model_id in CANDIDATE_MODELS:
        if model_id in expected_active_models(station):
            continue
        role = "commercial_sanity" if model_id in COMMERCIAL_SANITY_SOURCES else "candidate"
        source_stack = "commercial_sanity_shadow" if role == "commercial_sanity" else "open_meteo_expansion_shadow"
        entries.append(
            EnsembleRegistryEntry(
                model_id=model_id,
                display_name=model_display_name(model_id),
                role=role,
                status="candidate",
                source_stack=source_stack,
            )
        )
    return entries


def missing_expected_models(icao: str, observed_models: Iterable[str]) -> List[str]:
    observed = {str(model) for model in observed_models if model}
    return [model for model in expected_active_models(icao) if model not in observed]


def coverage_status(icao: str, observed_models: Iterable[str]) -> str:
    observed = {str(model) for model in observed_models if model}
    expected = set(expected_active_models(icao))
    if not observed:
        return "empty"
    if expected and expected.issubset(observed):
        return "complete"
    if observed & expected:
        return "partial"
    return "unexpected_only"


def observed_model_values(snapshot: Mapping[str, object]) -> Dict[str, float]:
    models = snapshot.get("models") if isinstance(snapshot.get("models"), dict) else {}
    maxes = models.get("maxes") if isinstance(models.get("maxes"), dict) else {}
    values: Dict[str, float] = {}
    for model_id, value in maxes.items():
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            continue
        if parsed == parsed and parsed not in (float("inf"), float("-inf")):
            values[str(model_id)] = parsed
    return values
