#!/usr/bin/env python3
"""Telegram watcher for weather-brain pre-flip alerts.

Read-only. Sends deduplicated operator alerts for weather-first pre-flip
conditions. It never places orders, changes live flags, or changes risk limits.
"""

from __future__ import annotations

from html import escape
import json
import math
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from project_runtime import project_alerts_enabled, telegram_outbound_enabled  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_telegram_watcher.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_pre_flip_telegram_watcher.md"
STATE_JSON = data_file("weather_brain_pre_flip_telegram_state.json")
CHAT_IDS_JSON = data_file("telegram_chat_ids.json")

ALERT_STATUSES = {"pre_flip_watch", "pre_flip_strong", "bucket_hold_watch", "bucket_hold_strong"}
DEFAULT_MAX_ALERTS_PER_RUN = 5
TelegramNotifier = Callable[[str], Mapping[str, Any]]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def bool_env(name: str, default: bool = True) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        parsed = int(raw)
    except ValueError:
        return default
    return max(0, parsed)


def csv_env(name: str) -> list[str]:
    raw = os.getenv(name, "")
    return [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]


def unique_chat_ids(chat_ids: Sequence[Any]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for value in chat_ids:
        chat_id = str(value or "").strip()
        if not chat_id or chat_id in seen:
            continue
        seen.add(chat_id)
        ordered.append(chat_id)
    return ordered


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def load_state(path: Path = STATE_JSON) -> Dict[str, Any]:
    payload = read_json(path, {})
    notified = payload.get("notified") if isinstance(payload, Mapping) else {}
    return {"notified": dict(notified) if isinstance(notified, Mapping) else {}}


def save_state(state: Mapping[str, Any], path: Path = STATE_JSON) -> None:
    write_json(
        path,
        {
            "updated_at_utc": now_utc(),
            "notified": dict(sorted((state.get("notified") or {}).items())),
        },
    )


def load_started_chat_ids(path: Path = CHAT_IDS_JSON) -> list[str]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return []
    return unique_chat_ids(payload.get("chat_ids") or [])


def broadcast_chat_ids(*, primary_chat_id: str = "") -> list[str]:
    explicit = csv_env("POLYMETEO_WEATHER_BRAIN_PREFLIP_EXTRA_CHAT_IDS")
    started = load_started_chat_ids()
    merged = unique_chat_ids([*explicit, *started])
    return [chat_id for chat_id in merged if chat_id != str(primary_chat_id or "").strip()]


def alert_signature(row: Mapping[str, Any]) -> str:
    return str(row.get("alert_signature") or "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("primary_bucket") or ""),
            str(row.get("candidate_next_bucket") or ""),
            str(row.get("alert_status") or ""),
        ]
    ))


def should_alert(row: Mapping[str, Any]) -> bool:
    if str(row.get("alert_status") or "") not in ALERT_STATUSES:
        return False
    if str(row.get("entry_timing_state") or "") != "entry_window":
        return False
    if str(row.get("strategy_core_gate") or "") != "strategy_core_ready":
        return False
    if row.get("telegram_alert_candidate") is False:
        return False
    if row.get("orders_sent") not in (None, 0):
        return False
    if row.get("live_flags_changed") is True or row.get("risk_limits_changed") is True:
        return False
    return True


def sort_key(row: Mapping[str, Any]) -> tuple[int, int, str]:
    rank = {"pre_flip_strong": 0, "pre_flip_watch": 1, "bucket_hold_strong": 2, "bucket_hold_watch": 3}.get(str(row.get("alert_status") or ""), 9)
    return (rank, -int(row.get("alert_score") or 0), str(row.get("icao") or ""))


def signal_label(status: str) -> str:
    return {
        "pre_flip_strong": "сильный",
        "pre_flip_watch": "наблюдение",
        "bucket_hold_strong": "бакет закрепляется",
        "bucket_hold_watch": "бакет под наблюдением",
    }.get(status, status or "наблюдение")


