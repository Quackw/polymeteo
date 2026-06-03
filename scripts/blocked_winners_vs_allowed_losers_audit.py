#!/usr/bin/env python3
"""Audit money filters against paper/simulation outcomes.

This report answers two practical questions:
- which historical/simulation winners are currently blocked by money filters;
- which historical/simulation losers are currently still allowed past filters.

Read-only: it never enables live trading, changes limits, or sends orders.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EVIDENCE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
EXECUTION_MONEY_JSON = ANALYSIS_DIR / "execution_money_readiness_board.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
MONEY_LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "blocked_winners_vs_allowed_losers_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "blocked_winners_vs_allowed_losers_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "blocked_winners_vs_allowed_losers_audit.csv"


ALLOWED_STATUSES = {"manual_micro_ready", "manual_micro_review", "paper_rehearsal"}
REVIEW_STATUSES = {"manual_micro_ready", "manual_micro_review"}
WIN_OUTCOMES = {"helicopter", "proven_pre_helicopter", "forward_core_clean"}
LOSE_OUTCOMES = {"died", "forward_core_died"}
CITY_BLOCKING_STATUSES = {"blocked_repair", "source_repair", "excluded", "not_for_live", "watch_repair"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def bucket_of(row: Mapping[str, Any]) -> float | None:
    value = safe_float(row.get("bucket") or row.get("bucket_c") or row.get("sample_bucket_c"))
    return round(value, 6) if value is not None else None


def signal_key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
        bucket_of(row),
    )


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def unique_list(values: Sequence[Any], limit: int | None = None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if limit is not None and len(out) >= limit:
            break
    return out


def index_exact(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = signal_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def index_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = pair_key(row)
        if key[0] and key[1] and key[2]:
            out.setdefault(key, row)
    return out


def index_city(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def match(
    row: Mapping[str, Any],
    exact: Mapping[tuple[str, str, str, float | None], Mapping[str, Any]],
    pair: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> tuple[Mapping[str, Any] | None, str]:
    exact_match = exact.get(signal_key(row))
    if exact_match is not None:
        return exact_match, "exact_signal"
    pair_match = pair.get(pair_key(row))
    if pair_match is not None:
        return pair_match, "pair_fallback"
    return None, "missing"


def money_status_of(money: Mapping[str, Any] | None, ladder: Mapping[str, Any] | None) -> str:
    if money is not None:
        status = str(money.get("money_status") or "")
        if status:
            return status
    if ladder is not None:
        return str(ladder.get("ladder") or ladder.get("money_status") or "")
    return ""


def blockers_of(
    money: Mapping[str, Any] | None,
    ladder: Mapping[str, Any] | None,
    city: Mapping[str, Any] | None,
) -> list[str]:
    blockers: list[str] = []
    blockers.extend(listify((money or {}).get("blockers")))
    blockers.extend(listify((ladder or {}).get("blockers")))
    blockers.extend(listify((ladder or {}).get("forward_blockers")))
    city_status = str((city or {}).get("money_status") or (city or {}).get("status") or "")
    if city_status and city_status in CITY_BLOCKING_STATUSES:
        blockers.append(f"city_money_status:{city_status}")
    source_status = str((city or {}).get("source_status") or "")
    if source_status and source_status not in {"contract_ok", "ok", "clean", "match"}:
        blockers.append(f"city_source_status:{source_status}")
    return unique_list(blockers, limit=16)


def effective_money_status(raw_status: str, city: Mapping[str, Any] | None) -> str:
    city_status = str((city or {}).get("money_status") or (city or {}).get("status") or "")
    if city_status in CITY_BLOCKING_STATUSES:
        return "blocked"
    return raw_status


def classify_filter_result(
    outcome: str,
    money_status: str,
    match_type: str,
    move: float | None,
) -> tuple[str, int, str]:
    if match_type == "missing":
        return "unjoined_evidence", 1, "simulation row has no current money-board match; use for coverage repair"
    is_win = outcome in WIN_OUTCOMES or (move is not None and move >= 0.35)
    is_loss = outcome in LOSE_OUTCOMES
    allowed = money_status in ALLOWED_STATUSES
    review_allowed = money_status in REVIEW_STATUSES
    if is_win and money_status == "blocked":
        return "blocked_winner", 3, "filter blocked a simulation winner; inspect blockers before tightening further"
    if is_win and allowed:
        return "allowed_winner", 0, "filter allowed a winning simulation shape"
    if is_loss and review_allowed:
        return "allowed_loser_high_risk", 3, "manual/review lane allowed a loser; tighten before money"
    if is_loss and allowed:
        return "allowed_loser", 2, "paper/rehearsal lane allowed a loser; useful filter-training case"
    if is_loss and money_status == "blocked":
        return "blocked_loser_good_block", 0, "filter correctly blocked a losing simulation shape"
    if money_status == "blocked":
        return "blocked_unknown_or_pending", 1, "blocked but outcome is not a clean win/loss yet"
    return "allowed_unknown_or_pending", 1, "allowed but outcome is not closed yet"


def build_audit_row(
    evidence: Mapping[str, Any],
    *,
    money: Mapping[str, Any] | None,
    ladder: Mapping[str, Any] | None,
    city: Mapping[str, Any] | None,
    match_type: str,
) -> dict[str, Any]:
    raw_status = money_status_of(money, ladder) or "missing"
    status = effective_money_status(raw_status, city)
    outcome = str(evidence.get("outcome") or "")
    move = safe_float(evidence.get("move_from_entry_to_max") or evidence.get("forward_move"))
    audit_class, severity, action_reason = classify_filter_result(outcome, status, match_type, move)
    blockers = blockers_of(money, ladder, city)
    return {
        "audit_class": audit_class,
        "severity": severity,
        "action_reason": action_reason,
        "icao": str(evidence.get("icao") or "").upper(),
        "city": evidence.get("city") or (money or {}).get("city") or (city or {}).get("city"),
        "local_date": evidence.get("local_date"),
        "strategy": evidence.get("strategy"),
        "side": str(evidence.get("side") or "").upper(),
        "bucket": evidence.get("bucket_c") or evidence.get("bucket"),
        "outcome": outcome,
        "entry_price": evidence.get("entry_price_used") or evidence.get("entry_price"),
        "max_future_price": evidence.get("max_future_price"),
        "move_from_entry_to_max": move,
        "future_quote_points": evidence.get("future_quote_points"),
        "source_grade": evidence.get("source_grade"),
        "money_status": status,
        "raw_money_status": raw_status,
        "money_decision": (money or {}).get("strategy_decision"),
        "core_alignment": (money or {}).get("core_alignment"),
        "forward_status": (money or {}).get("forward_status"),
        "city_money_status": (city or {}).get("money_status") or (city or {}).get("status"),
        "blockers": blockers,
        "match_type": match_type,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
    }


def top_rows(out_rows: Sequence[Mapping[str, Any]], audit_class: str, limit: int = 8) -> list[dict[str, Any]]:
    selected = [row for row in out_rows if row.get("audit_class") == audit_class]
    selected.sort(
        key=lambda row: (
            -safe_int(row.get("severity")),
            -(safe_float(row.get("move_from_entry_to_max"), 0.0) or 0.0),
            safe_float(row.get("entry_price"), 999.0) or 999.0,
            str(row.get("icao") or ""),
        )
    )
    return [
        {
            "icao": row.get("icao"),
            "strategy": row.get("strategy"),
            "side": row.get("side"),
            "bucket": row.get("bucket"),
            "outcome": row.get("outcome"),
            "entry_price": row.get("entry_price"),
            "move": row.get("move_from_entry_to_max"),
            "money_status": row.get("money_status"),
            "blockers": row.get("blockers"),
        }
        for row in selected[:limit]
    ]


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_class = Counter(str(row.get("audit_class")) for row in out_rows)
    by_strategy_class: dict[str, Counter[str]] = defaultdict(Counter)
    by_blocker = Counter()
    for row in out_rows:
        strategy = str(row.get("strategy") or "")
        by_strategy_class[strategy][str(row.get("audit_class"))] += 1
        for blocker in listify(row.get("blockers")):
            by_blocker[blocker] += 1
    return {
        "rows": len(out_rows),
        "by_audit_class": dict(by_class),
        "blocked_winners": by_class.get("blocked_winner", 0),
        "allowed_losers": by_class.get("allowed_loser", 0) + by_class.get("allowed_loser_high_risk", 0),
        "allowed_loser_high_risk": by_class.get("allowed_loser_high_risk", 0),
        "allowed_winners": by_class.get("allowed_winner", 0),
        "blocked_losers_good_blocks": by_class.get("blocked_loser_good_block", 0),
        "unjoined_evidence": by_class.get("unjoined_evidence", 0),
        "by_strategy_class": {strategy: dict(counter) for strategy, counter in sorted(by_strategy_class.items())},
        "top_blockers": dict(by_blocker.most_common(12)),
        "top_blocked_winners": top_rows(out_rows, "blocked_winner"),
        "top_allowed_losers": top_rows(out_rows, "allowed_loser_high_risk")
        + top_rows(out_rows, "allowed_loser"),
        "top_allowed_winners": top_rows(out_rows, "allowed_winner", limit=5),
        "top_good_blocks": top_rows(out_rows, "blocked_loser_good_block", limit=5),
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
    }


def build_payload(
    *,
    evidence_json: Path = EVIDENCE_JSON,
    execution_money_json: Path = EXECUTION_MONEY_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    money_ladder_json: Path = MONEY_LADDER_JSON,
    city_money_json: Path = CITY_MONEY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    evidence_payload = read_json(evidence_json)
    money_payload = read_json(execution_money_json)
    forward_payload = read_json(forward_monitor_json)
    ladder_payload = read_json(money_ladder_json)
    city_payload = read_json(city_money_json)

    money_exact = index_exact(money_payload)
    money_pair = index_pair(money_payload)
    forward_exact = index_exact(forward_payload)
    forward_pair = index_pair(forward_payload)
    ladder_exact = index_exact(ladder_payload)
    ladder_pair = index_pair(ladder_payload)
    city_by_icao = index_city(city_payload)

    out_rows: list[dict[str, Any]] = []
    for evidence in rows(evidence_payload):
        icao = str(evidence.get("icao") or "").upper()
        if not icao:
            continue
        money, money_match_type = match(evidence, money_exact, money_pair)
        forward, forward_match_type = match(evidence, forward_exact, forward_pair)
        ladder, ladder_match_type = match(evidence, ladder_exact, ladder_pair)
        match_type = money_match_type
        if money is None and forward is not None:
            money = {
                "money_status": "paper_rehearsal",
                "forward_status": forward.get("monitor_status"),
                "blockers": forward.get("blockers"),
            }
            match_type = f"forward_{forward_match_type}"
        if money is None and ladder is not None:
            match_type = f"ladder_{ladder_match_type}"
        out_rows.append(
            build_audit_row(
                evidence,
                money=money,
                ladder=ladder,
                city=city_by_icao.get(icao),
                match_type=match_type if (money is not None or ladder is not None) else "missing",
            )
        )

    out_rows.sort(
        key=lambda row: (
            -safe_int(row.get("severity")),
            str(row.get("audit_class") or ""),
            str(row.get("strategy") or ""),
            str(row.get("icao") or ""),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "read_only_blocked_winners_vs_allowed_losers",
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "source_paths": {
            "evidence": str(evidence_json),
            "execution_money": str(execution_money_json),
            "forward_monitor": str(forward_monitor_json),
            "money_ladder": str(money_ladder_json),
            "city_money": str(city_money_json),
        },
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    out_rows = rows(payload)
    if out_rows:
        with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(out_rows[0].keys()))
            writer.writeheader()
            writer.writerows(out_rows)
    summary = payload.get("summary", {})
    lines = [
        "# Blocked Winners vs Allowed Losers Audit",
        "",
        f"Generated: {payload.get('generated_at_utc')}",
        "",
        "Read-only: no live flags, no risk-limit changes, no orders.",
        "",
        "## Summary",
        "",
        f"- rows: {summary.get('rows')}",
        f"- blocked_winners: {summary.get('blocked_winners')}",
        f"- allowed_losers: {summary.get('allowed_losers')}",
        f"- allowed_loser_high_risk: {summary.get('allowed_loser_high_risk')}",
        f"- allowed_winners: {summary.get('allowed_winners')}",
        f"- blocked_losers_good_blocks: {summary.get('blocked_losers_good_blocks')}",
        f"- unjoined_evidence: {summary.get('unjoined_evidence')}",
        "",
        "## Top Blocked Winners",
        "",
    ]
    for item in summary.get("top_blocked_winners", []):
        lines.append(
            f"- `{item.get('icao')}` {item.get('strategy')} {item.get('side')} "
            f"{item.get('bucket')} entry={item.get('entry_price')} move={item.get('move')} "
            f"blockers={item.get('blockers')}"
        )
    lines.extend(["", "## Top Allowed Losers", ""])
    for item in summary.get("top_allowed_losers", [])[:8]:
        lines.append(
            f"- `{item.get('icao')}` {item.get('strategy')} {item.get('side')} "
            f"{item.get('bucket')} entry={item.get('entry_price')} status={item.get('money_status')} "
            f"blockers={item.get('blockers')}"
        )
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary = payload["summary"]
    print(
        "blocked_winners_vs_allowed_losers_audit "
        f"rows={summary['rows']} blocked_winners={summary['blocked_winners']} "
        f"allowed_losers={summary['allowed_losers']} allowed_winners={summary['allowed_winners']} "
        f"good_blocks={summary['blocked_losers_good_blocks']}"
    )


if __name__ == "__main__":
    main()
