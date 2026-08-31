#!/usr/bin/env python3
"""Causal research ledger for rejected or unselected paper candidates.

This module has no decision, order, risk, or Telegram delivery authority.  It
scores only an entry that was executable from the contemporaneous ask book and
only after an exact token settlement is published.  Mid/last prices are never
used as fills.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _jsonl(paths: Iterable[Path]) -> Iterable[dict[str, Any]]:
    for path in paths:
        with path.open(encoding="utf-8") as stream:
            for raw in stream:
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row


def _jsonl_from_offset(path: Path, *, offset: int) -> tuple[list[dict[str, Any]], int]:
    """Read complete active-ledger records after a committed byte offset."""
    if not path.exists():
        if offset:
            raise ValueError("active ledger disappeared behind committed offset")
        return [], 0
    size = path.stat().st_size
    if offset < 0 or offset > size:
        raise ValueError("active ledger is shorter than committed projection offset")
    rows: list[dict[str, Any]] = []
    with path.open("rb") as stream:
        stream.seek(offset)
        while True:
            line_start = stream.tell()
            raw = stream.readline()
            if not raw:
                break
            if not raw.endswith(b"\n"):
                stream.seek(line_start)
                break
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(value, dict):
                rows.append(value)
        return rows, stream.tell()


def _append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def _append_jsonl_rows(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    """Append a batch with one file open while preserving one-row JSONL records."""
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(
                json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n"
            )
            written += 1
    return written


def _write_json_atomic(path: Path, value: Mapping[str, Any]) -> None:
    """Replace a JSON state file without exposing a partially written value."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(dict(value), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _candidate_path_identity(row: Mapping[str, Any]) -> tuple[str, ...]:
    """One candidate path, independent of repeated decision snapshots."""
    return tuple(str(row.get(field) or "") for field in (
        "station",
        "market_date",
        "event_slug",
        "strategy",
        "token_id",
        "side",
        "bucket_label",
    ))


def _candidate_path_id(row: Mapping[str, Any]) -> str:
    return hashlib.sha256("|".join(_candidate_path_identity(row)).encode()).hexdigest()


def _row_storage_identity(row: Mapping[str, Any]) -> str:
    """Stable identity used only to avoid duplicating projection replay rows."""
    encoded = json.dumps(
        dict(row), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _daily_evaluation_projection(row: Mapping[str, Any]) -> dict[str, Any]:
    """Fields used by daily counters before full path support rows are joined."""
    fields = (
        "station",
        "market_date",
        "event_slug",
        "strategy",
        "token_id",
        "side",
        "bucket_label",
        "candidate_path_id",
        "evaluation_fingerprint",
        "decision_at_utc",
        "capture_generation_id",
        "exact_entry_executability",
        "reason_classes",
        "classification",
        "official_token_outcome",
        "token_payout",
    )
    value = {field: row.get(field) for field in fields}
    value["_projection_daily_evaluation_only"] = True
    return value


def retain_material_transitions_from_projection(
    new_rows: Iterable[Mapping[str, Any]],
    *,
    projection: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], int]:
    """Projection-backed equivalent of retain_material_transitions."""
    latest = dict(projection.get("latest_fingerprint_by_path") or {})
    retained: list[dict[str, Any]] = []
    suppressed = 0
    for source in new_rows:
        row = dict(source)
        path_id = str(row.get("candidate_path_id") or _candidate_path_id(row))
        fingerprint = str(
            row.get("evaluation_fingerprint")
            or _material_evaluation_fingerprint(row)
        )
        row["candidate_path_id"] = path_id
        row["evaluation_fingerprint"] = fingerprint
        if latest.get(path_id) == fingerprint:
            suppressed += 1
            continue
        latest[path_id] = fingerprint
        retained.append(row)
    return retained, suppressed


