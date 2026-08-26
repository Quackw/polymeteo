from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: refresh Paris Tmin settlement/CLOB evidence without touching live runtime.

This module is intentionally evidence-only. It fetches public Polymarket Gamma
event payloads and CLOB price histories, stores raw snapshots, then regenerates
the existing Paris Tmin settlement and market-bias reports.
"""

import csv
import json
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from legacy.project_paris_tmin_market import normalize_tmin_market_label, tmin_bucket_sort_key
from legacy.project_paris_tmin_market_intelligence import write_paris_tmin_market_intelligence_outputs
from legacy.project_paris_tmin_settlement_verification import write_paris_tmin_settlement_verification_outputs
from core.project_runtime import fetch_text


GAMMA_API_BASE = "https://gamma-api.polymarket.com"
CLOB_API_BASE = "https://clob.polymarket.com"

RAW_DIR = Path("data/night_markets/paris/raw")
SERIES_EVENTS_PATH = RAW_DIR / "polymarket_paris_tmin_series_events.json"
CLOB_HISTORY_DIR = RAW_DIR / "clob_price_history"

SETTLEMENT_VERIFICATION_PATH = Path("reports/analysis/paris_tmin_settlement_verification.csv")
MARKET_ODDS_HISTORY_PATH = Path("reports/analysis/paris_tmin_market_odds_history.csv")
SETTLEMENT_PROGRESS_PATH = Path("reports/analysis/paris_settlement_progress.md")
DUAL_READINESS_PASSPORT_PATH = Path("reports/analysis/paris_dual_readiness_passport.md")
EVIDENCE_STATUS_PATH = Path("reports/analysis/paris_tmin_evidence_refresh_status.md")

FetchFn = Callable[[str], Optional[str]]


def refresh_paris_tmin_evidence(
    repo_root: Optional[Path] = None,
    *,
    dates: Optional[Sequence[date]] = None,
    fetcher: Optional[FetchFn] = None,
    overwrite_clob_history: bool = False,
) -> Dict[str, Any]:
    """Fetch available Paris Tmin evidence and regenerate analysis artifacts."""
    root = repo_root or Path(".")
    fetcher = fetcher or _default_fetcher
    event_dates = list(dates) if dates is not None else _default_event_dates(root)

    fetched_events = _fetch_events(root, event_dates, fetcher)
    events = _merge_events(load_local_events(root / SERIES_EVENTS_PATH), fetched_events)
    _write_json(root / SERIES_EVENTS_PATH, events)

    clob_result = fetch_missing_clob_histories(
        root,
        events,
        fetcher=fetcher,
        overwrite=overwrite_clob_history,
    )

    write_paris_tmin_settlement_verification_outputs(root)
    write_paris_tmin_market_intelligence_outputs(root)

    counts = build_evidence_counts(root)
    counts.update(
        {
            "events_fetched": len(fetched_events),
            "events_available": len(events),
            "clob_files_written": clob_result["written"],
            "clob_files_skipped": clob_result["skipped"],
            "clob_fetch_failed": clob_result["failed"],
        }
    )
    _write_progress(root, counts)
    _append_passport_update(root, counts)
    _write_status(root, counts)
    return counts


def load_local_events(path: Path) -> List[Dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("events"), list):
        return [item for item in payload["events"] if isinstance(item, dict)]
    return []


def fetch_missing_clob_histories(
    repo_root: Path,
    events: Sequence[Dict[str, Any]],
    *,
    fetcher: FetchFn,
    overwrite: bool = False,
) -> Dict[str, int]:
    written = 0
    skipped = 0
    failed = 0
    history_dir = repo_root / CLOB_HISTORY_DIR
    history_dir.mkdir(parents=True, exist_ok=True)

    for event in events:
        if not event.get("closed"):
            continue
        event_date = str(event.get("eventDate") or event.get("endDate") or "")[:10]
        if not event_date:
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, dict):
                continue
            slug = str(market.get("slug") or "")
            yes_token = _yes_token_id(market)
            if not slug or not yes_token:
                continue
            output_path = history_dir / f"{event_date}_{slug}_yes.json"
            if output_path.exists() and output_path.stat().st_size > 0 and not overwrite:
                skipped += 1
                continue
            start = _parse_time(market.get("gameStartTime")) or _parse_time(event.get("startDate"))
            end = _parse_time(market.get("closedTime")) or _parse_time(market.get("umaEndDate")) or _parse_time(event.get("closedTime")) or _parse_time(event.get("endDate"))
            if start is None or end is None:
                failed += 1
                continue
            url = _clob_history_url(yes_token, start, end + timedelta(hours=1))
            raw = fetcher(url)
            if not raw:
                failed += 1
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                failed += 1
                continue
            if not isinstance(payload, dict) or not isinstance(payload.get("history"), list):
                failed += 1
                continue
            _write_json(output_path, payload)
            written += 1
    return {"written": written, "skipped": skipped, "failed": failed}


def build_evidence_counts(repo_root: Path) -> Dict[str, Any]:
    settlement_rows = _read_csv(repo_root / SETTLEMENT_VERIFICATION_PATH)
    odds_rows = _read_csv(repo_root / MARKET_ODDS_HISTORY_PATH)
    closed_rows = [row for row in settlement_rows if row.get("status") == "closed_resolved_bucket"]
    matched_rows = [row for row in closed_rows if str(row.get("match")).lower() == "yes"]
    mismatched_rows = [row for row in closed_rows if str(row.get("match")).lower() == "no"]
    usable_clob_dates = sorted({row.get("date") for row in odds_rows if str(row.get("usable_for_bias")).lower() == "yes" and row.get("date")})
    readiness = "trading-ready" if len(matched_rows) >= 7 and len(usable_clob_dates) >= 10 and not mismatched_rows else "trading-pilot"
    return {
        "closed_count": len(closed_rows),
        "matched_count": len(matched_rows),
        "mismatch_count": len(mismatched_rows),
        "clob_usable_dates": len(usable_clob_dates),
        "clob_usable_date_list": ", ".join(usable_clob_dates),
        "readiness": readiness,
    }


def _default_event_dates(repo_root: Path) -> List[date]:
    events = load_local_events(repo_root / SERIES_EVENTS_PATH)
    values = sorted({_date_from_event(event) for event in events if _date_from_event(event) is not None})
    if values:
        return values
    today = datetime.now(timezone.utc).date()
    return [today - timedelta(days=offset) for offset in range(5, -2, -1)]


def _fetch_events(repo_root: Path, dates: Sequence[date], fetcher: FetchFn) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for target_date in dates:
        slug = paris_tmin_slug(target_date)
        url = f"{GAMMA_API_BASE}/events?slug={urllib.parse.quote(slug, safe='')}"
        raw = fetcher(url)
        if not raw:
            continue
        decoded = _decode_event_payload(raw)
        if not decoded:
            continue
        event = decoded[0]
        events.append(event)
        _write_json(repo_root / RAW_DIR / f"polymarket_paris_tmin_{target_date.isoformat()}_event.json", event)
    return events


def _merge_events(existing: Sequence[Dict[str, Any]], fetched: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_date: Dict[str, Dict[str, Any]] = {}
    for event in existing:
        event_date = str(event.get("eventDate") or event.get("endDate") or "")[:10]
        if event_date:
            by_date[event_date] = dict(event)
    for event in fetched:
        event_date = str(event.get("eventDate") or event.get("endDate") or "")[:10]
        if event_date:
            by_date[event_date] = dict(event)
    return [by_date[key] for key in sorted(by_date, reverse=True)]


def paris_tmin_slug(target_date: date) -> str:
    month = target_date.strftime("%B").lower()
    return f"lowest-temperature-in-paris-on-{month}-{target_date.day}-{target_date.year}"


def _decode_event_payload(raw: str) -> List[Dict[str, Any]]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        if isinstance(payload.get("events"), list):
            return [item for item in payload["events"] if isinstance(item, dict)]
        return [payload]
    return []


def _date_from_event(event: Dict[str, Any]) -> Optional[date]:
    text = str(event.get("eventDate") or event.get("endDate") or "")[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _yes_token_id(market: Dict[str, Any]) -> str:
    outcomes = _json_list(market.get("outcomes"))
    token_ids = _json_list(market.get("clobTokenIds") or market.get("tokenIds"))
    if not token_ids:
        return ""
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return str(token_ids[idx]) if idx < len(token_ids) else ""
    return str(token_ids[0])


def _clob_history_url(token_id: str, start: datetime, end: datetime) -> str:
    query = urllib.parse.urlencode(
        {
            "market": token_id,
            "startTs": int(start.timestamp()),
            "endTs": int(end.timestamp()),
            "fidelity": 60,
        }
    )
    return f"{CLOB_API_BASE}/prices-history?{query}"


def _parse_time(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    if " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    if text.endswith("+00"):
        text = f"{text}:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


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


def _read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _write_progress(repo_root: Path, counts: Dict[str, Any]) -> None:
    path = repo_root / SETTLEMENT_PROGRESS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "# Paris Settlement Progress",
                "",
                f"- Tmin settlement: `{counts['matched_count']}/{counts['closed_count']}` closed matches.",
                f"- Tmin settlement promotion gate: `{counts['matched_count']}/7`.",
                f"- Tmin CLOB usable dates: `{counts['clob_usable_dates']}/10`.",
                f"- CLOB dates: `{counts.get('clob_usable_date_list') or 'none'}`.",
                f"- Readiness: `{counts['readiness']}`.",
                "- Trading-ready requires BOTH settlement >=7/10 and CLOB >=10.",
                "- This refresh is report/data-only and does not change live trading logic.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _append_passport_update(repo_root: Path, counts: Dict[str, Any]) -> None:
    path = repo_root / DUAL_READINESS_PASSPORT_PATH
    text = path.read_text(encoding="utf-8") if path.exists() else "# Paris Dual Readiness Passport\n"
    marker = "\n## Paris Tmin Evidence Refresh\n"
    text = text.split(marker)[0].rstrip()
    update = "\n".join(
        [
            marker.strip(),
            "",
            f"- Closed settlement matches: `{counts['matched_count']}/{counts['closed_count']}`.",
            f"- Settlement gate progress: `{counts['matched_count']}/7`.",
            f"- CLOB gate progress: `{counts['clob_usable_dates']}/10`.",
            f"- Current status: `{counts['readiness']}`.",
            "- Promotion remains blocked unless both gates pass.",
        ]
    )
    path.write_text(text + "\n\n" + update + "\n", encoding="utf-8")


def _write_status(repo_root: Path, counts: Dict[str, Any]) -> None:
    path = repo_root / EVIDENCE_STATUS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "# Paris Tmin Evidence Refresh Status",
                "",
                f"- Gamma events fetched this run: `{counts['events_fetched']}`.",
                f"- Series events available: `{counts['events_available']}`.",
                f"- CLOB files written: `{counts['clob_files_written']}`.",
                f"- CLOB files skipped existing: `{counts['clob_files_skipped']}`.",
                f"- CLOB fetch failures: `{counts['clob_fetch_failed']}`.",
                f"- Settlement matches: `{counts['matched_count']}/{counts['closed_count']}`.",
                f"- CLOB usable dates: `{counts['clob_usable_dates']}/10`.",
                f"- Readiness: `{counts['readiness']}`.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=15,
        user_agent="PolymeteoParisTminEvidence/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="ParisTminEvidenceRefresh",
    )


__all__ = [
    "build_evidence_counts",
    "fetch_missing_clob_histories",
    "paris_tmin_slug",
    "refresh_paris_tmin_evidence",
]


if __name__ == "__main__":
    result = refresh_paris_tmin_evidence(Path("."))
    print(
        "Paris Tmin evidence refresh OK: "
        f"settlement={result['matched_count']}/{result['closed_count']} "
        f"clob={result['clob_usable_dates']}/10 "
        f"readiness={result['readiness']}"
    )
