"""ARCH_TAG: nightly
ARCH_ROLE: rollout policy for diagnostic support layers; keeps support hints staged and safely separated from settlement truth.
"""

from __future__ import annotations

from typing import Final


ROLLOUT_SHADOW_ONLY: Final[str] = "shadow_only"
ROLLOUT_CARD_ONLY: Final[str] = "card_only"
ROLLOUT_PM_ONLY: Final[str] = "pm_only"
ROLLOUT_LIMITED_CITIES: Final[str] = "limited_cities"
ROLLOUT_FULL_LIVE: Final[str] = "full_live"

SUPPORT_LAYER_LIMITED_CITY_SET: Final[tuple[str, ...]] = ("LLBG", "LTFM", "UUWW")


# Support layers are allowed to run in trade feed and nightly audits, but they stay
# out of live user-facing surfaces until a separate shadow review approves them.
MODEL_SIGNAL_ROLLOUT_STAGE: Final[str] = ROLLOUT_SHADOW_ONLY
MODEL_SIGNAL_CONFIDENCE_SHAPING_ENABLED: Final[bool] = False

RANGE_HINT_ROLLOUT_STAGE: Final[str] = ROLLOUT_SHADOW_ONLY
HISTORICAL_HINT_ROLLOUT_STAGE: Final[str] = ROLLOUT_CARD_ONLY


def support_layer_rollout_stage(layer: str) -> str:
    key = str(layer or "").strip().lower()
    if key == "model_signal":
        return MODEL_SIGNAL_ROLLOUT_STAGE
    if key == "range_hint":
        return RANGE_HINT_ROLLOUT_STAGE
    if key == "historical_hint":
        return HISTORICAL_HINT_ROLLOUT_STAGE
    return ROLLOUT_SHADOW_ONLY


def _stage_allows(stage: str, surface: str, icao: str | None = None) -> bool:
    stage_text = str(stage or ROLLOUT_SHADOW_ONLY).strip().lower()
    surface_text = str(surface or "").strip().lower()
    icao_text = str(icao or "").strip().upper()

    if stage_text == ROLLOUT_FULL_LIVE:
        return surface_text in {"card", "pm"}
    if stage_text == ROLLOUT_CARD_ONLY:
        return surface_text == "card"
    if stage_text == ROLLOUT_PM_ONLY:
        return surface_text == "pm"
    if stage_text == ROLLOUT_LIMITED_CITIES:
        return surface_text in {"card", "pm"} and icao_text in SUPPORT_LAYER_LIMITED_CITY_SET
    return False


def support_layer_enabled(layer: str, surface: str, icao: str | None = None) -> bool:
    return _stage_allows(support_layer_rollout_stage(layer), surface, icao=icao)


def support_layer_gate_decision(layer: str, surface: str, icao: str | None = None) -> dict[str, object]:
    stage = support_layer_rollout_stage(layer)
    enabled = support_layer_enabled(layer, surface, icao=icao)
    icao_text = str(icao or "").strip().upper()
    if enabled:
        reason = "gate passed for this surface"
    elif stage == ROLLOUT_SHADOW_ONLY:
        reason = "shadow-only until further review"
    elif stage == ROLLOUT_LIMITED_CITIES and icao_text and icao_text not in SUPPORT_LAYER_LIMITED_CITY_SET:
        reason = "limited-city rollout does not include this city"
    else:
        reason = f"{stage} does not allow {surface}"
    return {
        "layer": str(layer or ""),
        "surface": surface,
        "stage": stage,
        "icao": icao_text,
        "enabled": enabled,
        "reason": reason,
    }


def card_model_signal_enabled() -> bool:
    return support_layer_enabled("model_signal", "card")


def card_range_hint_enabled() -> bool:
    return support_layer_enabled("range_hint", "card")


def pm_model_signal_enabled() -> bool:
    return support_layer_enabled("model_signal", "pm")


def pm_range_hint_enabled() -> bool:
    return support_layer_enabled("range_hint", "pm")


def historical_hint_card_enabled(icao: str | None = None) -> bool:
    return support_layer_enabled("historical_hint", "card", icao=icao)


def historical_hint_pm_enabled(icao: str | None = None) -> bool:
    return support_layer_enabled("historical_hint", "pm", icao=icao)


def model_confidence_shaping_enabled() -> bool:
    return MODEL_SIGNAL_CONFIDENCE_SHAPING_ENABLED
