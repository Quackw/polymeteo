#!/usr/bin/env python3
"""Inventory Telegram cards/alerts and their current gates.

Read-only board: it does not call Telegram, place orders, change live flags, or
change risk limits. It only summarizes existing Telegram-facing surfaces.
"""

from __future__ import annotations

import csv
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_config import TELEGRAM_LISTENER_ENABLED  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from core.project_runtime import project_alerts_enabled, telegram_outbound_enabled  # noqa: E402
from scripts import weather_brain_pre_flip_telegram_watcher as preflip_watcher  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "telegram_alert_inventory_board.json"
OUTPUT_MD = ANALYSIS_DIR / "telegram_alert_inventory_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "telegram_alert_inventory_board.csv"

FRESH_MINUTES = 30.0
STALE_MINUTES = 180.0
ACTIVE_AUTO_TELEGRAM_SURFACES = {"paper_model_signal_publisher"}


@dataclass(frozen=True)
class Surface:
    name: str
    category: str
    artifact: str | None = None
    summary_mode: str = "summary"
    candidate_key: str | None = None
    selected_key: str | None = None
    sent_key: str | None = None
    failed_key: str | None = None
    enabled_key: str | None = None
    notes: str = ""


SURFACES: tuple[Surface, ...] = (
    Surface(
        name="paper_model_signal_publisher",
        category="scheduled_signal_publisher",
        notes=(
            "The only scheduled primary-chat writer: new fully verified paper "
            "model signals, one candidate per card."
        ),
    ),
    Surface(
        name="deadman_68_local_only",
        category="local_monitor",
        notes="Server-68 dead-man incidents stay in the local journal; Telegram is disabled.",
    ),
    Surface(
        name="deadman_174_local_only",
        category="local_monitor",
        notes="Server-174 dead-man incidents stay in the local journal; Telegram is disabled.",
    ),
    Surface(
        name="unified_runtime_outbound",
        category="runtime_gate",
        notes="Global Telegram outbound/listener gate used by the main bot.",
    ),
    Surface(
        name="telegram_weather_card",
        category="card_renderer",
        notes="Canonical user-facing weather card renderer.",
    ),
    Surface(
        name="paris_tmin_night_card",
        category="card_renderer",
        notes="Paris Tmin night-card formatter, rendered on command/request.",
    ),
    Surface(
        name="weather_brain_pre_flip",
        category="weather_brain_alert",
        artifact="weather_brain_pre_flip_alert_board.json",
        candidate_key="telegram_alert_candidates",
        notes="Weather-first pre-flip/helicopter candidate board.",
    ),
    Surface(
        name="weather_brain_pre_flip_telegram",
        category="telegram_watcher",
        artifact="weather_brain_pre_flip_telegram_watcher.json",
        candidate_key="alert_candidates",
        selected_key="alerts_selected",
        sent_key="alerts_sent",
        failed_key="alerts_failed",
        enabled_key="alerts_enabled",
        notes="Deduplicated Telegram watcher for weather-brain pre-flip alerts.",
    ),
    Surface(
        name="weather_brain_strict_paper_telegram",
        category="telegram_watcher",
        artifact="weather_brain_strict_paper_telegram_watcher.json",
        candidate_key="alert_candidates",
        selected_key="alerts_selected",
        sent_key="alerts_sent",
        failed_key="alerts_failed",
        enabled_key="alerts_enabled",
        notes="Deduplicated operator-watch Telegram route for Wellington-like strict paper signals.",
    ),
    Surface(
        name="upper_no_combined_candidate",
        category="telegram_watcher",
        artifact="thermal_core_upper_no_combined_candidate_alert.json",
        candidate_key="actionable_candidates",
        selected_key="alerts_selected",
        sent_key="alerts_sent",
        failed_key="alerts_failed",
        enabled_key="alerts_enabled",
        notes="Strict combined Upper NO manual-review candidate watcher.",
    ),
    Surface(
        name="near_deal_digest",
        category="telegram_watcher",
        artifact="thermal_core_near_deal_alerts.json",
        candidate_key="alert_candidates",
        selected_key="alerts_selected",
        sent_key="alerts_sent",
        failed_key="alerts_failed",
        enabled_key="alerts_enabled",
        notes="Digest of near-deal cards; runner skips it by default.",
    ),
    Surface(
        name="live_fill_alerts",
        category="telegram_watcher",
        artifact="polymeteo_2_0_fill_alerts.json",
        candidate_key="live_orders_seen",
        selected_key="checked",
        sent_key="fills_notified",
        failed_key="errors",
        notes="Live-fill notifier report; read-only unless live credentials exist.",
    ),
    Surface(
        name="auto_bot_telegram_notify",
        category="execution_notification",
        artifact="polymeteo_2_0_auto_bot.json",
        sent_key="telegram_notifications",
        notes="Auto-bot Telegram notification summary; runner disables notify by default.",
    ),
    Surface(
        name="signal_alerter",
        category="manual_cli_alert",
        notes="Manual/CLI alerter with dry-run and global Telegram gates.",
    ),
)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_utc(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def env_present(name: str) -> bool:
    return bool(os.getenv(name, "").strip())


def env_value(name: str) -> str | None:
    value = os.getenv(name)
    return value if value not in {"", None} else None


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    normalized = str(raw).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return bool(default)


def telegram_gate_status() -> dict[str, Any]:
    default_ready = env_present("TELEGRAM_BOT_TOKEN") and env_present("TELEGRAM_CHAT_ID")
    trading_ready = env_present("TRADING_TELEGRAM_BOT_TOKEN") and env_present("TRADING_TELEGRAM_CHAT_ID")
    missing: list[str] = []
    if not trading_ready:
        for key in ("TRADING_TELEGRAM_BOT_TOKEN", "TRADING_TELEGRAM_CHAT_ID"):
            if not env_present(key):
                missing.append(key)
    if not default_ready:
        for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
            if not env_present(key):
                missing.append(key)
    return {
        "project_alerts_enabled": project_alerts_enabled(),
        "telegram_outbound_enabled": telegram_outbound_enabled(),
        "unified_tg_enabled": env_bool("POLYMETEO_UNIFIED_TG_ENABLED", False),
        "telegram_listener_enabled": bool(TELEGRAM_LISTENER_ENABLED),
        "telegram_ready": default_ready or trading_ready,
        "telegram_route": "trading" if trading_ready else ("default" if default_ready else None),
        "missing_credentials": missing if not (default_ready or trading_ready) else [],
        "env": {
            "POLYMETEO_TELEGRAM_OUTBOUND_ENABLED": env_value("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"),
            "POLYMETEO_TELEGRAM_MUTE": env_value("POLYMETEO_TELEGRAM_MUTE"),
            "POLYMETEO_ALERTS_ENABLED": env_value("POLYMETEO_ALERTS_ENABLED"),
            "POLYMETEO_ALERTS_MUTE": env_value("POLYMETEO_ALERTS_MUTE"),
            "POLYMETEO_ENABLE_TELEGRAM_LISTENER": env_value("POLYMETEO_ENABLE_TELEGRAM_LISTENER"),
            "POLYMETEO_UNIFIED_TG_ENABLED": env_value("POLYMETEO_UNIFIED_TG_ENABLED"),
        },
    }


def summary_for(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    summary = payload.get("summary")
    if isinstance(summary, Mapping):
        return summary
    current = payload.get("current_snapshot")
    if isinstance(current, Mapping):
        return current
    return {}


def artifact_age_min(path: Path, generated_at: Any, board_generated_at: str) -> float | None:
    generated_dt = parse_utc(generated_at)
    board_dt = parse_utc(board_generated_at)
    if generated_dt and board_dt:
        return round(max(0.0, (board_dt - generated_dt).total_seconds() / 60.0), 3)
    if path.exists() and board_dt:
        return round(max(0.0, (board_dt.timestamp() - path.stat().st_mtime) / 60.0), 3)
    return None


def freshness(age_min: float | None, *, exists: bool, category: str) -> str:
    if category in {"card_renderer", "manual_cli_alert", "runtime_gate"}:
        return "static_or_runtime"
    if not exists:
        return "missing"
    if age_min is None:
        return "unknown"
    if age_min <= FRESH_MINUTES:
        return "fresh"
    if age_min <= STALE_MINUTES:
        return "aging"
    return "stale"


def blocked_reason(
    *,
    surface: Surface,
    exists: bool,
    fresh: str,
    enabled: bool | None,
    selected: int,
    sent: int,
    failed: int,
    candidates: int,
    new_candidates: int,
    deduped_candidates: int,
    gate: Mapping[str, Any],
    summary: Mapping[str, Any],
) -> str:
    if surface.category == "local_monitor":
        return "local_only_no_telegram"
    if surface.category in {"card_renderer", "manual_cli_alert"}:
        if not gate.get("telegram_outbound_enabled"):
            return "global_telegram_outbound_disabled"
        if not gate.get("telegram_ready"):
            return "missing_telegram_credentials"
        return "on_demand_ready"
    if surface.category == "runtime_gate":
        if surface.name == "unified_runtime_outbound" and not gate.get("unified_tg_enabled"):
            return "unified_tg_disabled"
        if not gate.get("telegram_outbound_enabled"):
            return "global_telegram_outbound_disabled"
        if not gate.get("telegram_ready"):
            return "missing_telegram_credentials"
        if not gate.get("telegram_listener_enabled"):
            return "listener_disabled"
        return "runtime_ready"
    if not exists:
        return "artifact_missing"
    if fresh == "stale":
        return "artifact_stale"
    if surface.category in {"telegram_watcher", "execution_notification"} and surface.name not in ACTIVE_AUTO_TELEGRAM_SURFACES:
        return "legacy_tg_disabled"
    if enabled is False:
        if summary.get("telegram_outbound_enabled") is False:
            return "global_telegram_outbound_disabled"
        if summary.get("telegram_ready") is False:
            return "missing_telegram_credentials"
        return "surface_disabled"
    if not gate.get("telegram_outbound_enabled"):
        return "global_telegram_outbound_disabled"
    if not gate.get("telegram_ready"):
        return "missing_telegram_credentials"
    if failed:
        return "send_failures_present"
    if sent:
        return "sent"
    if selected:
        return "selected_waiting_or_suppressed"
    if candidates and not new_candidates and deduped_candidates:
        return "candidates_already_sent_deduped"
    if new_candidates:
        return "new_candidates_waiting"
    if candidates:
        return "candidates_not_selected"
    return "no_candidates"


def preflip_delivery_state(payload: Mapping[str, Any], summary: Mapping[str, Any]) -> dict[str, int]:
    raw_summary_candidates = safe_int(summary.get("alert_candidates"), 0)
    source_paths = payload.get("source_paths") if isinstance(payload.get("source_paths"), Mapping) else {}
    input_path_raw = source_paths.get("input_json")
    state_path_raw = source_paths.get("state_json")
    input_path = Path(str(input_path_raw)) if input_path_raw else ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
    state_path = Path(str(state_path_raw)) if state_path_raw else preflip_watcher.STATE_JSON

    if not input_path.exists():
        return {
            "raw_candidates": raw_summary_candidates,
            "new_candidates": raw_summary_candidates,
            "deduped_candidates": 0,
            "notified_signatures": safe_int(summary.get("notified_signatures"), 0),
        }

    source = preflip_watcher.read_json(input_path, {})
    state = preflip_watcher.load_state(state_path)
    cards = preflip_watcher.rows(source)
    if not cards and raw_summary_candidates:
        return {
            "raw_candidates": raw_summary_candidates,
            "new_candidates": raw_summary_candidates,
            "deduped_candidates": 0,
            "notified_signatures": safe_int(summary.get("notified_signatures"), 0),
        }
    notified = state.get("notified") if isinstance(state.get("notified"), Mapping) else {}
    raw_candidates = [row for row in cards if preflip_watcher.should_alert(row)]
    if not raw_candidates and raw_summary_candidates:
        raw_candidates = [
            row
            for row in cards
            if str(row.get("alert_status") or "") in preflip_watcher.ALERT_STATUSES
            and str(row.get("strategy_core_gate") or "") == "strategy_core_ready"
            and row.get("telegram_alert_candidate") is True
            and row.get("orders_sent") in (None, 0)
            and row.get("live_flags_changed") is not True
            and row.get("risk_limits_changed") is not True
        ]
    deduped = 0
    for row in raw_candidates:
        signature = preflip_watcher.alert_signature(row)
        if signature in notified:
            deduped += 1
    raw_count = max(raw_summary_candidates, len(raw_candidates))
    fresh_new = max(0, raw_count - deduped)
    return {
        "raw_candidates": raw_count,
        "new_candidates": fresh_new,
        "deduped_candidates": deduped,
        "notified_signatures": safe_int(summary.get("notified_signatures"), len(notified)),
    }


def build_row(surface: Surface, *, board_generated_at: str, gate: Mapping[str, Any]) -> dict[str, Any]:
    if surface.artifact is None:
        enabled: bool | None
        if surface.category == "runtime_gate":
            enabled = bool(
                gate.get("telegram_outbound_enabled")
                and gate.get("telegram_ready")
                and gate.get("unified_tg_enabled")
            )
        elif surface.category in {"card_renderer", "manual_cli_alert"}:
            enabled = None
        elif surface.category == "local_monitor":
            enabled = True
        else:
            enabled = bool(gate.get("telegram_outbound_enabled") and gate.get("telegram_ready") and gate.get("project_alerts_enabled"))
        reason = blocked_reason(
            surface=surface,
            exists=True,
            fresh="static_or_runtime",
            enabled=enabled,
            selected=0,
            sent=0,
            failed=0,
            candidates=0,
            new_candidates=0,
            deduped_candidates=0,
            gate=gate,
            summary={},
        )
        return {
            "surface": surface.name,
            "category": surface.category,
            "artifact": None,
            "exists": True,
            "generated_at_utc": None,
            "age_min": None,
            "freshness": "static_or_runtime",
            "enabled": enabled,
            "effective_enabled": (
                False
                if surface.category in {"card_renderer", "manual_cli_alert", "local_monitor"}
                else enabled
            ),
            "candidates": 0,
            "selected": 0,
            "sent": 0,
            "failed": 0,
            "new_candidates": 0,
            "deduped_candidates": 0,
            "blocked_reason": reason,
            "notes": surface.notes,
        }

    path = ANALYSIS_DIR / surface.artifact
    payload = read_json(path)
    summary = summary_for(payload)
    exists = path.exists()
    generated = payload.get("generated_at_utc") or summary.get("generated_at_utc")
    age = artifact_age_min(path, generated, board_generated_at)
    fresh = freshness(age, exists=exists, category=surface.category)
    candidates = safe_int(summary.get(surface.candidate_key), 0) if surface.candidate_key else 0
    selected = safe_int(summary.get(surface.selected_key), 0) if surface.selected_key else 0
    sent = safe_int(summary.get(surface.sent_key), 0) if surface.sent_key else 0
    failed = safe_int(summary.get(surface.failed_key), 0) if surface.failed_key else 0
    new_candidates = candidates
    deduped_candidates = 0
    if surface.name == "weather_brain_pre_flip_telegram":
        delivery_state = preflip_delivery_state(payload, summary)
        new_candidates = safe_int(delivery_state.get("new_candidates"), candidates)
        deduped_candidates = safe_int(delivery_state.get("deduped_candidates"), 0)
    enabled: bool | None = None
    if surface.enabled_key:
        value = summary.get(surface.enabled_key)
        enabled = bool(value) if value is not None else None
    effective = bool(enabled if enabled is not None else True)
    effective = effective and bool(gate.get("project_alerts_enabled")) and bool(gate.get("telegram_outbound_enabled")) and bool(gate.get("telegram_ready"))
    if surface.category in {"telegram_watcher", "execution_notification"} and surface.name not in ACTIVE_AUTO_TELEGRAM_SURFACES:
        effective = False
    reason = blocked_reason(
        surface=surface,
        exists=exists,
        fresh=fresh,
        enabled=enabled,
        selected=selected,
        sent=sent,
        failed=failed,
        candidates=candidates,
        new_candidates=new_candidates,
        deduped_candidates=deduped_candidates,
        gate=gate,
        summary=summary,
    )
    return {
        "surface": surface.name,
        "category": surface.category,
        "artifact": str(path),
        "exists": exists,
        "generated_at_utc": generated,
        "age_min": age,
        "freshness": fresh,
        "enabled": enabled,
        "effective_enabled": effective,
        "candidates": candidates,
        "selected": selected,
        "sent": sent,
        "failed": failed,
        "new_candidates": new_candidates,
        "deduped_candidates": deduped_candidates,
        "blocked_reason": reason,
        "notes": surface.notes,
    }


def build_payload(*, generated_at_utc: str | None = None) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    gate = telegram_gate_status()
    out_rows = [build_row(surface, board_generated_at=generated, gate=gate) for surface in SURFACES]
    fresh_rows = [row for row in out_rows if row.get("freshness") == "fresh"]
    stale_rows = [row for row in out_rows if row.get("freshness") == "stale"]
    active_auto_rows = [row for row in out_rows if row.get("surface") in ACTIVE_AUTO_TELEGRAM_SURFACES]
    new_signal_row = next(
        (
            row
            for row in active_auto_rows
            if row.get("surface") == "paper_model_signal_publisher"
        ),
        active_auto_rows[0] if active_auto_rows else {},
    )
    if not gate.get("telegram_ready"):
        signal_system_status = "blocked_missing_telegram_credentials"
    elif not gate.get("telegram_outbound_enabled"):
        signal_system_status = "blocked_telegram_outbound_disabled"
    elif new_signal_row.get("freshness") not in {"fresh", "aging"}:
        signal_system_status = "waiting_for_fresh_signal_board"
    elif safe_int(new_signal_row.get("failed")):
        signal_system_status = "send_failures_present"
    elif safe_int(new_signal_row.get("selected")):
        signal_system_status = "signal_selected_or_sent"
    elif safe_int(new_signal_row.get("new_candidates")):
        signal_system_status = "signal_candidates_waiting"
    elif safe_int(new_signal_row.get("deduped_candidates")):
        signal_system_status = "signal_already_sent_deduped"
    else:
        signal_system_status = "ready_no_signal"
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "telegram_alert_inventory_board",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "telegram_gate": gate,
        "summary": {
            "surfaces": len(out_rows),
            "fresh": sum(1 for row in out_rows if row.get("freshness") == "fresh"),
            "stale": sum(1 for row in out_rows if row.get("freshness") == "stale"),
            "missing": sum(1 for row in out_rows if row.get("freshness") == "missing"),
            "effective_enabled": sum(1 for row in out_rows if row.get("effective_enabled") is True),
            "candidates": sum(safe_int(row.get("candidates")) for row in out_rows),
            "selected": sum(safe_int(row.get("selected")) for row in out_rows),
            "sent": sum(safe_int(row.get("sent")) for row in out_rows),
            "failed": sum(safe_int(row.get("failed")) for row in out_rows),
            "fresh_candidates": sum(safe_int(row.get("candidates")) for row in fresh_rows),
            "fresh_selected": sum(safe_int(row.get("selected")) for row in fresh_rows),
            "fresh_sent": sum(safe_int(row.get("sent")) for row in fresh_rows),
            "fresh_failed": sum(safe_int(row.get("failed")) for row in fresh_rows),
            "stale_sent": sum(safe_int(row.get("sent")) for row in stale_rows),
            "signal_system_status": signal_system_status,
            "active_auto_surfaces": [row.get("surface") for row in active_auto_rows],
            "new_signal_raw_candidates": safe_int(new_signal_row.get("candidates")),
            "new_signal_candidates": safe_int(new_signal_row.get("new_candidates")),
            "new_signal_deduped": safe_int(new_signal_row.get("deduped_candidates")),
            "new_signal_selected": safe_int(new_signal_row.get("selected")),
            "new_signal_sent": safe_int(new_signal_row.get("sent")),
            "new_signal_failed": safe_int(new_signal_row.get("failed")),
            "by_blocked_reason": {
                reason: sum(1 for row in out_rows if row.get("blocked_reason") == reason)
                for reason in sorted({str(row.get("blocked_reason")) for row in out_rows})
            },
        },
        "rows": out_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    gate = payload.get("telegram_gate") if isinstance(payload.get("telegram_gate"), Mapping) else {}
    lines = [
        "# Telegram Alert Inventory Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only inventory. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        "## Gate",
        "",
        f"- Project alerts: **{gate.get('project_alerts_enabled')}**",
        f"- Telegram outbound: **{gate.get('telegram_outbound_enabled')}**",
        f"- Telegram listener: **{gate.get('telegram_listener_enabled')}**",
        f"- Telegram ready: **{gate.get('telegram_ready')}**",
        f"- Route: `{gate.get('telegram_route')}`",
        f"- Missing credentials: `{gate.get('missing_credentials')}`",
        "",
        "## Summary",
        "",
        f"- Surfaces: **{summary.get('surfaces')}**",
        f"- Fresh/stale/missing: **{summary.get('fresh')} / {summary.get('stale')} / {summary.get('missing')}**",
        f"- Candidates/selected/sent/failed: **{summary.get('candidates')} / {summary.get('selected')} / {summary.get('sent')} / {summary.get('failed')}**",
        f"- Fresh candidates/selected/sent/failed: **{summary.get('fresh_candidates')} / {summary.get('fresh_selected')} / {summary.get('fresh_sent')} / {summary.get('fresh_failed')}**",
        f"- New signal status: **{summary.get('signal_system_status')}**",
        f"- New signal raw/new/deduped/selected/sent/failed: **{summary.get('new_signal_raw_candidates')} / {summary.get('new_signal_candidates')} / {summary.get('new_signal_deduped')} / {summary.get('new_signal_selected')} / {summary.get('new_signal_sent')} / {summary.get('new_signal_failed')}**",
        f"- Active auto surfaces: `{summary.get('active_auto_surfaces')}`",
        f"- Stale sent retained in old artifacts: **{summary.get('stale_sent')}**",
        f"- Blocked reasons: `{summary.get('by_blocked_reason')}`",
        "",
        "| Surface | Fresh | Enabled | Candidates | Selected | Sent | Failed | Blocked reason |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {surface} | {fresh} | {enabled} | {candidates} | {selected} | {sent} | {failed} | {reason} |".format(
                surface=row.get("surface"),
                fresh=row.get("freshness"),
                enabled=row.get("effective_enabled"),
                candidates=row.get("candidates"),
                selected=row.get("selected"),
                sent=row.get("sent"),
                failed=row.get("failed"),
                reason=row.get("blocked_reason"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "surface",
    "category",
    "artifact",
    "exists",
    "generated_at_utc",
    "age_min",
    "freshness",
    "enabled",
    "effective_enabled",
    "candidates",
    "selected",
    "sent",
    "failed",
    "new_candidates",
    "deduped_candidates",
    "blocked_reason",
    "notes",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_telegram_alert_inventory_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_telegram_alert_inventory_board()
    summary = payload.get("summary", {})
    print(
        "telegram_alert_inventory_board "
        f"surfaces={summary.get('surfaces')} "
        f"fresh={summary.get('fresh')} stale={summary.get('stale')} "
        f"candidates={summary.get('candidates')} selected={summary.get('selected')} "
        f"sent={summary.get('sent')} failed={summary.get('failed')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