def path_label(path: Any) -> str:
    return {
        "accelerating": "быстрый прогрев",
        "building": "прогрев набирает ход",
        "preheat": "ранний прогрев",
        "peak_locked": "день уже на максимуме",
        "fragile": "хрупкий прогрев",
    }.get(str(path or ""), str(path or "неясно"))


def weather_label(value: Any) -> str:
    return {
        "supports_early_heating_path": "погода помогает прогреву",
        "weather_context_watch": "погода позволяет наблюдать",
        "fragile_heating_path_weather_risk": "погода спорная",
        "weather_warns_against_bucket_chase": "погода тормозит рост",
        "late_weather_context_only": "день уже в поздней фазе",
    }.get(str(value or ""), str(value or "неясно"))


def market_label(value: Any) -> str:
    return {
        "market_already_prices_candidate_high": "рынок уже высоко держит этот диапазон",
        "market_leaning_to_candidate": "рынок склоняется к этому диапазону",
        "market_watching_candidate": "рынок присматривается к этому диапазону",
        "market_not_pricing_candidate_yet": "рынок пока почти не верит в этот диапазон",
        "candidate_not_quoted": "для диапазона нет котировки",
        "candidate_quote_missing_price": "котировка есть, но цена не прочиталась",
        "no_candidate_bucket": "нет соседнего диапазона для сравнения",
    }.get(str(value or ""), "рынок неясен")


def strategy_label(value: Any) -> str:
    return {
        "printed_bucket_market_lag_v2": "будет переворот",
        "printed_bucket_market_lag": "будет переворот",
        "confirmed_bucket_lag": "будет переворот",
        "bucket_flip_printed_YES": "будет переворот",
        "neighbor_bucket_flip": "будет переворот",
        "yes_ladder_hot": "будет переворот",
        "pre_peak_stall_upper_NO": "этот бакет останется",
        "bucket_flip_upper_NO": "этот бакет останется",
        "bucket_flip_upper_NO_compression": "этот бакет останется",
    }.get(str(value or ""), str(value or "сценарий стратегии"))


def strategy_gate_label(value: Any) -> str:
    return {
        "weather_brain_primary_aligned": "стратегия смотрит в основной диапазон модели",
        "weather_brain_runner_supported": "стратегия смотрит в соседний диапазон модели",
        "profile_supports_upper_no_caution": "профиль города поддерживает осторожность к верхнему диапазону",
        "weather_brain_bucket_hold_supported": "стратегия смотрит в закрепляющийся диапазон модели",
        "strategy_entry_window_watch": "раннее окно входа открыто, но это ещё operator watch",
    }.get(str(value or ""), "стратегия согласована с моделью")


def translate_reason(reason: Any) -> str:
    text = str(reason or "")
    if text.startswith("next_runner:"):
        return f"соседний диапазон {text.split(':', 1)[1]} уже виден модели"
    if text.startswith("primary_bucket:"):
        return f"основной диапазон {text.split(':', 1)[1]} уже поддержан температурой"
    if text == "brain_bucket_hold_market_catchup":
        return "модель видит закрепление бакета"
    if text.startswith("bucket_hold_phase:"):
        return path_label(text.split(":", 1)[1])
    if text == "temperature_trace_supports_primary":
        return "температурный след поддерживает этот бакет"
    if text.startswith("primary_probability"):
        return "вероятность исполнения достаточная"
    if text.startswith("runner_gap"):
        return "соседние бакеты заметно слабее"
    if text.startswith("weather_context:"):
        return weather_label(text.split(":", 1)[1])
    if text.startswith("heating_path:"):
        return path_label(text.split(":", 1)[1])
    if text.startswith("distance_to_next:") or text.startswith("distance_watch:"):
        return f"до соседнего диапазона близко: {text.split(':', 1)[1]}"
    if text.startswith("warm60_covers_required:"):
        return "часовой прогрев достаточный"
    if text.startswith("warm30_covers_required:"):
        return "получасовой прогрев достаточный"
    if text.startswith("weather:"):
        return weather_label(text.split(":", 1)[1])
    if text == "weather_fragile_watch":
        return "погода спорная, но сигнал ещё жив"
    if text == "no_hard_weather_brake":
        return "нет жёсткого погодного тормоза"
    if text == "brain_uncertain_keeps_watch":
        return "модель не уверена, но оставляет наблюдение"
    if text.startswith("brain_claim:"):
        return "модель поддерживает этот сценарий"
    if text.startswith("similarity_memory:"):
        return f"есть похожие прошлые случаи: {text.split(':', 1)[1]}"
    return text


