"""ARCH_TAG: live-support
ARCH_ROLE: Stable emoji signal dictionary for weather-card narrative text.

Emoji are presentation-only hints. They must not change weather truth, max
logic, settlement logic, or market decisions.
"""

from __future__ import annotations

from typing import Optional


ATMOSPHERE_EMOJI = {
    "morning": "🌅",
    "clean_warm": "🔆",
    "muted": "⛅",
    "cloud_cap": "☁️",
    "heavy": "🌫️",
    "fade": "💤",
    "up": "⬆️",
    "down": "⬇️",
    "flat": "↔️",
    "hold": "⚖️",
    "wind": "💨",
    "moisture": "💧",
    "humid": "💦",
    "marine": "🌊",
    "support": "📌",
    "market_hit": "🎯",
    "risk": "⚠️",
    "market": "💹",
    "ok": "✅",
    "weak": "❌",
    "spike": "🔥",
}

_KNOWN_PREFIXES = tuple(sorted(set(ATMOSPHERE_EMOJI.values()), key=len, reverse=True))


def prefix_signal(text: str, emoji: Optional[str]) -> str:
    """Prefix text with one stable emoji unless it already has one."""
    cleaned = str(text or "").strip()
    if not cleaned or not emoji:
        return cleaned
    if cleaned.startswith(_KNOWN_PREFIXES):
        return cleaned
    return f"{emoji} {cleaned}"


def today_scene_emoji(regime: str, growth: str, truth_mode: str) -> str:
    if truth_mode == "source_mismatch":
        return ATMOSPHERE_EMOJI["risk"]
    if regime in {"closeout"} or growth == "post_peak":
        return ATMOSPHERE_EMOJI["fade"]
    if regime in {"wet_suppressed"}:
        return ATMOSPHERE_EMOJI["heavy"]
    if regime in {"cloud_suppressed"}:
        return ATMOSPHERE_EMOJI["cloud_cap"]
    if regime in {"near_cap"} or growth == "near_cap":
        return ATMOSPHERE_EMOJI["hold"]
    if regime in {"clean_strong"} or growth == "working":
        return ATMOSPHERE_EMOJI["clean_warm"]
    if regime in {"wind_limited", "mixed"} or growth == "mixed":
        return ATMOSPHERE_EMOJI["muted"]
    return ATMOSPHERE_EMOJI["hold"]


def today_motion_emoji(growth: str, trend: Optional[float] = None) -> str:
    if growth == "working":
        return ATMOSPHERE_EMOJI["up"]
    if growth in {"post_peak", "suppressed"}:
        return ATMOSPHERE_EMOJI["down"]
    if growth in {"near_cap", "possible", "flat"}:
        return ATMOSPHERE_EMOJI["flat"]
    if growth in {"mixed", "uncertain"}:
        return ATMOSPHERE_EMOJI["hold"]
    if trend is not None and trend > 0.2:
        return ATMOSPHERE_EMOJI["up"]
    return ATMOSPHERE_EMOJI["flat"]


def driver_emoji(text: str) -> str:
    lowered = str(text or "").lower()
    if any(token in lowered for token in ("солн", "сух", "прогрев", "тепл")):
        return ATMOSPHERE_EMOJI["clean_warm"]
    if "вет" in lowered:
        return ATMOSPHERE_EMOJI["wind"]
    if any(token in lowered for token in ("мор", "бриз")):
        return ATMOSPHERE_EMOJI["marine"]
    if any(token in lowered for token in ("влаж", "рос", "дефиц")):
        return ATMOSPHERE_EMOJI["moisture"]
    if "облак" in lowered:
        return ATMOSPHERE_EMOJI["muted"]
    return ATMOSPHERE_EMOJI["hold"]


def tension_emoji(text: str, truth_mode: str = "") -> str:
    lowered = str(text or "").lower()
    if truth_mode == "source_mismatch" or any(token in lowered for token in ("mismatch", "риск", "нельзя", "расход")):
        return ATMOSPHERE_EMOJI["risk"]
    if any(token in lowered for token in ("тормоз", "пик", "потол", "облак", "ветер", "нехват")):
        return ATMOSPHERE_EMOJI["risk"]
    return ATMOSPHERE_EMOJI["hold"]


def meaning_emoji(truth_mode: str) -> str:
    if truth_mode == "market_confirmed":
        return ATMOSPHERE_EMOJI["support"]
    if truth_mode == "pending_confirmation":
        return ATMOSPHERE_EMOJI["hold"]
    if truth_mode == "source_mismatch":
        return ATMOSPHERE_EMOJI["risk"]
    if truth_mode == "proxy_only":
        return ATMOSPHERE_EMOJI["hold"]
    return ATMOSPHERE_EMOJI["support"]


def tomorrow_scene_emoji(scenario: str) -> str:
    return {
        "clean_warming_day": ATMOSPHERE_EMOJI["clean_warm"],
        "capped_day": ATMOSPHERE_EMOJI["muted"],
        "late_release_day": ATMOSPHERE_EMOJI["morning"],
        "plateau_day": ATMOSPHERE_EMOJI["hold"],
        "risky_spike_day": ATMOSPHERE_EMOJI["spike"],
        "heavy_humid_day": ATMOSPHERE_EMOJI["heavy"],
        "uncertain_day": ATMOSPHERE_EMOJI["risk"],
    }.get(str(scenario or ""), ATMOSPHERE_EMOJI["hold"])


def tomorrow_motion_emoji(scenario: str) -> str:
    return {
        "clean_warming_day": ATMOSPHERE_EMOJI["up"],
        "late_release_day": ATMOSPHERE_EMOJI["up"],
        "risky_spike_day": ATMOSPHERE_EMOJI["risk"],
        "capped_day": ATMOSPHERE_EMOJI["flat"],
        "heavy_humid_day": ATMOSPHERE_EMOJI["flat"],
        "plateau_day": ATMOSPHERE_EMOJI["flat"],
        "uncertain_day": ATMOSPHERE_EMOJI["hold"],
    }.get(str(scenario or ""), ATMOSPHERE_EMOJI["flat"])


def force_emoji(kind: str, text: str = "") -> str:
    lowered = str(text or "").lower()
    if kind == "cloud":
        if any(token in lowered for token in ("почти открыто", "проходит", "окно")):
            return ATMOSPHERE_EMOJI["muted"]
        return ATMOSPHERE_EMOJI["cloud_cap"]
    if kind == "wind":
        if any(token in lowered for token in ("мор", "бриз")):
            return ATMOSPHERE_EMOJI["marine"]
        return ATMOSPHERE_EMOJI["wind"]
    if kind == "moisture":
        if any(token in lowered for token in ("вязк", "влаж", "мокр")):
            return ATMOSPHERE_EMOJI["humid"]
        return ATMOSPHERE_EMOJI["moisture"]
    if kind == "market":
        return ATMOSPHERE_EMOJI["market"]
    return ATMOSPHERE_EMOJI["hold"]

