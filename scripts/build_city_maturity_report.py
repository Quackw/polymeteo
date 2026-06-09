#!/usr/bin/env python3
from __future__ import annotations

"""Build a human-readable city maturity report from the trade-base audit.

This report is deliberately read-only for trading behavior. It explains which
cities are usable now, which are collecting shadow evidence, and what is needed
before promotion review.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.audit_city_trade_bases import build_outputs, build_audit_rows


ANALYSIS_DIR = REPO_ROOT / "reports" / "analysis"
MATURITY_CSV_PATH = ANALYSIS_DIR / "city_maturity_report.csv"
MATURITY_JSON_PATH = ANALYSIS_DIR / "city_maturity_report.json"
MATURITY_MD_PATH = ANALYSIS_DIR / "city_maturity_report.md"

FORWARD_REVIEW_FLOOR_DAYS = 7

CSV_FIELDS = [
    "icao",
    "name",
    "city",
    "maturity_stage",
    "trade_readiness",
    "forward_snapshot_days",
    "remaining_forward_days",
    "base_status",
    "blocking_reason",
    "operator_meaning",
    "next_action",
]


def _as_int(value: Any, default: int = 0) -> int:
    try:
        if value in ("", None):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def classify_maturity(row: Dict[str, Any]) -> Dict[str, Any]:
    """Translate machine audit status into operator-facing maturity language."""

    base_status = str(row.get("base_status") or "")
    issues = str(row.get("issues") or "")
    forward_days = _as_int(row.get("runtime_snapshot_days"))
    remaining_forward_days = max(0, FORWARD_REVIEW_FLOOR_DAYS - forward_days)

    if base_status == "TRADE_ALERT_BASE_OK":
        maturity_stage = "trade_base_ready"
        trade_readiness = "live_micro_allowed_by_current_guardrails"
        blocking_reason = ""
        operator_meaning = "Можно использовать в текущем боевом micro-контуре, но только с действующими лимитами и стопами."
        next_action = "Продолжать live/paper closeout и следить за PnL/ошибками."
    elif base_status == "SHADOW_BASE_OK_FORWARD_REQUIRED":
        maturity_stage = "shadow_collecting_forward"
        trade_readiness = "not_for_live_yet"
        blocking_reason = (
            f"Нужно ещё {remaining_forward_days} forward-дн. до review-пола."
            if remaining_forward_days
            else "Forward-пол набран; нужен promotion review."
        )
        operator_meaning = "История и source-proof уже есть, но город должен показать себя несколько живых дней подряд."
        next_action = "Копить forward snapshots; после 7+ дней разбирать попадания и решать, можно ли дать micro-live."
    elif base_status == "SHADOW_BASE_CLOSEOUT_REVIEW_REQUIRED":
        maturity_stage = "shadow_closeout_review"
        trade_readiness = "not_for_live_yet"
        blocking_reason = "Есть closeout-данные, но settlement/source alignment ещё не доказан."
        operator_meaning = "Город полезен для обучения, но его факт/settlement ещё надо проверить руками/скриптом."
        next_action = "Разобрать closeout proof и источник settlement; только потом promotion review."
    elif base_status == "SHADOW_BASE_NEEDS_CLOSEOUT_PROOF":
        maturity_stage = "shadow_needs_closeout_proof"
        trade_readiness = "not_for_live_yet"
        blocking_reason = "Нет достаточного closeout-proof."
        operator_meaning = "Пока это наблюдение, а не торговый город."
        next_action = "Собрать closeout journal и market-vs-source match-rate."
    elif base_status == "SUPPORT_ONLY_ALERT_GATED":
        maturity_stage = "support_only"
        trade_readiness = "support_signal_only"
        blocking_reason = "Город не включён как торговая база."
        operator_meaning = "Можно использовать как подсказку/фон, но бот не должен торговать его сигналом."
        next_action = "Оставить support-only до отдельного решения о продвижении."
    else:
        maturity_stage = "blocked_or_unknown"
        trade_readiness = "blocked"
        blocking_reason = issues or "Неизвестный base_status."
        operator_meaning = "Не использовать для торговли."
        next_action = "Сначала исправить audit/config/data contract."

    return {
        "icao": row.get("icao", ""),
        "name": row.get("name", ""),
        "city": row.get("polymarket_city", ""),
        "maturity_stage": maturity_stage,
        "trade_readiness": trade_readiness,
        "forward_snapshot_days": forward_days,
        "remaining_forward_days": remaining_forward_days,
        "base_status": base_status,
        "blocking_reason": blocking_reason,
        "operator_meaning": operator_meaning,
        "next_action": next_action,
    }


def build_maturity_rows(audit_rows: Sequence[Dict[str, Any]] | None = None) -> List[Dict[str, Any]]:
    rows = list(audit_rows) if audit_rows is not None else build_audit_rows()
    return [classify_maturity(row) for row in rows]


def read_existing_audit_rows(path: Path = ANALYSIS_DIR / "city_trade_base_audit.csv") -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in CSV_FIELDS})


def render_markdown(rows: Sequence[Dict[str, Any]], *, generated_at: str) -> str:
    by_stage: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        by_stage.setdefault(str(row.get("maturity_stage") or "unknown"), []).append(dict(row))

    def icaos(stage: str) -> str:
        values = [str(row["icao"]) for row in by_stage.get(stage, [])]
        return ", ".join(values) if values else "none"

    lines = [
        "# City Maturity Report",
        "",
        f"Generated: `{generated_at}`",
        "",
        "Цель: простым языком показать, какие города уже можно использовать в текущем micro-live контуре, какие только учатся, и что им не хватает.",
        "",
        "## Коротко",
        "",
        f"- Trade-ready base: `{icaos('trade_base_ready')}`.",
        f"- Shadow, копят forward-дни: `{icaos('shadow_collecting_forward')}`.",
        f"- Shadow, нужен closeout-review: `{icaos('shadow_closeout_review')}`.",
        f"- Shadow, не хватает closeout-proof: `{icaos('shadow_needs_closeout_proof')}`.",
        f"- Support-only: `{icaos('support_only')}`.",
        f"- Blocked/unknown: `{icaos('blocked_or_unknown')}`.",
        "",
        "## Что это значит",
        "",
        "- `trade_base_ready`: город можно использовать в текущем боевом micro-контуре, но только с лимитами, стопами и live-readiness.",
        "- `shadow_collecting_forward`: город уже имеет базу, но ему нужно накопить живые дни наблюдений, чтобы не торговать по красивой, но непроверенной истории.",
        "- `shadow_closeout_review`: есть данные, но надо доказать, что наш факт совпадает с settlement-логикой рынка.",
        "- `support_only`: город помогает модели и карточкам, но не должен сам запускать сделку.",
        "",
        "## По городам",
        "",
        "| ICAO | Город | Статус | Forward дни | Не хватает | Что делать |",
        "|---|---|---|---:|---:|---|",
    ]
    for row in sorted(rows, key=lambda item: (str(item.get("maturity_stage")), str(item.get("icao")))):
        lines.append(
            "| {icao} | {city} | {stage} | {forward} | {remaining} | {action} |".format(
                icao=row.get("icao", ""),
                city=row.get("city", ""),
                stage=row.get("maturity_stage", ""),
                forward=row.get("forward_snapshot_days", 0),
                remaining=row.get("remaining_forward_days", 0),
                action=str(row.get("next_action", "")).replace("|", "/"),
            )
        )

    lines.extend(
        [
            "",
            "## Решение",
            "",
            "Этот отчёт ничего не включает в торговлю сам. Он только показывает, какие города созрели, какие ещё учатся, и почему.",
        ]
    )
    return "\n".join(lines)


def build_outputs_for_maturity(*, refresh_audit: bool = True) -> Dict[str, Path]:
    if refresh_audit:
        # Refresh the source audit first so the maturity layer never reads stale rows.
        build_outputs()
        rows = build_maturity_rows()
    else:
        # Operator repair path: reuse the current trade-base audit when the full
        # runtime snapshot scan is too heavy for an immediate policy-coverage
        # rebuild. This is still read-only and keeps all gates unchanged.
        rows = build_maturity_rows(read_existing_audit_rows())
    generated_at = datetime.now(timezone.utc).isoformat()

    _write_csv(MATURITY_CSV_PATH, rows)
    MATURITY_JSON_PATH.write_text(
        json.dumps(
            {
                "generated_at_utc": generated_at,
                "forward_review_floor_days": FORWARD_REVIEW_FLOOR_DAYS,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    MATURITY_MD_PATH.write_text(render_markdown(rows, generated_at=generated_at), encoding="utf-8")
    return {"csv": MATURITY_CSV_PATH, "json": MATURITY_JSON_PATH, "report": MATURITY_MD_PATH}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the city maturity report.")
    parser.add_argument("--json", action="store_true", help="Print the generated JSON payload.")
    parser.add_argument(
        "--no-refresh-audit",
        action="store_true",
        help="Reuse the existing city_trade_base_audit.csv instead of refreshing the heavy audit first.",
    )
    args = parser.parse_args()

    outputs = build_outputs_for_maturity(refresh_audit=not args.no_refresh_audit)
    if args.json:
        print(MATURITY_JSON_PATH.read_text(encoding="utf-8"))
        return 0
    print(f"csv: {outputs['csv']}")
    print(f"json: {outputs['json']}")
    print(f"report: {outputs['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
