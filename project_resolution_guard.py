from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: Alert Governor safety helpers for market-facing live decisions and resolution-aware messaging.

from typing import Dict, Optional


PROVISIONAL_FACTLIKE_SOURCES = {
    "new_day_max_alert",
    "CLOSEOUT_DAYMAX",
    "ACTUAL_MAX",
    "fallback:closeout_daymax",
    "fallback:day_max",
}


def resolve_resolution_mode(cfg: Dict) -> str:
    source_url = str(cfg.get("source_url") or "").strip().lower()
    source_name = str(cfg.get("source") or "").strip().lower()
    explicit_mode = str(cfg.get("resolution_mode") or "").strip().lower()

    if explicit_mode:
        return explicit_mode
    if "wunderground.com/history/daily" in source_url:
        return "wu_daily_history_finalized"
    if "weather.gov" in source_url or "noaa" in source_name:
        return "noaa_timeseries"
    return "unspecified"


def resolution_requires_finalized_history(cfg: Dict) -> bool:
    return resolve_resolution_mode(cfg) == "wu_daily_history_finalized"


def build_resolution_guard(
    cfg: Dict,
    *,
    decision_source: Optional[str] = None,
    closeout_mode: bool = False,
    locked: bool = False,
    history_confirm: Optional[Dict] = None,
) -> Dict[str, object]:
    mode = resolve_resolution_mode(cfg)
    normalized_source = str(decision_source or "").strip()
    provisional_intraday = resolution_requires_finalized_history(cfg)
    factlike_signal = bool(
        closeout_mode
        or locked
        or normalized_source in PROVISIONAL_FACTLIKE_SOURCES
    )
    history_confirm = history_confirm or {}
    history_status = str(history_confirm.get("confirm_status") or "").strip()
    history_max = history_confirm.get("source_summary_max_c")
    history_target_date = history_confirm.get("target_local_date")
    history_finalized = bool(history_confirm.get("finalized"))
    history_source_confirmed = bool(history_confirm.get("source_confirmed_intraday"))

    if provisional_intraday and history_finalized:
        return {
            "resolution_mode": mode,
            "status": "wu_history_finalized_confirmed",
            "factlike_signal": factlike_signal,
            "action_blocked": False,
            "alert_allowed": True,
            "reason": (
                "settlement-source строка уже финализирована; hard max можно читать как подтверждённый факт"
            ),
            "history_confirm_status": history_status,
            "history_target_local_date": history_target_date,
            "history_source_summary_max_c": history_max,
            "history_finalized": True,
        }

    if provisional_intraday and factlike_signal:
        if history_status == "current_day_summary_open":
            return {
                "resolution_mode": mode,
                "status": "wu_history_open_day_unfinalized",
                "factlike_signal": True,
                "action_blocked": True,
                "alert_allowed": False,
                "reason": (
                    "settlement source уже показывает текущий WU daily max, но день ещё не финализирован; "
                    "использовать это как окончательный факт дня рано"
                ),
                "history_confirm_status": history_status,
                "history_target_local_date": history_target_date,
                "history_source_summary_max_c": history_max,
                "history_finalized": False,
            }
        if history_status in {"current_day_summary_pending", "row_missing", "fetch_failed"}:
            return {
                "resolution_mode": mode,
                "status": "wu_history_unconfirmed",
                "factlike_signal": True,
                "action_blocked": True,
                "alert_allowed": False,
                "reason": (
                    "рынок резолвится по Weather Underground daily history, а settlement-source confirm "
                    "по этой дате ещё не дал usable max"
                ),
                "history_confirm_status": history_status or None,
                "history_target_local_date": history_target_date,
                "history_source_summary_max_c": history_max,
                "history_finalized": False,
            }
        return {
            "resolution_mode": mode,
            "status": "provisional_fact_unconfirmed",
            "factlike_signal": True,
            "action_blocked": True,
            "alert_allowed": False,
            "reason": (
                "рынок резолвится по финализированному Weather Underground daily history, "
                "поэтому intraday max/current update ещё не считается подтверждённым фактом"
            ),
            "history_confirm_status": history_status or None,
            "history_target_local_date": history_target_date,
            "history_source_summary_max_c": history_max,
            "history_finalized": history_finalized,
        }

    if provisional_intraday:
        return {
            "resolution_mode": mode,
            "status": "forecast_only_resolution_pending",
            "factlike_signal": False,
            "action_blocked": False,
            "alert_allowed": True,
            "reason": (
                "рынок резолвится по финализированному Weather Underground daily history; "
                "прогноз читать можно, но не как уже подтверждённый итог дня"
            ),
            "history_confirm_status": history_status or None,
            "history_target_local_date": history_target_date,
            "history_source_summary_max_c": history_max,
            "history_finalized": history_finalized,
        }

    return {
        "resolution_mode": mode,
        "status": "direct_observation_resolution",
        "factlike_signal": factlike_signal,
        "action_blocked": False,
        "alert_allowed": True,
        "reason": "",
        "history_confirm_status": history_status or None,
        "history_target_local_date": history_target_date,
        "history_source_summary_max_c": history_max,
        "history_finalized": history_finalized,
    }
