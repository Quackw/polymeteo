#!/usr/bin/env python3
"""Append bucket quote history from the shared Polymarket connection cache.

Read-only recorder for Bucket Flip / printed bucket repricing research.  It
stores the full price path so later analysis can see moves like
0.25 -> 0.45 -> 0.80 instead of only the final 0.99 cache value.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_quote_history_recorder.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_quote_history_recorder.md"
HISTORY_DIR = data_file("polymarket_quote_history")
STATE_JSON = data_file("polymarket_quote_history_state.json")

DEFAULT_SLOT_SECONDS = 60


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> Optional[datetime]:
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


def slot_time(value: Any, *, slot_seconds: int = DEFAULT_SLOT_SECONDS) -> datetime:
    parsed = parse_dt(value) or datetime.now(timezone.utc)
    seconds = int(parsed.timestamp())
    slotted = seconds - (seconds % max(1, slot_seconds))
    return datetime.fromtimestamp(slotted, tz=timezone.utc).replace(microsecond=0)


def rows_from_cache(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def history_path_for(slot: datetime, *, history_dir: Path = HISTORY_DIR) -> Path:
    return history_dir / f"{slot.date().isoformat()}.jsonl"


def compact_row(row: Mapping[str, Any], *, observed_slot: datetime, generated_at_utc: str) -> Optional[Dict[str, Any]]:
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    side = str(row.get("side") or "").upper()
    bucket = safe_float(row.get("bucket_c"))
    price = safe_float(row.get("price"))
    if not icao or not local_date or side not in {"YES", "NO"} or bucket is None or price is None:
        return None
    bucket_int = int(round(bucket))
    quote_key = str(row.get("quote_key") or "|".join([icao, local_date, side, str(bucket_int)]))
    history_key = "|".join([observed_slot.isoformat(), quote_key])
    return {
        "history_key": history_key,
        "observed_at_utc": observed_slot.isoformat(),
        "cache_timestamp_utc": row.get("timestamp_utc") or generated_at_utc,
        "icao": icao,
        "city": row.get("city") or icao,
        "city_slug": row.get("city_slug"),
        "local_date": local_date,
        "market_unit": row.get("market_unit"),
        "bucket_c": bucket_int,
        "bucket_label": row.get("bucket_label"),
        "side": side,
        "price": round(price, 4),
        "yes_price": safe_float(row.get("yes_price")),
        "no_price": safe_float(row.get("no_price")),
        "token_id": row.get("token_id"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "event_slug": row.get("event_slug"),
        "event_url": row.get("event_url"),
        "market_slug": row.get("market_slug"),
        "quote_source": row.get("quote_source") or "polymarket_connection_hub",
    }


def append_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> int:
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


def load_seen_keys(state_json: Path) -> set[str]:
    state = read_json(state_json, {})
    keys = state.get("recent_history_keys") if isinstance(state, Mapping) else None
    return {str(key) for key in keys} if isinstance(keys, list) else set()


def save_seen_keys(state_json: Path, keys: Iterable[str], *, generated_at_utc: str, keep: int = 250_000) -> None:
    sorted_keys = sorted({str(key) for key in keys})
    if len(sorted_keys) > keep:
        sorted_keys = sorted_keys[-keep:]
    write_json(
        state_json,
        {
            "generated_at_utc": generated_at_utc,
            "recent_history_keys": sorted_keys,
            "recent_history_keys_count": len(sorted_keys),
        },
    )


def summarize(rows: Sequence[Mapping[str, Any]], appended: Sequence[Mapping[str, Any]], *, history_path: Path) -> Dict[str, Any]:
    return {
        "cache_rows": len(rows),
        "appended_rows": len(appended),
        "history_path": str(history_path),
        "by_side": dict(Counter(str(row.get("side") or "unknown") for row in appended)),
        "city_count": len({str(row.get("icao") or "") for row in appended if row.get("icao")}),
        "local_date_count": len({str(row.get("local_date") or "") for row in appended if row.get("local_date")}),
        "bucket_quote_count": len({str(row.get("history_key") or "") for row in appended}),
        "sample_cities": sorted({str(row.get("icao") or "") for row in appended if row.get("icao")})[:12],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymarket Quote History Recorder",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only quote history append**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cache rows scanned: **{summary.get('cache_rows')}**",
        f"- Rows appended: **{summary.get('appended_rows')}**",
        f"- City count appended: **{summary.get('city_count')}**",
        f"- By side: `{summary.get('by_side')}`",
        f"- History path: `{summary.get('history_path')}`",
        "",
        "## Recent Rows",
        "",
        "| Time | City | Date | Bucket | Side | Price |",
        "|---|---|---|---:|---|---:|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('observed_at_utc')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('local_date')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('side')} | {row.get('price')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    quote_cache_json: Path = QUOTE_CACHE_JSON,
    history_dir: Path = HISTORY_DIR,
    state_json: Path = STATE_JSON,
    generated_at_utc: Optional[str] = None,
    slot_seconds: int = DEFAULT_SLOT_SECONDS,
    append_enabled: bool = True,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    cache_payload = read_json(quote_cache_json, {})
    cache_rows = rows_from_cache(cache_payload if isinstance(cache_payload, Mapping) else {})
    observed_slot = slot_time(generated, slot_seconds=slot_seconds)
    candidates = [
        row
        for row in (compact_row(row, observed_slot=observed_slot, generated_at_utc=generated) for row in cache_rows)
        if row is not None
    ]
    seen = load_seen_keys(state_json)
    new_rows = [row for row in candidates if str(row.get("history_key") or "") not in seen]
    history_path = history_path_for(observed_slot, history_dir=history_dir)
    appended = append_jsonl(history_path, new_rows) if append_enabled else 0
    if append_enabled:
        save_seen_keys(state_json, [*seen, *(str(row.get("history_key") or "") for row in new_rows)], generated_at_utc=generated)
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "polymarket_quote_history_recorder",
        "read_only": True,
        "source_paths": {
            "quote_cache_json": str(quote_cache_json),
            "history_dir": str(history_dir),
            "state_json": str(state_json),
        },
        "summary": {
            "new_rows_appended": appended,
            **summarize(cache_rows, new_rows, history_path=history_path),
        },
        "rows": new_rows[:50],
    }
    return payload


def run_polymarket_quote_history_recorder(
    *,
    quote_cache_json: Path = QUOTE_CACHE_JSON,
    history_dir: Path = HISTORY_DIR,
    state_json: Path = STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload = build_payload(quote_cache_json=quote_cache_json, history_dir=history_dir, state_json=state_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_polymarket_quote_history_recorder()
    summary = payload.get("summary") or {}
    print(
        "polymarket_quote_history_recorder "
        f"appended={summary.get('new_rows_appended')} "
        f"cities={summary.get('city_count')} "
        f"history={summary.get('history_path')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
