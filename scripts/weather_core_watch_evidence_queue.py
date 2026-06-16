#!/usr/bin/env python3
"""Persist and score weather-core watch candidates against quote history.

The super-model edge audit can now mark rows as weather_core_watch_candidate:
weather looks interesting, but the full probability/live proof is not there yet.
This report turns those rows into a training queue and checks later quote history
to learn which watch shapes became bucket flips and which died.

Read-only: no orders, no live flags, no risk changes.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_HISTORY_DIR = BASE_DIR / "data" / "polymarket_quote_history"
QUEUE_JSONL = BASE_DIR / "data" / "weather_core_watch_evidence_queue.jsonl"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_watch_evidence_queue.md"

HELICOPTER_PRICE = 0.80
HELICOPTER_MOVE = 0.35
DEAD_MAX_PRICE = 0.25
MIN_FUTURE_POINTS = 2
FAST_RECHECK_LIMIT = 120


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def iter_jsonl(path: Path) -> Iterable[Mapping[str, Any]]:
    if not path.exists():
        return
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, Mapping):
                yield row


def logical_evidence_key(row: Mapping[str, Any]) -> str:
    bucket = safe_float(row.get("bucket_c"))
    bucket_text = "" if bucket is None else str(round(bucket, 6))
    return "|".join(
        [
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("strategy") or ""),
            str(row.get("side") or "").upper(),
            bucket_text,
        ]
    )


def append_jsonl_unique(path: Path, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    existing = {logical_evidence_key(row) for row in iter_jsonl(path)}
    appended: list[dict[str, Any]] = []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            evidence_key = logical_evidence_key(row)
            if not evidence_key or evidence_key in existing:
                continue
            payload = dict(row)
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            existing.add(evidence_key)
            appended.append(payload)
    return appended


def candidate_id(row: Mapping[str, Any], generated_at: str) -> str:
    return "|".join(
        [
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("strategy") or ""),
            str(row.get("side") or "").upper(),
            str(row.get("bucket_c") or ""),
        ]
    )


def compact_queue_rows(rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_key: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        key = logical_evidence_key(row)
        if not key:
            continue
        previous = by_key.get(key)
        if previous is None:
            by_key[key] = row
            continue
        previous_dt = parse_dt(previous.get("created_at_utc"))
        current_dt = parse_dt(row.get("created_at_utc"))
        if previous_dt is None or (current_dt is not None and current_dt < previous_dt):
            by_key[key] = row
    return list(by_key.values())


def extract_watch_candidates(super_model: Mapping[str, Any]) -> list[dict[str, Any]]:
    generated_at = str(super_model.get("generated_at_utc") or now_utc())
    out: list[dict[str, Any]] = []
    for row in super_model.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("super_model_verdict") != "weather_core_watch_candidate":
            continue
        evidence_id = candidate_id(row, generated_at)
        out.append(
            {
                "evidence_id": evidence_id,
                "created_at_utc": generated_at,
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": str(row.get("side") or "").upper(),
                "bucket_c": safe_float(row.get("bucket_c")),
                "entry_price": safe_float(row.get("market_price")),
                "model_probability": safe_float(row.get("model_probability")),
                "edge": safe_float(row.get("edge")),
                "model_probability_source": row.get("model_probability_source"),
                "source_grade": row.get("source_grade"),
                "city_readiness": row.get("city_readiness"),
                "next_action": row.get("next_action"),
            }
        )
    return out


def quote_history_paths(quote_history_dir: Path) -> list[Path]:
    return sorted(quote_history_dir.glob("*.jsonl"))


def build_quote_history_index(
    candidates: Iterable[Mapping[str, Any]],
    quote_history_dir: Path,
) -> dict[tuple[str, str, str, float], list[Mapping[str, Any]]]:
    wanted: set[tuple[str, str, str, float]] = set()
    for candidate in candidates:
        icao = str(candidate.get("icao") or "").upper()
        local_date = str(candidate.get("local_date") or "")
        side = str(candidate.get("side") or "").upper()
        bucket = safe_float(candidate.get("bucket_c"))
        if icao and local_date and side and bucket is not None:
            wanted.add((icao, local_date, side, round(bucket, 6)))
    indexed: dict[tuple[str, str, str, float], list[Mapping[str, Any]]] = {item: [] for item in wanted}
    if not wanted:
        return indexed
    wanted_dates = {item[1] for item in wanted}
    for path in quote_history_paths(quote_history_dir):
        if path.stem not in wanted_dates:
            continue
        for row in iter_jsonl(path):
            row_bucket = safe_float(row.get("bucket_c"))
            if row_bucket is None:
                continue
            row_key = (
                str(row.get("icao") or "").upper(),
                str(row.get("local_date") or ""),
                str(row.get("side") or "").upper(),
                round(row_bucket, 6),
            )
            if row_key in indexed:
                indexed[row_key].append(row)
    for value in indexed.values():
        value.sort(key=lambda row: str(row.get("observed_at_utc") or row.get("cache_timestamp_utc") or ""))
    return indexed


def matching_future_quotes(
    candidate: Mapping[str, Any],
    quote_index: Mapping[tuple[str, str, str, float], list[Mapping[str, Any]]],
) -> list[Mapping[str, Any]]:
    created_at = parse_dt(candidate.get("created_at_utc"))
    if created_at is None:
        return []
    icao = str(candidate.get("icao") or "").upper()
    local_date = str(candidate.get("local_date") or "")
    side = str(candidate.get("side") or "").upper()
    bucket = safe_float(candidate.get("bucket_c"))
    if not icao or not local_date or not side or bucket is None:
        return []
    row_key = (icao, local_date, side, round(bucket, 6))
    matches: list[Mapping[str, Any]] = []
    for row in quote_index.get(row_key, []):
        observed = parse_dt(row.get("observed_at_utc") or row.get("cache_timestamp_utc"))
        if observed is None or observed < created_at:
            continue
        matches.append(row)
    return matches


def score_candidate(
    candidate: Mapping[str, Any],
    quote_index: Mapping[tuple[str, str, str, float], list[Mapping[str, Any]]],
) -> dict[str, Any]:
    quotes = matching_future_quotes(candidate, quote_index)
    prices = [safe_float(row.get("price")) for row in quotes]
    prices = [price for price in prices if price is not None]
    entry = safe_float(candidate.get("entry_price"))
    if entry is None and prices:
        entry = prices[0]
    max_price = max(prices) if prices else None
    min_price = min(prices) if prices else None
    last_price = prices[-1] if prices else None
    move = (max_price - entry) if max_price is not None and entry is not None else None

    if len(prices) < MIN_FUTURE_POINTS:
        outcome = "pending_quote_path"
    elif max_price is not None and move is not None and max_price >= HELICOPTER_PRICE and move >= HELICOPTER_MOVE:
        outcome = "helicopter"
    elif max_price is not None and max_price <= DEAD_MAX_PRICE:
        outcome = "died"
    else:
        outcome = "developing_or_partial"

    return {
        **dict(candidate),
        "future_quote_points": len(prices),
        "entry_price_used": entry,
        "max_future_price": max_price,
        "min_future_price": min_price,
        "last_future_price": last_price,
        "move_from_entry_to_max": move,
        "outcome": outcome,
    }


def previous_scored_rows_by_key(previous_output_json: Path | None) -> dict[str, Mapping[str, Any]]:
    if previous_output_json is None:
        return {}
    payload = read_json(previous_output_json)
    out: dict[str, Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = logical_evidence_key(row)
        if key:
            out[key] = row
    return out


def generated_date(generated_at_utc: str) -> str:
    parsed = parse_dt(generated_at_utc)
    if parsed is None:
        return ""
    return parsed.date().isoformat()


def reusable_previous_score(row: Mapping[str, Any], *, current_utc_date: str) -> bool:
    outcome = str(row.get("outcome") or "")
    if outcome == "helicopter":
        return True
    local_date = str(row.get("local_date") or "")
    if outcome == "died" and local_date and current_utc_date and local_date < current_utc_date:
        return True
    return False


def unresolved_previous_score(row: Mapping[str, Any]) -> bool:
    return str(row.get("outcome") or "") in {"pending_quote_path", "developing_or_partial"}


def row_created_sort_key(row: Mapping[str, Any]) -> tuple[str, float]:
    return (
        str(row.get("created_at_utc") or ""),
        safe_float(row.get("edge")) or 0.0,
    )


def fast_score_keys(
    queue_rows: list[Mapping[str, Any]],
    *,
    previous_by_key: Mapping[str, Mapping[str, Any]],
    appended: list[Mapping[str, Any]],
    current_utc_date: str,
    fast_recheck_limit: int,
) -> set[str]:
    keys = {logical_evidence_key(row) for row in appended}
    keys.discard("")
    candidates: list[Mapping[str, Any]] = []
    for row in queue_rows:
        key = logical_evidence_key(row)
        previous = previous_by_key.get(key)
        local_date = str(row.get("local_date") or "")
        if previous is None:
            candidates.append(row)
            continue
        if unresolved_previous_score(previous) and (not local_date or not current_utc_date or local_date >= current_utc_date):
            candidates.append(row)
    for row in sorted(candidates, key=row_created_sort_key, reverse=True):
        if len(keys) >= fast_recheck_limit:
            break
        key = logical_evidence_key(row)
        if key:
            keys.add(key)
    return keys


def pending_placeholder(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        **dict(row),
        "future_quote_points": 0,
        "entry_price_used": safe_float(row.get("entry_price")),
        "max_future_price": None,
        "min_future_price": None,
        "last_future_price": None,
        "move_from_entry_to_max": None,
        "outcome": "pending_quote_path",
        "fast_placeholder": True,
    }


def build_payload(
    *,
    super_model_json: Path = ANALYSIS_DIR / "polymeteo_super_model_edge_audit.json",
    queue_jsonl: Path = QUEUE_JSONL,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    previous_output_json: Path | None = None,
    generated_at_utc: str | None = None,
    fast_mode: bool = False,
    fast_recheck_limit: int = FAST_RECHECK_LIMIT,
) -> dict[str, Any]:
    generated_at = generated_at_utc or now_utc()
    super_model = read_json(super_model_json)
    new_rows = extract_watch_candidates(super_model)
    appended = append_jsonl_unique(queue_jsonl, new_rows)
    raw_queue_rows = list(iter_jsonl(queue_jsonl))
    queue_rows = compact_queue_rows(raw_queue_rows)
    previous_by_key = previous_scored_rows_by_key(previous_output_json)
    current_utc_date = generated_date(generated_at)
    score_keys = (
        fast_score_keys(
            queue_rows,
            previous_by_key=previous_by_key,
            appended=appended,
            current_utc_date=current_utc_date,
            fast_recheck_limit=fast_recheck_limit,
        )
        if fast_mode
        else None
    )
    reused: list[Mapping[str, Any]] = []
    placeholders: list[Mapping[str, Any]] = []
    to_score: list[Mapping[str, Any]] = []
    for row in queue_rows:
        key = logical_evidence_key(row)
        previous = previous_by_key.get(key)
        if fast_mode and score_keys is not None and key not in score_keys:
            if previous is not None:
                reused.append(previous)
            else:
                placeholders.append(pending_placeholder(row))
        elif previous is not None and reusable_previous_score(previous, current_utc_date=current_utc_date):
            reused.append(previous)
        else:
            to_score.append(row)
    quote_index = build_quote_history_index(to_score, quote_history_dir)
    rescored = [score_candidate(row, quote_index) for row in to_score]
    scored = [*reused, *placeholders, *rescored]
    by_outcome = Counter(str(row.get("outcome")) for row in scored)
    by_strategy = Counter(str(row.get("strategy")) for row in scored)
    by_icao_helicopter = Counter(str(row.get("icao")) for row in scored if row.get("outcome") == "helicopter")
    top_helicopters = sorted(
        [row for row in scored if row.get("outcome") == "helicopter"],
        key=lambda row: safe_float(row.get("move_from_entry_to_max")) or 0.0,
        reverse=True,
    )[:20]
    top_pending = sorted(
        [row for row in scored if row.get("outcome") in {"pending_quote_path", "developing_or_partial"}],
        key=lambda row: safe_float(row.get("edge")) or 0.0,
        reverse=True,
    )[:20]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "generated_at": generated_at,
        "mode": "weather_core_watch_evidence_queue",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "queue_rows": len(scored),
        "helicopter_rows": by_outcome.get("helicopter", 0),
        "pending_or_developing_rows": by_outcome.get("pending_quote_path", 0) + by_outcome.get("developing_or_partial", 0),
        "summary": {
            "queue_rows": len(scored),
            "raw_queue_rows": len(raw_queue_rows),
            "deduped_queue_rows": len(queue_rows),
            "duplicate_rows_ignored": max(0, len(raw_queue_rows) - len(queue_rows)),
            "new_rows_appended": len(appended),
            "reused_previous_rows": len(reused),
            "fast_placeholder_rows": len(placeholders),
            "rescored_rows": len(rescored),
            "fast_mode": fast_mode,
            "fast_recheck_limit": fast_recheck_limit if fast_mode else None,
            "by_outcome": dict(by_outcome),
            "by_strategy": dict(by_strategy),
            "helicopters": by_outcome.get("helicopter", 0),
            "died": by_outcome.get("died", 0),
            "pending_or_developing": by_outcome.get("pending_quote_path", 0) + by_outcome.get("developing_or_partial", 0),
            "helicopter_icaos": dict(by_icao_helicopter),
        },
        "top_helicopters": top_helicopters,
        "top_pending": top_pending,
        "rows": scored,
        "thresholds": {
            "helicopter_price": HELICOPTER_PRICE,
            "helicopter_move": HELICOPTER_MOVE,
            "dead_max_price": DEAD_MAX_PRICE,
            "min_future_points": MIN_FUTURE_POINTS,
        },
        "source_paths": {
            "super_model_json": str(super_model_json),
            "queue_jsonl": str(queue_jsonl),
            "quote_history_dir": str(quote_history_dir),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Watch Evidence Queue",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. This is training/evidence, not execution.",
        "",
        "## Summary",
        "",
        f"- Queue rows: **{s.get('queue_rows')}**",
        f"- New rows appended: **{s.get('new_rows_appended')}**",
        f"- Helicopters: **{s.get('helicopters')}**",
        f"- Died: **{s.get('died')}**",
        f"- Pending/developing: **{s.get('pending_or_developing')}**",
        "",
        "## Top Helicopters",
        "",
    ]
    top = payload.get("top_helicopters")
    if isinstance(top, list) and top:
        for row in top[:10]:
            lines.append(
                "- "
                f"{row.get('icao')} {row.get('strategy')} {row.get('side')} {row.get('bucket_c')} "
                f"entry `{row.get('entry_price_used')}` -> max `{row.get('max_future_price')}` "
                f"move `{row.get('move_from_entry_to_max')}`"
            )
    else:
        lines.append("- No closed helicopter evidence yet.")
    lines.extend(["", "## Best Pending / Developing", ""])
    pending = payload.get("top_pending")
    if isinstance(pending, list) and pending:
        for row in pending[:10]:
            lines.append(
                "- "
                f"{row.get('outcome')} · {row.get('icao')} {row.get('strategy')} {row.get('side')} {row.get('bucket_c')} "
                f"price `{row.get('entry_price_used')}` edge `{row.get('edge')}` future_points `{row.get('future_quote_points')}`"
            )
    else:
        lines.append("- No pending rows.")
    return "\n".join(lines) + "\n"


def run_weather_core_watch_evidence_queue(
    *,
    super_model_json: Path = ANALYSIS_DIR / "polymeteo_super_model_edge_audit.json",
    queue_jsonl: Path = QUEUE_JSONL,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    fast_mode: bool = False,
) -> dict[str, Any]:
    payload = build_payload(
        super_model_json=super_model_json,
        queue_jsonl=queue_jsonl,
        quote_history_dir=quote_history_dir,
        previous_output_json=output_json,
        fast_mode=fast_mode,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast", action="store_true", help="rescore only new/recent unresolved rows and reuse previous output")
    args = parser.parse_args()
    payload = run_weather_core_watch_evidence_queue(fast_mode=args.fast)
    s = payload["summary"]
    print(
        "weather_core_watch_evidence_queue "
        f"queue={s['queue_rows']} new={s['new_rows_appended']} "
        f"helicopters={s['helicopters']} pending={s['pending_or_developing']} "
        f"fast={s['fast_mode']} rescored={s['rescored_rows']} reused={s['reused_previous_rows']}"
    )


if __name__ == "__main__":
    main()