class LedgerProjectionStore:
    """Disk-backed bounded projection for the research-only hot path."""

    SCHEMA_VERSION = "missed_opportunity_ledger_projection_sqlite_v2"

    def __init__(self, path: Path) -> None:
        self.path = path
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "LedgerProjectionStore":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def initialize_schema(self) -> None:
        self.connection.executescript(
            """
            PRAGMA journal_mode=DELETE;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS candidate_paths (
                path_key TEXT PRIMARY KEY,
                candidate_path_id TEXT NOT NULL,
                path_order INTEGER NOT NULL UNIQUE,
                latest_fingerprint TEXT NOT NULL,
                representative_decision_at TEXT NOT NULL,
                representative_json TEXT NOT NULL,
                first_executable_decision_at TEXT,
                first_executable_json TEXT,
                latest_official_outcome TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS daily_rows (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                report_date TEXT NOT NULL,
                row_identity TEXT NOT NULL,
                row_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS daily_rows_report_date
                ON daily_rows(report_date, sequence);
            """
        )
        self.set_metadata("schema_version", self.SCHEMA_VERSION)
        self.set_metadata("decision_influence", False)
        self.set_metadata("paper_only", True)
        self.set_metadata("shadow_only", True)
        self.set_metadata("active_ledger_offset", 0)
        self.set_metadata("source_row_count", 0)
        self.connection.commit()

    def set_metadata(self, key: str, value: Any) -> None:
        self.connection.execute(
            "INSERT INTO metadata(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False, sort_keys=True)),
        )

    def metadata(self, key: str, default: Any = None) -> Any:
        row = self.connection.execute(
            "SELECT value FROM metadata WHERE key=?", (key,)
        ).fetchone()
        return json.loads(row["value"]) if row is not None else default

    def merge_rows(
        self,
        rows: Iterable[Mapping[str, Any]],
        *,
        retained_report_dates: set[str],
    ) -> int:
        count = 0
        next_order = int(self.connection.execute(
            "SELECT COALESCE(MAX(path_order), -1) + 1 AS value FROM candidate_paths"
        ).fetchone()["value"])
        for source in rows:
            row = dict(source)
            path_key = json.dumps(
                _candidate_path_identity(row),
                ensure_ascii=False,
                separators=(",", ":"),
            )
            path_id = str(row.get("candidate_path_id") or _candidate_path_id(row))
            fingerprint = str(
                row.get("evaluation_fingerprint")
                or _material_evaluation_fingerprint(row)
            )
            row["candidate_path_id"] = path_id
            row["evaluation_fingerprint"] = fingerprint
            decision_at = str(row.get("decision_at_utc") or "")
            encoded = json.dumps(
                row, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            current = self.connection.execute(
                "SELECT * FROM candidate_paths WHERE path_key=?", (path_key,)
            ).fetchone()
            if current is None:
                executable_decision = (
                    decision_at
                    if row.get("exact_entry_executability") == "PROVEN" else None
                )
                executable_json = encoded if executable_decision is not None else None
                self.connection.execute(
                    "INSERT INTO candidate_paths VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        path_key, path_id, next_order, fingerprint, decision_at, encoded,
                        executable_decision, executable_json,
                        str(row.get("official_token_outcome") or "NO_EVIDENCE"),
                    ),
                )
                next_order += 1
            else:
                representative_decision = str(
                    current["representative_decision_at"] or ""
                )
                representative_json = str(current["representative_json"])
                if decision_at < representative_decision:
                    representative_decision = decision_at
                    representative_json = encoded
                executable_decision = current["first_executable_decision_at"]
                executable_json = current["first_executable_json"]
                if row.get("exact_entry_executability") == "PROVEN" and (
                    executable_decision is None
                    or decision_at < str(executable_decision)
                ):
                    executable_decision = decision_at
                    executable_json = encoded
                self.connection.execute(
                    "UPDATE candidate_paths SET latest_fingerprint=?, "
                    "candidate_path_id=?, "
                    "representative_decision_at=?, representative_json=?, "
                    "first_executable_decision_at=?, first_executable_json=? "
                    ", latest_official_outcome=? "
                    "WHERE path_key=?",
                    (
                        fingerprint, path_id, representative_decision, representative_json,
                        executable_decision, executable_json,
                        str(row.get("official_token_outcome") or "NO_EVIDENCE"),
                        path_key,
                    ),
                )
            report_date = decision_at[:10]
            if report_date in retained_report_dates:
                daily_encoded = json.dumps(
                    _daily_evaluation_projection(row),
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                self.connection.execute(
                    "INSERT INTO daily_rows(report_date, row_identity, row_json) "
                    "VALUES(?, ?, ?)",
                    (report_date, _row_storage_identity(row), daily_encoded),
                )
            count += 1
        self.set_metadata(
            "source_row_count", int(self.metadata("source_row_count", 0)) + count
        )
        self.set_metadata(
            "updated_at_utc",
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        self.connection.commit()
        return count

    def rotate_report_date(self, report_date: str) -> None:
        current = str(self.metadata("report_date_utc", ""))
        if current != report_date:
            self.connection.execute(
                "DELETE FROM daily_rows WHERE report_date != ?", (report_date,)
            )
            self.set_metadata("report_date_utc", report_date)
            self.connection.commit()

    def latest_fingerprints(self) -> dict[str, str]:
        return {
            str(row["path_id"]): str(row["latest_fingerprint"])
            for row in self.connection.execute(
                "SELECT candidate_path_id AS path_id, latest_fingerprint "
                "FROM candidate_paths"
            )
        }

    def global_rows(self) -> Iterable[dict[str, Any]]:
        for row in self.connection.execute(
            "SELECT representative_json, first_executable_json "
            "FROM candidate_paths ORDER BY path_order"
        ):
            yield json.loads(row["representative_json"])
            if row["first_executable_json"] is not None:
                executable = json.loads(row["first_executable_json"])
                if _row_storage_identity(executable) != _row_storage_identity(
                    json.loads(row["representative_json"])
                ):
                    yield executable

    def unsettled_global_rows(self) -> Iterable[dict[str, Any]]:
        """Yield only paths that can still gain a settlement transition."""
        for row in self.connection.execute(
            "SELECT representative_json, first_executable_json "
            "FROM candidate_paths WHERE first_executable_json IS NOT NULL "
            "AND latest_official_outcome != 'PROVEN' ORDER BY path_order"
        ):
            yield json.loads(row["representative_json"])
            executable = json.loads(row["first_executable_json"])
            if _row_storage_identity(executable) != _row_storage_identity(
                json.loads(row["representative_json"])
            ):
                yield executable

    def report_rows(self, *, report_date: str) -> Iterable[dict[str, Any]]:
        for row in self.connection.execute(
            "SELECT row_identity, row_json FROM daily_rows "
            "WHERE report_date=? ORDER BY sequence",
            (report_date,),
        ):
            yield json.loads(row["row_json"])
        for row in self.connection.execute(
            "SELECT representative_json, first_executable_json "
            "FROM candidate_paths ORDER BY path_order"
        ):
            for encoded in (
                row["representative_json"], row["first_executable_json"]
            ):
                if encoded is None:
                    continue
                value = json.loads(encoded)
                value["_projection_support_only"] = True
                yield value

    def stats(self) -> dict[str, int]:
        return {
            "candidate_paths": int(self.connection.execute(
                "SELECT COUNT(*) AS value FROM candidate_paths"
            ).fetchone()["value"]),
            "daily_rows": int(self.connection.execute(
                "SELECT COUNT(*) AS value FROM daily_rows"
            ).fetchone()["value"]),
            "source_rows": int(self.metadata("source_row_count", 0)),
        }


def _causal_miss_assessment(
    row: Mapping[str, Any], *, research_pnl: float
) -> tuple[str, list[str]]:
    """Separate a profitable outcome from a causally credible missed decision.

    A winning token is not evidence that the rejected decision was wrong.  The
    decision also needed positive expected value *at that time*, an atomic
    generation identity, and decision-time source/integrity proof.  This helper
    intentionally does not promote post-outcome luck into a model signal.
    """
    if research_pnl <= 0:
        return "NOT_PROFITABLE_AFTER_OUTCOME", []

    known = row.get("known_at_decision")
    known = known if isinstance(known, Mapping) else {}
    reasons: list[str] = []
    expected = _number(known.get("expected_settlement_pnl_usd"))
    if expected is None or expected <= 0:
        reasons.append("expected_edge_not_positive_at_decision")
    if not str(row.get("capture_generation_id") or ""):
        reasons.append("atomic_capture_generation_missing")
    if str(known.get("observer_status") or "") not in {"OBSERVED", "PROVEN"}:
        reasons.append("decision_source_observation_not_proven")
    reason_classes = {
        str(value) for value in (row.get("reason_classes") or []) if value
    }
    raw_reasons = {
        str(value) for value in (row.get("raw_reasons") or []) if value
    }
    if reason_classes & {
        "source_or_passport_incomplete",
        "integrity_conflict",
        "stale_book",
        "entry_not_executable",
    }:
        reasons.append("decision_integrity_or_freshness_not_proven")
    if any(
        marker in reason
        for reason in raw_reasons
        for marker in (
            "requires_causal_forward_calibration",
            "not_causally_proven",
            "causal_timing_not_available",
            "early_forecast_window_not_observed",
        )
    ):
        reasons.append("decision_strategy_causal_gate_not_proven")
    if reasons:
        return "PROFITABLE_COUNTERFACTUAL_NO_CAUSAL_PROOF", sorted(set(reasons))
    return "CAUSALLY_AUDITABLE_POTENTIAL_MISS_RESEARCH", []


def _forward_calibration_assessment(
    row: Mapping[str, Any],
) -> tuple[str, list[str]]:
    """Select an outcome-blind early-forecast cohort for forward scoring only."""
    reasons: list[str] = []
    if str(row.get("strategy") or "") != "EARLY_FORECAST_VALUE":
        reasons.append("not_early_forecast_value")
    if row.get("exact_entry_executability") != "PROVEN":
        reasons.append("entry_executability_not_proven")
    if not str(row.get("capture_generation_id") or ""):
        reasons.append("atomic_capture_generation_missing")
    known = row.get("known_at_decision")
    known = known if isinstance(known, Mapping) else {}
    if str(known.get("observer_status") or "") not in {"OBSERVED", "PROVEN"}:
        reasons.append("early_forecast_observer_not_proven")
    if str(known.get("exit_status") or "") != "executable":
        reasons.append("reversible_exit_not_executable")
    expected = _number(known.get("expected_settlement_pnl_usd"))
    if expected is None or expected <= 0:
        reasons.append("expected_edge_not_positive_at_decision")
    reason_classes = {
        str(value) for value in (row.get("reason_classes") or []) if value
    }
    if reason_classes & {
        "source_or_passport_incomplete",
        "integrity_conflict",
        "stale_book",
        "entry_not_executable",
        "missing_bid",
    }:
        reasons.append("decision_integrity_or_reversibility_not_proven")
    calibration_reason = str(
        known.get("calibration_compatibility_reason") or ""
    )
    run_aligned_fallback = bool(
        calibration_reason
        == "calibration_anchor_run_incompatible_with_forecast_horizon"
        and str(known.get("calibration_method") or "") == "fallback"
        and int(known.get("calibration_sample_size") or 0) == 0
    )
    allowed_advisories = {
        "forecast_only_requires_causal_forward_calibration",
        "not_selected_by_frozen_formula",
    }
    if run_aligned_fallback:
        # This is the repaired, outcome-blind research variant: the current
        # model run is retained, while a station bias trained at a different
        # horizon is explicitly refused.  It remains forward paper only.
        allowed_advisories.update({
            "calibration_model_horizon_compatibility_not_proven",
            "probability_surface_not_calibrated",
        })
    unexpected_reasons = {
        str(value) for value in (row.get("raw_reasons") or []) if value
    } - allowed_advisories
    if unexpected_reasons:
        reasons.append("additional_decision_gate_not_proven")
    if reasons:
        return "NOT_ELIGIBLE", sorted(set(reasons))
    return "ELIGIBLE_FORWARD_PAPER", []


def _material_evaluation_fingerprint(row: Mapping[str, Any]) -> str:
    """Hash decision-known facts, excluding clock/generation-only churn."""
    material = {
        "candidate_path": _candidate_path_identity(row),
        "was_selected": row.get("was_selected"),
        "reason_classes": row.get("reason_classes"),
        "raw_reasons": row.get("raw_reasons"),
        "known_at_decision": row.get("known_at_decision"),
        "exact_entry_executability": row.get("exact_entry_executability"),
        "official_token_outcome": row.get("official_token_outcome"),
        "token_payout": row.get("token_payout"),
        "research_pnl": row.get(
            "research_hold_to_settlement_pnl_after_entry_costs_usd"
        ),
        "classification": row.get("classification"),
    }
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def retain_material_transitions(
    new_rows: Iterable[Mapping[str, Any]],
    *,
    existing_rows: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Keep only material state transitions in the derived ledger.

    The authoritative Airport journal remains append-only and complete.  This
    derived research ledger does not need another identical copy merely because
    a new capture generation was published.
    """
    latest_by_path: dict[str, str] = {}
    for existing in existing_rows:
        path_id = str(existing.get("candidate_path_id") or _candidate_path_id(existing))
        fingerprint = str(
            existing.get("evaluation_fingerprint")
            or _material_evaluation_fingerprint(existing)
        )
        latest_by_path[path_id] = fingerprint

    retained: list[dict[str, Any]] = []
    suppressed = 0
    for value in new_rows:
        row = dict(value)
        path_id = str(row.get("candidate_path_id") or _candidate_path_id(row))
        fingerprint = str(
            row.get("evaluation_fingerprint")
            or _material_evaluation_fingerprint(row)
        )
        row["candidate_path_id"] = path_id
        row["evaluation_fingerprint"] = fingerprint
        if latest_by_path.get(path_id) == fingerprint:
            suppressed += 1
            continue
        latest_by_path[path_id] = fingerprint
        retained.append(row)
    return retained, suppressed


def _scan_incremental_records(
    journal_paths: Iterable[Path],
    *,
    state: Mapping[str, Any],
    backfill: bool = False,
    on_record: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Apply a consumer to appended complete records without retaining sources."""
    offsets = dict(state.get("journal_offsets") or {})
    bootstrap: list[str] = []
    record_count = 0
    for path in sorted(journal_paths):
        key = str(path)
        size = path.stat().st_size
        if key not in offsets and not backfill:
            offsets[key] = size
            bootstrap.append(key)
            continue
        start = int(offsets.get(key) or 0)
        if start < 0 or start > size:
            start = 0 if backfill else size
        with path.open("rb") as stream:
            stream.seek(start)
            while True:
                line_start = stream.tell()
                raw = stream.readline()
                if not raw:
                    break
                if not raw.endswith(b"\n"):
                    stream.seek(line_start)
                    break
                try:
                    value = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(value, dict):
                    on_record(value)
                    record_count += 1
            offsets[key] = stream.tell()
    return {
        "schema_version": "missed_opportunity_incremental_state_v1",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "journal_offsets": offsets,
        "backlog_suppressed_paths": sorted(set(state.get("backlog_suppressed_paths") or []) | set(bootstrap)),
        "last_scan_records": record_count,
    }


def incremental_records(
    journal_paths: Iterable[Path],
    *,
    state: Mapping[str, Any],
    backfill: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read appended complete lines only; default first run suppresses backlog."""
    rows: list[dict[str, Any]] = []
    next_state = _scan_incremental_records(
        journal_paths,
        state=state,
        backfill=backfill,
        on_record=rows.append,
    )
    return rows, next_state


def _reason_classes(reasons: Iterable[Any], economics: Mapping[str, Any]) -> list[str]:
    text = " ".join(str(reason or "").lower() for reason in reasons)
    classes: set[str] = set()
    if "stale" in text or "fresh" in text or economics.get("entry_rejection") in {"stale", "quote_stale"}:
        classes.add("stale_book")
    if any(word in text for word in ("source", "passport", "weather")):
        classes.add("source_or_passport_incomplete")
    if "missing_bid" in text or economics.get("exit_status") == "missing_bid":
        classes.add("missing_bid")
    if any(word in text for word in ("conflict", "broken", "mismatch")):
        classes.add("integrity_conflict")
    if any(word in text for word in ("late", "after_peak", "post_peak")):
        classes.add("late_observation_or_timing")
    if any(word in text for word in ("limit", "budget", "cap")):
        classes.add("limit_or_budget")
    if economics.get("entry_status") != "executable":
        classes.add("entry_not_executable")
    expected = _number(economics.get("expected_settlement_pnl_usd"))
    if expected is None or expected <= 0:
        classes.add("insufficient_expected_edge")
    return sorted(classes or {"not_selected_by_frozen_formula"})


def _settlement(cache: Mapping[str, Any], slug: str, token: str) -> tuple[str, float | None]:
    event = cache.get(slug)
    if not isinstance(event, Mapping):
        return "NO_EVIDENCE", None
    if event.get("resolution_status") != "resolved":
        return "NO_EVIDENCE", None
    settlements = event.get("token_settlements")
    if not isinstance(settlements, Mapping) or token not in settlements:
        return "NO_EVIDENCE", None
    payout = _number(settlements.get(token))
    if payout not in {0.0, 1.0}:
        return "BROKEN", None
    return "PROVEN", payout


def build_rows(
    records: Iterable[Mapping[str, Any]],
    *,
    settlement_cache: Mapping[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        for event in record.get("events") or []:
            if not isinstance(event, Mapping):
                continue
            selected = event.get("single_monetary_shadow_selection")
            selected = selected if isinstance(selected, Mapping) else {}
            selected_identity = (str(selected.get("strategy") or ""), str(selected.get("token_id") or ""))
            for strategy, observation in (event.get("strategy_observations") or {}).items():
                if not isinstance(observation, Mapping):
                    continue
                candidate = observation.get("candidate")
                if not isinstance(candidate, Mapping):
                    continue
                identity = (str(candidate.get("strategy") or strategy), str(candidate.get("token_id") or ""))
                contract = candidate.get("monetary_shadow_contract")
                contract = contract if isinstance(contract, Mapping) else {}
                economics = candidate.get("economics")
                economics = economics if isinstance(economics, Mapping) else {}
                was_selected = identity == selected_identity and bool(identity[1])
                contract_eligible = contract.get("status") == "ELIGIBLE"
                entry_executable = economics.get("entry_status") == "executable"
                expected = _number(economics.get("expected_settlement_pnl_usd"))
                # A fully accepted selected candidate is not a missed candidate.
                if was_selected and contract_eligible and entry_executable and expected is not None and expected > 0:
                    continue

                decision_at = str(event.get("decision_at_utc") or event.get("captured_at_utc") or "")
                miss_material = "|".join((
                    str(event.get("icao") or ""), str(event.get("local_date") or ""),
                    decision_at, identity[0], identity[1], str(event.get("capture_generation_id") or ""),
                ))
                miss_id = hashlib.sha256(miss_material.encode()).hexdigest()
                if miss_id in seen:
                    continue
                seen.add(miss_id)

                raw_reasons = [
                    *(observation.get("reasons") or []),
                    *(contract.get("reasons") or []),
                ]
                if not was_selected:
                    raw_reasons.append("not_selected_by_frozen_formula")
                if economics.get("entry_rejection"):
                    raw_reasons.append(str(economics.get("entry_rejection")))
                reason_classes = _reason_classes(raw_reasons, economics)

                fill = economics.get("fill") if isinstance(economics.get("fill"), Mapping) else {}
                shares = _number(economics.get("shares"))
                principal = _number(economics.get("allocated_stake_usd"))
                entry_fee = _number(economics.get("entry_fee_usd"))
                exact_entry_proven = bool(
                    entry_executable
                    and fill.get("fully_filled") is True
                    and shares is not None and shares > 0
                    and principal is not None and principal > 0
                    and entry_fee is not None and entry_fee >= 0
                )
                slug = str(event.get("event_slug") or "")
                token = identity[1]
                settlement_status, payout = _settlement(settlement_cache, slug, token)
                research_pnl = (
                    payout * shares - principal - entry_fee
                    if exact_entry_proven and settlement_status == "PROVEN" and payout is not None
                    else None
                )
                if not exact_entry_proven:
                    classification = "CORRECTLY_SKIPPED_NO_EXECUTABLE_PROOF"
                elif settlement_status != "PROVEN":
                    classification = "UNRESOLVED_NO_OFFICIAL_TOKEN_OUTCOME"
                elif research_pnl is not None and research_pnl > 0:
                    classification = "POTENTIALLY_MISSED_RESEARCH"
                else:
                    classification = "CORRECTLY_SKIPPED_AFTER_OUTCOME"

                row = {
                    "miss_id": miss_id,
                    "station": event.get("icao"),
                    "market_date": event.get("local_date"),
                    "decision_at_utc": decision_at or None,
                    "capture_generation_id": event.get("capture_generation_id"),
                    "event_slug": slug or None,
                    "strategy": identity[0],
                    "token_id": token or None,
                    "side": candidate.get("side"),
                    "bucket_label": candidate.get("bucket_label"),
                    "was_selected": was_selected,
                    "reason_classes": reason_classes,
                    "raw_reasons": sorted(set(str(reason) for reason in raw_reasons if reason)),
                    "known_at_decision": {
                        "observer_status": observation.get("status"),
                        "contract_status": contract.get("status") or "NO_EVIDENCE",
                        "entry_status": economics.get("entry_status"),
                        "entry_rejection": economics.get("entry_rejection"),
                        "weather_probability": candidate.get("probability"),
                        "expected_settlement_pnl_usd": expected,
                        "average_executable_ask": fill.get("average_ask"),
                        "shares": shares,
                        "principal_usd": principal,
                        "entry_fee_usd": entry_fee,
                        "exit_status": economics.get("exit_status"),
                        "probability_formula_version": event.get(
                            "source_probability_formula_version"
                        ),
                        "calibration_method": (
                            (event.get("model") or {}).get(
                                "calibration_method"
                            )
                        ),
                        "calibration_sample_size": (
                            (event.get("model") or {}).get(
                                "calibration_sample_size"
                            )
                        ),
                        "calibration_compatibility_status": (
                            ((event.get("model") or {}).get(
                                "calibration_compatibility"
                            ) or {}).get("status")
                        ),
                        "calibration_compatibility_reason": (
                            ((event.get("model") or {}).get(
                                "calibration_compatibility"
                            ) or {}).get("reason")
                        ),
                    },
                    "exact_entry_executability": "PROVEN" if exact_entry_proven else "NO_EVIDENCE",
                    "official_token_outcome": settlement_status,
                    "token_payout": payout,
                    "research_hold_to_settlement_pnl_after_entry_costs_usd": (
                        round(research_pnl, 8) if research_pnl is not None else None
                    ),
                    "classification": classification,
                    "classification_is_post_outcome_research_only": True,
                    "decision_error_claimed": False,
                    "decision_influence": False,
                    "paper_only": True,
                    "orders_sent": False,
                    "risk_changed": False,
                    "telegram_trade_action": False,
                }
                row["candidate_path_id"] = _candidate_path_id(row)
                row["evaluation_fingerprint"] = _material_evaluation_fingerprint(row)
                rows.append(row)
    return rows


def incremental_candidate_rows(
    journal_paths: Iterable[Path],
    *,
    state: Mapping[str, Any],
    settlement_cache: Mapping[str, Any],
    backfill: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build compact candidates one source record at a time.

    Airport journal records contain a full decision board and can be many
    megabytes each.  Retaining a backlog of those boards before projecting the
    small missed-opportunity rows violates the observer's bounded-memory
    contract.  The authoritative journal remains untouched; only each parsed
    source record is released before the next one is read.
    """
    candidate_rows: list[dict[str, Any]] = []

    def project(record: dict[str, Any]) -> None:
        candidate_rows.extend(build_rows((record,), settlement_cache=settlement_cache))

    next_state = _scan_incremental_records(
        journal_paths,
        state=state,
        backfill=backfill,
        on_record=project,
    )
    return candidate_rows, next_state


def build_settlement_transition_rows(
    existing_rows: Iterable[Mapping[str, Any]],
    *,
    settlement_cache: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Materialize post-outcome research transitions for prior executable paths.

    Airport decisions often stop producing journal rows before the official token
    settlement arrives. The daily aggregate can rescore those paths in memory,
    but without this transition the append-only research ledger remains stuck at
    ``UNRESOLVED`` and the reported misses cannot be audited individually.

    The copied row keeps the original decision timestamp and decision-known
    evidence. Only explicitly post-outcome fields are updated, and the result
    remains research-only with no decision authority.
    """
    first_executable_by_path: dict[tuple[str, ...], Mapping[str, Any]] = {}
    path_order: list[tuple[str, ...]] = []
    seen_paths: set[tuple[str, ...]] = set()
    for row in existing_rows:
        path = _candidate_path_identity(row)
        if path not in seen_paths:
            seen_paths.add(path)
            path_order.append(path)
        if row.get("exact_entry_executability") != "PROVEN":
            continue
        current = first_executable_by_path.get(path)
        if current is None or str(row.get("decision_at_utc") or "") < str(
            current.get("decision_at_utc") or ""
        ):
            first_executable_by_path[path] = row

    transitions: list[dict[str, Any]] = []
    for path in path_order:
        first_executable = first_executable_by_path.get(path)
        if first_executable is None:
            continue
        settlement_status, payout = _settlement(
            settlement_cache,
            str(first_executable.get("event_slug") or ""),
            str(first_executable.get("token_id") or ""),
        )
        if settlement_status != "PROVEN" or payout is None:
            continue
        known = first_executable.get("known_at_decision")
        known = known if isinstance(known, Mapping) else {}
        shares = _number(known.get("shares"))
        principal = _number(known.get("principal_usd"))
        entry_fee = _number(known.get("entry_fee_usd"))
        if shares is None or principal is None or entry_fee is None:
            continue
        research_pnl = payout * shares - principal - entry_fee
        transition = dict(first_executable)
        transition.update({
            "official_token_outcome": "PROVEN",
            "token_payout": payout,
            "research_hold_to_settlement_pnl_after_entry_costs_usd": round(
                research_pnl, 8
            ),
            "classification": (
                "POTENTIALLY_MISSED_RESEARCH"
                if research_pnl > 0 else "CORRECTLY_SKIPPED_AFTER_OUTCOME"
            ),
            "classification_is_post_outcome_research_only": True,
            "decision_error_claimed": False,
            "decision_influence": False,
            "paper_only": True,
            "orders_sent": False,
            "risk_changed": False,
            "telegram_trade_action": False,
        })
        transition["candidate_path_id"] = _candidate_path_id(transition)
        transition["evaluation_fingerprint"] = _material_evaluation_fingerprint(
            transition
        )
        transitions.append(transition)
    return transitions


def daily_report(
    rows: Iterable[Mapping[str, Any]],
    *,
    report_date: str | None = None,
    settlement_cache: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    def decision_snapshot_identity(row: Mapping[str, Any]) -> tuple[str, ...]:
        return tuple(str(row.get(field) or "") for field in (
            "station",
            "market_date",
            "decision_at_utc",
            "capture_generation_id",
        ))

    selected_count = 0
    executable_count = 0
    reason_counts: Counter[str] = Counter()
    class_counts: Counter[str] = Counter()
    representative_by_path: dict[tuple[str, ...], Mapping[str, Any]] = {}
    global_representative_by_path: dict[tuple[str, ...], Mapping[str, Any]] = {}
    first_executable_by_path: dict[tuple[str, ...], Mapping[str, Any]] = {}
    global_first_executable_by_path: dict[tuple[str, ...], Mapping[str, Any]] = {}
    unique_station_dates: set[tuple[str, str]] = set()
    unique_decision_snapshots: set[tuple[str, ...]] = set()
    executable_candidate_paths: set[tuple[str, ...]] = set()
    candidate_reason_sets: dict[tuple[str, ...], set[str]] = {}
    for row in rows:
        path = _candidate_path_identity(row)
        decision_at = str(row.get("decision_at_utc") or "")
        if row.get("_projection_daily_evaluation_only") is not True:
            global_representative = global_representative_by_path.get(path)
            if global_representative is None or decision_at < str(
                global_representative.get("decision_at_utc") or ""
            ):
                global_representative_by_path[path] = row
            if row.get("exact_entry_executability") == "PROVEN":
                global_executable = global_first_executable_by_path.get(path)
                if global_executable is None or decision_at < str(
                    global_executable.get("decision_at_utc") or ""
                ):
                    global_first_executable_by_path[path] = row
        if row.get("_projection_support_only") is True:
            continue
        if report_date and str(row.get("decision_at_utc") or "")[:10] != report_date:
            continue
        selected_count += 1
        current_representative = representative_by_path.get(path)
        if current_representative is None or decision_at < str(
            current_representative.get("decision_at_utc") or ""
        ):
            representative_by_path[path] = row
        reasons = [
            str(reason) for reason in (row.get("reason_classes") or []) if reason
        ]
        reason_counts.update(reasons)
        class_counts[str(row.get("classification") or "UNKNOWN")] += 1
        candidate_reason_sets.setdefault(path, set()).update(
            str(reason) for reason in (row.get("reason_classes") or []) if reason
        )
        unique_station_dates.add(
            (str(row.get("station") or ""), str(row.get("market_date") or ""))
        )
        unique_decision_snapshots.add(decision_snapshot_identity(row))
        if row.get("exact_entry_executability") == "PROVEN":
            executable_count += 1
            executable_candidate_paths.add(path)
            current_executable = first_executable_by_path.get(path)
            if current_executable is None or decision_at < str(
                current_executable.get("decision_at_utc") or ""
            ):
                first_executable_by_path[path] = row

    unique_candidate_paths = set(representative_by_path)
    unique_candidate_reason_counts = Counter(
        reason for reasons in candidate_reason_sets.values() for reason in reasons
    )

    scored: list[tuple[Mapping[str, Any], float]] = []
    scored_candidate_paths: list[dict[str, Any]] = []
    forward_calibration_candidate_paths: list[dict[str, Any]] = []
    current_class_counts: Counter[str] = Counter()
    for path, representative in representative_by_path.items():
        first_executable = global_first_executable_by_path.get(path)
        representative = first_executable or representative
        settlement_status = str(representative.get("official_token_outcome") or "NO_EVIDENCE")
        payout = _number(representative.get("token_payout"))
        if settlement_cache is not None:
            settlement_status, payout = _settlement(
                settlement_cache,
                str(representative.get("event_slug") or ""),
                str(representative.get("token_id") or ""),
            )
        if first_executable is None:
            current_class_counts["CORRECTLY_SKIPPED_NO_EXECUTABLE_PROOF"] += 1
            continue
        known = first_executable.get("known_at_decision")
        known = known if isinstance(known, Mapping) else {}
        shares = _number(known.get("shares"))
        principal = _number(known.get("principal_usd"))
        entry_fee = _number(known.get("entry_fee_usd"))
        if settlement_status != "PROVEN" or payout is None:
            current_class_counts["UNRESOLVED_NO_OFFICIAL_TOKEN_OUTCOME"] += 1
            continue
        if shares is None or principal is None or entry_fee is None:
            current_class_counts["CORRECTLY_SKIPPED_NO_EXECUTABLE_PROOF"] += 1
            continue
        research_pnl = payout * shares - principal - entry_fee
        scored.append((first_executable, research_pnl))
        classification = (
            "POTENTIALLY_MISSED_RESEARCH"
            if research_pnl > 0 else "CORRECTLY_SKIPPED_AFTER_OUTCOME"
        )
        causal_miss_status, causal_miss_reasons = _causal_miss_assessment(
            first_executable, research_pnl=research_pnl
        )
        current_class_counts[classification] += 1
        scored_candidate_paths.append({
            "candidate_path_id": str(
                first_executable.get("candidate_path_id")
                or _candidate_path_id(first_executable)
            ),
            "station": first_executable.get("station"),
            "market_date": first_executable.get("market_date"),
            "event_slug": first_executable.get("event_slug"),
            "strategy": first_executable.get("strategy"),
            "token_id": first_executable.get("token_id"),
            "side": first_executable.get("side"),
            "bucket_label": first_executable.get("bucket_label"),
            "first_proven_executable_decision_at_utc": first_executable.get(
                "decision_at_utc"
            ),
            "capture_generation_id": first_executable.get(
                "capture_generation_id"
            ),
            "reason_classes_at_decision": list(
                first_executable.get("reason_classes") or []
            ),
            "raw_reasons_at_decision": list(
                first_executable.get("raw_reasons") or []
            ),
            "entry_execution": {
                "average_executable_ask": known.get("average_executable_ask"),
                "shares": shares,
                "principal_usd": principal,
                "entry_fee_usd": entry_fee,
            },
            "weather_probability_at_decision": known.get(
                "weather_probability"
            ),
            "expected_settlement_pnl_at_decision_usd": known.get(
                "expected_settlement_pnl_usd"
            ),
            "official_token_outcome": settlement_status,
            "token_payout": payout,
            "research_hold_to_settlement_pnl_after_entry_costs_usd": round(
                research_pnl, 8
            ),
            "classification": classification,
            "causal_miss_status": causal_miss_status,
            "causal_miss_reasons": causal_miss_reasons,
            "classification_is_post_outcome_research_only": True,
            "decision_error_claimed": False,
            "decision_influence": False,
        })

    # The calibration cohort is cumulative rather than tied to one UTC report
    # date.  Otherwise a valid unresolved forward case would silently vanish at
    # midnight before its official outcome arrived.
    for path, representative in global_representative_by_path.items():
        first_executable = global_first_executable_by_path.get(path)
        if first_executable is None:
            continue
        forward_status, forward_reasons = _forward_calibration_assessment(
            first_executable
        )
        if forward_status != "ELIGIBLE_FORWARD_PAPER":
            continue
        known = first_executable.get("known_at_decision")
        known = known if isinstance(known, Mapping) else {}
        shares = _number(known.get("shares"))
        principal = _number(known.get("principal_usd"))
        entry_fee = _number(known.get("entry_fee_usd"))
        settlement_status = str(
            representative.get("official_token_outcome") or "NO_EVIDENCE"
        )
        payout = _number(representative.get("token_payout"))
        if settlement_cache is not None:
            settlement_status, payout = _settlement(
                settlement_cache,
                str(first_executable.get("event_slug") or ""),
                str(first_executable.get("token_id") or ""),
            )
        forward_research_pnl = (
            payout * shares - principal - entry_fee
            if settlement_status == "PROVEN"
            and payout is not None
            and shares is not None
            and principal is not None
            and entry_fee is not None
            else None
        )
        forward_calibration_candidate_paths.append({
            "candidate_path_id": str(
                first_executable.get("candidate_path_id")
                or _candidate_path_id(first_executable)
            ),
            "station": first_executable.get("station"),
            "market_date": first_executable.get("market_date"),
            "event_slug": first_executable.get("event_slug"),
            "token_id": first_executable.get("token_id"),
            "side": first_executable.get("side"),
            "bucket_label": first_executable.get("bucket_label"),
            "first_proven_executable_decision_at_utc": first_executable.get(
                "decision_at_utc"
            ),
            "capture_generation_id": first_executable.get(
                "capture_generation_id"
            ),
            "average_executable_ask": known.get("average_executable_ask"),
            "weather_probability_at_decision": known.get(
                "weather_probability"
            ),
            "expected_settlement_pnl_at_decision_usd": known.get(
                "expected_settlement_pnl_usd"
            ),
            "official_token_outcome": settlement_status,
            "research_hold_to_settlement_pnl_after_entry_costs_usd": (
                round(forward_research_pnl, 8)
                if forward_research_pnl is not None else None
            ),
            "forward_calibration_status": forward_status,
            "forward_calibration_reasons": forward_reasons,
            "probability_formula_version": known.get(
                "probability_formula_version"
            ),
            "calibration_variant": (
                "RUN_ALIGNED_UNCALIBRATED_FALLBACK"
                if known.get("calibration_compatibility_reason")
                == "calibration_anchor_run_incompatible_with_forecast_horizon"
                else "HORIZON_MATCHED_STATION_CALIBRATION"
            ),
            "calibration_compatibility_reason": known.get(
                "calibration_compatibility_reason"
            ),
            "decision_influence": False,
            "paper_only": True,
        })

    token_exposure_by_identity: dict[tuple[str, str], dict[str, Any]] = {}
    for item in scored_candidate_paths:
        identity = (
            str(item.get("event_slug") or ""),
            str(item.get("token_id") or ""),
        )
        current = token_exposure_by_identity.get(identity)
        if current is None or str(
            item.get("first_proven_executable_decision_at_utc") or ""
        ) < str(current.get("first_proven_executable_decision_at_utc") or ""):
            token_exposure_by_identity[identity] = item
    scored_token_exposures = list(token_exposure_by_identity.values())
    token_exposure_pnl = sum(
        float(item["research_hold_to_settlement_pnl_after_entry_costs_usd"])
        for item in scored_token_exposures
    )
    profitable_token_exposures = [
        item for item in scored_token_exposures
        if float(item["research_hold_to_settlement_pnl_after_entry_costs_usd"]) > 0
    ]
    causally_auditable_misses = [
        item for item in scored_candidate_paths
        if item["causal_miss_status"]
        == "CAUSALLY_AUDITABLE_POTENTIAL_MISS_RESEARCH"
    ]
    causal_miss_status_counts = Counter(
        str(item.get("causal_miss_status") or "UNKNOWN")
        for item in scored_candidate_paths
    )
    forward_scored = [
        item for item in forward_calibration_candidate_paths
        if item["official_token_outcome"] == "PROVEN"
        and item["research_hold_to_settlement_pnl_after_entry_costs_usd"]
        is not None
    ]
    forward_probabilities = [
        float(item["weather_probability_at_decision"])
        for item in forward_scored
        if _number(item.get("weather_probability_at_decision")) is not None
    ]
    forward_outcomes = [
        1.0
        if float(item["research_hold_to_settlement_pnl_after_entry_costs_usd"])
        > 0 else 0.0
        for item in forward_scored
    ]
    forward_independent_dates = sorted({
        str(item.get("market_date") or "") for item in forward_scored
        if item.get("market_date")
    })
    forward_mean_probability = (
        sum(forward_probabilities) / len(forward_probabilities)
        if forward_probabilities else None
    )
    forward_hit_rate = (
        sum(forward_outcomes) / len(forward_outcomes)
        if forward_outcomes else None
    )
    forward_brier = (
        sum(
            (probability - outcome) ** 2
            for probability, outcome in zip(
                forward_probabilities, forward_outcomes, strict=True
            )
        ) / len(forward_outcomes)
        if len(forward_probabilities) == len(forward_outcomes)
        and forward_outcomes else None
    )
    pnl = sum(value for _row, value in scored)
    potentially_missed_pnl = sum(
        value for _row, value in scored if value > 0
    )
    correctly_skipped_after_outcome_pnl = sum(
        value for _row, value in scored if value <= 0
    )
    top_reason, top_count = (
        unique_candidate_reason_counts.most_common(1)[0]
        if unique_candidate_reason_counts else (None, 0)
    )
    unique_candidate_count = len(unique_candidate_paths)
    insight_eligible = bool(
        unique_candidate_count >= 5
        and top_count >= 3
        and top_count / unique_candidate_count >= 0.30
    )
    return {
        "schema_version": "missed_opportunity_daily_report_v5",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "report_date_utc": report_date,
        "candidate_evaluation_rows": selected_count,
        "missed_candidate_evaluations": selected_count,
        "unique_candidate_paths": unique_candidate_count,
        "unique_station_dates": len(unique_station_dates),
        "unique_decision_snapshots": len(unique_decision_snapshots),
        "classification_counts": dict(sorted(class_counts.items())),
        "reason_counts": dict(reason_counts.most_common()),
        "unique_candidate_reason_counts": dict(unique_candidate_reason_counts.most_common()),
        "unique_candidate_current_classification_counts": dict(
            sorted(current_class_counts.items())
        ),
        "provably_executable_evaluations": executable_count,
        "provably_executable_at_decision": executable_count,
        "provably_executable_share": (
            round(executable_count / selected_count, 6) if selected_count else 0.0
        ),
        "provably_executable_unique_candidate_paths": len(executable_candidate_paths),
        "provably_executable_unique_candidate_share": (
            round(len(executable_candidate_paths) / unique_candidate_count, 6)
            if unique_candidate_count else 0.0
        ),
        "officially_scored_executable": len(scored),
        "officially_scored_unique_candidate_paths": len(scored),
        "officially_scored_unique_token_exposures": len(scored_token_exposures),
        "profitable_unique_token_exposures": len(profitable_token_exposures),
        "deduplicated_token_exposure_pnl_after_entry_costs_usd": round(
            token_exposure_pnl, 8
        ),
        "deduplicated_profitable_token_exposure_pnl_usd": round(
            sum(
                float(item["research_hold_to_settlement_pnl_after_entry_costs_usd"])
                for item in profitable_token_exposures
            ),
            8,
        ),
        "officially_scored_candidate_paths": sorted(
            scored_candidate_paths,
            key=lambda item: (
                -float(
                    item[
                        "research_hold_to_settlement_pnl_after_entry_costs_usd"
                    ]
                ),
                str(item.get("candidate_path_id") or ""),
            ),
        ),
        "potentially_missed_research_candidate_paths": [
            item for item in sorted(
                scored_candidate_paths,
                key=lambda value: (
                    -float(
                        value[
                            "research_hold_to_settlement_pnl_after_entry_costs_usd"
                        ]
                    ),
                    str(value.get("candidate_path_id") or ""),
                ),
            )
            if item["classification"] == "POTENTIALLY_MISSED_RESEARCH"
        ],
        "post_outcome_profitable_counterfactual_candidate_paths": [
            item for item in sorted(
                scored_candidate_paths,
                key=lambda value: (
                    -float(value["research_hold_to_settlement_pnl_after_entry_costs_usd"]),
                    str(value.get("candidate_path_id") or ""),
                ),
            )
            if item["classification"] == "POTENTIALLY_MISSED_RESEARCH"
        ],
        "causally_auditable_potential_miss_candidate_paths": sorted(
            causally_auditable_misses,
            key=lambda value: (
                -float(value["research_hold_to_settlement_pnl_after_entry_costs_usd"]),
                str(value.get("candidate_path_id") or ""),
            ),
        ),
        "causally_auditable_potential_miss_count": len(
            causally_auditable_misses
        ),
        "causal_miss_status_counts": dict(sorted(causal_miss_status_counts.items())),
        "early_forecast_positive_edge_forward_cohort": {
            "selection_is_outcome_blind": True,
            "decision_influence": False,
            "paper_only": True,
            "candidate_count": len(forward_calibration_candidate_paths),
            "officially_scored_count": len(forward_scored),
            "officially_scored_wins": int(sum(forward_outcomes)),
            "officially_scored_pnl_after_entry_costs_usd": round(
                sum(
                    float(item["research_hold_to_settlement_pnl_after_entry_costs_usd"] or 0)
                    for item in forward_scored
                ),
                8,
            ),
            "independent_market_dates": len(forward_independent_dates),
            "market_dates": forward_independent_dates,
            "mean_model_probability": (
                round(forward_mean_probability, 8)
                if forward_mean_probability is not None else None
            ),
            "observed_hit_rate": (
                round(forward_hit_rate, 8)
                if forward_hit_rate is not None else None
            ),
            "expected_wins_from_model": round(
                sum(forward_probabilities), 8
            ),
            "calibration_gap_observed_minus_expected": (
                round(forward_hit_rate - forward_mean_probability, 8)
                if forward_hit_rate is not None
                and forward_mean_probability is not None else None
            ),
            "brier_score": (
                round(forward_brier, 8) if forward_brier is not None else None
            ),
            "calibration_readiness": "NO_EVIDENCE",
            "minimum_readiness_requirements": {
                "officially_scored_count": 20,
                "independent_market_dates": 3,
                "note": "thresholds permit evaluation; they do not prove profit",
            },
            "profit_proven": False,
            "candidate_paths": sorted(
                forward_calibration_candidate_paths,
                key=lambda item: (
                    str(item.get("first_proven_executable_decision_at_utc") or ""),
                    str(item.get("candidate_path_id") or ""),
                ),
            ),
        },
        "hypothetical_hold_to_settlement_pnl_after_entry_costs_usd": round(pnl, 8),
        "potentially_missed_research_pnl_after_entry_costs_usd": round(
            potentially_missed_pnl, 8
        ),
        "correctly_skipped_after_outcome_pnl_if_taken_usd": round(
            correctly_skipped_after_outcome_pnl, 8
        ),
        "largest_potentially_missed_research_pnl_usd": round(
            max((value for _row, value in scored if value > 0), default=0.0),
            8,
        ),
        "pnl_is_research_only": True,
        "top_repeating_reason": {"reason": top_reason, "count": top_count},
        "counting_contract": {
            "candidate_evaluation_rows": "every causal decision-time evaluation retained in the ledger",
            "unique_candidate_paths": "station/date/event/strategy/token/side/bucket, independent of repeated evaluation time",
            "unique_decision_snapshots": "station/date/decision timestamp/capture generation",
            "research_pnl": "first globally provably executable observation per unique candidate path, scored once after exact token settlement",
            "report_date_scope": "a path appears when it had an evaluation on report_date_utc; its entry economics always use the globally first executable observation",
            "unique_token_exposures": "event/token deduplication across overlapping strategy candidate paths",
            "post_outcome_profit_is_not_a_decision_error": True,
            "not_a_trade_count": True,
        },
        "telegram_daily_insight": {
            "eligible": insight_eligible,
            "aggregate_only": True,
            "individual_missed_cards_allowed": False,
            "delivery_authority": False,
        },
        "decision_influence": False,
        "live_changed": False,
        "orders_sent": False,
        "risk_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--journal-dir", type=Path, required=True)
    parser.add_argument("--settlement-cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument(
        "--projection",
        type=Path,
        help=(
            "bounded technical projection; when present, the active ledger is "
            "read only from its committed tail"
        ),
    )
    parser.add_argument("--report-date")
    parser.add_argument("--backfill", action="store_true")
    args = parser.parse_args()
    cache = json.loads(args.settlement_cache.read_text(encoding="utf-8"))
    state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else {}
    report_date = args.report_date or datetime.now(timezone.utc).date().isoformat()
    projection_store: LedgerProjectionStore | None = None
    recovered_active_rows: list[dict[str, Any]] = []
    recovered_active_offset = 0
    if args.projection is not None:
        if not args.projection.exists():
            raise FileNotFoundError(
                "projection must be initialized offline before bounded mode"
            )
        projection_store = LedgerProjectionStore(args.projection)
        if projection_store.metadata("schema_version") != (
            LedgerProjectionStore.SCHEMA_VERSION
        ):
            raise ValueError("unsupported or uninitialized projection database")
        projection_store.rotate_report_date(report_date)
        recovered_active_rows, recovered_active_offset = _jsonl_from_offset(
            args.ledger,
            offset=int(projection_store.metadata("active_ledger_offset", 0)),
        )
        if recovered_active_rows:
            projection_store.merge_rows(
                recovered_active_rows,
                retained_report_dates={report_date},
            )

    candidate_evaluation_rows, next_state = incremental_candidate_rows(
        sorted(args.journal_dir.glob("airport_degree_transition_*.jsonl")),
        state=state,
        settlement_cache=cache,
        backfill=args.backfill,
    )
    existing_rows: Iterable[Mapping[str, Any]]
    if projection_store is not None:
        existing_rows = projection_store.unsettled_global_rows()
    else:
        existing_rows = _jsonl([args.ledger]) if args.ledger.exists() else ()
    settlement_transition_rows = build_settlement_transition_rows(
        existing_rows, settlement_cache=cache
    )
    if projection_store is not None:
        rows, suppressed_unchanged = retain_material_transitions_from_projection(
            [*candidate_evaluation_rows, *settlement_transition_rows],
            projection={
                "latest_fingerprint_by_path": (
                    projection_store.latest_fingerprints()
                )
            },
        )
    else:
        rows, suppressed_unchanged = retain_material_transitions(
            [*candidate_evaluation_rows, *settlement_transition_rows],
            existing_rows=_jsonl([args.ledger]) if args.ledger.exists() else (),
        )
    _append_jsonl_rows(args.ledger, rows)
    new_row_count = len(rows)
    candidate_row_count = len(candidate_evaluation_rows)
    settlement_transition_count = len(settlement_transition_rows)
    if projection_store is not None:
        projection_store.merge_rows(
            rows, retained_report_dates={report_date}
        )
        projection_store.set_metadata(
            "active_ledger_offset", args.ledger.stat().st_size
        )
        projection_store.set_metadata(
            "last_recovered_active_rows", len(recovered_active_rows)
        )
        projection_store.set_metadata(
            "last_recovered_active_offset", recovered_active_offset
        )
        projection_store.connection.commit()
        report_rows = projection_store.report_rows(report_date=report_date)
    else:
        report_rows = _jsonl([args.ledger]) if args.ledger.exists() else ()
    # The source offset may advance once the same rows are durable in both the
    # append-only active ledger and its committed projection.  Publishing the
    # human-facing report is deliberately later: a report timeout must not
    # force the next run to reparse and reproject the same giant source rows.
    _write_json_atomic(args.state, next_state)
    # The report is the largest in-memory phase.  New source and transition
    # batches are already durable in the active ledger/projection and must not
    # remain referenced while that phase runs under the bounded cgroup limit.
    del candidate_evaluation_rows
    del settlement_transition_rows
    del rows
    payload = {
        "schema_version": "missed_opportunity_shadow_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "new_rows": new_row_count,
        "new_candidate_evaluation_rows": candidate_row_count,
        "settlement_transition_candidates": settlement_transition_count,
        "new_material_transition_rows": new_row_count,
        "suppressed_unchanged_evaluations": suppressed_unchanged,
        "bounded_projection_mode": projection_store is not None,
        "recovered_active_ledger_rows": len(recovered_active_rows),
        "daily_report": daily_report(
            report_rows,
            report_date=report_date,
            settlement_cache=cache,
        ),
        "incremental_state": {
            "last_scan_records": next_state["last_scan_records"],
            "backlog_suppressed": bool(next_state["backlog_suppressed_paths"]),
        },
        "decision_influence": False,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
    _write_json_atomic(args.output, payload)
    if projection_store is not None:
        projection_store.close()
    report = payload["daily_report"]
    print(json.dumps({
        "new_rows": new_row_count,
        "new_candidate_evaluation_rows": candidate_row_count,
        "settlement_transition_candidates": settlement_transition_count,
        "suppressed_unchanged_evaluations": suppressed_unchanged,
        "daily_report_summary": {
            "schema_version": report["schema_version"],
            "unique_candidate_paths": report["unique_candidate_paths"],
            "officially_scored_unique_candidate_paths": report[
                "officially_scored_unique_candidate_paths"
            ],
            "unique_candidate_current_classification_counts": report[
                "unique_candidate_current_classification_counts"
            ],
            "hypothetical_hold_to_settlement_pnl_after_entry_costs_usd": report[
                "hypothetical_hold_to_settlement_pnl_after_entry_costs_usd"
            ],
            "potentially_missed_research_pnl_after_entry_costs_usd": report[
                "potentially_missed_research_pnl_after_entry_costs_usd"
            ],
            "top_repeating_reason": report["top_repeating_reason"],
        },
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