def translate_blocker(blocker: Any) -> str:
    text = str(blocker or "")
    if text == "warm_rate_below_required_or_missing":
        return "нагрев может не дотянуть до границы"
    if text == "distance_to_next_too_wide":
        return "до соседнего диапазона ещё далеко"
    if text.startswith("active_brain_repair:"):
        return "по городу активен ремонт модели"
    if text == "bucket_hold_after_fact_market_already_moved":
        return "рынок уже сделал ход"
    if text.startswith("bucket_hold_too_early_before_peak:"):
        return "до пика ещё рано закреплять бакет"
    if text.startswith("weather_not_supportive:"):
        return "погода не подтверждает рост"
    if text.startswith("heating_path_not_active:"):
        return "прогрев сейчас не активный"
    if text == "precip_brake":
        return "осадки тормозят прогрев"
    if text in {"humid_weather_brake", "humid_cloud_brake"}:
        return "влажность/облачность тормозит прогрев"
    if text in {"city_profile_upper_chase_brake", "water_cloud_brake"}:
        return "профиль города просит осторожность"
    if text.startswith("brain_context:"):
        return "контекст модели спорный"
    if text == "primary_not_trace_supported":
        return "температура не подтверждает основной бакет"
    if text.startswith("runner_too_close:"):
        return "соседний бакет слишком близко"
    return text


def translate_signal_state_reason(reason: Any) -> str:
    text = str(reason or "")
    if text == "model_strategy_core_agree":
        return "модель, стратегия и ядро согласны"
    if text == "market_already_moved":
        return "рынок уже сделал ход"
    if text == "strategy_core_not_ready":
        return "стратегия и ядро не подтвердили сигнал"
    if text == "no_strategy_bucket_alignment":
        return "стратегия не смотрит в этот бакет"
    if text == "core_market_not_confirming_strategy":
        return "ядро и рынок не подтверждают сценарий"
    if text == "core_probability_too_low":
        return "вероятность исполнения ниже порога"
    if text == "market_price_already_high":
        return "рынок уже высоко держит бакет"
    if text == "market_recent_lift_watch":
        return "рынок уже быстро поднялся"
    if text.startswith("bucket_hold_too_early_before_peak:"):
        return "до пика ещё рано закреплять бакет"
    if text.startswith("score_watch:"):
        return f"сила сигнала только {text.split(':', 1)[1]}/100"
    if text.startswith("alert_status:"):
        return "это уже не рабочий статус сигнала"
    return translate_blocker(text)


def signal_state_line(row: Mapping[str, Any]) -> str:
    state = row.get("signal_state") if isinstance(row.get("signal_state"), Mapping) else {}
    status = str(state.get("status") or "")
    reasons = compact_join(state.get("reasons"), translate_signal_state_reason, limit=2)
    labels = {
        "active": "🟢 активен",
        "weakened": "🟡 ослаб",
        "cancelled": "🔴 отменён",
    }
    label = labels.get(status, "⚪ неясно")
    return f"{label} — {reasons}" if reasons else label


