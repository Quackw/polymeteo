#!/usr/bin/env python3
"""Causal replay for post-peak upper-NO v11 without settlement look-ahead."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from core.post_peak_upper_no_v11 import build_v11_case_observation  # noqa: E402


DEFAULT_BOOKS = (
    ROOT / "outputs/temperature_ladder_books/books_2026-08-01.jsonl",
    ROOT / "outputs/temperature_ladder_books/books_2026-08-02.jsonl",
    ROOT / "outputs/temperature_ladder_books/books_2026-08-03.jsonl",
)
DEFAULT_TIMING = ROOT / "outputs/peak_timing_shadow_v2/journal.jsonl"
DEFAULT_SETTLEMENT = ROOT / "outputs/pair_market_settlement_cache.json"
DEFAULT_OUTPUT = ROOT / "outputs/post_peak_upper_no_v11_replay/report.json"


def parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def timing_index(path: Path) -> dict[tuple[str, str], list[tuple[datetime, dict[str, Any]]]]:
    result: dict[tuple[str, str], list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    try:
        stream = path.open(encoding="utf-8")
    except OSError:
        return result
    with stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            station = str(row.get("station") or "").upper()
            local_date = str(row.get("local_date") or "")
            known_at = parse_time(row.get("as_of_utc"))
            if station and local_date and known_at is not None:
                compact = {
                    key: row.get(key)
                    for key in (
                        "schema_version",
                        "station",
                        "settlement_station",
                        "local_date",
                        "as_of_utc",
                        "source_cutoff_utc",
                        "timezone_status",
                        "fallback_used",
                        "weather_context_usable",
                        "phase",
                        "watch_status",
                        "fifth_layer_verdict",
                        "uncertainty_reasons",
                        "timing_anomalies",
                        "minutes_to_peak",
                        "expected_peak_local",
                        "historical_peak_range_local",
                        "weather_recorded_at_utc",
                    )
                }
                result[(station, local_date)].append((known_at, compact))
    for rows in result.values():
        rows.sort(key=lambda item: item[0])
    return result


def latest_timing(
    index: dict[tuple[str, str], list[tuple[datetime, dict[str, Any]]]],
    *,
    station: str,
    local_date: str,
    not_after: datetime | None,
) -> dict[str, Any] | None:
    if not_after is None:
        return None
    selected = None
    for known_at, row in index.get((station.upper(), local_date), []):
        if known_at > not_after:
            break
        selected = row
    return selected


def iter_book_groups(paths: Iterable[Path]) -> Iterable[list[dict[str, Any]]]:
    current_generation: str | None = None
    generation_rows: list[dict[str, Any]] = []

    def split_generation(rows: list[dict[str, Any]]) -> Iterable[list[dict[str, Any]]]:
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            key = (
                str(row.get("icao") or "").upper(),
                str(row.get("local_date") or ""),
            )
            if all(key):
                grouped[key].append(row)
        for key in sorted(grouped):
            yield grouped[key]

    for path in paths:
        try:
            stream = path.open(encoding="utf-8")
        except OSError:
            continue
        with stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                generation = str(row.get("capture_generation_id") or "")
                if not generation:
                    continue
                if current_generation is None:
                    current_generation = generation
                if generation != current_generation:
                    yield from split_generation(generation_rows)
                    generation_rows = []
                    current_generation = generation
                generation_rows.append(row)
    if generation_rows:
        yield from split_generation(generation_rows)


def settlement_index(cache: Any) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for event_slug, event in (cache.items() if isinstance(cache, dict) else []):
        if not isinstance(event, dict) or event.get("resolution_status") != "resolved":
            continue
        official = event.get("official_result_confirmed") is True and event.get("local_day_finished") is True
        if not official and not event.get("closed_time"):
            continue
        for token_id, value in (event.get("token_settlements") or {}).items():
            index[str(token_id)] = {
                "final_value_per_share": float(value),
                "event_slug": event_slug,
                "confirmation_basis": "official_source_and_exchange" if official else "polymarket_resolved_closed",
            }
    return index


def compact_selection(case: dict[str, Any]) -> dict[str, Any]:
    selection = case.get("single_monetary_paper_selection") or {}
    alternative = (case.get("alternatives") or {}).get("higher_step_1_no") or {}
    execution = alternative.get("execution") or {}
    timing = case.get("timing_assessment") or {}
    contract = ((case.get("source_assessment") or {}).get("station_contract")) or {}
    return {
        "position_key": f"{contract.get('settlement_station') or case.get('icao')}|{case.get('market_date')}",
        "icao": case.get("icao"),
        "market_date": case.get("market_date"),
        "capture_generation_id": case.get("capture_generation_id"),
        "capture_at_utc": (alternative.get("book_snapshot") or {}).get("captured_at_utc"),
        "token_id": selection.get("token_id"),
        "bucket": selection.get("bucket"),
        "side": selection.get("side"),
        "entry_price": execution.get("average_executable_ask"),
        "entry_fee_usd": execution.get("entry_fee_usd"),
        "stake_usd": execution.get("stake_usd"),
        "shares": execution.get("shares"),
        "entry_bid_depth_usd": execution.get("bid_depth_usd"),
        "entry_ask_depth_usd": execution.get("ask_depth_usd"),
        "entry_spread": execution.get("spread"),
        "immediate_exit_pnl_usd": execution.get("immediate_exit_pnl_usd"),
        "running_daily_max_c": contract.get("market_running_daily_max_c"),
        "bucket_rule": contract.get("bucket_rule"),
        "timing_as_of_utc": timing.get("as_of_utc"),
        "timing_source_cutoff_utc": timing.get("source_cutoff_utc"),
        "peak_phase": timing.get("phase"),
        "weather_verdict": timing.get("fifth_layer_verdict"),
        "all_observations_retained": True,
    }


def replay(
    *,
    book_paths: Iterable[Path],
    timing_path: Path,
    settlement_path: Path,
    stake_usd: float,
    fee_rate: float,
) -> dict[str, Any]:
    timings = timing_index(timing_path)
    selected: dict[str, dict[str, Any]] = {}
    reason_counts: Counter[str] = Counter()
    observations = generations = 0
    for rows in iter_book_groups(book_paths):
        generations += 1
        observations += len(rows)
        first = rows[0]
        capture_at = max((parse_time(row.get("captured_at_utc")) for row in rows), default=None, key=lambda value: value or datetime.min.replace(tzinfo=timezone.utc))
        timing = latest_timing(
            timings,
            station=str(first.get("icao") or ""),
            local_date=str(first.get("local_date") or ""),
            not_after=capture_at,
        )
        case = build_v11_case_observation(
            rows,
            peak_timing=timing,
            stake_usd=stake_usd,
            fee_rate=fee_rate,
        )
        reason_counts.update(case.get("paper_candidate_reasons") or [])
        if case.get("single_monetary_paper_selection") is None:
            continue
        compact = compact_selection(case)
        selected.setdefault(compact["position_key"], compact)

    settlements = settlement_index(read_json(settlement_path, {}))
    closed: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    for position in selected.values():
        settlement = settlements.get(str(position.get("token_id") or ""))
        if settlement is None:
            active.append(position)
            continue
        shares = float(position.get("shares") or 0.0)
        stake = float(position.get("stake_usd") or 0.0)
        fee = float(position.get("entry_fee_usd") or 0.0)
        final_value = float(settlement["final_value_per_share"])
        pnl = shares * final_value - stake - fee
        closed.append({
            **position,
            "final_value_per_share": final_value,
            "hold_pnl_after_entry_costs_usd": round(pnl, 6),
            "settlement_evidence": settlement,
        })
    pnl = [float(row["hold_pnl_after_entry_costs_usd"]) for row in closed]
    largest = max(pnl, default=0.0)
    without_largest = list(pnl)
    if without_largest:
        without_largest.remove(largest)
    dates = sorted({str(row.get("market_date")) for row in closed})
    return {
        "schema_version": "post_peak_upper_no_v11_causal_replay_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "causal_contract": {
            "timing_not_after_book_capture": True,
            "weather_and_book_choose_before_settlement": True,
            "settlement_used_only_for_scoring": True,
            "first_ready_position_per_station_date": True,
            "market_probability_used": False,
        },
        "summary": {
            "capture_generations": generations,
            "observations_preserved": observations,
            "selected_positions": len(selected),
            "active": len(active),
            "officially_closed": len(closed),
            "wins": sum(value > 0.0 for value in pnl),
            "losses": sum(value <= 0.0 for value in pnl),
            "hold_pnl_after_entry_costs_usd": round(sum(pnl), 6),
            "largest_winner_usd": round(largest, 6),
            "pnl_without_largest_winner_usd": round(sum(without_largest), 6),
            "independent_days": len(dates),
            "market_dates": dates,
            "top_observation_only_reasons": reason_counts.most_common(20),
        },
        "closed_positions": closed,
        "active_positions": active,
        "decision_influence": False,
        "safety": {
            "paper_only": True,
            "telegram_sent": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--book", type=Path, action="append", dest="books")
    parser.add_argument("--timing-journal", type=Path, default=DEFAULT_TIMING)
    parser.add_argument("--settlement-cache", type=Path, default=DEFAULT_SETTLEMENT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    payload = replay(
        book_paths=tuple(args.books or DEFAULT_BOOKS),
        timing_path=args.timing_journal,
        settlement_path=args.settlement_cache,
        stake_usd=args.stake_usd,
        fee_rate=args.fee_rate,
    )
    atomic_json(args.output, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
