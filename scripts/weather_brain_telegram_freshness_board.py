#!/usr/bin/env python3
"""Freshness and consistency audit for the weather-brain Telegram chain.

Read-only board. It does not send Telegram messages, place orders, change live
flags, or change risk limits.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
WATCHER_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_telegram_watcher.json"
STRICT_WATCHER_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_telegram_watcher.json"
GATE_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_telegram_gate_audit.json"
INVENTORY_JSON = ANALYSIS_DIR / "telegram_alert_inventory_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_telegram_freshness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_telegram_freshness_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_telegram_freshness_board.csv"

FRESH_MINUTES = 30.0
STALE_MINUTES = 180.0

ARTIFACTS = (
    ("preflip_board", PREFLIP_JSON),
    ("telegram_watcher", WATCHER_JSON),
    ("strict_paper_watcher", STRICT_WATCHER_JSON),
    ("gate_audit", GATE_AUDIT_JSON),
    ("inventory", INVENTORY_JSON),
)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_utc(value: Any) -> datetime | None:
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


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def age_minutes(*, board_dt: datetime | None, artifact_dt: datetime | None) -> float | None:
    if board_dt is None or artifact_dt is None:
        return None
    return round(max(0.0, (board_dt - artifact_dt).total_seconds() / 60.0), 3)


def freshness(*, exists: bool, age_min: float | None) -> str:
    if not exists:
        return "missing"
    if age_min is None:
        return "unknown"
    if age_min <= FRESH_MINUTES:
        return "fresh"
    if age_min <= STALE_MINUTES:
        return "aging"
    return "stale"


def artifact_row(name: str, path: Path, payload: Mapping[str, Any], board_dt: datetime | None) -> dict[str, Any]:
    info = summary(payload)
    artifact_dt = parse_utc(payload.get("generated_at_utc"))
    age_min = age_minutes(board_dt=board_dt, artifact_dt=artifact_dt)
    watcher_like = name in {"telegram_watcher", "strict_paper_watcher"}
    return {
        "artifact": name,
        "path": str(path),
        "exists": path.exists(),
        "generated_at_utc": payload.get("generated_at_utc"),
        "age_minutes": age_min,
        "freshness": freshness(exists=path.exists(), age_min=age_min),
        "telegram_alert_candidates": safe_int(
            info.get("telegram_alert_candidates")
            if name == "preflip_board"
            else info.get("alert_candidates")
            if watcher_like
            else info.get("telegram_candidates")
        ),
        "review_alert_candidates": safe_int(
            info.get("review_alert_candidates")
            if name == "preflip_board"
            else info.get("review_candidates")
            if name == "gate_audit"
            else None
        ),
        "alerts_selected": safe_int(info.get("alerts_selected")),
        "alerts_sent": safe_int(info.get("alerts_sent") or info.get("telegram_sent")),
        "alerts_enabled": info.get("alerts_enabled"),
        "telegram_outbound_enabled": info.get("telegram_outbound_enabled"),
        "signal_system_status": info.get("signal_system_status"),
    }


def build_payload(
    *,
    preflip_json: Path = PREFLIP_JSON,
    watcher_json: Path = WATCHER_JSON,
    strict_watcher_json: Path = STRICT_WATCHER_JSON,
    gate_audit_json: Path = GATE_AUDIT_JSON,
    inventory_json: Path = INVENTORY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    board_dt = parse_utc(generated)
    payloads = {
        "preflip_board": read_json(preflip_json),
        "telegram_watcher": read_json(watcher_json),
        "strict_paper_watcher": read_json(strict_watcher_json),
        "gate_audit": read_json(gate_audit_json),
        "inventory": read_json(inventory_json),
    }
    paths = {
        "preflip_board": preflip_json,
        "telegram_watcher": watcher_json,
        "strict_paper_watcher": strict_watcher_json,
        "gate_audit": gate_audit_json,
        "inventory": inventory_json,
    }
    out_rows = [artifact_row(name, paths[name], payloads[name], board_dt) for name, _ in ARTIFACTS]
    row_by_name = {row["artifact"]: row for row in out_rows}

    issues: list[dict[str, Any]] = []

    def add(code: str, severity: str, detail: str, next_action: str) -> None:
        issues.append(
            {
                "issue_code": code,
                "severity": severity,
                "detail": detail,
                "next_action": next_action,
            }
        )

    for row in out_rows:
        if not row["exists"]:
            add(
                f"missing_artifact:{row['artifact']}",
                "P0",
                f"{row['artifact']} artifact is missing",
                "rebuild the missing Telegram-chain artifact",
            )
        elif row["freshness"] == "stale":
            add(
                f"stale_artifact:{row['artifact']}",
                "P1",
                f"{row['artifact']} is stale at {row['age_minutes']} minutes",
                "refresh this artifact before trusting Telegram metrics",
            )

    preflip_row = row_by_name.get("preflip_board", {})
    watcher_row = row_by_name.get("telegram_watcher", {})
    gate_row = row_by_name.get("gate_audit", {})
    inventory_row = row_by_name.get("inventory", {})
    strict_row = row_by_name.get("strict_paper_watcher", {})

    preflip_tg = safe_int(preflip_row.get("telegram_alert_candidates"))
    watcher_tg = safe_int(watcher_row.get("telegram_alert_candidates"))
    gate_tg = safe_int(gate_row.get("telegram_alert_candidates"))
    strict_tg = safe_int(strict_row.get("telegram_alert_candidates"))
    preflip_review = safe_int(preflip_row.get("review_alert_candidates"))
    gate_review = safe_int(gate_row.get("review_alert_candidates"))
    watcher_selected = safe_int(watcher_row.get("alerts_selected"))
    strict_selected = safe_int(strict_row.get("alerts_selected"))
    strict_sent = safe_int(strict_row.get("alerts_sent"))

    if preflip_tg is not None and watcher_tg is not None and preflip_tg != watcher_tg:
        add(
            "preflip_watcher_candidate_mismatch",
            "P1",
            f"preflip telegram candidates={preflip_tg} but watcher alert_candidates={watcher_tg}",
            "align pre-flip board candidate semantics with watcher should_alert logic",
        )
    if preflip_tg is not None and gate_tg is not None and preflip_tg != gate_tg:
        add(
            "preflip_gate_candidate_mismatch",
            "P1",
            f"preflip telegram candidates={preflip_tg} but gate-audit telegram_candidates={gate_tg}",
            "rebuild gate audit or fix candidate propagation into audit",
        )
    if preflip_review is not None and gate_review is not None and preflip_review != gate_review:
        add(
            "review_candidate_mismatch",
            "P1",
            f"preflip review candidates={preflip_review} but gate-audit review_candidates={gate_review}",
            "keep review-only counts in sync across the Telegram chain",
        )
    if watcher_tg is not None and watcher_selected is not None and watcher_selected > watcher_tg:
        add(
            "watcher_selected_exceeds_candidates",
            "P0",
            f"watcher selected {watcher_selected} alerts from {watcher_tg} candidates",
            "fix watcher selection or summary math before trusting sends",
        )
    if strict_tg is not None and strict_selected is not None and strict_selected > strict_tg:
        add(
            "strict_watcher_selected_exceeds_candidates",
            "P0",
            f"strict watcher selected {strict_selected} alerts from {strict_tg} candidates",
            "fix strict watcher selection or summary math before trusting sends",
        )
    if strict_sent is not None and strict_sent > 0:
        add(
            "strict_watcher_sent_alerts",
            "P1",
            f"strict watcher sent {strict_sent} alerts",
            "review sent strict paper alerts before any money-lane promotion",
        )
    if (
        watcher_tg is not None
        and watcher_tg > 0
        and str(inventory_row.get("signal_system_status") or "").startswith("blocked_")
    ):
        add(
            "inventory_blocked_with_candidates",
            "P1",
            f"inventory status={inventory_row.get('signal_system_status')} while watcher still sees {watcher_tg} candidates",
            "check Telegram outbound gates and credentials before expecting sends",
        )

    severity_counter = Counter(str(item["severity"]) for item in issues)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_telegram_freshness_board",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "active_p0": severity_counter.get("P0", 0),
            "active_p1": severity_counter.get("P1", 0),
            "telegram_alert_candidates": preflip_tg or 0,
            "review_alert_candidates": preflip_review or 0,
            "watcher_alert_candidates": watcher_tg or 0,
            "watcher_alerts_selected": watcher_selected or 0,
            "strict_watcher_alert_candidates": strict_tg or 0,
            "strict_watcher_alerts_enabled": strict_row.get("alerts_enabled"),
            "strict_watcher_alerts_selected": strict_selected or 0,
            "strict_watcher_alerts_sent": strict_sent or 0,
            "by_issue": dict(Counter(str(item["issue_code"]) for item in issues)),
            "freshness_by_artifact": {row["artifact"]: row["freshness"] for row in out_rows},
            "p0_issues": [item["issue_code"] for item in issues if item["severity"] == "P0"],
            "p1_issues": [item["issue_code"] for item in issues if item["severity"] == "P1"],
        },
        "issues": issues,
        "rows": out_rows,
        "source_paths": {
            "preflip_json": str(preflip_json),
            "watcher_json": str(watcher_json),
            "strict_watcher_json": str(strict_watcher_json),
            "gate_audit_json": str(gate_audit_json),
            "inventory_json": str(inventory_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary_map = summary(payload)
    lines = [
        "# Weather Brain Telegram Freshness Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"- Active P0: **{summary_map.get('active_p0')}**",
        f"- Active P1: **{summary_map.get('active_p1')}**",
        f"- Telegram-ready candidates: **{summary_map.get('telegram_alert_candidates')}**",
        f"- Review-only candidates: **{summary_map.get('review_alert_candidates')}**",
        f"- Strict watcher enabled/candidates/selected/sent: **{summary_map.get('strict_watcher_alerts_enabled')} / {summary_map.get('strict_watcher_alert_candidates')} / {summary_map.get('strict_watcher_alerts_selected')} / {summary_map.get('strict_watcher_alerts_sent')}**",
        "",
        "| Artifact | Freshness | Age min | Telegram-ready | Review-only | Enabled | Selected | Sent |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {artifact} | {freshness} | {age} | {tg} | {review} | {enabled} | {selected} | {sent} |".format(
                artifact=row.get("artifact"),
                freshness=row.get("freshness"),
                age=row.get("age_minutes"),
                tg=row.get("telegram_alert_candidates"),
                review=row.get("review_alert_candidates"),
                enabled=row.get("alerts_enabled"),
                selected=row.get("alerts_selected"),
                sent=row.get("alerts_sent"),
            )
        )
    if payload.get("issues"):
        lines.extend(
            [
                "",
                "## Issues",
                "",
            ]
        )
        for issue in payload.get("issues") or []:
            if not isinstance(issue, Mapping):
                continue
            lines.append(f"- `{issue.get('severity')}` `{issue.get('issue_code')}` - {issue.get('detail')}")
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "artifact",
    "exists",
    "generated_at_utc",
    "age_minutes",
    "freshness",
    "telegram_alert_candidates",
    "review_alert_candidates",
    "alerts_enabled",
    "telegram_outbound_enabled",
    "alerts_selected",
    "alerts_sent",
    "signal_system_status",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) for field in CSV_FIELDS})


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary_map = summary(payload)
    print(
        "weather_brain_telegram_freshness_board "
        f"p0={summary_map.get('active_p0')} "
        f"p1={summary_map.get('active_p1')} "
        f"tg={summary_map.get('telegram_alert_candidates')} "
        f"review={summary_map.get('review_alert_candidates')}"
    )


if __name__ == "__main__":
    main()