def translate_cancel(item: Any) -> str:
    text = str(item or "")
    if text == "temperature stalls for 30m":
        return "температура стоит около 30 минут"
    if text == "runner bucket stops being next_threshold":
        return "соседний диапазон пропадает из наблюдения"
    if text == "distance to next bucket stays wide":
        return "граница остаётся далеко"
    if text == "warm rate stays below required threshold":
        return "скорость прогрева ниже нужной"
    if text.startswith("weather brake persists:"):
        return "погодный тормоз сохраняется"
    return text


def signal_reason_items(row: Mapping[str, Any]) -> list[str]:
    raw_reasons = row.get("support_reasons") if isinstance(row.get("support_reasons"), list) else []
    strategy_reasons = row.get("strategy_core_reasons") if isinstance(row.get("strategy_core_reasons"), list) else []
    out: list[str] = []

    def add(text: str) -> None:
        if text and text not in out:
            out.append(text)

    def value_after(prefix: str, items: Sequence[Any]) -> str:
        for item in items:
            text = str(item)
            if text.startswith(prefix):
                return text.split(":", 1)[1]
        return ""

    if any(str(item).startswith("next_runner:") for item in raw_reasons):
        runner = value_after("next_runner:", raw_reasons)
        add(f"модель видит соседний бакет {runner}" if runner else "модель видит соседний бакет")
    if "brain_bucket_hold_market_catchup" in {str(item) for item in raw_reasons}:
        add("модель считает: этот бакет закрепляется сейчас")
    if "temperature_trace_supports_primary" in {str(item) for item in raw_reasons}:
        primary = row.get("primary_bucket")
        add(f"температура подтверждает бакет {primary}" if primary is not None else "температура подтверждает этот бакет")
    if any(str(item).startswith("heating_path:accelerating") for item in raw_reasons):
        add("быстрый прогрев")
    elif any(str(item).startswith("heating_path:building") for item in raw_reasons):
        add("прогрев набирает ход")
    if any(
        str(item).startswith(("core_probability:", "core_edge:", "market_and_core_watch:"))
        for item in strategy_reasons
    ):
        core_prob = value_after("core_probability:", strategy_reasons)
        add(f"вероятность исполнения достаточная: {float(core_prob):.1%}" if core_prob else "вероятность исполнения достаточная")
    if any(str(item).startswith(("primary_probability:", "primary_probability_watch:")) for item in raw_reasons):
        primary_prob = value_after("primary_probability:", raw_reasons) or value_after("primary_probability_watch:", raw_reasons)
        add(f"модель даёт бакету {float(primary_prob):.1%}" if primary_prob else "вероятность исполнения достаточная")
    if any(str(item).startswith(("runner_gap:", "runner_gap_watch:")) for item in raw_reasons):
        gap = value_after("runner_gap:", raw_reasons) or value_after("runner_gap_watch:", raw_reasons)
        add(f"соседние бакеты слабее: разрыв {float(gap):.1%}" if gap else "соседние бакеты слабее")
    if any(str(item).startswith("strategy_gate:") for item in strategy_reasons):
        add("стратегия подтверждает сценарий")
    if any(str(item).startswith(("distance_to_next:", "distance_watch:")) for item in raw_reasons):
        add("граница близко")
    if "no_hard_weather_brake" in {str(item) for item in raw_reasons}:
        add("погода не мешает")
    if not out:
        for item in raw_reasons:
            add(translate_reason(item))
            if len(out) >= 4:
                break
    return out[:5]


def signal_cancel_items(row: Mapping[str, Any]) -> list[str]:
    out: list[str] = []

    def add(text: str) -> None:
        if text and text not in out:
            out.append(text)

    raw_cancel = row.get("what_would_cancel") if isinstance(row.get("what_would_cancel"), list) else []
    for item in raw_cancel:
        translated = translate_cancel(item)
        if translated == "температура стоит около 30 минут":
            translated = "температура стоит 30 минут"
        if translated == "соседний диапазон пропадает из наблюдения":
            translated = "соседний бакет пропал"
        add(translated)
    if str(row.get("alert_status") or "").startswith("bucket_hold"):
        add("модель перестала держать этот бакет")
        add("соседний бакет стал сильнее")
    if str(row.get("strategy_core_gate") or "") == "strategy_core_ready":
        add("вероятность исполнения упала ниже порога")
    if not out:
        add("сценарий больше не подтверждается")
    return out[:3]


