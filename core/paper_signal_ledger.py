"""Append-only accounting primitives for three paper-signal contours.

The ledger deliberately separates:

* census: every generated signal, before gates and ranking;
* execution: an independent, normalized USD 1 executable-shadow result;
* allocation: the counterfactual portfolio decision (USD 0/1/2/5).

This module has no trading, Telegram, live, or risk-side effects.
"""

from __future__ import annotations

import hashlib
import json
import os
import fcntl
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping


SCHEMA = "paper_signal_ledger_v2"
EVENT_TYPES = {"census", "execution", "allocation"}
ALLOWED_ALLOCATIONS = {0.0, 1.0, 2.0, 5.0}


def _canonical(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _digest(prefix: str, payload: Mapping[str, Any]) -> str:
    encoded = _canonical(payload).encode("utf-8")
    return f"{prefix}_{hashlib.sha256(encoded).hexdigest()[:24]}"


def opportunity_id(signal: Mapping[str, Any]) -> str:
    """Stable identity for one market hypothesis across repeated snapshots."""

    identity = {
        "layer": signal.get("layer"),
        "generator": signal.get("generator"),
        "icao": str(signal.get("icao") or "").upper(),
        "local_date": signal.get("local_date"),
        "market_id": signal.get("market_id"),
        "token_id": signal.get("token_id"),
        "strategy": signal.get("strategy"),
        "side": str(signal.get("side") or "").upper(),
        "bucket_low": signal.get("bucket_low"),
        "bucket_high": signal.get("bucket_high"),
        "unit": str(signal.get("unit") or "").upper(),
    }
    return _digest("opp", identity)


def signal_id(signal: Mapping[str, Any]) -> str:
    """Stable identity for one emitted snapshot of a market hypothesis."""

    identity = {
        "opportunity_id": opportunity_id(signal),
        "cohort_id": signal.get("cohort_id"),
        "source_locator": signal.get("source_event_id")
        if signal.get("source_event_id") is not None
        else signal.get("source_offset"),
        "source_row_number": signal.get("source_row_number"),
        "raw_payload_hash": signal.get("raw_payload_hash"),
        "source_cutoff_utc": signal.get("source_cutoff_utc"),
        "emitted_at_utc": signal.get("emitted_at_utc"),
    }
    return _digest("sig", identity)


def _event(event_type: str, signal_key: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unsupported event type: {event_type}")
    body = dict(payload)
    event_key = _digest(
        "evt",
        {"event_type": event_type, "signal_id": signal_key, "payload": body},
    )
    return {
        **body,
        "schema_version": SCHEMA,
        "event_id": event_key,
        "event_type": event_type,
        "signal_id": signal_key,
    }


def census_event(signal: Mapping[str, Any]) -> dict[str, Any]:
    """Create the immutable pre-filter census event."""

    payload = dict(signal)
    payload["icao"] = str(payload.get("icao") or "").upper()
    payload["side"] = str(payload.get("side") or "").upper()
    payload["unit"] = str(payload.get("unit") or "").upper()
    payload["opportunity_id"] = opportunity_id(payload)
    key = signal_id(payload)
    return _event("census", key, payload)


def execution_event(
    signal_key: str,
    *,
    status: str,
    reasons: Iterable[str] = (),
    entry_price: float | None = None,
    exit_price: float | None = None,
    settlement_value: float | None = None,
    fee_usd: float = 0.0,
    quote_cutoff_utc: str | None = None,
    ask_depth_usd: float | None = None,
    normalized_pnl_override_usd: float | None = None,
    all_signals_entry_price: float | None = None,
    all_signals_fee_usd: float | None = None,
    cohort_id: str | None = None,
    warnings: Iterable[str] = (),
) -> dict[str, Any]:
    """Record the fixed USD 1 executable-shadow assessment and result."""

    if status not in {"pending", "executable", "rejected", "closed"}:
        raise ValueError(f"unsupported execution status: {status}")
    if not math.isfinite(float(fee_usd)) or float(fee_usd) < 0.0:
        raise ValueError("fee_usd must be finite and non-negative")
    if normalized_pnl_override_usd is not None and not math.isfinite(
        float(normalized_pnl_override_usd)
    ):
        raise ValueError("normalized PnL override must be finite")
    value = settlement_value if settlement_value is not None else exit_price
    all_price = (
        all_signals_entry_price
        if all_signals_entry_price is not None
        else entry_price
    )
    all_signals_pnl = None
    all_fee = fee_usd if all_signals_fee_usd is None else all_signals_fee_usd
    if not math.isfinite(float(all_fee)) or float(all_fee) < 0.0:
        raise ValueError("all-signals fee must be finite and non-negative")
    if (
        all_signals_pnl is None
        and all_price is not None
        and 0.0 < all_price < 1.0
        and value is not None
    ):
        if not 0.0 <= value <= 1.0:
            raise ValueError("exit or settlement value must be between zero and one")
        all_signals_pnl = (1.0 / all_price) * value - 1.0 - all_fee
    normalized_pnl = None
    if status == "closed":
        normalized_pnl = (
            float(normalized_pnl_override_usd)
            if normalized_pnl_override_usd is not None
            else (
                (1.0 / entry_price) * value - 1.0 - fee_usd
                if entry_price is not None
                and 0.0 < entry_price < 1.0
                and value is not None
                else None
            )
        )
    if status == "closed" and normalized_pnl is None:
        raise ValueError(
            "closed execution requires a valid entry and exit/settlement value"
        )
    return _event(
        "execution",
        signal_key,
        {
            "execution_status": status,
            "cohort_id": cohort_id,
            "reasons": sorted({str(reason) for reason in reasons}),
            "warnings": sorted({str(warning) for warning in warnings}),
            "normalized_stake_usd": 1.0,
            "entry_price": entry_price,
            "exit_price": exit_price,
            "settlement_value": settlement_value,
            "fee_usd": fee_usd,
            "quote_cutoff_utc": quote_cutoff_utc,
            "ask_depth_usd": ask_depth_usd,
            "all_signals_normalized_pnl_usd": all_signals_pnl,
            "normalized_pnl_usd": normalized_pnl,
            "normalized_pnl_override_used": normalized_pnl_override_usd is not None,
            "all_signals_entry_price": all_signals_entry_price,
            "all_signals_fee_usd": all_signals_fee_usd,
        },
    )


def allocation_event(
    signal_key: str,
    *,
    allocation_usd: float,
    reasons: Iterable[str] = (),
    portfolio_snapshot_id: str,
    normalized_pnl_usd: float | None = None,
    cohort_id: str | None = None,
) -> dict[str, Any]:
    """Record an explicit USD 0/1/2/5 portfolio allocation."""

    allocation = float(allocation_usd)
    reason_values = sorted({str(reason) for reason in reasons})
    if allocation not in ALLOWED_ALLOCATIONS:
        raise ValueError("allocation must be one of 0, 1, 2, or 5 USD")
    allocated_pnl = (
        normalized_pnl_usd * allocation
        if normalized_pnl_usd is not None
        else None
    )
    if allocation == 0.0 and not reason_values:
        raise ValueError("zero allocation requires an explicit reason")
    return _event(
        "allocation",
        signal_key,
        {
            "allocation_usd": allocation,
            "cohort_id": cohort_id,
            "reasons": reason_values,
            "portfolio_snapshot_id": portfolio_snapshot_id,
            "normalized_pnl_usd": normalized_pnl_usd,
            "allocated_pnl_usd": allocated_pnl,
        },
    )


@dataclass
class AppendResult:
    appended: int
    duplicates: int


class PaperSignalLedger:
    """Small append-only JSONL writer with event-level idempotency."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def read(self) -> list[dict[str, Any]]:
        return list(self.iter_events())

    def iter_events(self):
        """Yield committed events without loading the ledger into memory."""
        if not self.path.exists():
            return
        with self.path.open("rb") as stream:
            line_number = 0
            while True:
                raw_line = stream.readline()
                if not raw_line:
                    break
                line_number += 1
                if not raw_line.endswith(b"\n"):
                    break
                try:
                    line = raw_line.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ValueError(
                        f"invalid ledger UTF-8 at line {line_number}"
                    ) from exc
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"invalid ledger JSON at line {line_number}"
                    ) from exc
                if not isinstance(row, dict) or not row.get("event_id"):
                    raise ValueError(f"invalid ledger event at line {line_number}")
                yield row

    def append(
        self,
        events: Iterable[Mapping[str, Any]],
        *,
        known_event_ids: set[str] | None = None,
    ) -> AppendResult:
        incoming = [dict(event) for event in events]
        if not incoming:
            return AppendResult(0, 0)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        lock_descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
            if self.path.exists():
                with self.path.open("r+b") as stream:
                    stream.seek(0, os.SEEK_END)
                    size = stream.tell()
                    if size:
                        stream.seek(-1, os.SEEK_END)
                        complete = stream.read(1) == b"\n"
                    else:
                        complete = True
                    if not complete:
                        keep = 0
                        cursor = size
                        while cursor > 0:
                            start = max(0, cursor - 8192)
                            stream.seek(start)
                            chunk = stream.read(cursor - start)
                            index = chunk.rfind(b"\n")
                            if index >= 0:
                                keep = start + index + 1
                                break
                            cursor = start
                        stream.truncate(keep)
                        stream.flush()
                        os.fsync(stream.fileno())
            if known_event_ids is None:
                incoming_ids = {
                    str(event.get("event_id") or "") for event in incoming
                }
                known: set[str] = set()
                for row in self.iter_events():
                    event_id = str(row["event_id"])
                    if event_id in incoming_ids:
                        known.add(event_id)
                        if len(known) == len(incoming_ids):
                            break
            else:
                known = known_event_ids
            new_rows: list[dict[str, Any]] = []
            duplicates = 0
            for event in incoming:
                event_id = str(event.get("event_id") or "")
                if (
                    event.get("schema_version") != SCHEMA
                    or event.get("event_type") not in EVENT_TYPES
                    or not event_id
                    or not event.get("signal_id")
                ):
                    raise ValueError("invalid ledger event")
                if event_id in known:
                    duplicates += 1
                    continue
                known.add(event_id)
                new_rows.append(event)
            if new_rows:
                descriptor = os.open(
                    self.path,
                    os.O_APPEND | os.O_CREAT | os.O_WRONLY,
                    0o600,
                )
                try:
                    for row in new_rows:
                        data = (_canonical(row) + "\n").encode("utf-8")
                        written = 0
                        while written < len(data):
                            count = os.write(descriptor, data[written:])
                            if count <= 0:
                                raise OSError("short ledger write made no progress")
                            written += count
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
            return AppendResult(len(new_rows), duplicates)
        finally:
            fcntl.flock(lock_descriptor, fcntl.LOCK_UN)
            os.close(lock_descriptor)


def _price_band(price: float | None) -> str:
    if price is None:
        return "missing"
    if price < 0.005:
        return "under_0_5c"
    if price < 0.02:
        return "0_5c_to_2c"
    if price < 0.10:
        return "2c_to_10c"
    return "10c_or_higher"


def _lane_summary(values: list[float], total: int) -> dict[str, Any]:
    winners = [value for value in values if value > 0.0]
    return {
        "unique_trades": total,
        "closed_scored": len(values),
        "pending": total - len(values),
        "wins": sum(value > 0.0 for value in values),
        "losses": sum(value < 0.0 for value in values),
        "flat": sum(value == 0.0 for value in values),
        "pnl_after_costs_usd": round(sum(values), 8),
        "pnl_without_largest_winner_usd": round(
            sum(values) - (max(winners) if winners else 0.0),
            8,
        ),
    }


def _unique_trade_report(
    census_by_signal: Mapping[str, Mapping[str, Any]],
    execution_by_signal: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    grouped: dict[str, list[tuple[str, Mapping[str, Any]]]] = {}
    for signal_key, census in census_by_signal.items():
        opportunity = str(census.get("opportunity_id") or "").strip()
        if opportunity:
            grouped.setdefault(opportunity, []).append((signal_key, census))

    rows: list[dict[str, Any]] = []
    research_values: list[float] = []
    executable_values: list[float] = []
    band_values: dict[str, list[float]] = {}
    band_totals: dict[str, int] = {}
    for opportunity in sorted(grouped):
        snapshots = sorted(
            grouped[opportunity],
            key=lambda item: (
                str(item[1].get("emitted_at_utc") or ""),
                item[0],
            ),
        )
        first_observed = None
        first_executable = None
        for signal_key, census in snapshots:
            execution = execution_by_signal.get(signal_key) or {}
            observed_price = execution.get("all_signals_entry_price")
            if observed_price is None:
                observed_price = census.get("best_ask")
            try:
                observed_price = float(observed_price)
            except (TypeError, ValueError):
                observed_price = None
            if (
                first_observed is None
                and observed_price is not None
                and 0.0 < observed_price < 1.0
            ):
                first_observed = (signal_key, census, execution, observed_price)
            if (
                first_executable is None
                and execution.get("execution_status") in {"executable", "closed"}
                and execution.get("entry_price") is not None
            ):
                first_executable = (signal_key, census, execution)

        reference = (
            first_observed[1]
            if first_observed is not None
            else snapshots[0][1]
        )
        research_pnl = (
            first_observed[2].get("all_signals_normalized_pnl_usd")
            if first_observed is not None
            else None
        )
        executable_pnl = (
            first_executable[2].get("normalized_pnl_usd")
            if first_executable is not None
            else None
        )
        research_pnl = (
            float(research_pnl) if research_pnl is not None else None
        )
        executable_pnl = (
            float(executable_pnl) if executable_pnl is not None else None
        )
        observed_price = (
            float(first_observed[3]) if first_observed is not None else None
        )
        band = _price_band(observed_price)
        band_totals[band] = band_totals.get(band, 0) + 1
        if research_pnl is not None:
            research_values.append(research_pnl)
            band_values.setdefault(band, []).append(research_pnl)
        if executable_pnl is not None:
            executable_values.append(executable_pnl)
        rows.append(
            {
                "opportunity_id": opportunity,
                "city": reference.get("city") or reference.get("icao"),
                "icao": reference.get("icao"),
                "local_date": reference.get("local_date"),
                "market_id": reference.get("market_id"),
                "token_id": reference.get("token_id"),
                "side": reference.get("side"),
                "bucket_low": reference.get("bucket_low"),
                "bucket_high": reference.get("bucket_high"),
                "unit": reference.get("unit"),
                "snapshot_count": len(snapshots),
                "first_observed_at_utc": (
                    first_observed[1].get("emitted_at_utc")
                    if first_observed is not None
                    else None
                ),
                "first_observed_price": observed_price,
                "price_band": band,
                "research_pnl_after_costs_usd": research_pnl,
                "first_book_executable_at_utc": (
                    first_executable[1].get("emitted_at_utc")
                    if first_executable is not None
                    else None
                ),
                "first_book_executable_price": (
                    first_executable[2].get("entry_price")
                    if first_executable is not None
                    else None
                ),
                "book_executable_pnl_after_costs_usd": executable_pnl,
            }
        )

    total = len(rows)
    snapshot_count = sum(int(row["snapshot_count"]) for row in rows)
    return {
        "schema_version": "paper_unique_trade_report_v1",
        "grouping_key": (
            "opportunity_id(city,date,market,token,bucket,side,unit,strategy)"
        ),
        "snapshot_rows": snapshot_count,
        "unique_trades": total,
        "duplicate_snapshots_collapsed": snapshot_count - total,
        "compression_ratio": round(snapshot_count / total, 4) if total else 0.0,
        "research_first_observed": _lane_summary(research_values, total),
        "book_executable_first": _lane_summary(executable_values, total),
        "research_by_entry_price": {
            band: _lane_summary(band_values.get(band, []), count)
            for band, count in sorted(band_totals.items())
        },
        "actual_portfolio_claim": False,
        "actual_selection_available": False,
        "trades": rows,
    }


def conservation_report(
    events: Iterable[Mapping[str, Any]],
    *,
    include_unique_trades: bool = False,
) -> dict[str, Any]:
    """Reconcile contours and classify zero allocations after closeout."""

    # Keep only the fields used below. Production ledgers contain repeated
    # execution events and can be hundreds of MiB; retaining every decoded
    # JSON object made the settlement pass hit its 384 MiB cgroup limit.
    census_ids: set[str] = set()
    census_event_count = 0
    census_payloads: dict[str, set[str]] = {}
    census_by_signal: dict[str, dict[str, Any]] = {}
    execution_by_signal: dict[str, dict[str, Any]] = {}
    allocation_by_signal: dict[str, dict[str, Any]] = {}
    for source_row in events:
        row = dict(source_row)
        key = str(row.get("signal_id") or "")
        event_type = row.get("event_type")
        if event_type == "census":
            census_event_count += 1
            census_ids.add(key)
            census_payloads.setdefault(key, set()).add(
                hashlib.sha256(_canonical(row).encode("utf-8")).hexdigest()
            )
            if include_unique_trades:
                census_by_signal[key] = {
                    field: row.get(field)
                    for field in (
                        "opportunity_id", "city", "icao", "local_date",
                        "market_id", "token_id", "side", "bucket_low",
                        "bucket_high", "unit", "emitted_at_utc", "best_ask",
                    )
                }
        elif event_type == "execution":
            execution_by_signal[key] = {
                "execution_status": row.get("execution_status"),
                "normalized_pnl_usd": row.get("normalized_pnl_usd"),
                "all_signals_normalized_pnl_usd": row.get(
                    "all_signals_normalized_pnl_usd"
                ),
                "entry_price": row.get("entry_price"),
                "all_signals_entry_price": row.get(
                    "all_signals_entry_price"
                ),
            }
        elif event_type == "allocation":
            allocation_by_signal[key] = {
                "allocation_usd": row.get("allocation_usd"),
                "allocated_pnl_usd": row.get("allocated_pnl_usd"),
            }
    collision_ids = sorted(
        key for key, payloads in census_payloads.items() if len(payloads) > 1
    )

    missing_execution = sorted(census_ids - execution_by_signal.keys())
    missing_allocation = sorted(census_ids - allocation_by_signal.keys())
    orphan_execution = sorted(execution_by_signal.keys() - census_ids)
    orphan_allocation = sorted(allocation_by_signal.keys() - census_ids)
    all_signals_pnl = sum(
        float(row.get("all_signals_normalized_pnl_usd") or 0.0)
        for key, row in execution_by_signal.items()
        if key in census_ids
    )
    executable_pnl = sum(
        float(row.get("normalized_pnl_usd") or 0.0)
        for key, row in execution_by_signal.items()
        if key in census_ids
    )
    allocated_pnl = sum(
        float(row.get("allocated_pnl_usd") or 0.0)
        for key, row in allocation_by_signal.items()
        if key in census_ids
    )
    missed: list[str] = []
    prevented: list[str] = []
    missed_profit_usd = 0.0
    prevented_loss_usd = 0.0
    for key in census_ids:
        allocation = allocation_by_signal.get(key)
        execution = execution_by_signal.get(key)
        if not allocation or float(allocation.get("allocation_usd") or 0.0) != 0.0:
            continue
        pnl = execution.get("normalized_pnl_usd") if execution else None
        if pnl is None:
            continue
        if float(pnl) > 0.0:
            missed.append(key)
            missed_profit_usd += float(pnl)
        else:
            prevented.append(key)
            prevented_loss_usd += abs(float(pnl))

    all_values = [
        float(row["all_signals_normalized_pnl_usd"])
        for key, row in execution_by_signal.items()
        if key in census_ids
        and row.get("all_signals_normalized_pnl_usd") is not None
    ]
    executable_values = [
        float(row["normalized_pnl_usd"])
        for key, row in execution_by_signal.items()
        if key in census_ids and row.get("normalized_pnl_usd") is not None
    ]
    allocated_values = [
        float(row["allocated_pnl_usd"])
        for key, row in allocation_by_signal.items()
        if key in census_ids and row.get("allocated_pnl_usd") is not None
    ]

    def without_largest_winner(values: list[float]) -> float:
        winners = [value for value in values if value > 0.0]
        return sum(values) - (max(winners) if winners else 0.0)

    all_closed = len(all_values)
    executable_closed = len(executable_values)
    census_count = len(census_ids)
    all_outcome_coverage = all_closed / census_count if census_count else 0.0
    execution_status_counts: dict[str, int] = {}
    for key, row in execution_by_signal.items():
        if key not in census_ids:
            continue
        status = str(row.get("execution_status") or "unknown")
        execution_status_counts[status] = execution_status_counts.get(status, 0) + 1

    report = {
        "schema_version": SCHEMA,
        "census": len(census_ids),
        "census_event_count": census_event_count,
        "signal_id_collision_ids": collision_ids,
        "execution_assessed": len(execution_by_signal.keys() & census_ids),
        "allocation_assessed": len(allocation_by_signal.keys() & census_ids),
        "missing_execution_signal_ids": missing_execution,
        "missing_allocation_signal_ids": missing_allocation,
        "orphan_execution_signal_ids": orphan_execution,
        "orphan_allocation_signal_ids": orphan_allocation,
        "event_coverage_ok": not (
            missing_execution
            or missing_allocation
            or orphan_execution
            or orphan_allocation
            or collision_ids
        ),
        # Compatibility alias: this means event coverage only, not financial truth.
        "conservation_ok": not (
            missing_execution
            or missing_allocation
            or orphan_execution
            or orphan_allocation
            or collision_ids
        ),
        "financial_claims_ready": False,
        "financial_claims_blockers": [
            "source_completeness_manifest_not_verified",
            "full_order_book_walk_not_verified",
            "chronological_portfolio_lifecycle_not_verified",
            "grouped_counterfactual_not_verified",
        ],
        "all_signals_closed_scored": all_closed,
        "all_signals_unscored_or_open": census_count - all_closed,
        "all_signals_outcome_coverage": round(all_outcome_coverage, 8),
        "executable_closed_scored": executable_closed,
        "execution_status_counts": execution_status_counts,
        "all_signals_normalized_one_usd_pnl": round(all_signals_pnl, 8),
        "executable_normalized_one_usd_pnl": round(executable_pnl, 8),
        "all_signals_without_largest_winner": round(
            without_largest_winner(all_values), 8
        ),
        "executable_without_largest_winner": round(
            without_largest_winner(executable_values), 8
        ),
        # Compatibility alias. New reports must label this executable-only.
        "normalized_one_usd_pnl": round(executable_pnl, 8),
        "portfolio_pnl_usd": None,
        "allocated_pnl": None,
        "allocated_pnl_diagnostic_unverified": round(allocated_pnl, 8),
        "allocated_pnl_without_largest_winner_diagnostic_unverified": round(
            without_largest_winner(allocated_values), 8
        ),
        "missed_profitable_signal_ids": sorted(missed),
        "prevented_nonprofitable_signal_ids": sorted(prevented),
        "missed_profit_diagnostic_usd_not_additive": round(
            missed_profit_usd, 8
        ),
        "prevented_loss_diagnostic_usd_not_additive": round(
            prevented_loss_usd, 8
        ),
    }
    if include_unique_trades:
        report["unique_trade_report"] = _unique_trade_report(
            census_by_signal,
            execution_by_signal,
        )
    return report
