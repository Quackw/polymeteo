#!/usr/bin/env python3
"""Audit Polymarket positions that are not attributed to bot/manual ledgers.

The main case this catches is negative-risk decomposition: a single old NO
position can appear in the public positions API as many opposite YES legs.
Those legs are accounting artifacts for our learning layer, not independent
model/trader decisions.
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence


BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from project_paths import data_file


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
ACCOUNT_IMPORT_JSON = ANALYSIS_DIR / "polymarket_account_positions_import.json"
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_unknown_position_attribution_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_unknown_position_attribution_audit.md"
LESSON_LEDGER_JSONL = data_file("operator_position_lessons.jsonl")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def unknown_positions(account_payload: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    positions = account_payload.get("positions") if isinstance(account_payload.get("positions"), list) else []
    return [
        row
        for row in positions
        if isinstance(row, Mapping) and row.get("attribution") == "account_position_not_in_local_ledger"
    ]


def fills(account_payload: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    rows = account_payload.get("fills") if isinstance(account_payload.get("fills"), list) else []
    return [row for row in rows if isinstance(row, Mapping)]


def sameish(a: Any, b: Any, *, tolerance: float = 0.75) -> bool:
    av = safe_float(a)
    bv = safe_float(b)
    if av is None or bv is None:
        return False
    return abs(av - bv) <= tolerance


def classify_unknown_group(event_slug: str, rows: Sequence[Mapping[str, Any]], event_fills: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    yes_rows = [row for row in rows if str(row.get("side") or "").upper() == "YES"]
    no_rows = [row for row in rows if str(row.get("side") or "").upper() == "NO"]
    no_fills = [row for row in event_fills if str(row.get("side") or "").upper() == "NO"]
    classifications: List[Dict[str, Any]] = []

    if yes_rows and no_fills:
        best_fill = max(no_fills, key=lambda row: safe_float(row.get("notional_usd"), 0.0) or 0.0)
        yes_like_fill = sum(1 for row in yes_rows if sameish(row.get("shares"), best_fill.get("shares")))
        if yes_like_fill >= 2:
            for row in yes_rows:
                classifications.append(
                    {
                        "token_id": row.get("token_id"),
                        "city": row.get("city"),
                        "icao": row.get("icao"),
                        "event_slug": event_slug,
                        "side": row.get("side"),
                        "contract_label": row.get("contract_label"),
                        "shares": row.get("shares"),
                        "cost_basis_usd": row.get("cost_basis_usd"),
                        "unrealized_pnl_usd": row.get("unrealized_pnl_usd"),
                        "classification": "derived_negative_risk_leg_from_external_no_fill",
                        "confidence": "high",
                        "parent_fill": {
                            "side": best_fill.get("side"),
                            "contract_label": best_fill.get("contract_label"),
                            "shares": best_fill.get("shares"),
                            "price": best_fill.get("price"),
                            "notional_usd": best_fill.get("notional_usd"),
                            "timestamp_utc": best_fill.get("timestamp_utc"),
                            "token_id": best_fill.get("token_id"),
                        },
                        "learning_action": "exclude_as_independent_trade; attribute to parent external NO exposure",
                    }
                )

    for row in no_rows:
        direct_fill = next((fill for fill in event_fills if str(fill.get("token_id") or "") == str(row.get("token_id") or "")), None)
        if direct_fill:
            classifications.append(
                {
                    "token_id": row.get("token_id"),
                    "city": row.get("city"),
                    "icao": row.get("icao"),
                    "event_slug": event_slug,
                    "side": row.get("side"),
                    "contract_label": row.get("contract_label"),
                    "shares": row.get("shares"),
                    "cost_basis_usd": row.get("cost_basis_usd"),
                    "unrealized_pnl_usd": row.get("unrealized_pnl_usd"),
                    "classification": "external_direct_fill_not_in_bot_ledger",
                    "confidence": "high",
                    "parent_fill": {
                        "side": direct_fill.get("side"),
                        "contract_label": direct_fill.get("contract_label"),
                        "shares": direct_fill.get("shares"),
                        "price": direct_fill.get("price"),
                        "notional_usd": direct_fill.get("notional_usd"),
                        "timestamp_utc": direct_fill.get("timestamp_utc"),
                        "token_id": direct_fill.get("token_id"),
                    },
                    "learning_action": "external/manual attribution needed; do not count as bot model error",
                }
            )
        else:
            classifications.append(
                {
                    "token_id": row.get("token_id"),
                    "city": row.get("city"),
                    "icao": row.get("icao"),
                    "event_slug": event_slug,
                    "side": row.get("side"),
                    "contract_label": row.get("contract_label"),
                    "shares": row.get("shares"),
                    "cost_basis_usd": row.get("cost_basis_usd"),
                    "unrealized_pnl_usd": row.get("unrealized_pnl_usd"),
                    "classification": "unmatched_unknown_position",
                    "confidence": "low",
                    "parent_fill": None,
                    "learning_action": "manual review required",
                }
            )
    classified_tokens = {str(row.get("token_id") or "") for row in classifications}
    for row in rows:
        if str(row.get("token_id") or "") in classified_tokens:
            continue
        classifications.append(
            {
                "token_id": row.get("token_id"),
                "city": row.get("city"),
                "icao": row.get("icao"),
                "event_slug": event_slug,
                "side": row.get("side"),
                "contract_label": row.get("contract_label"),
                "shares": row.get("shares"),
                "cost_basis_usd": row.get("cost_basis_usd"),
                "unrealized_pnl_usd": row.get("unrealized_pnl_usd"),
                "classification": "unmatched_unknown_position",
                "confidence": "low",
                "parent_fill": None,
                "learning_action": "manual review required",
            }
        )
    return classifications


def build_payload(
    *,
    account_payload: Mapping[str, Any],
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    rows = unknown_positions(account_payload)
    trade_rows = fills(account_payload)
    by_event: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    fills_by_event: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_event[str(row.get("event_slug") or "unknown")].append(row)
    for row in trade_rows:
        fills_by_event[str(row.get("event_slug") or "unknown")].append(row)

    classifications: List[Dict[str, Any]] = []
    for event_slug, event_rows in sorted(by_event.items()):
        classifications.extend(classify_unknown_group(event_slug, event_rows, fills_by_event.get(event_slug, [])))

    by_class: Dict[str, int] = {}
    for row in classifications:
        name = str(row.get("classification") or "unknown")
        by_class[name] = by_class.get(name, 0) + 1

    decomposed_cost = sum(
        safe_float(row.get("cost_basis_usd"), 0.0) or 0.0
        for row in classifications
        if row.get("classification") == "derived_negative_risk_leg_from_external_no_fill"
    )
    return {
        "generated_at_utc": generated,
        "mode": "polymarket_unknown_position_attribution_audit",
        "schema_version": 1,
        "summary": {
            "unknown_positions": len(rows),
            "classified": len(classifications),
            "by_classification": by_class,
            "derived_negative_risk_cost_basis_usd": round(decomposed_cost, 6),
            "source_account_status": account_payload.get("status"),
        },
        "source_paths": {
            "account_import": str(ACCOUNT_IMPORT_JSON),
            "lesson_ledger": str(LESSON_LEDGER_JSONL),
        },
        "classifications": classifications,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymarket Unknown Position Attribution Audit",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        f"- Unknown positions: **{summary.get('unknown_positions', 0)}**",
        f"- Classified: **{summary.get('classified', 0)}**",
        f"- Derived negative-risk cost basis: **${safe_float(summary.get('derived_negative_risk_cost_basis_usd'), 0.0):.2f}**",
        "",
        "## Classification Counts",
    ]
    by_class = summary.get("by_classification") if isinstance(summary.get("by_classification"), Mapping) else {}
    if by_class:
        for name, count in sorted(by_class.items()):
            lines.append(f"- `{name}`: {count}")
    else:
        lines.append("- No unknown positions.")

    lines.extend(
        [
            "",
            "## Rows",
            "",
            "| City | Event | Side | Contract | Cost | PnL | Classification | Confidence | Action |",
            "|---|---|---|---:|---:|---:|---|---|---|",
        ]
    )
    for row in payload.get("classifications") or []:
        if not isinstance(row, Mapping):
            continue
        city = f"{row.get('city')} / {row.get('icao')}" if row.get("icao") else str(row.get("city") or "?")
        lines.append(
            "| {city} | {event} | {side} | {contract} | ${cost:.2f} | ${pnl:.2f} | `{klass}` | {conf} | {action} |".format(
                city=city,
                event=row.get("event_slug") or "?",
                side=row.get("side") or "?",
                contract=row.get("contract_label") or "?",
                cost=safe_float(row.get("cost_basis_usd"), 0.0) or 0.0,
                pnl=safe_float(row.get("unrealized_pnl_usd"), 0.0) or 0.0,
                klass=row.get("classification") or "unknown",
                conf=row.get("confidence") or "?",
                action=row.get("learning_action") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def run_unknown_position_attribution_audit(
    *,
    account_import_json: Path = ACCOUNT_IMPORT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    account_payload = read_json(account_import_json, {})
    payload = build_payload(account_payload=account_payload if isinstance(account_payload, Mapping) else {})
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_unknown_position_attribution_audit()
    summary = payload.get("summary", {})
    print(
        "unknown_position_attribution_audit "
        f"unknown={summary.get('unknown_positions', 0)} "
        f"classified={summary.get('classified', 0)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
