#!/usr/bin/env python3
"""Compare sent weather-brain Telegram signals against resolved city buckets.

Read-only model-quality board. It never sends Telegram messages, places
orders, changes live flags, or changes risk limits. It only compares already
sent weather-brain Telegram signatures against finalized daily temperature
closeout facts.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_thermal_core import infer_market_unit, market_bucket_for_c, safe_float  # noqa: E402
from scripts.thermal_core_closeout_monitor import load_source_closeout_audit_facts, normalize_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
STATE_JSON = data_file("weather_brain_pre_flip_telegram_state.json")
SOURCE_CLOSEOUT_AUDIT_JSONL = data_file("source_closeout_audit.jsonl")

OUTPUT_JSON = ANALYSIS_DIR / "telegram_signal_vs_resolve_board.json"
OUTPUT_MD = ANALYSIS_DIR / "telegram_signal_vs_resolve_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "telegram_signal_vs_resolve_board.csv"

CSV_FIELDS = [
    "signature",
    "notified_at_utc",
    "icao",
    "local_date",
    "alert_status",
    "primary_bucket",
    "candidate_bucket",
    "expected_bucket",
    "market_unit",
    "actual_max_c",
    "actual_market_bucket",
    "verification_quality_grade",
    "match_status",
]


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


def safe_int(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def dedupe_preserve(items: Sequence[Any]) -> list[Any]:
    out: list[Any] = []
    seen: set[Any] = set()
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def parse_signature(signature: str, notified_at_utc: str) -> dict[str, Any] | None:
    parts = str(signature or "").split("|")
    if len(parts) != 5:
        return None
    local_date, icao_raw, primary_raw, candidate_raw, alert_status = parts
    primary_bucket = safe_int(primary_raw)
    candidate_bucket = safe_int(candidate_raw)
    expected_bucket = candidate_bucket if str(alert_status).startswith("pre_flip") else (candidate_bucket if candidate_bucket is not None else primary_bucket)
    icao = normalize_icao(icao_raw)
    if not local_date or not icao or expected_bucket is None:
        return None
    return {
        "signature": str(signature),
        "notified_at_utc": str(notified_at_utc or ""),
        "local_date": str(local_date),
        "icao": icao,
        "alert_status": str(alert_status),
        "primary_bucket": primary_bucket,
        "candidate_bucket": candidate_bucket,
        "expected_bucket": expected_bucket,
    }


def load_sent_cards(state_json: Path) -> tuple[list[dict[str, Any]], int]:
    payload = read_json(state_json)
    notified = payload.get("notified") if isinstance(payload.get("notified"), Mapping) else {}
    cards: list[dict[str, Any]] = []
    invalid = 0
    for signature, notified_at in sorted(notified.items(), key=lambda item: (str(item[1]), str(item[0]))):
        row = parse_signature(str(signature), str(notified_at))
        if row is None:
            invalid += 1
            continue
        cards.append(row)
    return cards, invalid


def attach_closeout(card: Mapping[str, Any], facts: Mapping[tuple[str, str], Mapping[str, Any]]) -> dict[str, Any]:
    row = dict(card)
    unit = infer_market_unit(row.get("icao"), row.get("expected_bucket")) or "C"
    fact = facts.get((str(row.get("icao") or ""), str(row.get("local_date") or ""))) or {}
    actual_max_c = safe_float(fact.get("actual_max_c"))
    actual_market_bucket = market_bucket_for_c(actual_max_c, unit) if actual_max_c is not None else None
    match_status = "pending_closeout"
    if actual_market_bucket is not None:
        match_status = "matched" if actual_market_bucket == row.get("expected_bucket") else "mismatched"
    row.update(
        {
            "market_unit": unit,
            "actual_max_c": actual_max_c,
            "actual_market_bucket": actual_market_bucket,
            "verification_quality_grade": fact.get("verification_quality_grade"),
            "closeout_source_layer": fact.get("source_layer"),
            "closeout_timestamp_utc": fact.get("timestamp_utc"),
            "match_status": match_status,
        }
    )
    return row


def build_city_day_rows(card_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in card_rows:
        key = (str(row.get("icao") or ""), str(row.get("local_date") or ""))
        grouped[key].append(row)

    out: list[dict[str, Any]] = []
    for (icao, local_date), rows in sorted(grouped.items()):
        sorted_rows = sorted(rows, key=lambda row: (str(row.get("notified_at_utc") or ""), str(row.get("signature") or "")))
        first = sorted_rows[0]
        status = "pending_closeout"
        if first.get("actual_market_bucket") is not None:
            status = "matched" if any(row.get("match_status") == "matched" for row in sorted_rows) else "mismatched"
        out.append(
            {
                "icao": icao,
                "local_date": local_date,
                "signals_sent": len(sorted_rows),
                "alert_statuses": dedupe_preserve([str(row.get("alert_status") or "") for row in sorted_rows]),
                "expected_buckets": dedupe_preserve([row.get("expected_bucket") for row in sorted_rows]),
                "matching_expected_buckets": dedupe_preserve([row.get("expected_bucket") for row in sorted_rows if row.get("match_status") == "matched"]),
                "actual_max_c": first.get("actual_max_c"),
                "actual_market_bucket": first.get("actual_market_bucket"),
                "market_unit": first.get("market_unit"),
                "verification_quality_grade": first.get("verification_quality_grade"),
                "match_status": status,
                "matched_signals": sum(1 for row in sorted_rows if row.get("match_status") == "matched"),
                "mismatched_signals": sum(1 for row in sorted_rows if row.get("match_status") == "mismatched"),
                "signatures": [str(row.get("signature") or "") for row in sorted_rows],
            }
        )
    return out


def build_payload(
    *,
    state_json: Path = STATE_JSON,
    source_closeout_audit_jsonl: Path = SOURCE_CLOSEOUT_AUDIT_JSONL,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    sent_cards, invalid_signatures = load_sent_cards(state_json)
    facts = load_source_closeout_audit_facts(source_closeout_audit_jsonl)
    card_rows = [attach_closeout(card, facts) for card in sent_cards]
    city_day_rows = build_city_day_rows(card_rows)

    closed_cards = [row for row in card_rows if row.get("match_status") in {"matched", "mismatched"}]
    pending_cards = [row for row in card_rows if row.get("match_status") == "pending_closeout"]
    matched_cards = [row for row in card_rows if row.get("match_status") == "matched"]
    mismatched_cards = [row for row in card_rows if row.get("match_status") == "mismatched"]

    closed_city_days = [row for row in city_day_rows if row.get("match_status") in {"matched", "mismatched"}]
    pending_city_days = [row for row in city_day_rows if row.get("match_status") == "pending_closeout"]
    matched_city_days = [row for row in city_day_rows if row.get("match_status") == "matched"]
    mismatched_city_days = [row for row in city_day_rows if row.get("match_status") == "mismatched"]

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "telegram_signal_vs_resolve_board",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "invalid_signatures": invalid_signatures,
            "sent_cards": len(card_rows),
            "closed_cards": len(closed_cards),
            "pending_cards": len(pending_cards),
            "matched_cards": len(matched_cards),
            "mismatched_cards": len(mismatched_cards),
            "card_match_rate_on_closed": rate(len(matched_cards), len(closed_cards)),
            "sent_city_days": len(city_day_rows),
            "closed_city_days": len(closed_city_days),
            "pending_city_days": len(pending_city_days),
            "matched_city_days": len(matched_city_days),
            "mismatched_city_days": len(mismatched_city_days),
            "city_day_match_rate_on_closed": rate(len(matched_city_days), len(closed_city_days)),
            "multi_signal_city_days": sum(1 for row in city_day_rows if int(row.get("signals_sent") or 0) > 1),
            "by_alert_status": dict(Counter(str(row.get("alert_status") or "") for row in card_rows)),
            "closed_by_alert_status": dict(Counter(str(row.get("alert_status") or "") for row in closed_cards)),
            "matched_by_alert_status": dict(Counter(str(row.get("alert_status") or "") for row in matched_cards)),
            "mismatched_by_alert_status": dict(Counter(str(row.get("alert_status") or "") for row in mismatched_cards)),
            "top_mismatch_icaos": [str(row.get("icao") or "") for row in mismatched_city_days[:12]],
            "pending_icaos": [str(row.get("icao") or "") for row in pending_city_days[:12]],
        },
        "rows": card_rows,
        "city_day_rows": city_day_rows,
        "source_paths": {
            "state_json": str(state_json),
            "source_closeout_audit_jsonl": str(source_closeout_audit_jsonl),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    card_rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    city_day_rows = payload.get("city_day_rows") if isinstance(payload.get("city_day_rows"), list) else []
    lines = [
        "# Telegram Signal vs Resolve Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only quality board. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        "## Cards",
        "",
        f"- Sent/closed/pending: **{summary.get('sent_cards')} / {summary.get('closed_cards')} / {summary.get('pending_cards')}**",
        f"- Matched/mismatched: **{summary.get('matched_cards')} / {summary.get('mismatched_cards')}**",
        f"- Match rate on closed: **{summary.get('card_match_rate_on_closed')}**",
        f"- By alert status: `{summary.get('by_alert_status')}`",
        f"- Closed by alert status: `{summary.get('closed_by_alert_status')}`",
        f"- Matched by alert status: `{summary.get('matched_by_alert_status')}`",
        "",
        "## City-Day",
        "",
        f"- Sent/closed/pending: **{summary.get('sent_city_days')} / {summary.get('closed_city_days')} / {summary.get('pending_city_days')}**",
        f"- Matched/mismatched: **{summary.get('matched_city_days')} / {summary.get('mismatched_city_days')}**",
        f"- Match rate on closed: **{summary.get('city_day_match_rate_on_closed')}**",
        f"- Multi-signal city-days: **{summary.get('multi_signal_city_days')}**",
        f"- Top mismatch ICAOs: `{summary.get('top_mismatch_icaos')}`",
        f"- Pending ICAOs: `{summary.get('pending_icaos')}`",
        "",
        "## Card Rows",
        "",
        "| ICAO | Date | Status | Expected | Actual | Result |",
        "|---|---|---|---:|---:|---|",
    ]
    for row in card_rows[:60]:
        lines.append(
            "| {icao} | {local_date} | {alert_status} | {expected_bucket} | {actual_market_bucket} | {match_status} |".format(
                icao=row.get("icao"),
                local_date=row.get("local_date"),
                alert_status=row.get("alert_status"),
                expected_bucket=row.get("expected_bucket"),
                actual_market_bucket=row.get("actual_market_bucket") if row.get("actual_market_bucket") is not None else "—",
                match_status=row.get("match_status"),
            )
        )
    if city_day_rows:
        lines.extend([
            "",
            "## City-Day Rows",
            "",
            "| ICAO | Date | Signals | Expected | Actual | Result |",
            "|---|---|---:|---|---:|---|",
        ])
        for row in city_day_rows[:60]:
            lines.append(
                "| {icao} | {local_date} | {signals_sent} | {expected_buckets} | {actual_market_bucket} | {match_status} |".format(
                    icao=row.get("icao"),
                    local_date=row.get("local_date"),
                    signals_sent=row.get("signals_sent"),
                    expected_buckets=row.get("expected_buckets"),
                    actual_market_bucket=row.get("actual_market_bucket") if row.get("actual_market_bucket") is not None else "—",
                    match_status=row.get("match_status"),
                )
            )
    return "\n".join(lines).rstrip() + "\n"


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


def run_telegram_signal_vs_resolve_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_telegram_signal_vs_resolve_board()
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    print(
        "telegram_signal_vs_resolve_board "
        f"sent={summary.get('sent_cards')} "
        f"closed={summary.get('closed_cards')} "
        f"matched={summary.get('matched_cards')} "
        f"mismatched={summary.get('mismatched_cards')} "
        f"pending={summary.get('pending_cards')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
