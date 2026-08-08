#!/usr/bin/env python3
"""Low-noise Telegram operator digest for Polymeteo paper/shadow evidence.

This process has presentation authority only.  It cannot place orders, change
risk, or alter any model decision.  Existing evidence files are read-only and
all delivery state is kept in a dedicated append-only operator directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path.cwd()))
OUT = ROOT / "outputs"
STATE = OUT / "paper_operator_digest" / "state.json"
JOURNAL = OUT / "paper_operator_digest" / "delivery_journal.jsonl"
ENV_FILE = Path(os.environ.get("POLYMETEO_EXECUTOR_ENV", "/opt/polymeteo_executor/.env"))
MAX_MESSAGE = 3900


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def stable_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + f".incoming.{os.getpid()}")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    os.replace(incoming, path)


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode()
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def load_credentials() -> tuple[str, str]:
    values: dict[str, str] = {}
    if ENV_FILE.exists():
        for raw in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or values.get("TELEGRAM_BOT_TOKEN") or values.get("POLYMETEO_TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID") or values.get("TELEGRAM_CHAT_ID") or values.get("POLYMETEO_TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise RuntimeError("configured project Telegram credentials are unavailable")
    return token, chat


def notifications_enabled() -> bool:
    return os.environ.get("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED", "false").lower() == "true"


def send_telegram(text: str) -> dict[str, Any]:
    if not notifications_enabled():
        raise RuntimeError("operator notifications are disabled")
    token, chat = load_credentials()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode(),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if not payload.get("ok"):
        raise RuntimeError("Telegram rejected the operator digest")
    return payload


def case_id(case: dict[str, Any]) -> str:
    return "|".join(str(case.get(k) or "") for k in ("station", "market_date", "selected_at_utc", "capture_generation_id"))


def v12_cases() -> list[dict[str, Any]]:
    payload = read_json(OUT / "source_aligned_v12_forward_score" / "latest.json")
    forward = payload.get("forward") if isinstance(payload.get("forward"), dict) else {}
    cases = forward.get("cases") if isinstance(forward.get("cases"), list) else []
    return [row for row in cases if isinstance(row, dict)]


def compact_signal(case: dict[str, Any]) -> str:
    event = case.get("event") if isinstance(case.get("event"), dict) else {}
    selected = event.get("single_monetary_shadow_selection") if isinstance(event.get("single_monetary_shadow_selection"), dict) else {}
    diag = case.get("selected_decision_diagnostics") if isinstance(case.get("selected_decision_diagnostics"), dict) else {}
    side = selected.get("side") or "?"
    bucket = selected.get("bucket_label") or "?"
    ask = diag.get("average_executable_ask")
    probability = selected.get("weather_probability")
    ask_text = "?" if not isinstance(ask, (int, float)) else f"{100*ask:.1f}¢"
    p_text = "?" if not isinstance(probability, (int, float)) else f"{100*probability:.1f}%"
    phase = diag.get("timing_phase") or "UNKNOWN"
    return f"• {case.get('station')} {case.get('market_date')}: {side} {bucket}, ask {ask_text}, погода {p_text}, {phase}"


def active_positions() -> dict[str, dict[str, Any]]:
    payload = read_json(OUT / "airport_degree_transition_shadow_v1" / "state.json")
    rows = payload.get("active_positions")
    return rows if isinstance(rows, dict) else {}


def closed_positions() -> dict[str, dict[str, Any]]:
    payload = read_json(OUT / "airport_degree_transition_shadow_v1" / "state.json")
    rows = payload.get("closed_positions")
    return rows if isinstance(rows, dict) else {}


def official_finals() -> dict[str, dict[str, Any]]:
    payload = read_json(OUT / "official_weather_closeouts" / "latest.json")
    rows = payload.get("passports")
    if not isinstance(rows, dict):
        return {}
    return {str(k): v for k, v in rows.items() if isinstance(v, dict) and v.get("status") == "PROVEN" and v.get("source_finalized") is True}


def health_snapshot() -> dict[str, Any]:
    paper = read_json(OUT / "PAPER_EVIDENCE_HEALTH.json")
    topology = read_json(OUT / "runtime_topology_audit" / "latest.json")
    identity = read_json(OUT / "runtime_code_identity" / "latest.json")
    checks = paper.get("checks") if isinstance(paper.get("checks"), list) else []
    broken = [str(row.get("name") or row.get("check") or "unknown") for row in checks if isinstance(row, dict) and row.get("status") == "BROKEN"]
    return {
        "paper": paper.get("overall_status") or "NO_EVIDENCE",
        "topology": topology.get("status") or "NO_EVIDENCE",
        "identity": identity.get("status") or "NO_EVIDENCE",
        "broken_checks": sorted(broken),
    }


def accounting_snapshot() -> dict[str, Any]:
    payload = read_json(OUT / "project_paper_accounting" / "master.json")
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    airport = (summary.get("by_lane") or {}).get("airport_degree_transition", {}) if isinstance(summary.get("by_lane"), dict) else {}
    return {
        "positions": airport.get("positions", 0),
        "closed": airport.get("closed", 0),
        "open": airport.get("open_or_unscored", 0),
        "wins": airport.get("wins", 0),
        "losses": airport.get("losses", 0),
        "pnl": airport.get("pnl_after_costs_usd", 0),
    }


def baseline() -> dict[str, Any]:
    cases = v12_cases()
    active = active_positions()
    closed = closed_positions()
    finals = official_finals()
    health = health_snapshot()
    return {
        "schema_version": "paper_operator_digest_state_v1",
        "updated_at_utc": now_utc(),
        "seen_v12_cases": sorted(case_id(row) for row in cases),
        "active_position_hash": stable_hash(active),
        "active_position_keys": sorted(active),
        "closed_position_keys": sorted(closed),
        "official_final_keys": sorted(finals),
        "health_hash": stable_hash(health),
        "last_daily_date": datetime.now().astimezone().date().isoformat(),
        "test_sent": False,
    }


V12_FOOTER = (
    "v12: сначала погода и четыре синхронных стакана current YES/current NO/+1/+2; "
    "бумажная позиция только при PROVEN receipt. Замена — bid старой против ask новой, "
    "глубина, spread, fee. Наблюдение не является сделкой."
)


def build_changes(state: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    lines: list[str] = []
    new_state = dict(state)
    cases = v12_cases()
    seen = set(state.get("seen_v12_cases") or [])
    fresh = [row for row in cases if case_id(row) not in seen]
    if fresh:
        lines.append("🧪 СВЕЖИЙ PAPER/SHADOW — НЕ СДЕЛКА")
        lines.extend(compact_signal(row) for row in fresh[-3:])
        if len(fresh) > 3:
            lines.append(f"• ещё {len(fresh)-3} наблюдений сохранено в журнале")
        lines.append(V12_FOOTER)
    new_state["seen_v12_cases"] = sorted(case_id(row) for row in cases)

    active, closed = active_positions(), closed_positions()
    old_active = set(state.get("active_position_keys") or [])
    old_closed = set(state.get("closed_position_keys") or [])
    if stable_hash(active) != state.get("active_position_hash"):
        opened = sorted(set(active) - old_active)
        removed = sorted(old_active - set(active))
        lines.append("📄 Изменение бумажных позиций")
        if opened: lines.append("• открыты: " + ", ".join(opened[:8]))
        if removed: lines.append("• больше не активны: " + ", ".join(removed[:8]))
        if not opened and not removed: lines.append("• обновились bid/выход/замена; реальные ордера не отправлялись")
    newly_closed = sorted(set(closed) - old_closed)
    if newly_closed:
        lines.append("✅ Закрыты бумажные позиции: " + ", ".join(newly_closed[:8]))
    new_state.update(active_position_hash=stable_hash(active), active_position_keys=sorted(active), closed_position_keys=sorted(closed))

    finals = official_finals()
    new_finals = sorted(set(finals) - set(state.get("official_final_keys") or []))
    if new_finals:
        lines.append("🌡 Официальные исходы")
        for key in new_finals[-8:]:
            value = finals[key].get("official_daily_max_market_unit")
            lines.append(f"• {key}: {value}°{finals[key].get('market_temperature_unit') or 'C'} · PROVEN")
    new_state["official_final_keys"] = sorted(finals)

    health = health_snapshot()
    if stable_hash(health) != state.get("health_hash") and ("BROKEN" in health.values() or health["broken_checks"]):
        lines.append(f"🚨 Контур: paper={health['paper']}, topology={health['topology']}, identity={health['identity']}")
        if health["broken_checks"]: lines.append("• сбои: " + ", ".join(health["broken_checks"][:8]))
    new_state["health_hash"] = stable_hash(health)

    today = datetime.now().astimezone().date().isoformat()
    if state.get("last_daily_date") != today:
        a = accounting_snapshot()
        lines.append(f"📊 Дневной paper health: {a['closed']} закрыто, {a['open']} открыто, W/L {a['wins']}/{a['losses']}, PnL ${a['pnl']:.2f}; доказанная прибыль: НЕТ")
        new_state["last_daily_date"] = today
    new_state["updated_at_utc"] = now_utc()
    return lines, new_state


def deliver(text: str, kind: str, sender: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    response = sender(text[:MAX_MESSAGE])
    result = response.get("result") if isinstance(response.get("result"), dict) else {}
    append_jsonl(JOURNAL, {"recorded_at_utc": now_utc(), "kind": kind, "message_sha256": stable_hash(text), "telegram_ok": response.get("ok") is True, "message_id": result.get("message_id"), "paper_only": True, "orders_sent": False, "risk_changed": False, "live_changed": False})
    return response


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--initialize", action="store_true")
    group.add_argument("--test", action="store_true")
    group.add_argument("--send", action="store_true")
    args = parser.parse_args()
    if args.initialize:
        state = baseline()
        atomic_json(STATE, state)
        print(json.dumps({"status": "initialized", "real_send": False}, sort_keys=True))
        return 0
    if not notifications_enabled():
        raise RuntimeError("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED is not true")
    state = read_json(STATE)
    if not state:
        raise RuntimeError("operator digest must be initialized before delivery")
    if args.test:
        if state.get("test_sent") is True:
            print(json.dumps({"status": "test_already_sent", "sent": 0}, sort_keys=True))
            return 0
        text = "✅ Polymeteo: операторские Telegram-уведомления включены. Только paper/shadow, сервисы, источники, официальные исходы и PnL. Каждый сигнал помечается «НЕ СДЕЛКА». Live, orders и risk выключены."
        deliver(text, "activation_test", send_telegram)
        state["test_sent"] = True
        state["updated_at_utc"] = now_utc()
        atomic_json(STATE, state)
        print(json.dumps({"status": "test_sent", "sent": 1}, sort_keys=True))
        return 0
    lines, new_state = build_changes(state)
    if not lines:
        atomic_json(STATE, new_state)
        print(json.dumps({"status": "no_change", "sent": 0}, sort_keys=True))
        return 0
    text = "Polymeteo operator\n\n" + "\n".join(lines)
    deliver(text, "operator_digest", send_telegram)
    atomic_json(STATE, new_state)
    print(json.dumps({"status": "digest_sent", "sent": 1, "sections": len(lines)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
