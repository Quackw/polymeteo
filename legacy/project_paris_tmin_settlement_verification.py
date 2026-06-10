from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: Paris Tmin settlement verification against closed Polymarket markets.

This module is deliberately conservative: it verifies whether closed Paris Tmin
markets resolve to the same bucket as our LFPB reconstruction.  It does not
promote Paris Tmin to trading-ready unless the closed-market sample is large
enough and exact WU-final evidence is not contradicted.
"""

import csv
import json
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional, Sequence, Tuple

from legacy.project_paris_tmin_market import normalize_tmin_market_label, tmin_bucket_sort_key


PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")
PARIS_TMIN_SERIES_EVENTS_PATH = Path("data/night_markets/paris/raw/polymarket_paris_tmin_series_events.json")

PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH = Path("reports/analysis/paris_tmin_settlement_verification.csv")
PARIS_TMIN_SETTLEMENT_VERDICT_PATH = Path("reports/analysis/paris_tmin_settlement_verdict.md")

MIN_CONFIRMED_MARKETS = 7
TARGET_CONFIRMED_MARKETS = 10


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_series_events(path: Path = PARIS_TMIN_SERIES_EVENTS_PATH) -> List[Dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(payload, list):
        return [event for event in payload if isinstance(event, dict)]
    if isinstance(payload, dict):
        events = payload.get("events")
        if isinstance(events, list):
            return [event for event in events if isinstance(event, dict)]
    return []


def build_paris_tmin_settlement_rows(
    archive_rows: Sequence[Dict[str, Any]],
    events: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    archive_by_date = {str(row.get("market_date") or ""): row for row in archive_rows}
    rows: List[Dict[str, Any]] = []

    for event in sorted(events, key=lambda item: str(item.get("eventDate") or item.get("endDate") or "")):
        event_date = str(event.get("eventDate") or "")[:10]
        if not event_date:
            continue
        markets = event.get("markets") if isinstance(event.get("markets"), list) else []
        won_bucket, winning_market_slug, winning_note = _winning_bucket_from_markets(markets)
        archive_row = archive_by_date.get(event_date, {})
        our_tmin = _safe_float(archive_row.get("tmin_c"))
        our_bucket = str(archive_row.get("tmin_bucket") or "")
        is_closed = bool(event.get("closed"))
        market_status = _event_status(event, won_bucket)
        match = ""
        if is_closed and won_bucket and our_bucket:
            match = "yes" if won_bucket == our_bucket else "no"

        rows.append(
            {
                "date": event_date,
                "event_slug": event.get("slug") or "",
                "event_closed": is_closed,
                "status": market_status,
                "our_tmin_lfpb": "" if our_tmin is None else f"{our_tmin:.2f}",
                "our_bucket": our_bucket,
                "market_bucket_won": won_bucket,
                "wu_final": "not_visible_in_gamma",
                "match": match,
                "delta": "",
                "resolution_source": event.get("resolutionSource") or _first_resolution_source(markets),
                "winning_market_slug": winning_market_slug,
                "note": winning_note,
            }
        )
    return rows


def build_settlement_verdict(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    closed_rows = [row for row in rows if str(row.get("event_closed")) == "True" and row.get("market_bucket_won")]
    matched_rows = [row for row in closed_rows if row.get("match") == "yes"]
    mismatched_rows = [row for row in closed_rows if row.get("match") == "no"]
    exact_wu_rows = [row for row in closed_rows if _safe_float(row.get("wu_final")) is not None]
    deltas = [_safe_float(row.get("delta")) for row in closed_rows]
    deltas = [value for value in deltas if value is not None]

    if len(closed_rows) >= MIN_CONFIRMED_MARKETS and not mismatched_rows:
        status = "CONFIRMED"
        recommendation = "settlement blocker can be removed for LFPB bucket-level verification; exact WU numeric deltas remain separately tracked when visible"
    elif mismatched_rows:
        status = "CORRECTED"
        recommendation = "investigate mismatch and hold Paris Tmin below trading-ready"
    else:
        status = "PENDING"
        recommendation = "continue accumulating closed Paris Tmin markets"

    return {
        "status": status,
        "closed_count": len(closed_rows),
        "matched_count": len(matched_rows),
        "mismatch_count": len(mismatched_rows),
        "match_rate": None if not closed_rows else round(len(matched_rows) / len(closed_rows), 4),
        "exact_wu_count": len(exact_wu_rows),
        "avg_delta": None if not deltas else round(mean(deltas), 3),
        "needed_minimum": MIN_CONFIRMED_MARKETS,
        "target_count": TARGET_CONFIRMED_MARKETS,
        "recommendation": recommendation,
    }


def render_settlement_verdict(rows: Sequence[Dict[str, Any]], verdict: Dict[str, Any]) -> str:
    lines = [
        "# Paris Tmin Settlement Verification Verdict",
        "",
        f"Verdict: **{verdict.get('status')}**.",
        "",
        f"- Closed markets found: **{verdict.get('closed_count')}** / minimum **{verdict.get('needed_minimum')}**.",
        f"- Bucket matches: **{verdict.get('matched_count')}**.",
        f"- Mismatches: **{verdict.get('mismatch_count')}**.",
        f"- Match rate: **{_fmt_rate(verdict.get('match_rate'))}**.",
        f"- Exact WU final values visible in Gamma: **{verdict.get('exact_wu_count')}**.",
        f"- Average delta our_tmin vs WU final: **{verdict.get('avg_delta') if verdict.get('avg_delta') is not None else 'n/a'}**.",
        "",
        f"Recommendation: {verdict.get('recommendation')}.",
        "",
        "Current evidence:",
        "",
        "| Date | Our LFPB Tmin | Our bucket | Market won | Match | Status |",
        "| --- | ---: | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('date')} | {row.get('our_tmin_lfpb')} | {row.get('our_bucket')} | {row.get('market_bucket_won')} | {row.get('match')} | {row.get('status')} |"
        )
    lines.extend(
        [
            "",
            "Blocking note:",
            "",
            f"- The available Gamma series currently exposes **{verdict.get('closed_count')}** closed Paris Tmin events.",
            f"- The promotion gate needs at least **{verdict.get('needed_minimum')}** closed events with no bucket mismatch.",
            "- Gamma exposes the winning bucket through resolved YES/NO prices, but not the exact WU numeric final in the event payload. Exact WU-final delta remains pending unless a separate finalized WU scrape/export is added.",
            "",
            "Operational consequence:",
            "",
            "- Paris Tmin remains `TRADING-PILOT`, not `TRADING-READY`.",
            "- Do not remove the settlement blocker until the CSV contains at least 7 closed events with no bucket mismatch and no WU-final contradiction.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_paris_tmin_settlement_verification_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = repo_root or Path(".")
    archive_rows = load_csv_rows(root / PARIS_TMIN_ARCHIVE_PATH)
    events = load_series_events(root / PARIS_TMIN_SERIES_EVENTS_PATH)
    rows = build_paris_tmin_settlement_rows(archive_rows, events)
    verdict = build_settlement_verdict(rows)

    verification_path = root / PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH
    verdict_path = root / PARIS_TMIN_SETTLEMENT_VERDICT_PATH
    _write_csv(verification_path, rows)
    verdict_path.parent.mkdir(parents=True, exist_ok=True)
    verdict_path.write_text(render_settlement_verdict(rows, verdict), encoding="utf-8")
    return {
        "settlement_verification_path": verification_path,
        "settlement_verdict_path": verdict_path,
    }


def _winning_bucket_from_markets(markets: Sequence[Dict[str, Any]]) -> Tuple[str, str, str]:
    winners: List[Tuple[str, str]] = []
    for market in markets:
        yes_price = _yes_price_from_market(market)
        bucket = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if yes_price is not None and yes_price >= 0.99:
            winners.append((bucket, str(market.get("slug") or "")))
    winners.sort(key=lambda item: tmin_bucket_sort_key(item[0]))
    if len(winners) == 1:
        return winners[0][0], winners[0][1], "resolved_yes_price"
    if len(winners) > 1:
        return winners[0][0], winners[0][1], "multiple_resolved_yes_candidates"
    return "", "", "winner_not_resolved_or_event_open"


def _event_status(event: Dict[str, Any], won_bucket: str) -> str:
    if event.get("closed") and won_bucket:
        return "closed_resolved_bucket"
    if event.get("closed"):
        return "closed_no_winner_detected"
    if won_bucket:
        return "partially_resolved_event_open"
    return "open_or_pending"


def _first_resolution_source(markets: Sequence[Dict[str, Any]]) -> str:
    for market in markets:
        source = str(market.get("resolutionSource") or "")
        if source:
            return source
    return ""


def _yes_price_from_market(market: Dict[str, Any]) -> Optional[float]:
    outcomes = _json_list(market.get("outcomes"))
    prices = _json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return _safe_float(prices[idx] if idx < len(prices) else None)
    if prices:
        return _safe_float(prices[0])
    return _safe_float(market.get("lastTradePrice"))


def _json_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in {"M", "not_visible_in_gamma"}:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _fmt_rate(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "n/a"
    return f"{number * 100:.1f}%"


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


__all__ = [
    "MIN_CONFIRMED_MARKETS",
    "build_paris_tmin_settlement_rows",
    "build_settlement_verdict",
    "load_series_events",
    "render_settlement_verdict",
    "write_paris_tmin_settlement_verification_outputs",
]