def compact_join(items: Any, translator, *, limit: int = 3) -> str:
    if not isinstance(items, list):
        return ""
    translated = [translator(item) for item in items]
    translated = [item for item in translated if item]
    return "; ".join(translated[:limit])


def selected_alerts(cards: Sequence[Mapping[str, Any]], *, state: Mapping[str, Any], max_alerts: int) -> list[dict[str, Any]]:
    if max_alerts <= 0:
        return []
    notified = state.get("notified") if isinstance(state.get("notified"), Mapping) else {}
    candidates = [dict(row) for row in cards if should_alert(row)]
    candidates.sort(key=sort_key)
    selected: list[dict[str, Any]] = []
    for card in candidates:
        signature = alert_signature(card)
        if signature in notified:
            continue
        card["alert_signature"] = signature
        selected.append(card)
        if len(selected) >= max_alerts:
            break
    return selected


def format_message(row: Mapping[str, Any]) -> str:
    status = str(row.get("alert_status") or "pre_flip_watch")
    city = str(row.get("city") or row.get("icao") or "?")
    icao = str(row.get("icao") or "").upper()
    score = int(row.get("alert_score") or 0)
    primary = row.get("primary_bucket")
    candidate = row.get("candidate_next_bucket")
    distance = safe_float(row.get("distance_to_next_bucket"))
    warm60 = safe_float(row.get("warm_rate_60m_c_h"))
    weather = str(row.get("weather_trust_verdict") or "unknown")
    current_state = signal_state_line(row)
    support = "; ".join(signal_reason_items(row))
    cancel = "; ".join(signal_cancel_items(row))
    blockers = compact_join(row.get("blockers"), translate_blocker, limit=2)
    market = row.get("market_comparison") if isinstance(row.get("market_comparison"), Mapping) else {}
    market_yes = safe_float(market.get("candidate_market_yes_price"))
    market_no = safe_float(market.get("candidate_market_no_price"))
    core_prob = safe_float(market.get("candidate_core_probability"))
    market_status = str(market.get("market_compare_status") or "market_unknown")
    event_url = str(market.get("market_event_url") or "").strip()
    strategy = row.get("strategy_alignment") if isinstance(row.get("strategy_alignment"), Mapping) else {}
    strategy_name = str(strategy.get("strategy") or "").strip()
    strategy_gate = str(strategy.get("weather_brain_gate") or "").strip()
    strategy_core_gate = str(row.get("strategy_core_gate") or "").strip()
    display_strategy_gate = strategy_core_gate if strategy_core_gate == "strategy_entry_window_watch" else strategy_gate
    timing_state = str(row.get("entry_timing_state") or "")
    is_hold = status.startswith("bucket_hold")
    strategy_text = "этот бакет закрепляется" if is_hold else strategy_label(strategy_name)
    yes_text = "нет quote" if market_yes is None else f"{market_yes:.3f}"
    no_text = "нет quote" if market_no is None else f"{market_no:.3f}"
    core_text = "n/a" if core_prob is None else f"{core_prob:.1%}"
    if is_hold and candidate == primary:
        model_bucket_line = f"Бакет дня: <b>{escape(str(primary))}</b> держится"
    else:
        model_bucket_line = f"Сейчас: <b>{escape(str(primary))}</b> → {'закрепляется' if is_hold else 'рядом'}: <b>{escape(str(candidate))}</b>"
    lines = [
        "🧠 <b>Стратегический погодный сигнал</b>",
        f"<b>{escape(city)}</b> <code>{escape(icao)}</code> · <b>{escape(signal_label(status))}</b> ({score}/100)",
        "",
        "🌡 <b>Модель</b>",
        model_bucket_line,
        f"День: <b>{escape(path_label(row.get('heating_path')))}</b>",
        f"До след. границы: <b>{escape('n/a' if distance is None else f'{distance:.2f}')}</b> · нагрев за час: <b>{escape('n/a' if warm60 is None else f'{warm60:.2f}')}</b>",
        f"Погода: <b>{escape(weather_label(weather))}</b>",
        f"📍 Сейчас: <b>{escape(current_state)}</b>",
    ]
    if timing_state == "late_hold":
        lines.append("⏱ <b>Тайминг:</b> позднее удержание бакета, не свежий вход")
    lines.extend([
        "",
        "📊 <b>Рынок</b>",
        f"Диапазон {escape(str(candidate))}: Да <b>{escape(yes_text)}</b> / Нет <b>{escape(no_text)}</b>",
        f"Вероятность исполнения: <b>{escape(core_text)}</b>",
        f"Вывод: <b>{escape(market_label(market_status))}</b>",
    ])
    if strategy_name or display_strategy_gate:
        lines.extend(
            [
        "",
        "🎯 <b>Сценарий</b>",
        f"<b>{escape(strategy_text)}</b>",
                f"Связка: <b>{escape(strategy_gate_label(display_strategy_gate))}</b>",
            ]
        )
    if support:
        lines.append("")
        lines.append(f"✅ <b>Почему:</b> {escape(support)}")
    if blockers:
        lines.append(f"⚠️ <b>Мешает:</b> {escape(blockers)}")
    if cancel:
        lines.append(f"👀 <b>Модель следит:</b> {escape(cancel)}")
    if event_url:
        lines.append(f"Рынок: {escape(event_url)}")
    lines.append("Только наблюдение: без ордеров, live и лимитов.")
    return "\n".join(lines)


