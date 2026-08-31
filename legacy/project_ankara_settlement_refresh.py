from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: Ankara Tmax settlement evidence refresh.

Report-only layer. It fetches public Polymarket Ankara Daily Weather events,
compares resolved buckets with the local LTAC archive reconstruction, and writes
settlement/readiness artifacts without touching live truth or trading logic.
"""

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from legacy.project_paris_tmin_evidence_refresh import GAMMA_API_BASE
from market.project_polymarket_client import normalize_temperature_outcome
from core.project_runtime import fetch_text


ANKARA_SERIES_URL = f"{GAMMA_API_BASE}/events?series_slug=ankara-daily-weather&limit=200"
RAW_EVENTS_PATH = Path("data/ankara/raw/polymarket_ankara_tmax_series_events.json")
RAW_EVENTS_DIR = Path("data/ankara/raw/polymarket_tmax_events")
LTAC_RAW_PATH = Path("data/ltac/raw/ltac_iem_asos_2023-04-16_2026-04-15.csv")
LTAC_SUPPLEMENTAL_RAW_PATHS = (
    Path("data/ltac/current/ltac_iem_recent_2026-04-14_2026-04-17.csv"),
    Path("data/ltac/raw/ltac_iem_asos_recent_2026-04-16_2026-04-28.csv"),
)

SETTLEMENT_VERIFICATION_PATH = Path("reports/analysis/ankara_settlement_verification.csv")
SETTLEMENT_CONTRACT_PATH = Path("reports/analysis/ankara_settlement_contract.md")
PASSPORT_PATH = Path("reports/analysis/ankara_unified_readiness_passport.md")
BLOCKERS_PATH = Path("reports/analysis/ankara_blockers.md")
STATUS_PATH = Path("reports/analysis/ankara_settlement_refresh_status.md")

FetchFn = Callable[[str], Optional[str]]


def refresh_ankara_settlement(repo_root: Optional[Path] = None, *, fetcher: Optional[FetchFn] = None) -> Dict[str, Any]:
    root = repo_root or Path(".")
    fetcher = fetcher or _default_fetcher
    events = fetch_ankara_series_events(fetcher)
    if events:
        _write_json(root / RAW_EVENTS_PATH, events)
        for event in events:
            slug = str(event.get("slug") or "")
            if slug:
                _write_json(root / RAW_EVENTS_DIR / f"{slug}.json", event)
    else:
        events = load_events(root / RAW_EVENTS_PATH)

    daily_tmax = build_ltac_daily_tmax(
        root / LTAC_RAW_PATH,
        supplemental_paths=[root / path for path in LTAC_SUPPLEMENTAL_RAW_PATHS],
    )
    rows = build_ankara_settlement_rows(events, daily_tmax)
    _write_csv(root / SETTLEMENT_VERIFICATION_PATH, rows)
    summary = summarize_settlement_rows(rows)
    write_ankara_settlement_reports(root, summary, rows)
    return summary


def fetch_ankara_series_events(fetcher: FetchFn) -> List[Dict[str, Any]]:
    raw = fetcher(ANKARA_SERIES_URL)
    if not raw:
        return []
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("events"), list):
        return [item for item in payload["events"] if isinstance(item, dict)]
    return []


def load_events(path: Path) -> List[Dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def build_ltac_daily_tmax(path: Path, supplemental_paths: Optional[Sequence[Path]] = None) -> Dict[str, float]:
    grouped: Dict[str, List[float]] = defaultdict(list)
    for candidate in [path, *(supplemental_paths or [])]:
        if not candidate.exists():
            continue
        with candidate.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                stamp = _parse_iem_valid(row.get("valid"))
                tmpf = _safe_float(row.get("tmpf"))
                if stamp is None or tmpf is None:
                    continue
                local_date = (stamp + timedelta(hours=3)).date().isoformat()
                grouped[local_date].append(round((tmpf - 32.0) * 5.0 / 9.0, 2))
    return {local_date: max(values) for local_date, values in grouped.items() if values}


def build_ankara_settlement_rows(events: Sequence[Dict[str, Any]], daily_tmax: Dict[str, float]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for event in sorted(events, key=lambda item: str(item.get("eventDate") or item.get("endDate") or item.get("slug") or "")):
        if not event.get("closed"):
            continue
        event_date = _event_date(event)
        if not event_date:
            continue
        won_bucket, winning_slug = _winning_bucket(event.get("markets") or [])
        source = str(event.get("resolutionSource") or _first_market_source(event.get("markets") or ""))
        tmax = daily_tmax.get(event_date)
        our_bucket = "" if tmax is None else str(int(round(tmax)))
        match = ""
        delta = ""
        if won_bucket and tmax is not None:
            match = "yes" if bucket_contains_value(won_bucket, tmax) else "no"
            if won_bucket.lstrip("≤≥").lstrip("-").isdigit():
                delta = round(int(round(tmax)) - int(won_bucket.lstrip("≤≥")), 2)
        rows.append(
            {
                "date": event_date,
                "event_slug": event.get("slug") or "",
                "event_closed": "yes",
                "resolution_source": source,
                "resolution_note_station": station_from_resolution_source(source),
                "our_tmax_ltac": "" if tmax is None else f"{tmax:.2f}",
                "our_bucket": our_bucket,
                "market_bucket_won": won_bucket,
                "match": match,
                "delta_bucket_minus_market": delta,
                "winning_market_slug": winning_slug,
                "local_archive_status": "found" if tmax is not None else "missing_for_date",
            }
        )
    return rows


def summarize_settlement_rows(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    comparable = [row for row in rows if row.get("market_bucket_won") and row.get("local_archive_status") == "found"]
    matches = [row for row in comparable if row.get("match") == "yes"]
    mismatches = [row for row in comparable if row.get("match") == "no"]
    ltac_source_rows = [row for row in rows if row.get("resolution_note_station") == "LTAC"]
    station_status = "CONFIRMED_SOURCE_LTAC" if ltac_source_rows else "UNKNOWN"
    match_rate = len(matches) / len(comparable) if comparable else 0.0
    if len(matches) >= 3 and match_rate >= 0.8:
        readiness = "trading-pilot"
        settlement_status = "CONFIRMED"
    elif comparable:
        readiness = "paper-trading-ready"
        settlement_status = "PENDING_RECONSTRUCTION_REVIEW"
    else:
        readiness = "paper-trading-ready"
        settlement_status = "PENDING_NO_COMPARABLE_SAMPLE"
    return {
        "events_closed": len(rows),
        "events_comparable": len(comparable),
        "matches": len(matches),
        "mismatches": len(mismatches),
        "match_rate": round(match_rate, 4) if comparable else "",
        "station_status": station_status,
        "settlement_status": settlement_status,
        "readiness": readiness,
    }


def write_ankara_settlement_reports(root: Path, summary: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> None:
    contract = root / SETTLEMENT_CONTRACT_PATH
    contract.parent.mkdir(parents=True, exist_ok=True)
    contract.write_text(
        "\n".join(
            [
                "# Ankara Settlement Contract",
                "",
                f"- Status: `{summary['settlement_status']}`.",
                f"- Settlement station evidence: `{summary['station_status']}`.",
                "- Resolution source observed: Weather Underground `LTAC` / Esenboğa Intl Airport when Gamma events are available.",
                f"- Closed events found: `{summary['events_closed']}`.",
                f"- Comparable LTAC rows: `{summary['events_comparable']}`.",
                f"- Bucket matches: `{summary['matches']}`.",
                f"- Bucket mismatches: `{summary['mismatches']}`.",
                f"- Match rate: `{summary['match_rate']}`.",
                f"- Readiness after settlement refresh: `{summary['readiness']}`.",
                "- This is report-level evidence only; no runtime settlement truth was changed.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    blockers = []
    if summary["readiness"] != "trading-pilot":
        blockers.append("settlement_sample_or_reconstruction_not_sufficient")
    if summary["mismatches"]:
        blockers.append("reconstruction_mismatches_need_casebook")
    if summary["events_comparable"] < summary["events_closed"]:
        blockers.append("local_ltac_archive_missing_recent_market_dates")
    (root / BLOCKERS_PATH).write_text(
        "\n".join(
            [
                "# Ankara Blockers",
                "",
                *[f"- `{item}`." for item in blockers],
                "" if blockers else "- No settlement blocker for `trading-pilot` in report layer; live use still requires manual review.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (root / PASSPORT_PATH).write_text(
        "\n".join(
            [
                "# Ankara Unified Readiness Passport",
                "",
                f"- Final readiness status: `{summary['readiness']}`.",
                f"- Settlement status: `{summary['settlement_status']}`.",
                f"- Settlement station: `{summary['station_status']}`.",
                f"- Evidence: `{summary['matches']}/{summary['events_comparable']}` comparable bucket matches.",
                "- Archive/model: LTAC archive and model artifacts remain support/paper inputs.",
                "- Allowed: report-layer paper/pilot analysis if manually reviewed.",
                "- Not allowed: auto-trading, live truth replacement, threshold changes, or alert expansion.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (root / STATUS_PATH).write_text(
        "\n".join(
            [
                "# Ankara Settlement Refresh Status",
                "",
                f"- Closed events found: `{summary['events_closed']}`.",
                f"- Comparable local rows: `{summary['events_comparable']}`.",
                f"- Matches: `{summary['matches']}`.",
                f"- Mismatches: `{summary['mismatches']}`.",
                f"- Readiness: `{summary['readiness']}`.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def bucket_contains_value(bucket: str, value_c: float) -> bool:
    label = _normalize_bucket_label(bucket)
    rounded = int(round(value_c))
    if label.startswith("≤"):
        return rounded <= int(label[1:])
    if label.startswith("≥"):
        return rounded >= int(label[1:])
    try:
        return rounded == int(label)
    except ValueError:
        return False


def station_from_resolution_source(source: str) -> str:
    text = str(source or "").upper()
    if "LTAC" in text:
        return "LTAC"
    if "ANKARA" in text or "ESENBO" in text:
        return "ANKARA_WU"
    return "UNKNOWN"


def _winning_bucket(markets: Sequence[Dict[str, Any]]) -> tuple[str, str]:
    winners: List[tuple[str, str]] = []
    for market in markets:
        if not isinstance(market, dict):
            continue
        price = _yes_price(market)
        if price is not None and price >= 0.99:
            label = _normalize_bucket_label(market.get("groupItemTitle") or market.get("question") or market.get("slug") or "")
            winners.append((label, str(market.get("slug") or "")))
    winners.sort(key=lambda item: _bucket_sort_key(item[0]))
    if len(winners) == 1:
        return winners[0]
    return "", ""


def _first_market_source(markets: Sequence[Dict[str, Any]]) -> str:
    for market in markets:
        if isinstance(market, dict) and market.get("resolutionSource"):
            return str(market.get("resolutionSource"))
    return ""


def _yes_price(market: Dict[str, Any]) -> Optional[float]:
    outcomes = _json_list(market.get("outcomes"))
    prices = _json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return _safe_float(prices[idx] if idx < len(prices) else None)
    return _safe_float(prices[0] if prices else market.get("lastTradePrice"))


def _event_date(event: Dict[str, Any]) -> str:
    explicit = str(event.get("eventDate") or "")[:10]
    if explicit:
        return explicit
    text = str(event.get("endDateIso") or event.get("endDate") or "")[:10]
    return text


def _parse_iem_valid(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _bucket_sort_key(bucket: str) -> tuple[int, int]:
    label = _normalize_bucket_label(bucket)
    if label.startswith("≤"):
        return (0, int(label[1:]))
    if label.startswith("≥"):
        return (2, int(label[1:]))
    try:
        return (1, int(label))
    except ValueError:
        return (9, 999)


def _normalize_bucket_label(bucket: Any) -> str:
    text = str(bucket or "").strip()
    if text.startswith("≤") or text.startswith("≥"):
        return text.replace("°C", "").strip()
    return normalize_temperature_outcome(text)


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
    try:
        if value in {None, "", "M"}:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: List[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=15,
        user_agent="PolymeteoAnkaraSettlement/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="AnkaraSettlementRefresh",
    )


__all__ = [
    "bucket_contains_value",
    "build_ankara_settlement_rows",
    "build_ltac_daily_tmax",
    "refresh_ankara_settlement",
    "summarize_settlement_rows",
]


if __name__ == "__main__":
    result = refresh_ankara_settlement(Path("."))
    print(
        "Ankara settlement refresh OK: "
        f"matches={result['matches']}/{result['events_comparable']} "
        f"closed={result['events_closed']} "
        f"readiness={result['readiness']}"
    )
