#!/usr/bin/env python3
"""Offline three-contour accountant for concrete weather-market signals.

The input is JSONL containing one concrete side+bucket snapshot per line.
Every valid JSON object is retained in the census.  Execution and portfolio
decisions are annotations; neither is allowed to remove a census row.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from analysis.paper_signal_ledger import (  # noqa: E402
        PaperSignalLedger,
        allocation_event,
        census_event,
        conservation_report,
        execution_event,
    )
except ModuleNotFoundError:
    from paper_signal_ledger import (  # type: ignore[no-redef] # noqa: E402
        PaperSignalLedger,
        allocation_event,
        census_event,
        conservation_report,
        execution_event,
    )


SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "live_flags_changed": False,
    "risk_limits_changed": False,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at line {line_number}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"non-object JSONL row at line {line_number}")
            rows.append(row)
    return rows


def stream_fingerprint(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    rows = 0
    with path.open("rb") as stream:
        try:
            os.posix_fadvise(
                stream.fileno(), 0, 0, os.POSIX_FADV_SEQUENTIAL
            )
        except (AttributeError, OSError):
            pass
        drop_start = 0
        for line_number, raw in enumerate(stream, 1):
            digest.update(raw)
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"invalid JSONL at line {line_number}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"non-object JSONL row at line {line_number}")
            rows += 1
            current = stream.tell()
            if current - drop_start >= 8 * 1024 * 1024:
                try:
                    os.posix_fadvise(
                        stream.fileno(),
                        drop_start,
                        current - drop_start,
                        os.POSIX_FADV_DONTNEED,
                    )
                    drop_start = current
                except (AttributeError, OSError):
                    pass
    return digest.hexdigest(), rows


def _cursor_guard(path: Path, offset: int) -> str:
    if offset <= 0:
        return ""
    start = max(0, offset - 256)
    with path.open("rb") as stream:
        stream.seek(start)
        data = stream.read(offset - start)
    return hashlib.sha256(data).hexdigest()


def _float(row: dict[str, Any], *names: str) -> float | None:
    for name in names:
        value = row.get(name)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None
    return None


def _fee_for_fill(shares: float, price: float, rate: float) -> float:
    raw = shares * rate * price * (1.0 - price)
    if raw <= 0.0:
        return 0.0
    return max(round(raw, 5), 0.00001)


def _normalized_book_levels(
    levels: Any,
    *,
    side: str,
) -> tuple[list[tuple[float, float]], list[str]]:
    if not isinstance(levels, list) or not levels:
        return [], [f"full_{side}_book_missing"]
    normalized: list[tuple[float, float]] = []
    for level in levels:
        if not isinstance(level, dict):
            return [], [f"invalid_{side}_level"]
        price = _float(level, "price")
        available_shares = _float(level, "shares", "size")
        if (
            price is None
            or available_shares is None
            or not 0.0 < price <= 1.0
            or available_shares <= 0.0
        ):
            return [], [f"invalid_{side}_level"]
        normalized.append((price, available_shares))
    # Order-book APIs do not all guarantee the same wire ordering. Execution
    # must always consume the economically best level first.
    normalized.sort(key=lambda item: item[0], reverse=side == "bid")
    return normalized, []


def walk_one_usd_ask(
    levels: Any,
    *,
    fee_rate: float = 0.0,
) -> tuple[float | None, float, float, list[str]]:
    normalized, level_reasons = _normalized_book_levels(levels, side="ask")
    if level_reasons:
        return None, 0.0, 0.0, level_reasons
    remaining = 1.0
    shares = 0.0
    fees = 0.0
    for price, available_shares in normalized:
        if price >= 1.0:
            return None, 0.0, 0.0, ["invalid_ask_level"]
        spend = min(remaining, price * available_shares)
        filled = spend / price
        shares += filled
        fees += _fee_for_fill(filled, price, fee_rate)
        remaining -= spend
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None, shares, fees, ["insufficient_full_ask_book"]
    return 1.0 / shares, shares, fees, []


def walk_full_bid(
    levels: Any,
    *,
    shares: float,
    fee_rate: float = 0.0,
) -> tuple[float | None, float, list[str]]:
    normalized, level_reasons = _normalized_book_levels(levels, side="bid")
    if level_reasons:
        return None, 0.0, level_reasons
    remaining = shares
    proceeds = 0.0
    fees = 0.0
    for price, available_shares in normalized:
        filled = min(remaining, available_shares)
        proceeds += filled * price
        fees += _fee_for_fill(filled, price, fee_rate)
        remaining -= filled
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None, fees, ["insufficient_full_bid_book"]
    return proceeds / shares, fees, []


def census_payload(
    row: dict[str, Any], source_offset: int, *, cohort_id: str
) -> dict[str, Any]:
    interval = row.get("bucket_interval_market_unit") or {}
    raw_hash = hashlib.sha256(
        json.dumps(
            row, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    return {
        **row,
        "cohort_id": cohort_id,
        "raw_payload_hash": raw_hash,
        "layer": row.get("layer", 4),
        "generator": row.get("generator", "degree_transition"),
        "source_offset": row.get("source_offset"),
        "source_row_number": source_offset + 1,
        "source_event_id": row.get("source_event_id")
        or f"raw:{raw_hash}",
        "source_cutoff_utc": row.get("source_cutoff_utc")
        or row.get("captured_at_utc"),
        "emitted_at_utc": row.get("emitted_at_utc")
        or row.get("captured_at_utc")
        or row.get("source_cutoff_utc")
        or "unknown",
        "local_date": row.get("local_date") or row.get("market_date"),
        "market_id": row.get("market_id") or row.get("event_slug"),
        "unit": row.get("unit") or row.get("market_unit"),
        "bucket_low": row.get("bucket_low", interval.get("low")),
        "bucket_high": row.get("bucket_high", interval.get("high")),
        "strategy": row.get("strategy", "degree_transition_candidate"),
    }


def execution_assessment(
    census: dict[str, Any],
    *,
    min_shares: float,
) -> dict[str, Any]:
    displayed_ask = _float(census, "best_ask", "entry_price")
    ask_depth = _float(census, "ask_depth_usd")
    reasons: list[str] = []
    warnings: list[str] = []
    if census.get("fetch_status") not in (None, "ok"):
        reasons.append("fetch_not_ok")
    if not census.get("token_id"):
        reasons.append("token_id_missing")
    if not census.get("captured_at_utc"):
        reasons.append("quote_timestamp_missing")
    if not census.get("book_hash"):
        reasons.append("book_hash_missing")
    if displayed_ask is None:
        reasons.append("missing_ask")
    elif not 0.0 < displayed_ask < 1.0:
        reasons.append("invalid_ask")
    fee_rate = 0.0
    if census.get("fees_enabled") is None:
        # Degree-transition weather markets currently lack archived
        # feeSchedule metadata. Keep mechanical execution observable with the
        # documented weather fallback, but never call costs exact.
        fee_rate = 0.05
        warnings.append("weather_fee_schedule_unverified_fallback_0_05")
    elif census.get("fees_enabled") is True:
        schedule = census.get("fee_schedule")
        fee_rate_value = (
            _float(schedule, "taker_rate", "rate")
            if isinstance(schedule, dict)
            else None
        )
        if fee_rate_value is None or fee_rate_value < 0.0:
            reasons.append("fee_schedule_missing")
        else:
            fee_rate = fee_rate_value
    all_signals_fee = (
        _fee_for_fill(1.0 / displayed_ask, displayed_ask, fee_rate)
        if displayed_ask is not None and 0.0 < displayed_ask < 1.0
        else 0.0
    )
    average_entry, filled_shares, entry_fee, walk_reasons = walk_one_usd_ask(
        census.get("ask_levels"), fee_rate=fee_rate
    )
    reasons.extend(walk_reasons)
    if average_entry is not None and filled_shares < min_shares:
        reasons.append("minimum_shares_not_met")

    settlement = _float(census, "settlement_value")
    exit_price = _float(census, "exit_price")
    fee = entry_fee
    normalized_override = _float(census, "normalized_pnl_override_usd")
    official_settlement = (
        settlement is not None
        and (
            (
                census.get("official_result_confirmed") is True
                and census.get("local_day_finished") is True
            )
            or (
                census.get("market_closed") is True
                and census.get("uma_resolution_status") == "resolved"
            )
        )
    )
    if settlement is not None and not official_settlement:
        reasons.append("settlement_not_official")
        settlement = None
        normalized_override = None
    if exit_price is not None:
        walked_exit, exit_fee, bid_reasons = walk_full_bid(
            census.get("bid_levels"),
            shares=filled_shares,
            fee_rate=fee_rate,
        )
        reasons.extend(bid_reasons)
        exit_price = walked_exit
        fee += exit_fee
        if bid_reasons:
            normalized_override = None
    if reasons:
        status = "rejected"
    elif official_settlement:
        status = "closed"
    else:
        status = "executable"
    return execution_event(
        census["signal_id"],
        status=status,
        reasons=reasons,
        entry_price=average_entry,
        exit_price=exit_price,
        settlement_value=settlement,
        fee_usd=fee,
        quote_cutoff_utc=census.get("captured_at_utc"),
        ask_depth_usd=ask_depth,
        normalized_pnl_override_usd=normalized_override,
        all_signals_entry_price=displayed_ask,
        all_signals_fee_usd=all_signals_fee,
        cohort_id=census.get("cohort_id"),
        warnings=warnings,
    )


def build_events(
    rows: list[dict[str, Any]],
    *,
    portfolio_snapshot_id: str,
    min_shares: float = 5.0,
    cohort_id: str = "unverified",
    start_row_number: int = 0,
) -> list[dict[str, Any]]:
    """Create exactly one census, execution and allocation event per row."""

    prepared: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for offset, row in enumerate(rows, start=start_row_number):
        census = census_event(census_payload(row, offset, cohort_id=cohort_id))
        execution = execution_assessment(census, min_shares=min_shares)
        prepared.append((census, execution))

    events: list[dict[str, Any]] = []
    prepared.sort(
        key=lambda item: (
            str(item[0].get("emitted_at_utc") or ""),
            str(item[0]["signal_id"]),
        )
    )
    for census, execution in prepared:
        events.extend((census, execution))
        if execution["execution_status"] not in {"executable", "closed"}:
            allocation = 0.0
            reasons = ("not_executable_at_one_usd",)
        else:
            # Do not fabricate portfolio PnL from a flat snapshot file. A
            # causal allocator must model cash, open/close time, replacement,
            # and atomic pairs before any non-zero allocation is permitted.
            allocation = 0.0
            reasons = ("portfolio_lifecycle_not_implemented",)
        events.append(
            allocation_event(
                census["signal_id"],
                allocation_usd=allocation,
                reasons=reasons,
                portfolio_snapshot_id=portfolio_snapshot_id,
                normalized_pnl_usd=execution.get("normalized_pnl_usd"),
                cohort_id=cohort_id,
            )
        )
    return events


def _empty_accumulator() -> dict[str, Any]:
    return {
        "census": 0, "execution_assessed": 0, "allocation_assessed": 0,
        "all_pnl": 0.0, "executable_pnl": 0.0, "allocated_diag": 0.0,
        "all_largest_winner": 0.0,
        "executable_largest_winner": 0.0,
        "allocated_largest_winner": 0.0,
        "all_closed": 0, "executable_closed": 0,
        "missed_ids": [], "prevented_ids": [], "status_counts": {},
        "missed_profit": 0.0, "prevented_loss": 0.0,
        "event_coverage_ok": True,
    }


def _merge_batch(acc: dict[str, Any], batch: dict[str, Any]) -> None:
    for key, value in _empty_accumulator().items():
        acc.setdefault(key, value)
    acc["census"] += int(batch["census"])
    acc["execution_assessed"] += int(batch["execution_assessed"])
    acc["allocation_assessed"] += int(batch["allocation_assessed"])
    acc["all_pnl"] += float(batch["all_signals_normalized_one_usd_pnl"])
    acc["executable_pnl"] += float(batch["executable_normalized_one_usd_pnl"])
    acc["allocated_diag"] += float(
        batch.get("allocated_pnl_diagnostic_unverified") or 0.0
    )
    acc["all_largest_winner"] = max(
        float(acc["all_largest_winner"]),
        float(batch["all_signals_normalized_one_usd_pnl"])
        - float(batch["all_signals_without_largest_winner"]),
    )
    acc["executable_largest_winner"] = max(
        float(acc["executable_largest_winner"]),
        float(batch["executable_normalized_one_usd_pnl"])
        - float(batch["executable_without_largest_winner"]),
    )
    acc["allocated_largest_winner"] = max(
        float(acc["allocated_largest_winner"]),
        float(batch.get("allocated_pnl_diagnostic_unverified") or 0.0)
        - float(
            batch.get(
                "allocated_pnl_without_largest_winner_diagnostic_unverified"
            )
            or 0.0
        ),
    )
    acc["all_closed"] += int(batch["all_signals_closed_scored"])
    acc["executable_closed"] += int(batch["executable_closed_scored"])
    acc["event_coverage_ok"] = bool(
        acc["event_coverage_ok"] and batch["event_coverage_ok"]
    )
    acc["missed_ids"] = (
        acc["missed_ids"] + list(batch["missed_profitable_signal_ids"])
    )[-200:]
    acc["prevented_ids"] = (
        acc["prevented_ids"] + list(batch["prevented_nonprofitable_signal_ids"])
    )[-200:]
    acc["missed_profit"] += float(
        batch.get("missed_profit_diagnostic_usd_not_additive") or 0.0
    )
    acc["prevented_loss"] += float(
        batch.get("prevented_loss_diagnostic_usd_not_additive") or 0.0
    )
    for status, count in batch["execution_status_counts"].items():
        acc["status_counts"][status] = (
            int(acc["status_counts"].get(status, 0)) + int(count)
        )


def _report_from_accumulator(acc: dict[str, Any]) -> dict[str, Any]:
    for key, value in _empty_accumulator().items():
        acc.setdefault(key, value)
    census = int(acc["census"])
    return {
        "schema_version": "paper_signal_ledger_v2",
        "census": census,
        "census_event_count": census,
        "signal_id_collision_ids": [],
        "execution_assessed": int(acc["execution_assessed"]),
        "allocation_assessed": int(acc["allocation_assessed"]),
        "missing_execution_signal_ids": [],
        "missing_allocation_signal_ids": [],
        "orphan_execution_signal_ids": [],
        "orphan_allocation_signal_ids": [],
        "event_coverage_ok": bool(acc["event_coverage_ok"]),
        "conservation_ok": bool(acc["event_coverage_ok"]),
        "financial_claims_ready": False,
        "financial_claims_blockers": [
            "source_completeness_manifest_not_verified",
            "full_order_book_walk_not_verified",
            "chronological_portfolio_lifecycle_not_verified",
            "grouped_counterfactual_not_verified",
        ],
        "all_signals_closed_scored": int(acc["all_closed"]),
        "all_signals_unscored_or_open": census - int(acc["all_closed"]),
        "all_signals_outcome_coverage": round(
            int(acc["all_closed"]) / census if census else 0.0, 8
        ),
        "executable_closed_scored": int(acc["executable_closed"]),
        "execution_status_counts": dict(acc["status_counts"]),
        "all_signals_normalized_one_usd_pnl": round(float(acc["all_pnl"]), 8),
        "executable_normalized_one_usd_pnl": round(
            float(acc["executable_pnl"]), 8
        ),
        "normalized_one_usd_pnl": round(float(acc["executable_pnl"]), 8),
        "all_signals_without_largest_winner": round(
            float(acc["all_pnl"]) - float(acc["all_largest_winner"]), 8
        ),
        "executable_without_largest_winner": round(
            float(acc["executable_pnl"])
            - float(acc["executable_largest_winner"]),
            8,
        ),
        "allocated_pnl": None,
        "portfolio_pnl_usd": None,
        "allocated_pnl_diagnostic_unverified": round(
            float(acc["allocated_diag"]), 8
        ),
        "allocated_pnl_without_largest_winner_diagnostic_unverified": round(
            float(acc["allocated_diag"])
            - float(acc["allocated_largest_winner"]),
            8,
        ),
        "missed_profitable_signal_ids": list(acc["missed_ids"]),
        "prevented_nonprofitable_signal_ids": list(acc["prevented_ids"]),
        "missed_profit_diagnostic_usd_not_additive": round(
            float(acc["missed_profit"]), 8
        ),
        "prevented_loss_diagnostic_usd_not_additive": round(
            float(acc["prevented_loss"]), 8
        ),
    }


def _valid_incremental_state(state: Any) -> bool:
    if not isinstance(state, dict):
        return False
    required = {
        "device",
        "inode",
        "generation",
        "cohort_id",
        "offset",
        "rows_processed",
        "source_verified",
        "accumulator",
    }
    return required <= state.keys() and isinstance(state["accumulator"], dict)


def run(
    *,
    signals: Path,
    ledger_path: Path,
    report_path: Path,
    portfolio_snapshot_id: str,
    min_shares: float = 5.0,
    source_manifest: Path | None = None,
    state_path: Path | None = None,
    chunk_rows: int = 500,
    max_rows_per_run: int = 5_000,
) -> dict[str, Any]:
    if chunk_rows <= 0:
        raise ValueError("chunk_rows must be positive")
    if max_rows_per_run <= 0:
        raise ValueError("max_rows_per_run must be positive")
    source_hash, input_rows = stream_fingerprint(signals)
    source_completeness = {
        "provided": source_manifest is not None,
        "verified": False,
        "reasons": [],
    }
    manifest: dict[str, Any] = {}
    if source_manifest is not None:
        manifest = json.loads(source_manifest.read_text(encoding="utf-8"))
        expected_rows = manifest.get("emitted_rows")
        expected_sha256 = manifest.get("signals_sha256")
        if expected_rows != input_rows:
            source_completeness["reasons"].append("emitted_row_count_mismatch")
        if expected_sha256 != source_hash:
            source_completeness["reasons"].append("signals_sha256_mismatch")
        if not manifest.get("pre_filter_census"):
            source_completeness["reasons"].append("pre_filter_census_not_declared")
        source_completeness["verified"] = not source_completeness["reasons"]
        source_completeness["expected_rows"] = expected_rows
        source_completeness["actual_rows"] = input_rows
        source_completeness["actual_sha256"] = source_hash
        if not source_completeness["verified"]:
            raise ValueError(
                "source completeness manifest verification failed: "
                + ",".join(source_completeness["reasons"])
            )
    manifest_cohort = (
        str(manifest.get("cohort_id"))
        if source_completeness["verified"] and manifest.get("cohort_id")
        else None
    )
    state_file = state_path or report_path.with_suffix(report_path.suffix + ".state")
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        state = {}
    if not _valid_incremental_state(state):
        state = {}
    had_state = bool(state)
    stat = signals.stat()
    physical_source_same = (
        state.get("device") == stat.st_dev
        and state.get("inode") == stat.st_ino
    )
    state_manifest_cohort = state.get("source_manifest_cohort_id")
    if not state_manifest_cohort and manifest_cohort:
        state_manifest_cohort = str(state.get("cohort_id") or "").split(
            ":rollover:", 1
        )[0]
    logical_manifest_source_same = bool(
        source_completeness["verified"]
        and manifest_cohort
        and state_manifest_cohort == manifest_cohort
    )
    same_source = (
        (physical_source_same or logical_manifest_source_same)
        and int(state.get("offset", 0)) <= stat.st_size
        and bool(state.get("source_verified", False))
        == bool(source_completeness["verified"])
        and (not manifest_cohort or state_manifest_cohort == manifest_cohort)
        and (
            not state.get("cursor_guard")
            or state.get("cursor_guard")
            == _cursor_guard(signals, int(state.get("offset", 0)))
        )
    )
    if not same_source:
        generation = int(state.get("generation", 0)) + 1
        if manifest_cohort and not had_state:
            cohort_id = manifest_cohort
        elif manifest_cohort:
            cohort_id = f"{manifest_cohort}:rollover:{generation}"
        else:
            cohort_id = f"unverified:{stat.st_dev}:{stat.st_ino}:{generation}"
        state = {
            "schema_version": "paper_signal_accountant_state_v1",
            "device": stat.st_dev, "inode": stat.st_ino,
            "generation": generation, "cohort_id": cohort_id,
            "offset": 0, "rows_processed": 0,
            "cursor_guard": "",
            "source_verified": bool(source_completeness["verified"]),
            "source_manifest_cohort_id": manifest_cohort,
            "accumulator": _empty_accumulator(),
        }
    else:
        cohort_id = str(state["cohort_id"])
        state["schema_version"] = "paper_signal_accountant_state_v1"
        state["device"] = stat.st_dev
        state["inode"] = stat.st_ino
        state["source_manifest_cohort_id"] = manifest_cohort
    ledger = PaperSignalLedger(ledger_path)
    # A valid cursor means earlier source rows are already committed and this
    # run only appends later source rows.  Do not load the entire historical
    # ledger merely to prove that fact: on the VPS it can be gigabytes large
    # and would turn a small incremental reconciliation into a memory spike.
    # A source rollover is different: then we deliberately scan once to keep
    # event-level idempotency while rebuilding the cohort.
    known_event_ids = (
        set()
        if same_source
        else {str(event["event_id"]) for event in ledger.iter_events()}
    )
    appended_total = 0
    duplicates_total = 0
    pending: list[dict[str, Any]] = []
    row_number = int(state["rows_processed"])
    committed_offset = int(state["offset"])
    rows_processed_this_run = 0
    with signals.open("rb") as stream:
        stream.seek(committed_offset)
        while True:
            line_start = stream.tell()
            raw = stream.readline()
            if not raw or not raw.endswith(b"\n"):
                break
            committed_offset = stream.tell()
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f"invalid incremental JSONL after byte {line_start}"
                ) from exc
            if not isinstance(item, dict):
                raise ValueError("incremental JSONL row must be an object")
            pending.append(item)
            current_batch_limit = min(
                chunk_rows, max_rows_per_run - rows_processed_this_run
            )
            if len(pending) < current_batch_limit:
                continue
            events = build_events(
                pending, portfolio_snapshot_id=portfolio_snapshot_id,
                min_shares=min_shares, cohort_id=cohort_id,
                start_row_number=row_number,
            )
            append_result = ledger.append(
                events, known_event_ids=known_event_ids
            )
            appended_total += append_result.appended
            duplicates_total += append_result.duplicates
            _merge_batch(state["accumulator"], conservation_report(events))
            row_number += len(pending)
            rows_processed_this_run += len(pending)
            state["rows_processed"] = row_number
            state["offset"] = committed_offset
            state["cursor_guard"] = _cursor_guard(signals, committed_offset)
            atomic_json(state_file, state)
            pending = []
            if rows_processed_this_run >= max_rows_per_run:
                break
        if pending:
            events = build_events(
                pending, portfolio_snapshot_id=portfolio_snapshot_id,
                min_shares=min_shares, cohort_id=cohort_id,
                start_row_number=row_number,
            )
            append_result = ledger.append(
                events, known_event_ids=known_event_ids
            )
            appended_total += append_result.appended
            duplicates_total += append_result.duplicates
            _merge_batch(state["accumulator"], conservation_report(events))
            row_number += len(pending)
            rows_processed_this_run += len(pending)
            state["rows_processed"] = row_number
            state["offset"] = committed_offset
            state["cursor_guard"] = _cursor_guard(signals, committed_offset)
            atomic_json(state_file, state)
    accounting = _report_from_accumulator(state["accumulator"])
    if source_completeness["verified"]:
        accounting["financial_claims_blockers"] = [
            blocker
            for blocker in accounting["financial_claims_blockers"]
            if blocker != "source_completeness_manifest_not_verified"
        ]
    report = {
        **accounting,
        "generated_at_utc": utc_now(),
        "input_rows": input_rows,
        "events_appended": appended_total,
        "duplicate_events": duplicates_total,
        "source_completeness": source_completeness,
        "cohort_id": cohort_id,
        "cursor_offset": int(state["offset"]),
        "incremental_rows_processed": row_number,
        "rows_processed_this_run": rows_processed_this_run,
        "remaining_source_rows": max(0, input_rows - row_number),
        "ledger_scan_mode": "incremental_cursor" if same_source else "rollover_rebuild",
        "source_identity_mode": (
            "physical_inode"
            if physical_source_same
            else (
                "verified_manifest_cohort_and_cursor"
                if logical_manifest_source_same
                else "new_cohort"
            )
        ),
        "allocation_policy": {
            "name": "observation_only_until_causal_lifecycle",
            "research_signals_unlimited": True,
            "baseline_allocation_usd": 0.0,
            "five_usd_unlocked": False,
            "five_usd_gate": {
                "required_independent_closed": 20,
                "requires_positive_after_costs": True,
                "requires_positive_without_largest_winner": True,
                "requires_full_book_depth": True,
            },
        },
        "warning": (
            "experimental_event_coverage_only; financial claims remain blocked "
            "until source completeness, full book walks, lifecycle allocation, "
            "and grouped counterfactuals are verified"
        ),
        "safety": SAFETY,
    }
    atomic_json(report_path, report)
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--signals", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--portfolio-snapshot-id", required=True)
    parser.add_argument("--min-shares", type=float, default=5.0)
    parser.add_argument("--source-manifest", type=Path)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--chunk-rows", type=int, default=500)
    parser.add_argument("--max-rows-per-run", type=int, default=5_000)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = run(
        signals=args.signals,
        ledger_path=args.ledger,
        report_path=args.report,
        portfolio_snapshot_id=args.portfolio_snapshot_id,
        min_shares=args.min_shares,
        source_manifest=args.source_manifest,
        state_path=args.state,
        chunk_rows=args.chunk_rows,
        max_rows_per_run=args.max_rows_per_run,
    )
    print(
        "paper_signal_accountant "
        f"census={report['census']} event_coverage={report['event_coverage_ok']} "
        f"outcome_coverage={report['all_signals_outcome_coverage']} "
        "financial_claims_blocked=true"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