def send_notification(message: str, telegram_notifier: Optional[TelegramNotifier] = None) -> Dict[str, Any]:
    if telegram_notifier is not None:
        payload = telegram_notifier(message)
        ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
        return {"status": "sent" if ok else "failed", "ok": ok, "payload": dict(payload)}
    extra_results = []
    try:
        from project_config import (  # noqa: WPS433
            TELEGRAM_BOT_TOKEN,
            TELEGRAM_CHAT_ID,
            TRADING_TELEGRAM_BOT_TOKEN,
            TRADING_TELEGRAM_CHAT_ID,
        )
        from project_runtime import send_telegram, send_trading_telegram  # noqa: WPS433

        if TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID:
            payload = send_trading_telegram(message, source="WeatherBrainPreFlipTG")
            primary_chat_id = str(TRADING_TELEGRAM_CHAT_ID)
            primary_route = "trading"
        elif TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            payload = send_telegram(message, source="WeatherBrainPreFlipTG")
            primary_chat_id = str(TELEGRAM_CHAT_ID)
            primary_route = "default"
        else:
            return {"status": "skipped_missing_telegram_credentials", "ok": False}
        extra_results = []
        fanout_chat_ids = broadcast_chat_ids(primary_chat_id=primary_chat_id)
        can_fanout_default = bool(TELEGRAM_BOT_TOKEN)
        for chat_id in fanout_chat_ids:
            if not can_fanout_default:
                extra_results.append(
                    {
                        "chat_id_masked": mask_chat_id(chat_id),
                        "ok": False,
                        "status": "skipped_missing_default_bot_token",
                    }
                )
                continue
            extra_payload = send_telegram(message, chat_id=chat_id, source="WeatherBrainPreFlipTGExtra")
            extra_results.append(
                {
                    "chat_id_masked": mask_chat_id(chat_id),
                    "ok": bool(isinstance(extra_payload, Mapping) and extra_payload.get("ok")),
                    "status": "sent" if isinstance(extra_payload, Mapping) and extra_payload.get("ok") else "failed",
                }
            )
    except Exception as exc:  # pragma: no cover - alert loop must not break.
        return {"status": "error", "ok": False, "error_type": type(exc).__name__, "error": str(exc)}
    ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
    extra_ok = all(item.get("ok") for item in extra_results) if extra_results else True
    return {
        "status": "sent" if ok and extra_ok else "partial_or_failed",
        "ok": ok and extra_ok,
        "primary_ok": ok,
        "primary_route": primary_route,
        "extra_results": extra_results,
        "fanout_targets": len(extra_results),
    }


def mask_chat_id(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if len(raw) <= 6:
        return raw[:1] + "…" + raw[-1:]
    return raw[:4] + "…" + raw[-4:]


def telegram_credential_status(*, telegram_notifier: Optional[TelegramNotifier] = None) -> Dict[str, Any]:
    if telegram_notifier is not None:
        return {
            "mode": "injected_notifier",
            "ready": True,
            "preferred_route": "injected_notifier",
            "missing": [],
            "extra_chat_ids": [],
            "started_chat_ids": [mask_chat_id(chat_id) for chat_id in load_started_chat_ids()],
        }
    try:
        from project_config import (  # noqa: WPS433
            TELEGRAM_BOT_TOKEN,
            TELEGRAM_CHAT_ID,
            TRADING_TELEGRAM_BOT_TOKEN,
            TRADING_TELEGRAM_CHAT_ID,
        )
    except Exception as exc:  # pragma: no cover - defensive runtime diagnostics.
        return {
            "mode": "project_config",
            "ready": False,
            "preferred_route": None,
            "missing": ["project_config_import"],
            "error_type": type(exc).__name__,
        }
    trading_ready = bool(TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID)
    default_ready = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
    missing: list[str] = []
    if not trading_ready:
        if not TRADING_TELEGRAM_BOT_TOKEN:
            missing.append("TRADING_TELEGRAM_BOT_TOKEN")
        if not TRADING_TELEGRAM_CHAT_ID:
            missing.append("TRADING_TELEGRAM_CHAT_ID")
    if not default_ready:
        if not TELEGRAM_BOT_TOKEN:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not TELEGRAM_CHAT_ID:
            missing.append("TELEGRAM_CHAT_ID")
    return {
        "mode": "project_config",
        "ready": trading_ready or default_ready,
        "preferred_route": "trading" if trading_ready else ("default" if default_ready else None),
        "trading_route_ready": trading_ready,
        "default_route_ready": default_ready,
        "missing": missing if not (trading_ready or default_ready) else [],
        "extra_chat_ids": [mask_chat_id(chat_id) for chat_id in csv_env("POLYMETEO_WEATHER_BRAIN_PREFLIP_EXTRA_CHAT_IDS")],
        "started_chat_ids": [mask_chat_id(chat_id) for chat_id in load_started_chat_ids()],
    }


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: Optional[str] = None,
    alerts_enabled: Optional[bool] = None,
    max_alerts: int = DEFAULT_MAX_ALERTS_PER_RUN,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    source = read_json(input_json, {})
    state = load_state(state_json)
    cards = rows(source)
    alert_gate_enabled = True if telegram_notifier is not None else project_alerts_enabled()
    outbound_enabled = True if telegram_notifier is not None else telegram_outbound_enabled()
    enabled = (
        alert_gate_enabled
        and outbound_enabled
        and bool_env("POLYMETEO_WEATHER_BRAIN_PREFLIP_TG_ALERTS_ENABLED", False)
        if alerts_enabled is None
        else alerts_enabled
    )
    max_per_run = int_env("POLYMETEO_WEATHER_BRAIN_PREFLIP_MAX_ALERTS_PER_RUN", max_alerts)
    selected = selected_alerts(cards, state=state, max_alerts=max_per_run if enabled else 0)
    credential_status = telegram_credential_status(telegram_notifier=telegram_notifier)
    notified = dict(state.get("notified") or {})
    sent_rows: list[dict[str, Any]] = []
    sent = 0
    failed = 0
    for card in selected:
        message = format_message(card)
        notification = send_notification(message, telegram_notifier=telegram_notifier) if enabled else {"status": "disabled", "ok": False}
        row = dict(card)
        row["telegram_notification"] = notification
        row["telegram_message_preview"] = message[:800]
        sent_rows.append(row)
        if notification.get("ok"):
            sent += 1
        elif notification.get("status") not in {"disabled"}:
            failed += 1
        if notification.get("ok") or telegram_notifier is not None:
            notified[str(card.get("alert_signature") or alert_signature(card))] = generated
    if selected:
        save_state({"notified": notified}, state_json)
    by_status = Counter(str(row.get("alert_status") or "") for row in cards)
    summary = {
        "cards_seen": len(cards),
        "by_alert_status": dict(by_status),
        "alert_candidates": sum(1 for row in cards if should_alert(row)),
        "alerts_enabled": enabled,
        "project_alerts_gate_enabled": alert_gate_enabled,
        "telegram_outbound_enabled": outbound_enabled,
        "max_alerts_per_run": max_per_run,
        "alerts_selected": len(selected),
        "alerts_sent": sent,
        "alerts_failed": failed,
        "notified_signatures": len(notified),
        "telegram_ready": bool(credential_status.get("ready")),
        "telegram_route": credential_status.get("preferred_route"),
        "telegram_missing_credentials": credential_status.get("missing") or [],
        "telegram_extra_chat_ids": credential_status.get("extra_chat_ids") or [],
        "telegram_started_chat_ids": credential_status.get("started_chat_ids") or [],
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_pre_flip_telegram_watcher",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summary,
        "telegram_credential_status": credential_status,
        "rows": sent_rows,
        "source_paths": {
            "input_json": str(input_json),
            "state_json": str(state_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Pre-Flip Telegram Watcher",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only Telegram watcher**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Cards seen: **{summary.get('cards_seen')}**",
        f"- Candidates: **{summary.get('alert_candidates')}**",
        f"- Selected/sent/failed: **{summary.get('alerts_selected')} / {summary.get('alerts_sent')} / {summary.get('alerts_failed')}**",
        f"- Alerts enabled: **{summary.get('alerts_enabled')}**",
        "",
        "| Notify | Status | ICAO | Primary | Next | Score |",
        "|---|---|---:|---:|---:|---:|",
    ]
    rows_out = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows_out:
        lines.append("| - | - | - | - | - | - |")
    for row in rows_out:
        note = row.get("telegram_notification") if isinstance(row.get("telegram_notification"), Mapping) else {}
        lines.append(
            f"| {note.get('status')} | {row.get('alert_status')} | `{row.get('icao')}` | "
            f"{row.get('primary_bucket')} | {row.get('candidate_next_bucket')} | {row.get('alert_score')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(payload: Mapping[str, Any], *, output_json: Path = OUTPUT_JSON, output_md: Path = OUTPUT_MD) -> None:
    write_json(output_json, payload)
    output_md.write_text(render_markdown(payload), encoding="utf-8")


def run_weather_brain_pre_flip_telegram_watcher(
    *,
    input_json: Path = INPUT_JSON,
    state_json: Path = STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    payload = build_payload(input_json=input_json, state_json=state_json, telegram_notifier=telegram_notifier)
    persist_payload(payload, output_json=output_json, output_md=output_md)
    return payload


def main() -> int:
    payload = run_weather_brain_pre_flip_telegram_watcher()
    summary = payload.get("summary") or {}
    print(
        "weather_brain_pre_flip_telegram_watcher "
        f"selected={summary.get('alerts_selected')} "
        f"sent={summary.get('alerts_sent')} "
        f"failed={summary.get('alerts_failed')} "
        f"enabled={summary.get('alerts_enabled')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
