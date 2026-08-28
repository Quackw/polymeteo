#!/usr/bin/env python3
"""Run causal weather signals through independent paper exit policies.

The lab is intentionally isolated from every production decision path.  It
reads one atomic weather/book generation plus the matching peak-timing state,
opens only executable $1 paper entries, and keeps independent comparison
ledgers for full TP25/TP50/TP90, staged TP25/TP90/official-hold, and official
hold.  Entry selection is shared; exit policy is the only changed variable.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Iterable, Mapping
import zlib


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.degree_transition_shadow_contract import taker_fee
from work.build_station_max_jump_forward_cohort_v1 import load_token_settlements


CONTRACT_SCHEMA = "weather_reprice_strategy_lab_contract_v5"
STATE_SCHEMA = "weather_reprice_strategy_lab_state_v1"
HOT_STATE_EPOCH = "bounded_hot_state_sqlite_evaluation_archive_v1"
SOURCE_AUTHORITY_SCHEMA = "weather_source_authority_audit_v1"
ENTRY_INTEGRITY_EPOCH = "source_authority_and_coherent_exposure_v1"
SOURCE_AUTHORITY_CONTRACT = "settlement_authority_required_for_every_new_paper_entry_v1"
COHERENT_EXPOSURE_CONTRACT = "one_active_entry_group_per_station_date_bucket_v1"
REPORT_SCHEMA = "weather_reprice_strategy_lab_report_v1"
EVALUATION_SCHEMA = "weather_reprice_signal_evaluation_v1"
POSITION_SCHEMA = "weather_reprice_paper_position_v1"
OBSERVATION_SCHEMA = "weather_reprice_market_observation_v1"
ACTION_SCHEMA = "weather_reprice_paper_action_v1"
CAUSAL_INVALIDATION_SHADOW_SCHEMA = "weather_causal_invalidation_shadow_v1"
CAUSAL_INVALIDATION_SHADOW_EPOCH = "prospective_certain_loss_exit_v1"
EVALUATION_ARCHIVE_SCHEMA = "weather_reprice_evaluation_archive_record_v1"
EVALUATION_ARCHIVE_GAP_SCHEMA = "weather_reprice_evaluation_archive_gap_v1"
CYCLE_BOUNDARY_SCHEMA = "weather_reprice_strategy_lab_cycle_boundary_v1"
PRE_PRICE_RECHECK_SIGNAL_FAMILIES = (
    "ADJACENT_EXCLUSION",
    "EARLY_RUN_MATCHED",
    "HEATING_MOMENTUM",
    "MODEL_REVISION",
    "PEAK_TRANSITION",
    "REMAINING_HEAT_BUDGET",
    "RUN_CONSENSUS_PERSISTENCE",
    "STATION_JUMP_LAG",
)
PRICE_RECHECK_SIGNAL_FAMILIES = (
    "PRICE_RECHECK_MODAL_NEXT",
    "PRICE_RECHECK_REACHED",
)
PERSISTENT_VALUE_SIGNAL_FAMILIES = ("PERSISTENT_VALUE_TOP2",)
PRE_PERSISTENT_VALUE_SIGNAL_FAMILIES = tuple(sorted((
    *PRE_PRICE_RECHECK_SIGNAL_FAMILIES,
    *PRICE_RECHECK_SIGNAL_FAMILIES,
)))
TOKEN_SCOPED_SIGNAL_FAMILIES = (
    *PRICE_RECHECK_SIGNAL_FAMILIES,
    *PERSISTENT_VALUE_SIGNAL_FAMILIES,
)
SIGNAL_FAMILIES = tuple(sorted((
    *PRE_PERSISTENT_VALUE_SIGNAL_FAMILIES,
    *PERSISTENT_VALUE_SIGNAL_FAMILIES,
)))
LEGACY_SIGNAL_FAMILIES = (
    "EARLY_RUN_MATCHED",
    "HEATING_MOMENTUM",
    "MODEL_REVISION",
    "PEAK_TRANSITION",
    "STATION_JUMP_LAG",
)
LEGACY_EXIT_POLICIES = ("REPRICE_TP25", "HOLD_OFFICIAL")
FULL_REPRICE_POLICIES = ("REPRICE_TP25", "REPRICE_TP50", "REPRICE_TP90")
SPLIT_EXIT_POLICY = "SPLIT_TP25_TP90_HOLD"
EXIT_POLICIES = (*FULL_REPRICE_POLICIES, SPLIT_EXIT_POLICY, "HOLD_OFFICIAL")
FAMILY_DISPOSITION_EPOCH = "cycle2_family_disposition_v1"
PRIMARY_FORWARD_FAMILIES = ("PEAK_TRANSITION",)
PROBATION_FAMILIES = (
    "ADJACENT_EXCLUSION",
    "PERSISTENT_VALUE_TOP2",
    "PRICE_RECHECK_REACHED",
    "RUN_CONSENSUS_PERSISTENCE",
)
QUARANTINED_FAMILIES = (
    "EARLY_RUN_MATCHED",
    "HEATING_MOMENTUM",
    "MODEL_REVISION",
    "PRICE_RECHECK_MODAL_NEXT",
    "REMAINING_HEAT_BUDGET",
    "STATION_JUMP_LAG",
)
FAMILY_DISPOSITIONS = {
    **{family: "PRIMARY_FORWARD" for family in PRIMARY_FORWARD_FAMILIES},
    **{family: "PROBATION" for family in PROBATION_FAMILIES},
    **{family: "QUARANTINE" for family in QUARANTINED_FAMILIES},
}
if set(FAMILY_DISPOSITIONS) != set(SIGNAL_FAMILIES):
    raise RuntimeError("weather reprice family dispositions must partition signal families")
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The service is serialized with flock.  A stable incoming name is
    # therefore safe and, unlike PID-scoped temp files, is reused after a
    # cgroup timeout instead of leaking another ~100 MB orphan each cycle.
    temporary = path.with_name(f".{path.name}.incoming")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.incoming")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(value.rstrip() + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    with os.fdopen(descriptor, "ab") as stream:
        for row in materialized:
            stream.write((canonical(row) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def _empty_evaluation_summary() -> dict[str, Any]:
    return {
        "archived_unique_triggers": 0,
        "status_counts": {},
        "rejection_counts": {},
    }


def _evaluation_archive_record(
    trigger_id: str, evaluation: Mapping[str, Any],
) -> dict[str, Any]:
    payload = dict(evaluation)
    evaluation_id = str(payload.get("evaluation_id") or trigger_id)
    if not evaluation_id or evaluation_id != trigger_id:
        raise ValueError("evaluation archive identity mismatch")
    payload_sha256 = sha256_json(payload)
    return {
        "schema_version": EVALUATION_ARCHIVE_SCHEMA,
        "record_id": sha256_json({
            "evaluation_id": evaluation_id,
            "payload_sha256": payload_sha256,
        }),
        "evaluation_id": evaluation_id,
        "evaluated_at_utc": payload.get("evaluated_at_utc"),
        "status": payload.get("status"),
        "payload_sha256": payload_sha256,
        "payload": payload,
        "decision_influence": False,
    }


def _add_evaluation_to_summary(
    summary: Mapping[str, Any], evaluation: Mapping[str, Any],
) -> dict[str, Any]:
    result = dict(summary or _empty_evaluation_summary())
    statuses = Counter(result.get("status_counts") or {})
    rejections = Counter(result.get("rejection_counts") or {})
    status = str(evaluation.get("status") or "UNKNOWN")
    statuses[status] += 1
    if status != "PAPER_ENTRY":
        for reason in evaluation.get("reasons") or []:
            rejections[str(reason)] += 1
    result.update({
        "archived_unique_triggers": int(
            result.get("archived_unique_triggers") or 0
        ) + 1,
        "status_counts": dict(sorted(statuses.items())),
        "rejection_counts": dict(sorted(rejections.items())),
    })
    return result


def migrate_hot_state(
    state: Mapping[str, Any], *, reference: datetime,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Move terminal evaluations out of the bounded operational state.

    The returned outbox must be committed to the SQLite archive before it is
    cleared.  Pending evaluations remain hot because their retry counters and
    latest reasons are still needed by the causal entry lifecycle.
    """

    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("weather reprice lab state safety mismatch")
    if state.get("hot_state_epoch") == HOT_STATE_EPOCH:
        outbox = state.get("evaluation_archive_outbox") or []
        if not isinstance(outbox, list):
            raise ValueError("evaluation archive outbox invalid")
        return dict(state), [dict(row) for row in outbox]

    evaluations = state.get("evaluations_by_trigger_id") or {}
    pending_ids = set((state.get("pending_triggers") or {}).keys())
    hot: dict[str, Any] = {}
    archive_rows: list[dict[str, Any]] = []
    summary = _empty_evaluation_summary()
    for trigger_id, evaluation in evaluations.items():
        if not isinstance(evaluation, Mapping):
            raise ValueError("evaluation row invalid")
        if trigger_id in pending_ids:
            hot[str(trigger_id)] = dict(evaluation)
            continue
        archive_rows.append(_evaluation_archive_record(str(trigger_id), evaluation))
        summary = _add_evaluation_to_summary(summary, evaluation)

    next_state = dict(state)
    next_state.update({
        "hot_state_epoch": HOT_STATE_EPOCH,
        "hot_state_migrated_at_utc": reference.isoformat(),
        "evaluations_by_trigger_id": hot,
        "evaluation_summary": summary,
        "evaluation_archive_outbox": archive_rows,
        "evaluation_archive_committed_count": 0,
        "safety": dict(SAFETY),
    })
    return next_state, archive_rows


def commit_evaluation_archive(
    archive_path: Path, rows: Iterable[Mapping[str, Any]],
) -> int:
    """Idempotently commit evaluation records to a durable local archive."""

    materialized = [dict(row) for row in rows]
    if not materialized:
        return 0
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(archive_path), timeout=30.0)
    try:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS evaluations (
                evaluation_id TEXT PRIMARY KEY,
                record_id TEXT NOT NULL UNIQUE,
                evaluated_at_utc TEXT,
                status TEXT,
                payload_sha256 TEXT NOT NULL,
                payload_bytes INTEGER NOT NULL,
                payload_zlib BLOB NOT NULL
            )
            """
        )
        connection.execute("BEGIN IMMEDIATE")
        committed = 0
        for row in materialized:
            if row.get("schema_version") != EVALUATION_ARCHIVE_SCHEMA:
                raise ValueError("evaluation archive schema mismatch")
            evaluation_id = str(row.get("evaluation_id") or "")
            payload = row.get("payload")
            if not evaluation_id or not isinstance(payload, Mapping):
                raise ValueError("evaluation archive payload invalid")
            expected = _evaluation_archive_record(evaluation_id, payload)
            if any(row.get(key) != expected.get(key) for key in (
                "record_id", "payload_sha256", "status", "evaluated_at_utc",
            )):
                raise ValueError("evaluation archive digest mismatch")
            existing = connection.execute(
                "SELECT payload_sha256, record_id FROM evaluations WHERE evaluation_id = ?",
                (evaluation_id,),
            ).fetchone()
            if existing is not None:
                if existing != (expected["payload_sha256"], expected["record_id"]):
                    raise ValueError("evaluation archive conflicting identity")
                continue
            connection.execute(
                """
                INSERT INTO evaluations (
                    evaluation_id, record_id, evaluated_at_utc, status,
                    payload_sha256, payload_bytes, payload_zlib
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evaluation_id,
                    expected["record_id"],
                    expected["evaluated_at_utc"],
                    expected["status"],
                    expected["payload_sha256"],
                    len(canonical(expected["payload"]).encode("utf-8")),
                    zlib.compress(
                        canonical(expected["payload"]).encode("utf-8"), 9,
                    ),
                ),
            )
            committed += 1
        connection.commit()
        return committed
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def evaluation_archive_count(archive_path: Path) -> int:
    if not archive_path.exists():
        return 0
    connection = sqlite3.connect(f"file:{archive_path}?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if integrity != ("ok",):
            raise ValueError("evaluation archive integrity check failed")
        row = connection.execute("SELECT COUNT(*) FROM evaluations").fetchone()
        return int(row[0]) if row else 0
    finally:
        connection.close()


def _gap_unsigned(receipt: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in receipt.items() if key != "receipt_sha256"}


def evaluation_archive_gap_count(state: Mapping[str, Any]) -> int:
    """Return an explicitly quarantined historical payload gap.

    A gap is not evidence and never recreates payloads.  It only lets the
    closeout-only lifecycle distinguish a proven missing historical range from
    a fresh archive write failure.  The physical SQLite rows plus this frozen
    gap must equal the cumulative logical summary on every later cycle.
    """

    receipt = state.get("evaluation_archive_gap_receipt")
    if receipt in (None, {}):
        return 0
    if not isinstance(receipt, Mapping) or receipt.get("schema_version") != EVALUATION_ARCHIVE_GAP_SCHEMA:
        raise ValueError("evaluation archive gap receipt invalid")
    if receipt.get("status") != "NO_EVIDENCE_HISTORICAL_PAYLOAD_GAP":
        raise ValueError("evaluation archive gap status invalid")
    if receipt.get("decision_influence") is not False:
        raise ValueError("evaluation archive gap decision contract invalid")
    missing = int(receipt.get("missing_payload_count") or 0)
    recovered = int(receipt.get("recovered_sqlite_count") or 0)
    logical = int(receipt.get("logical_summary_count_at_repair") or 0)
    if missing <= 0 or recovered < 0 or recovered + missing != logical:
        raise ValueError("evaluation archive gap arithmetic invalid")
    if receipt.get("receipt_sha256") != sha256_json(_gap_unsigned(receipt)):
        raise ValueError("evaluation archive gap receipt integrity mismatch")
    return missing


def validate_evaluation_archive_accounting(
    archive_path: Path, state: Mapping[str, Any],
) -> int:
    physical = evaluation_archive_count(archive_path)
    logical = int((state.get("evaluation_summary") or {}).get("archived_unique_triggers") or 0)
    gap = evaluation_archive_gap_count(state)
    if physical + gap != logical:
        raise ValueError("evaluation archive physical ids plus explicit gap do not match logical summary")
    return physical


def adopt_evaluation_archive_gap(
    state: Mapping[str, Any], archive_path: Path, *, reference: datetime,
    reason: str, source_artifact: str, source_sha256: str,
) -> dict[str, Any]:
    """Freeze an already-existing irrecoverable gap without changing trades."""

    if state.get("evaluation_archive_gap_receipt"):
        raise ValueError("evaluation archive gap receipt already exists")
    if state.get("evaluation_archive_outbox"):
        raise ValueError("cannot adopt archive gap with pending outbox")
    if not reason or not source_artifact or len(source_sha256) != 64:
        raise ValueError("archive gap provenance incomplete")
    physical = evaluation_archive_count(archive_path)
    logical = int((state.get("evaluation_summary") or {}).get("archived_unique_triggers") or 0)
    missing = logical - physical
    if physical <= 0 or missing <= 0:
        raise ValueError("archive gap adoption requires recovered rows and a positive gap")
    receipt = {
        "schema_version": EVALUATION_ARCHIVE_GAP_SCHEMA,
        "status": "NO_EVIDENCE_HISTORICAL_PAYLOAD_GAP",
        "reason": reason,
        "adopted_at_utc": reference.isoformat(),
        "source_artifact": source_artifact,
        "source_sha256": source_sha256,
        "recovered_sqlite_count": physical,
        "logical_summary_count_at_repair": logical,
        "missing_payload_count": missing,
        "positions_changed": False,
        "pnl_changed": False,
        "decision_influence": False,
    }
    receipt["receipt_sha256"] = sha256_json(receipt)
    result = dict(state)
    result["evaluation_archive_gap_receipt"] = receipt
    result["evaluation_archive_committed_count"] = physical
    result["updated_at_utc"] = reference.isoformat()
    return result


def read_archived_evaluation(
    archive_path: Path, evaluation_id: str,
) -> dict[str, Any] | None:
    connection = sqlite3.connect(f"file:{archive_path}?mode=ro", uri=True)
    try:
        row = connection.execute(
            """
            SELECT payload_sha256, payload_bytes, payload_zlib
            FROM evaluations WHERE evaluation_id = ?
            """,
            (evaluation_id,),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        return None
    try:
        raw = zlib.decompress(row[2])
        payload = json.loads(raw.decode("utf-8"))
    except (zlib.error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("evaluation archive payload corrupt") from exc
    if len(raw) != int(row[1]) or not isinstance(payload, dict):
        raise ValueError("evaluation archive payload length mismatch")
    if sha256_json(payload) != str(row[0]):
        raise ValueError("evaluation archive payload hash mismatch")
    return payload


def clear_evaluation_archive_outbox(
    state: Mapping[str, Any], *, committed_total: int,
) -> dict[str, Any]:
    result = dict(state)
    result["evaluation_archive_outbox"] = []
    result["evaluation_archive_committed_count"] = committed_total
    return result


def read_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("unsupported weather reprice lab contract")
    if contract.get("safety") != SAFETY:
        raise ValueError("weather reprice lab safety mismatch")
    families = contract.get("signal_families")
    if not isinstance(families, dict) or tuple(sorted(families)) != SIGNAL_FAMILIES:
        raise ValueError("weather reprice lab signal-family set mismatch")
    if any((families[name] or {}).get("enabled") is not True for name in SIGNAL_FAMILIES):
        raise ValueError("all weather reprice signal families must remain enabled")
    if tuple(contract.get("exit_policies") or ()) != EXIT_POLICIES:
        raise ValueError("weather reprice lab exit-policy set mismatch")
    entry = contract.get("entry") or {}
    exit_contract = contract.get("exit") or {}
    if number(entry.get("requested_stake_usd")) != 1.0:
        raise ValueError("weather reprice lab stake must remain exactly $1")
    if number(entry.get("fee_rate")) != 0.05 or number(exit_contract.get("fee_rate")) != 0.05:
        raise ValueError("weather reprice lab fees must remain exactly 5%")
    for field in (
        "maximum_atomic_age_seconds", "maximum_average_ask",
        "maximum_weather_source_age_seconds",
        "minimum_calibration_sample_size", "minimum_expected_settlement_edge_usd",
        "model_revision_minimum_mean_shift_c",
        "model_revision_minimum_probability_increase",
        "cross_bucket_price_move_minimum",
        "persistent_value_maximum_candidates",
        "persistent_value_minimum_probability",
        "remaining_heat_budget_minimum_c",
        "run_consensus_maximum_mean_shift_c",
        "run_consensus_maximum_model_spread_c",
        "run_consensus_minimum_bucket_probability",
        "run_consensus_minimum_model_count", "retry_window_seconds",
        "timing_maximum_age_seconds",
    ):
        if number(entry.get(field)) is None:
            raise ValueError(f"weather reprice entry contract missing {field}")
    cross_bucket_move = number(entry.get("cross_bucket_price_move_minimum"))
    persistent_limit = number(entry.get("persistent_value_maximum_candidates"))
    persistent_floor = number(entry.get("persistent_value_minimum_probability"))
    if cross_bucket_move is None or not (0.0 < cross_bucket_move <= 1.0):
        raise ValueError("weather reprice cross-bucket move must be in (0,1]")
    if persistent_limit != 2.0:
        raise ValueError("weather reprice persistent-value candidate limit must be 2")
    if persistent_floor is None or not (0.0 < persistent_floor <= 1.0):
        raise ValueError("weather reprice persistent-value floor must be in (0,1]")
    fractions = exit_contract.get("full_reprice_return_fractions") or {}
    expected_fractions = {
        "REPRICE_TP25": 0.25,
        "REPRICE_TP50": 0.50,
        "REPRICE_TP90": 0.90,
    }
    if not isinstance(fractions, Mapping) or any(
        number(fractions.get(policy)) != expected
        for policy, expected in expected_fractions.items()
    ):
        raise ValueError("weather reprice full-exit thresholds mismatch")
    split = exit_contract.get("split_policy") or {}
    stages = split.get("stages") if isinstance(split, Mapping) else None
    if (
        not isinstance(split, Mapping)
        or split.get("policy_id") != SPLIT_EXIT_POLICY
        or number(split.get("official_hold_fraction")) != 0.25
        or not isinstance(stages, list)
        or len(stages) != 2
    ):
        raise ValueError("weather reprice split policy mismatch")
    expected_stages = (
        ("TP25_PARTIAL", 0.25, 0.50),
        ("TP90_PARTIAL", 0.90, 0.25),
    )
    for row, (stage_id, target, fraction) in zip(stages, expected_stages, strict=True):
        if (
            not isinstance(row, Mapping)
            or row.get("stage_id") != stage_id
            or number(row.get("target_return_fraction")) != target
            or number(row.get("sell_fraction_of_initial_shares")) != fraction
        ):
            raise ValueError("weather reprice split stage mismatch")
    return contract, sha256_json(contract)


def _timing_index(timing: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    if timing.get("schema_version") != "peak_timing_shadow_state_v2":
        return {}
    result: dict[str, Mapping[str, Any]] = {}
    for row in timing.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        station = str(row.get("station") or "").upper()
        local_date = str(row.get("local_date") or "")
        if station and local_date:
            result[f"{station}|{local_date}"] = row
    return result


def _compact_timing_state(timing: Mapping[str, Any]) -> dict[str, Any]:
    """Persist only timing facts that were actually known before a later book."""

    rows = []
    for row in timing.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        rows.append({
            "station": row.get("station"),
            "local_date": row.get("local_date"),
            "as_of_utc": row.get("as_of_utc"),
            "phase": row.get("phase"),
            "fifth_layer_verdict": row.get("fifth_layer_verdict"),
        })
    return {
        "schema_version": timing.get("schema_version"),
        "generated_at_utc": timing.get("generated_at_utc"),
        "rows": rows,
    }


def _probability_rows(event: Mapping[str, Any]) -> list[dict[str, Any]]:
    surface = event.get("probability_surface") or {}
    if not isinstance(surface, Mapping) or surface.get("status") != "available":
        return []
    result: list[dict[str, Any]] = []
    for row in surface.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        probability = number(row.get("probability"))
        interval = row.get("interval_c") or {}
        if probability is None or not (0.0 <= probability <= 1.0) or not isinstance(interval, Mapping):
            continue
        result.append({
            "bucket_label": str(row.get("bucket_label") or ""),
            "bucket_market_unit": row.get("bucket_market_unit"),
            "bucket_interval_c": {"low": interval.get("low"), "high": interval.get("high")},
            "weather_probability": probability,
            "underlying_yes_probability": probability,
            "side": "YES",
        })
    return result


def _model_fingerprint(event: Mapping[str, Any]) -> str | None:
    model = event.get("model") or {}
    provenance = model.get("forecast_run_provenance") if isinstance(model, Mapping) else None
    if not isinstance(provenance, Mapping) or not provenance:
        return None
    return sha256_json({
        "forecast_run_provenance": provenance,
        "forecast_models": model.get("forecast_models"),
        "probability_formula_version": event.get("probability_formula_version"),
    })


def _book_reprice_fingerprint(event: Mapping[str, Any]) -> str | None:
    """Hash executable book economics, excluding generation and receipt clocks."""

    rows: list[dict[str, Any]] = []
    for quote in event.get("market_ladder") or []:
        if not isinstance(quote, Mapping):
            continue
        if str(quote.get("side") or "").upper() != "YES":
            continue
        token = str(quote.get("token_id") or "")
        label = str(quote.get("bucket_label") or "")
        if not token or not label:
            continue
        rows.append({
            "token_id": token,
            "bucket_label": label,
            "bucket_market_unit": quote.get("bucket_market_unit"),
            "bucket_interval_c": quote.get("bucket_interval_c"),
            "present": quote.get("present"),
            "fetch_status": quote.get("fetch_status"),
            "best_bid": quote.get("best_bid"),
            "best_ask": quote.get("best_ask"),
            "spread": quote.get("spread"),
            "bids_top": quote.get("bids_top"),
            "asks_top": quote.get("asks_top"),
            "fill_1usd": quote.get("fill_1usd"),
            "order_min_size": quote.get("order_min_size"),
        })
    if not rows:
        return None
    return sha256_json(sorted(rows, key=lambda row: (row["token_id"], row["bucket_label"])))


def _yes_book_price_context(event: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Persist only the compact price identity needed for cross-bucket races."""

    result: dict[str, dict[str, Any]] = {}
    for quote in event.get("market_ladder") or []:
        if not isinstance(quote, Mapping):
            continue
        if str(quote.get("side") or "").upper() != "YES":
            continue
        label = str(quote.get("bucket_label") or "")
        token = str(quote.get("token_id") or "")
        interval = quote.get("bucket_interval_c")
        if not label or not token or not isinstance(interval, Mapping):
            continue
        result[label] = {
            "token_id": token,
            "bucket_market_unit": quote.get("bucket_market_unit"),
            "bucket_interval_c": {
                "low": interval.get("low"),
                "high": interval.get("high"),
            },
            "best_bid": quote.get("best_bid"),
            "best_ask": quote.get("best_ask"),
        }
    return result


def _event_context(
    event: Mapping[str, Any], timing_row: Mapping[str, Any] | None,
) -> dict[str, Any]:
    model = event.get("model") if isinstance(event.get("model"), Mapping) else {}
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    probabilities = {
        row["bucket_label"]: row["weather_probability"]
        for row in _probability_rows(event)
        if row["bucket_label"]
    }
    return {
        "captured_at_utc": event.get("captured_at_utc"),
        "model_fingerprint": _model_fingerprint(event),
        "forecast_mean_c": model.get("forecast_mean_c"),
        "model_values_c": [
            value for value in (
                number(item) for item in (model.get("values_c") or [])
            ) if value is not None
        ],
        "probabilities": probabilities,
        "book_reprice_fingerprint": _book_reprice_fingerprint(event),
        "yes_book_prices": _yes_book_price_context(event),
        "running_max_c": weather.get("operational_running_daily_max_c"),
        "source_observed_at_utc": weather.get("source_observed_at_utc"),
        "phase": (timing_row or {}).get("phase"),
        "fifth_layer_verdict": (timing_row or {}).get("fifth_layer_verdict"),
        "timing_as_of_utc": (timing_row or {}).get("as_of_utc"),
    }


def _baseline_contexts(
    atomic: Mapping[str, Any], timing: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    timing_rows = _timing_index(timing)
    result: dict[str, dict[str, Any]] = {}
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        key = f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"
        if key != "|":
            result[key] = _event_context(event, timing_rows.get(key))
    return result


def initialize_state(
    atomic: Mapping[str, Any], timing: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime,
) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "cohort_id": "weather_reprice_strategy_lab_v1",
        "current_cycle_id": "cycle3_legacy",
        "cycle_boundary_utc": reference.isoformat(),
        "cycle_boundary_capture_generation_id": atomic.get("capture_generation_id"),
        "cycle_boundary_history": [],
        "activation_boundary_utc": reference.isoformat(),
        "initialized_at_utc": reference.isoformat(),
        "contract_sha256": contract_sha256,
        "baseline_capture_generation_id": atomic.get("capture_generation_id"),
        "last_event_contexts": _baseline_contexts(atomic, timing),
        "known_timing_state": _compact_timing_state(timing),
        "pending_triggers": {},
        "seen_signal_trigger_ids": [],
        "evaluations_by_trigger_id": {},
        "evaluation_summary": _empty_evaluation_summary(),
        "evaluation_archive_outbox": [],
        "evaluation_archive_committed_count": 0,
        "hot_state_epoch": HOT_STATE_EPOCH,
        "hot_state_migrated_at_utc": reference.isoformat(),
        "active_positions": {},
        "closed_positions": {},
        "seen_market_observation_ids": [],
        "all_preexisting_atomic_events_excluded": True,
        "exit_policy_epoch": "expanded_exit_policies_v2",
        "exit_policy_expansion_boundary_utc": reference.isoformat(),
        "legacy_pending_trigger_ids": [],
        "entry_policy_set_after_boundary": list(EXIT_POLICIES),
        "signal_family_epoch": "persistent_value_signal_family_v5",
        "signal_family_expansion_boundary_utc": reference.isoformat(),
        "price_recheck_expansion_boundary_utc": reference.isoformat(),
        "persistent_value_expansion_boundary_utc": reference.isoformat(),
        "entry_signal_set_after_boundary": list(SIGNAL_FAMILIES),
        "family_disposition_epoch": FAMILY_DISPOSITION_EPOCH,
        "family_disposition_boundary_utc": reference.isoformat(),
        "family_dispositions_after_boundary": dict(FAMILY_DISPOSITIONS),
        "legacy_disposition_pending_trigger_ids": [],
        "entry_integrity_epoch": ENTRY_INTEGRITY_EPOCH,
        "entry_integrity_boundary_utc": reference.isoformat(),
        "source_authority_contract": SOURCE_AUTHORITY_CONTRACT,
        "coherent_exposure_contract": COHERENT_EXPOSURE_CONTRACT,
        "causal_invalidation_shadow_epoch": CAUSAL_INVALIDATION_SHADOW_EPOCH,
        "causal_invalidation_shadow_activation_boundary_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    }


def _validate_cycle_id(value: Any) -> str:
    cycle_id = str(value or "").strip().lower()
    if not cycle_id or len(cycle_id) > 64:
        raise ValueError("weather reprice cycle id invalid")
    if not all(character.isalnum() or character in "-_" for character in cycle_id):
        raise ValueError("weather reprice cycle id invalid")
    return cycle_id


def _sealed_cycle_boundary_receipt(payload: Mapping[str, Any]) -> dict[str, Any]:
    receipt = dict(payload)
    receipt.pop("receipt_sha256", None)
    receipt["receipt_sha256"] = sha256_json(receipt)
    return receipt


def validate_cycle_boundary_receipt(receipt: Mapping[str, Any]) -> None:
    if receipt.get("schema_version") != CYCLE_BOUNDARY_SCHEMA:
        raise ValueError("weather reprice cycle boundary schema mismatch")
    if receipt.get("safety") != SAFETY:
        raise ValueError("weather reprice cycle boundary safety mismatch")
    expected = _sealed_cycle_boundary_receipt(receipt)
    if receipt.get("receipt_sha256") != expected.get("receipt_sha256"):
        raise ValueError("weather reprice cycle boundary receipt hash mismatch")


def migrate_cycle_boundary_state(
    state: Mapping[str, Any], atomic: Mapping[str, Any], timing: Mapping[str, Any],
    contract_sha256: str, cycle_id: str, *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Start a prospective paper cycle without rewriting prior evidence."""

    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("weather reprice lab state safety mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("weather reprice lab contract changed; migration required")
    requested_cycle_id = _validate_cycle_id(cycle_id)
    existing_cycle_id = str(state.get("current_cycle_id") or "cycle3_legacy")
    if requested_cycle_id == existing_cycle_id:
        stored = state.get("current_cycle_boundary_receipt")
        if not isinstance(stored, Mapping):
            raise ValueError("weather reprice current cycle receipt missing")
        validate_cycle_boundary_receipt(stored)
        return dict(state), dict(stored)
    history = state.get("cycle_boundary_history") or []
    if not isinstance(history, list):
        raise ValueError("weather reprice cycle boundary history invalid")
    used_cycle_ids = {
        str(row.get(field) or "")
        for row in history if isinstance(row, Mapping)
        for field in ("cycle_id", "previous_cycle_id")
    }
    if requested_cycle_id in used_cycle_ids:
        raise ValueError("weather reprice cycle id already used")

    pending = state.get("pending_triggers") or {}
    evaluations = state.get("evaluations_by_trigger_id") or {}
    if not isinstance(pending, Mapping) or not isinstance(evaluations, Mapping):
        raise ValueError("weather reprice pending state invalid")
    seen = set(state.get("seen_signal_trigger_ids") or [])
    summary = dict(state.get("evaluation_summary") or _empty_evaluation_summary())
    outbox = [dict(row) for row in (state.get("evaluation_archive_outbox") or [])]
    superseded = 0
    for trigger_id in sorted(set(pending) | set(evaluations)):
        previous = evaluations.get(trigger_id)
        evaluation = dict(previous) if isinstance(previous, Mapping) else {}
        trigger = pending.get(trigger_id)
        trigger_row = trigger if isinstance(trigger, Mapping) else {}
        evaluation.update({
            "schema_version": EVALUATION_SCHEMA,
            "evaluation_id": str(trigger_id),
            "signal_family": evaluation.get("signal_family") or trigger_row.get("signal_family"),
            "station": evaluation.get("station") or trigger_row.get("station"),
            "local_date": evaluation.get("local_date") or trigger_row.get("local_date"),
            "event_slug": evaluation.get("event_slug") or trigger_row.get("event_slug"),
            "evaluated_at_utc": reference.isoformat(),
            "status": "REJECTED_FINAL",
            "reasons": sorted(set([
                *(evaluation.get("reasons") or []),
                "superseded_by_cycle_boundary",
            ])),
            "cycle_id": existing_cycle_id,
            "monetary_permission": False,
            **SAFETY,
        })
        outbox.append(_evaluation_archive_record(str(trigger_id), evaluation))
        summary = _add_evaluation_to_summary(summary, evaluation)
        seen.add(str(trigger_id))
        superseded += 1

    atomic_generation = str(atomic.get("capture_generation_id") or "")
    receipt = _sealed_cycle_boundary_receipt({
        "schema_version": CYCLE_BOUNDARY_SCHEMA,
        "cycle_id": requested_cycle_id,
        "previous_cycle_id": existing_cycle_id,
        "boundary_utc": reference.isoformat(),
        "baseline_capture_generation_id": atomic_generation,
        "contract_sha256": contract_sha256,
        "pre_boundary_state_sha256": sha256_json(state),
        "preserved_active_positions": len(state.get("active_positions") or {}),
        "preserved_closed_positions": len(state.get("closed_positions") or {}),
        "superseded_pending_evaluations": superseded,
        "replay_allowed": False,
        "formulas_changed": False,
        "safety": dict(SAFETY),
    })
    next_state = dict(state)
    next_state.update({
        "updated_at_utc": reference.isoformat(),
        "current_cycle_id": requested_cycle_id,
        "cycle_boundary_utc": reference.isoformat(),
        "cycle_boundary_capture_generation_id": atomic_generation,
        "current_cycle_boundary_receipt": receipt,
        "cycle_boundary_history": [*history, receipt],
        "baseline_capture_generation_id": atomic_generation,
        "last_capture_generation_id": atomic_generation,
        "last_event_contexts": _baseline_contexts(atomic, timing),
        "known_timing_state": _compact_timing_state(timing),
        "pending_triggers": {},
        "legacy_pending_trigger_ids": [],
        "legacy_disposition_pending_trigger_ids": [],
        "seen_signal_trigger_ids": sorted(seen),
        "evaluations_by_trigger_id": {},
        "evaluation_summary": summary,
        "evaluation_archive_outbox": outbox,
        "all_preexisting_atomic_events_excluded": True,
        "safety": dict(SAFETY),
    })
    return next_state, receipt


def migrate_entry_integrity_state(
    state: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    """Adopt universal authority and exposure coherence prospectively.

    Existing active/closed paper evidence is retained exactly. Pending and
    future triggers must pass the new generation-bound authority gate; no old
    trigger is grandfathered into a new paper entry.
    """

    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("weather reprice lab state safety mismatch")
    if state.get("entry_integrity_epoch") == ENTRY_INTEGRITY_EPOCH:
        if state.get("source_authority_contract") != SOURCE_AUTHORITY_CONTRACT:
            raise ValueError("weather reprice source authority contract mismatch")
        if state.get("coherent_exposure_contract") != COHERENT_EXPOSURE_CONTRACT:
            raise ValueError("weather reprice coherent exposure contract mismatch")
        return dict(state)
    migrated = dict(state)
    migrated.update({
        "entry_integrity_epoch": ENTRY_INTEGRITY_EPOCH,
        "entry_integrity_boundary_utc": reference.isoformat(),
        "source_authority_contract": SOURCE_AUTHORITY_CONTRACT,
        "coherent_exposure_contract": COHERENT_EXPOSURE_CONTRACT,
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return migrated


def migrate_exit_policy_state(
    state: Mapping[str, Any], contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    """Adopt the expanded policy set without backfilling old entry groups.

    Existing positions keep their original policy.  Triggers already pending at
    the migration boundary may still recover, but may open only the two legacy
    policies.  Only triggers first observed after the boundary can open the
    expanded forward cohort.
    """

    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("weather reprice lab state safety mismatch")
    if state.get("exit_policy_epoch") == "expanded_exit_policies_v2":
        if state.get("contract_sha256") != contract_sha256:
            raise ValueError("expanded weather reprice state contract mismatch")
        return dict(state)
    positions = [
        *(state.get("active_positions") or {}).values(),
        *(state.get("closed_positions") or {}).values(),
    ]
    unexpected = sorted({
        str(row.get("exit_policy") or "")
        for row in positions if isinstance(row, Mapping)
    } - set(LEGACY_EXIT_POLICIES))
    if unexpected:
        raise ValueError("refusing exit-policy migration with unexpected policies: " + ",".join(unexpected))
    migrated = dict(state)
    migrated.update({
        "contract_sha256": contract_sha256,
        "exit_policy_epoch": "expanded_exit_policies_v2",
        "exit_policy_expansion_boundary_utc": reference.isoformat(),
        "legacy_pending_trigger_ids": sorted(
            str(key) for key in (state.get("pending_triggers") or {})
        ),
        "entry_policy_set_after_boundary": list(EXIT_POLICIES),
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return migrated


def migrate_signal_family_state(
    state: Mapping[str, Any], contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    """Add signal families prospectively without rewriting earlier evidence."""

    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("weather reprice lab state safety mismatch")
    if (
        state.get("exit_policy_epoch") != "expanded_exit_policies_v2"
        or tuple(state.get("entry_policy_set_after_boundary") or ()) != EXIT_POLICIES
    ):
        raise ValueError("weather reprice exit-policy expansion required before signals")
    epoch = state.get("signal_family_epoch")
    if epoch == "persistent_value_signal_family_v5":
        if state.get("contract_sha256") != contract_sha256:
            raise ValueError("expanded weather reprice signal contract mismatch")
        return dict(state)
    if epoch == "price_recheck_signal_family_v4":
        allowed_existing = PRE_PERSISTENT_VALUE_SIGNAL_FAMILIES
    elif epoch == "expanded_signal_families_v3":
        allowed_existing = PRE_PRICE_RECHECK_SIGNAL_FAMILIES
    else:
        allowed_existing = LEGACY_SIGNAL_FAMILIES
    positions = [
        *(state.get("active_positions") or {}).values(),
        *(state.get("closed_positions") or {}).values(),
    ]
    unexpected = sorted({
        str(row.get("signal_family") or "")
        for row in positions if isinstance(row, Mapping)
    } - set(allowed_existing))
    if unexpected:
        raise ValueError(
            "refusing signal-family migration with unexpected families: "
            + ",".join(unexpected)
        )
    pending = state.get("pending_triggers") or {}
    pending_unexpected = sorted({
        str(row.get("signal_family") or "")
        for row in pending.values() if isinstance(row, Mapping)
    } - set(allowed_existing))
    if pending_unexpected:
        raise ValueError(
            "refusing signal-family migration with unexpected pending families: "
            + ",".join(pending_unexpected)
        )
    migrated = dict(state)
    migrated.update({
        "contract_sha256": contract_sha256,
        "signal_family_epoch": "persistent_value_signal_family_v5",
        "signal_family_expansion_boundary_utc": (
            state.get("signal_family_expansion_boundary_utc")
            or reference.isoformat()
        ),
        "price_recheck_expansion_boundary_utc": (
            state.get("price_recheck_expansion_boundary_utc")
            or reference.isoformat()
        ),
        "persistent_value_expansion_boundary_utc": reference.isoformat(),
        "entry_signal_set_after_boundary": list(SIGNAL_FAMILIES),
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return migrated


def migrate_family_disposition_state(
    state: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    """Freeze cycle-2 family tiers prospectively without rewriting evidence.

    Existing active/closed positions and their accounting remain byte-for-byte
    equivalent.  Triggers already pending at the boundary remain in the legacy
    comparison cohort; only later causal triggers receive the new permission.
    """

    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("weather reprice lab state safety mismatch")
    if (
        state.get("signal_family_epoch") != "persistent_value_signal_family_v5"
        or tuple(state.get("entry_signal_set_after_boundary") or ())
        != SIGNAL_FAMILIES
    ):
        raise ValueError("weather reprice signal-family expansion required")
    if state.get("family_disposition_epoch") == FAMILY_DISPOSITION_EPOCH:
        if state.get("family_dispositions_after_boundary") != FAMILY_DISPOSITIONS:
            raise ValueError("weather reprice family disposition contract mismatch")
        return dict(state)
    migrated = dict(state)
    migrated.update({
        "family_disposition_epoch": FAMILY_DISPOSITION_EPOCH,
        "family_disposition_boundary_utc": reference.isoformat(),
        "family_dispositions_after_boundary": dict(FAMILY_DISPOSITIONS),
        "legacy_disposition_pending_trigger_ids": sorted(
            str(key) for key in (state.get("pending_triggers") or {})
        ),
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return migrated


def _trigger_precedes_family_disposition_boundary(
    trigger: Mapping[str, Any], state: Mapping[str, Any],
) -> bool:
    boundary = parse_time(state.get("family_disposition_boundary_utc"))
    context = trigger.get("trigger_context")
    captured = parse_time(
        context.get("captured_at_utc") if isinstance(context, Mapping) else None
    )
    return boundary is None or captured is None or captured <= boundary


def _trigger_precedes_exit_policy_boundary(
    trigger: Mapping[str, Any], state: Mapping[str, Any],
) -> bool:
    """Keep source snapshots captured before migration in the legacy cohort.

    The first post-migration lab cycle can observe an atomic generation that was
    captured just before the migration command ran.  Classifying only the
    triggers already present in ``pending_triggers`` would therefore leak that
    pre-boundary generation into the expanded exit-policy cohort.
    """

    boundary = parse_time(state.get("exit_policy_expansion_boundary_utc"))
    context = trigger.get("trigger_context")
    captured = parse_time(
        context.get("captured_at_utc") if isinstance(context, Mapping) else None
    )
    return boundary is None or captured is None or captured <= boundary


def _new_family_trigger_is_prospective(
    trigger: Mapping[str, Any], state: Mapping[str, Any],
) -> bool:
    family = str(trigger.get("signal_family") or "")
    if family in LEGACY_SIGNAL_FAMILIES:
        return True
    if family in PERSISTENT_VALUE_SIGNAL_FAMILIES:
        boundary_field = "persistent_value_expansion_boundary_utc"
    elif family in PRE_PRICE_RECHECK_SIGNAL_FAMILIES:
        boundary_field = "signal_family_expansion_boundary_utc"
    else:
        boundary_field = "price_recheck_expansion_boundary_utc"
    boundary = parse_time(state.get(boundary_field))
    context = trigger.get("trigger_context")
    captured = parse_time(
        context.get("captured_at_utc") if isinstance(context, Mapping) else None
    )
    return boundary is not None and captured is not None and captured > boundary


def _validate_atomic(
    atomic: Mapping[str, Any], *, reference: datetime, max_age_seconds: float,
) -> list[str]:
    reasons: list[str] = []
    if atomic.get("schema_version") != "atomic_probability_passport_v1":
        reasons.append("atomic_schema_mismatch")
    if atomic.get("snapshot_status") != "complete":
        reasons.append("atomic_snapshot_incomplete")
    atomic_safety = atomic.get("safety") or {}
    if any(atomic_safety.get(key) != expected for key, expected in SAFETY.items() if key != "shadow_only"):
        reasons.append("atomic_safety_mismatch")
    generation = str(atomic.get("capture_generation_id") or "")
    if not generation:
        reasons.append("atomic_generation_missing")
    captured = parse_time(atomic.get("captured_at_utc"))
    if captured is None or captured > reference:
        reasons.append("atomic_clock_invalid")
    elif (reference - captured).total_seconds() > max_age_seconds:
        reasons.append("atomic_snapshot_stale")
    if atomic.get("row_generation_mismatches") not in (0, [], None):
        reasons.append("atomic_row_generation_mismatch")
    if atomic.get("intraday_row_evidence_mismatches") not in (0, [], None):
        reasons.append("atomic_intraday_evidence_mismatch")
    return sorted(set(reasons))


def _validate_source_authority_snapshot(
    source_authority: Mapping[str, Any], *, atomic_generation: str,
    atomic_captured_at: datetime | None, reference: datetime,
) -> list[str]:
    reasons: list[str] = []
    if source_authority.get("schema_version") != SOURCE_AUTHORITY_SCHEMA:
        reasons.append("source_authority_schema_mismatch")
    if str(source_authority.get("capture_generation_id") or "") != atomic_generation:
        reasons.append("source_authority_generation_mismatch")
    if source_authority.get("safety") != SAFETY:
        reasons.append("source_authority_safety_mismatch")
    generated = parse_time(source_authority.get("generated_at_utc"))
    if (
        generated is None or atomic_captured_at is None
        or generated < atomic_captured_at or generated > reference
    ):
        reasons.append("source_authority_clock_not_bound_to_atomic")
    elif (reference - generated).total_seconds() > 600:
        reasons.append("source_authority_snapshot_stale")
    if not isinstance(source_authority.get("rows"), list):
        reasons.append("source_authority_rows_missing")
    return sorted(set(reasons))


def _source_authority_entry_gate(
    event: Mapping[str, Any], source_authority: Mapping[str, Any],
    *, atomic_generation: str,
) -> tuple[list[str], dict[str, Any]]:
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    event_slug = str(event.get("event_slug") or "")
    matches = [
        row for row in source_authority.get("rows") or []
        if isinstance(row, Mapping)
        and str(row.get("station") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
        and str(row.get("event_slug") or "") == event_slug
        and str(row.get("capture_generation_id") or "") == atomic_generation
    ]
    if len(matches) != 1:
        return ["source_authority_row_missing_or_duplicate"], {
            "station": station,
            "local_date": local_date,
            "event_slug": event_slug,
            "capture_generation_id": atomic_generation,
            "verdict": None,
            "new_positive_paper_entry_allowed": False,
        }
    row = matches[0]
    reasons: list[str] = []
    verdict = str(row.get("verdict") or "")
    if verdict != "GREEN":
        reasons.append(f"source_authority_not_green:{verdict or 'missing'}")
    if row.get("new_positive_paper_entry_allowed") is not True:
        reasons.append("source_authority_positive_entry_not_allowed")
    authority = (
        row.get("source_authority")
        if isinstance(row.get("source_authority"), Mapping) else {}
    )
    authorized = number(authority.get("authorized_max_c"))
    if authorized is None:
        reasons.append("settlement_authorized_max_missing")
    if authority.get("source_conflict") is True:
        reasons.append("settlement_operational_source_conflict")
    if authority.get("potential_stale_source_conflict") is True:
        reasons.append("settlement_receipt_stale_conflict")
    if authority.get("operational_only_source_controls_probability_surface") is True:
        reasons.append("operational_only_source_controls_probability_surface")
    receipt = {
        "station": station,
        "local_date": local_date,
        "event_slug": event_slug,
        "capture_generation_id": atomic_generation,
        "verdict": verdict or None,
        "new_positive_paper_entry_allowed": (
            row.get("new_positive_paper_entry_allowed") is True
        ),
        "basis": authority.get("basis"),
        "authorized_max_c": authorized,
        "operational_max_c": number(authority.get("operational_max_c")),
        "source_conflict": authority.get("source_conflict") is True,
        "potential_stale_source_conflict": (
            authority.get("potential_stale_source_conflict") is True
        ),
        "fast_source_decision_influence": False,
    }
    return sorted(set(reasons)), receipt


def _causal_invalidation_shadow_check(
    event: Mapping[str, Any], position: Mapping[str, Any],
    source_authority: Mapping[str, Any], observation: Mapping[str, Any], *,
    atomic_generation: str, reference: datetime,
) -> dict[str, Any]:
    """Observe a certain-loss exit without changing any paper position.

    An exact YES bucket becomes irreversibly impossible once the fresh,
    identity-bound settlement high-water is strictly above its upper bound.
    This is materially different from a model probability decrease: the
    temperature maximum cannot move backwards.  The receipt remains shadow
    only and records whether the exact token could actually be sold at that
    causal instant.
    """

    base = {
        "schema_version": CAUSAL_INVALIDATION_SHADOW_SCHEMA,
        "position_id": position.get("position_id"),
        "entry_group_id": position.get("entry_group_id"),
        "station": position.get("station"),
        "local_date": position.get("local_date"),
        "token_id": position.get("token_id"),
        "bucket_label": position.get("bucket_label"),
        "capture_generation_id": atomic_generation or None,
        "evaluated_at_utc": reference.isoformat(),
        **SAFETY,
    }
    if str(position.get("side") or "YES").upper() != "YES":
        return {**base, "status": "NOT_APPLICABLE", "reasons": ["only_exact_yes_is_supported"]}
    interval = position.get("bucket_interval_c")
    if not isinstance(interval, Mapping):
        return {**base, "status": "NO_EVIDENCE", "reasons": ["bucket_interval_missing"]}
    upper = number(interval.get("high"))
    if upper is None:
        return {**base, "status": "NOT_APPLICABLE", "reasons": ["open_upper_bucket_not_irreversibly_excluded"]}

    gate_reasons, authority = _source_authority_entry_gate(
        event, source_authority, atomic_generation=atomic_generation,
    )
    # Entry permission can be false after the market/day lifecycle advances;
    # it does not invalidate an otherwise fresh settlement high-water receipt.
    authority_reasons = [
        reason for reason in gate_reasons
        if reason != "source_authority_positive_entry_not_allowed"
    ]
    authorized = number(authority.get("authorized_max_c"))
    common = {
        **base,
        "bucket_upper_c": upper,
        "authorized_max_c": authorized,
        "source_authority_receipt": authority,
    }
    if authority_reasons or authorized is None:
        return {
            **common,
            "status": "NO_EVIDENCE",
            "reasons": sorted(set(authority_reasons or ["settlement_authorized_max_missing"])),
        }
    if authorized <= upper + 1e-9:
        return {**common, "status": "MONITORING", "reasons": []}

    mark_proven = (
        observation.get("status") == "PROVEN"
        and number(observation.get("exit_pnl_after_all_costs_usd")) is not None
    )
    return {
        **common,
        "status": "TRIGGERED",
        "reasons": ["settlement_high_water_above_exact_bucket"],
        "triggered_at_utc": observation.get("captured_at_utc") or reference.isoformat(),
        "exit_mark_status": "PROVEN" if mark_proven else "NO_EVIDENCE",
        "exit_mark_reasons": (
            [] if mark_proven else sorted(set(
                str(reason) for reason in observation.get("reasons") or [] if reason
            ))
        ),
        "exit_average_bid": observation.get("exit_average_bid") if mark_proven else None,
        "exit_pnl_after_all_costs_usd": (
            number(observation.get("exit_pnl_after_all_costs_usd"))
            if mark_proven else None
        ),
    }


def _record_causal_invalidation_shadow(
    position: dict[str, Any], check: Mapping[str, Any],
) -> None:
    """Keep the first causal trigger and first executable exit, bounded."""

    position["causal_invalidation_shadow_last_check"] = dict(check)
    if check.get("status") != "TRIGGERED":
        return
    receipt = position.get("causal_invalidation_shadow")
    if not isinstance(receipt, Mapping) or not receipt:
        receipt = {
            "schema_version": CAUSAL_INVALIDATION_SHADOW_SCHEMA,
            "first_trigger": dict(check),
            "first_executable_exit": None,
            "decision_influence": False,
        }
    else:
        receipt = dict(receipt)
    if (
        not isinstance(receipt.get("first_executable_exit"), Mapping)
        and check.get("exit_mark_status") == "PROVEN"
    ):
        receipt["first_executable_exit"] = dict(check)
    receipt["last_checked_at_utc"] = check.get("evaluated_at_utc")
    position["causal_invalidation_shadow"] = receipt


def _timing_reasons(
    timing: Mapping[str, Any], row: Mapping[str, Any] | None,
    event: Mapping[str, Any], *, reference: datetime, max_age_seconds: float,
) -> list[str]:
    reasons: list[str] = []
    if timing.get("schema_version") != "peak_timing_shadow_state_v2":
        reasons.append("timing_schema_mismatch")
    generated = parse_time(timing.get("generated_at_utc"))
    if generated is None or generated > reference:
        reasons.append("timing_generation_clock_invalid")
    elif (reference - generated).total_seconds() > max_age_seconds:
        reasons.append("timing_state_stale")
    if not isinstance(row, Mapping):
        reasons.append("timing_station_date_missing")
        return reasons
    as_of = parse_time(row.get("as_of_utc"))
    captured = parse_time(event.get("captured_at_utc"))
    if as_of is None or captured is None or as_of > captured:
        reasons.append("timing_not_causal_to_atomic")
    elif (captured - as_of).total_seconds() > max_age_seconds:
        reasons.append("timing_row_stale_at_atomic")
    if str(row.get("station") or "").upper() != str(event.get("icao") or "").upper():
        reasons.append("timing_station_mismatch")
    if str(row.get("local_date") or "") != str(event.get("local_date") or ""):
        reasons.append("timing_local_date_mismatch")
    return sorted(set(reasons))


def _event_integrity_reasons(
    event: Mapping[str, Any], *, atomic_generation: str,
    atomic_captured_at: datetime | None,
) -> list[str]:
    reasons: list[str] = []
    if str(event.get("capture_generation_id") or "") != atomic_generation:
        reasons.append("event_generation_mismatch")
    captured = parse_time(event.get("captured_at_utc"))
    if captured is None or atomic_captured_at is None or captured > atomic_captured_at:
        reasons.append("event_clock_noncausal_to_atomic")
    if str(event.get("icao") or "").strip() == "":
        reasons.append("event_station_missing")
    if str(event.get("local_date") or "").strip() == "":
        reasons.append("event_local_date_missing")
    if str(event.get("event_slug") or "").strip() == "":
        reasons.append("event_slug_missing")
    if str(event.get("market_unit") or "") not in {"C", "F"}:
        reasons.append("event_market_unit_invalid")
    expected_bucket_rule = (
        "one_decimal_floor"
        if str(event.get("icao") or "").upper() == "HKO"
        else "nearest_integer"
    )
    if str(event.get("bucket_rule") or "") != expected_bucket_rule:
        reasons.append("event_bucket_rule_mismatch")
    return sorted(set(reasons))


def _weather_evidence_reasons(
    event: Mapping[str, Any], *, maximum_age_seconds: float,
) -> list[str]:
    reasons: list[str] = []
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    if event.get("source_status") != "complete":
        reasons.append("event_source_status_incomplete")
    if weather.get("date_aligned") is not True:
        reasons.append("weather_source_date_not_aligned")
    observed = parse_time(weather.get("source_observed_at_utc"))
    captured = parse_time(event.get("captured_at_utc"))
    if observed is None or captured is None or observed > captured:
        reasons.append("weather_source_clock_noncausal")
    elif (captured - observed).total_seconds() > maximum_age_seconds:
        reasons.append("weather_source_stale_at_atomic")
    if number(weather.get("operational_running_daily_max_c")) is None:
        reasons.append("weather_running_max_missing")
    return sorted(set(reasons))


def _quotes_for_candidate(
    event: Mapping[str, Any], candidate: Mapping[str, Any],
) -> list[Mapping[str, Any]]:
    bucket_label = str(candidate.get("bucket_label") or "")
    side = str(candidate.get("side") or "YES").upper()
    matches = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping)
        and str(row.get("side") or "").upper() == side
        and str(row.get("bucket_label") or "") == bucket_label
    ]
    if matches:
        return matches
    roles = event.get("strategy_roles")
    if side == "NO" and isinstance(roles, Mapping):
        role = roles.get("higher_step_1_no")
        if (
            isinstance(role, Mapping)
            and str(role.get("side") or "").upper() == side
            and str(role.get("bucket_label") or "") == bucket_label
        ):
            return [role]
    return []


def _native_temperature_to_c(value: float, unit: str) -> float | None:
    if unit == "C":
        return value
    if unit == "F":
        return (value - 32.0) * 5.0 / 9.0
    return None


def _settlement_source_high_water_c(event: Mapping[str, Any]) -> float | None:
    """Return only a causal, identity-bound settlement-source high-water."""

    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    captured = parse_time(event.get("captured_at_utc"))
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    candidates: list[float] = []
    aviation_candidate: float | None = None
    official = number(weather.get("official_history_running_daily_max_c"))
    if official is not None:
        candidates.append(official)
    aviation = weather.get("aviation_context")
    aviation_evidence = (
        aviation.get("station_day_high_water_evidence")
        if isinstance(aviation, Mapping) else None
    )
    if isinstance(aviation_evidence, Mapping):
        aviation_station = str(aviation_evidence.get("station") or "").upper()
        aviation_market = str(
            aviation_evidence.get("market_station") or ""
        ).upper()
        aviation_settlement = str(
            aviation_evidence.get("settlement_station") or ""
        ).upper()
        aviation_observed = parse_time(
            aviation_evidence.get("high_water_observation_utc")
        )
        aviation_capture = parse_time(aviation_evidence.get("capture_utc"))
        aviation_high = number(
            aviation_evidence.get("retained_station_day_high_water_c")
        )
        aviation_identity_proven = (
            aviation_evidence.get("status") == "PROVEN"
            and aviation_evidence.get("all_observations_retained") is True
            and aviation_station == station
            and aviation_market == station
            and aviation_settlement == station
            and str(aviation_evidence.get("local_date") or "") == local_date
        )
        aviation_causal = (
            captured is not None
            and aviation_observed is not None
            and aviation_capture is not None
            and aviation_observed <= aviation_capture <= captured
        )
        if aviation_identity_proven and aviation_causal and aviation_high is not None:
            aviation_candidate = aviation_high
    proof = weather.get("wu_intraday_settlement_station_observation")
    if not isinstance(proof, Mapping):
        return max(candidates) if candidates else aviation_candidate
    evidence = proof.get("station_day_high_water_evidence")
    if not isinstance(evidence, Mapping):
        return max(candidates) if candidates else aviation_candidate
    observed = parse_time(proof.get("station_day_max_observed_at_utc"))
    first_seen = parse_time(proof.get("station_day_max_first_seen_at_utc"))
    native = number(proof.get("station_day_max_native"))
    unit = str(evidence.get("native_unit") or "")
    identity_proven = (
        proof.get("settlement_source_identity_status") == "PROVEN"
        and evidence.get("settlement_source_identity_status") == "PROVEN"
        and str(proof.get("station") or "").upper() == station
        and str(evidence.get("station") or "").upper() == station
        and str(proof.get("local_date") or "") == local_date
        and str(evidence.get("local_date") or "") == local_date
        and proof.get("all_observations_retained") is True
    )
    causal = (
        captured is not None
        and observed is not None
        and first_seen is not None
        and observed <= first_seen <= captured
    )
    converted = (
        _native_temperature_to_c(native, unit)
        if native is not None else None
    )
    if identity_proven and causal and converted is not None:
        candidates.append(converted)
    return max(candidates) if candidates else aviation_candidate


def _settlement_source_conflict_reasons(
    event: Mapping[str, Any], candidate: Mapping[str, Any],
) -> list[str]:
    """Enforce irreversible high-water and quarantine unresolved hot conflicts."""

    if str(candidate.get("side") or "YES").upper() != "YES":
        return []
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    status = str(weather.get("source_status") or "").lower()
    cap = _settlement_source_high_water_c(event)
    interval = candidate.get("bucket_interval_c")
    if not isinstance(interval, Mapping):
        return ["settlement_source_candidate_interval_missing"]
    low = number(interval.get("low"))
    high = number(interval.get("high"))
    if cap is not None and high is not None and high < cap - 1e-9:
        return ["candidate_already_excluded_by_settlement_source_high_water"]
    explicit_conflict = "conflict" in status
    if not explicit_conflict:
        return []
    if cap is None:
        return ["settlement_source_conflict_cap_missing"]
    if low is not None and low > cap + 1e-9:
        return ["candidate_above_settlement_source_cap"]
    return []


def _ask_fill_cash(asks: Any, cash_usd: float) -> dict[str, Any]:
    levels: list[tuple[float, float]] = []
    for row in asks if isinstance(asks, list) else []:
        if not isinstance(row, Mapping):
            continue
        price = number(row.get("price"))
        size = number(row.get("size"))
        if price is not None and size is not None and 0.0 < price < 1.0 and size > 0.0:
            levels.append((price, size))
    remaining = cash_usd
    shares = 0.0
    spent = 0.0
    for price, size in sorted(levels):
        available_cash = price * size
        take_cash = min(remaining, available_cash)
        shares += take_cash / price
        spent += take_cash
        remaining -= take_cash
        if remaining <= 1e-9:
            break
    return {
        "fully_filled": remaining <= 1e-9 and shares > 0.0,
        "cash_usd": cash_usd,
        "cost_usd": spent,
        "shares": shares if shares > 0.0 else None,
        "average_ask": spent / shares if shares > 0.0 else None,
    }


def _entry_metrics(
    event: Mapping[str, Any], candidate: Mapping[str, Any], contract: Mapping[str, Any],
) -> dict[str, Any]:
    reasons: list[str] = _settlement_source_conflict_reasons(event, candidate)
    generation = str(event.get("capture_generation_id") or "")
    side = str(candidate.get("side") or "YES").upper()
    quotes = _quotes_for_candidate(event, candidate)
    quote: Mapping[str, Any] = quotes[0] if len(quotes) == 1 else {}
    if len(quotes) != 1:
        reasons.append("exact_side_book_missing_or_duplicate")
    if not quote.get("present") or quote.get("fetch_status") not in (None, "ok"):
        reasons.append("entry_book_not_present")
    if str(quote.get("capture_generation_id") or "") != generation:
        reasons.append("entry_book_generation_mismatch")
    if side not in {"YES", "NO"} or str(quote.get("side") or "").upper() != side:
        reasons.append("entry_side_mismatch")
    event_captured = parse_time(event.get("captured_at_utc"))
    quote_captured = parse_time(quote.get("captured_at_utc"))
    if event_captured is None or quote_captured is None or quote_captured > event_captured:
        reasons.append("entry_book_clock_noncausal")
    if str(quote.get("bucket_market_unit")) != str(candidate.get("bucket_market_unit")):
        reasons.append("entry_bucket_market_unit_mismatch")
    if quote.get("bucket_interval_c") != candidate.get("bucket_interval_c"):
        reasons.append("entry_bucket_interval_mismatch")
    token_id = str(quote.get("token_id") or "")
    if not token_id:
        reasons.append("entry_token_missing")
    best_ask = number(quote.get("best_ask"))
    best_bid = number(quote.get("best_bid"))
    asks = [
        (number(row.get("price")), number(row.get("size")))
        for row in quote.get("asks_top") or [] if isinstance(row, Mapping)
    ]
    asks = [(price, size) for price, size in asks if price is not None and size is not None and size > 0.0]
    bids = [
        (number(row.get("price")), number(row.get("size")))
        for row in quote.get("bids_top") or [] if isinstance(row, Mapping)
    ]
    bids = [(price, size) for price, size in bids if price is not None and size is not None and size > 0.0]
    if best_ask is None or not asks or abs(best_ask - min(price for price, _ in asks)) > 1e-9:
        reasons.append("entry_ask_ladder_inconsistent")
    if contract["entry"].get("requires_two_sided_entry_book") is True:
        if best_bid is None or not bids or abs(best_bid - max(price for price, _ in bids)) > 1e-9:
            reasons.append("entry_bid_ladder_inconsistent")
    computed_spread = best_ask - best_bid if best_ask is not None and best_bid is not None else None
    reported_spread = number(quote.get("spread"))
    if computed_spread is not None and (
        computed_spread < -1e-9 or reported_spread is None
        or abs(computed_spread - reported_spread) > 1e-6
    ):
        reasons.append("entry_spread_inconsistent")
    fill = quote.get("fill_1usd") if isinstance(quote.get("fill_1usd"), Mapping) else {}
    average = number(fill.get("avg_price"))
    cost = number(fill.get("cost_usd"))
    shares = number(fill.get("shares"))
    minimum = number(quote.get("order_min_size"))
    if fill.get("fully_filled") is not True or cost is None or abs(cost - 1.0) > 1e-6:
        reasons.append("one_dollar_entry_not_fully_filled")
    if average is None or best_ask is None or average + 1e-9 < best_ask:
        reasons.append("entry_average_ask_invalid")
    elif average > float(contract["entry"]["maximum_average_ask"]):
        reasons.append("entry_average_ask_above_cap")
    if shares is None or minimum is None or shares + 1e-9 < minimum:
        reasons.append("entry_order_minimum_not_met")
    probability = number(candidate.get("weather_probability"))
    fee = (
        taker_fee(shares, average, float(contract["entry"]["fee_rate"]))
        if shares is not None and average is not None else None
    )
    total = cost + fee if cost is not None and fee is not None else None
    expected_pnl = (
        probability * shares - total
        if probability is not None and shares is not None and total is not None else None
    )
    if probability is None:
        reasons.append("weather_probability_missing")
    if expected_pnl is None or expected_pnl < float(
        contract["entry"]["minimum_expected_settlement_edge_usd"]
    ):
        reasons.append("expected_settlement_edge_below_floor")
    scale_10usd = _ask_fill_cash(quote.get("asks_top"), 10.0)
    scale_average = number(scale_10usd.get("average_ask"))
    scale_shares = number(scale_10usd.get("shares"))
    scale_fee = (
        taker_fee(scale_shares, scale_average, float(contract["entry"]["fee_rate"]))
        if scale_shares is not None and scale_average is not None else None
    )
    scale_10usd.update({
        "entry_fee_usd": scale_fee,
        "entry_total_cost_usd": (
            float(scale_10usd["cost_usd"]) + scale_fee
            if scale_fee is not None else None
        ),
        "slippage_vs_1usd_average_ask": (
            scale_average - average
            if scale_average is not None and average is not None else None
        ),
        "decision_influence": False,
    })
    return {
        **dict(candidate),
        "token_id": token_id or None,
        "quote_captured_at_utc": quote.get("captured_at_utc"),
        "book_hash": quote.get("book_hash"),
        "entry_best_ask": best_ask,
        "entry_average_ask": average,
        "entry_best_bid": best_bid,
        "entry_spread": computed_spread,
        "entry_ask_depth_usd": quote.get("ask_depth_usd"),
        "entry_bid_depth_usd": quote.get("bid_depth_usd"),
        "entry_fee_usd": fee,
        "entry_total_cost_usd": total,
        "shares": shares,
        "order_min_size": minimum,
        "expected_settlement_pnl_usd": expected_pnl,
        "scale_10usd_entry": scale_10usd,
        "entry_reasons": sorted(set(reasons)),
        "entry_status": "PAPER_ENTRY" if not reasons else "OBSERVATION_ONLY",
    }


def _contains(interval: Mapping[str, Any], value: float) -> bool:
    low = number(interval.get("low"))
    high = number(interval.get("high"))
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def _current_candidate(event: Mapping[str, Any], context: Mapping[str, Any]) -> dict[str, Any] | None:
    running = number(context.get("running_max_c"))
    if running is None:
        return None
    matches = [row for row in _probability_rows(event) if _contains(row["bucket_interval_c"], running)]
    return matches[0] if len(matches) == 1 else None


def _next_candidate(event: Mapping[str, Any], context: Mapping[str, Any]) -> dict[str, Any] | None:
    rows = _probability_rows(event)
    current = _current_candidate(event, context)
    if current is None:
        return None
    for index, row in enumerate(rows):
        if row["bucket_label"] == current["bucket_label"] and index + 1 < len(rows):
            return rows[index + 1]
    return None


def _next_candidate_by_interval(
    event: Mapping[str, Any], context: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Return the next hotter listed bucket without trusting source row order."""

    rows = sorted(
        _probability_rows(event),
        key=lambda row: (
            float("-inf") if number(row["bucket_interval_c"].get("low")) is None
            else float(number(row["bucket_interval_c"].get("low"))),
            float("inf") if number(row["bucket_interval_c"].get("high")) is None
            else float(number(row["bucket_interval_c"].get("high"))),
            str(row.get("bucket_label") or ""),
        ),
    )
    current = _current_candidate(event, context)
    if current is None:
        return None
    indexes = [
        index for index, row in enumerate(rows)
        if row["bucket_label"] == current["bucket_label"]
        and row["bucket_interval_c"] == current["bucket_interval_c"]
    ]
    if len(indexes) != 1 or indexes[0] + 1 >= len(rows):
        return None
    return rows[indexes[0] + 1]


def _modal_candidate(event: Mapping[str, Any]) -> dict[str, Any] | None:
    rows = _probability_rows(event)
    if not rows:
        return None
    return max(
        rows,
        key=lambda row: (
            float(row["weather_probability"]),
            str(row.get("bucket_label") or ""),
        ),
    )


def _adjacent_no_candidate(
    event: Mapping[str, Any], context: Mapping[str, Any],
) -> dict[str, Any] | None:
    next_yes = _next_candidate_by_interval(event, context)
    if next_yes is None:
        return None
    yes_probability = number(next_yes.get("weather_probability"))
    if yes_probability is None:
        return None
    candidate = dict(next_yes)
    candidate.update({
        "side": "NO",
        "underlying_yes_probability": yes_probability,
        "weather_probability": 1.0 - yes_probability,
    })
    return candidate


def _best_early_candidate(
    event: Mapping[str, Any], contract: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    evaluated = [_entry_metrics(event, row, contract) for row in _probability_rows(event)]
    proven = [row for row in evaluated if row["entry_status"] == "PAPER_ENTRY"]
    if not proven:
        return None, ["no_executable_positive_edge_bucket"]
    return max(proven, key=lambda row: (float(row["expected_settlement_pnl_usd"]), float(row["weather_probability"]))), []


def _price_recheck_candidates(
    event: Mapping[str, Any], context: Mapping[str, Any],
    contract: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    """Return separately scored modal-next and source-reached candidates.

    These are different hypotheses and must never compete in one winner-picked
    lane.  The modal line asks whether the next calibrated degree is underpriced;
    the reached line asks whether a settlement-source-confirmed degree is still
    underpriced once heating is no longer explicitly continuing.
    """

    phase = str(context.get("phase") or "")
    verdict = str(context.get("fifth_layer_verdict") or "")
    running_max = number(context.get("running_max_c"))
    candidates: dict[str, dict[str, Any]] = {}
    if phase in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}:
        modal = _modal_candidate(event)
        interval = modal.get("bucket_interval_c") if isinstance(modal, Mapping) else None
        low = number(interval.get("low")) if isinstance(interval, Mapping) else None
        high = number(interval.get("high")) if isinstance(interval, Mapping) else None
        step_c = 1.0 if str(event.get("market_unit") or "") == "C" else 5.0 / 9.0
        if (
            modal is not None and running_max is not None
            and low is not None and high is not None
            and low >= running_max - 1e-9
            and low <= running_max + step_c + 1e-9
        ):
            evaluated = _entry_metrics(event, modal, contract)
            if evaluated.get("entry_status") == "PAPER_ENTRY":
                candidates["PRICE_RECHECK_MODAL_NEXT"] = evaluated

    current = _current_candidate(event, context)
    current_interval = (
        current.get("bucket_interval_c") if isinstance(current, Mapping) else None
    )
    current_low = (
        number(current_interval.get("low"))
        if isinstance(current_interval, Mapping) else None
    )
    current_high = (
        number(current_interval.get("high"))
        if isinstance(current_interval, Mapping) else None
    )
    source_high = _settlement_source_high_water_c(event)
    source_anchors_current = (
        source_high is not None and current_low is not None and current_high is not None
        and current_low - 1e-9 <= source_high <= current_high + 1e-9
    )
    if (
        current is not None and source_anchors_current
        and verdict != "HEATING_CONTINUES"
    ):
        evaluated = _entry_metrics(event, current, contract)
        if evaluated.get("entry_status") == "PAPER_ENTRY":
            candidates["PRICE_RECHECK_REACHED"] = evaluated
    return candidates


def _persistent_value_candidates(
    event: Mapping[str, Any], contract: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Return at most two central, calibrated and executable value buckets.

    The probability ranking happens before price/edge ranking.  This prevents a
    one-tick far tail from winning merely because its mechanical payout ratio is
    enormous.  Each retained candidate must still pass the ordinary executable
    $1 entry contract.
    """

    floor = float(contract["entry"]["persistent_value_minimum_probability"])
    limit = int(contract["entry"]["persistent_value_maximum_candidates"])
    ranked = sorted(
        (
            row for row in _probability_rows(event)
            if float(row.get("weather_probability") or 0.0) >= floor
        ),
        key=lambda row: (
            -float(row.get("weather_probability") or 0.0),
            str(row.get("bucket_label") or ""),
        ),
    )[:limit]
    return [
        evaluated for evaluated in (
            _entry_metrics(event, row, contract) for row in ranked
        )
        if evaluated.get("entry_status") == "PAPER_ENTRY"
    ]


def _adjacent_hotter_candidate(
    event: Mapping[str, Any], candidate: Mapping[str, Any],
) -> dict[str, Any] | None:
    rows = sorted(
        _probability_rows(event),
        key=lambda row: (
            float("-inf") if number(row["bucket_interval_c"].get("low")) is None
            else float(number(row["bucket_interval_c"].get("low"))),
            float("inf") if number(row["bucket_interval_c"].get("high")) is None
            else float(number(row["bucket_interval_c"].get("high"))),
            str(row.get("bucket_label") or ""),
        ),
    )
    indexes = [
        index for index, row in enumerate(rows)
        if row.get("bucket_label") == candidate.get("bucket_label")
        and row.get("bucket_interval_c") == candidate.get("bucket_interval_c")
    ]
    if len(indexes) != 1 or indexes[0] + 1 >= len(rows):
        return None
    return rows[indexes[0] + 1]


def _cross_bucket_source_race_reasons(
    event: Mapping[str, Any], candidate: Mapping[str, Any],
    previous_context: Mapping[str, Any], current_context: Mapping[str, Any],
    contract: Mapping[str, Any],
) -> list[str]:
    """Quarantine a market-led bucket rotation until the source catches up.

    A simultaneous collapse of one bucket and surge of the immediately hotter
    bucket is useful evidence that the market learned something, but it is not
    itself weather proof.  A causal settlement-source high-water inside the
    candidate interval exempts legitimate source-first reached-bucket entries.
    """

    if str(candidate.get("side") or "YES").upper() != "YES":
        return []
    interval = candidate.get("bucket_interval_c")
    source_high = _settlement_source_high_water_c(event)
    if (
        isinstance(interval, Mapping) and source_high is not None
        and _contains(interval, source_high)
    ):
        return []
    hotter = _adjacent_hotter_candidate(event, candidate)
    if hotter is None:
        return []
    previous_prices = previous_context.get("yes_book_prices")
    current_prices = current_context.get("yes_book_prices")
    if not isinstance(previous_prices, Mapping) or not isinstance(current_prices, Mapping):
        return []
    label = str(candidate.get("bucket_label") or "")
    hotter_label = str(hotter.get("bucket_label") or "")
    previous_candidate = previous_prices.get(label)
    current_candidate = current_prices.get(label)
    previous_hotter = previous_prices.get(hotter_label)
    current_hotter = current_prices.get(hotter_label)
    if not all(isinstance(row, Mapping) for row in (
        previous_candidate, current_candidate, previous_hotter, current_hotter,
    )):
        return []
    previous_candidate_bid = number(previous_candidate.get("best_bid"))
    current_candidate_bid = number(current_candidate.get("best_bid"))
    previous_hotter_bid = number(previous_hotter.get("best_bid"))
    current_hotter_bid = number(current_hotter.get("best_bid"))
    if None in (
        previous_candidate_bid, current_candidate_bid,
        previous_hotter_bid, current_hotter_bid,
    ):
        return []
    threshold = float(contract["entry"]["cross_bucket_price_move_minimum"])
    candidate_collapse = previous_candidate_bid - current_candidate_bid
    hotter_surge = current_hotter_bid - previous_hotter_bid
    if candidate_collapse >= threshold and hotter_surge >= threshold:
        return ["cross_bucket_source_race_unresolved"]
    return []


def _candidate_from_price_trigger(
    event: Mapping[str, Any], trigger: Mapping[str, Any],
) -> dict[str, Any] | None:
    frozen = trigger.get("candidate_snapshot")
    if not isinstance(frozen, Mapping):
        return None
    matches = [
        row for row in _probability_rows(event)
        if row.get("bucket_label") == frozen.get("bucket_label")
        and row.get("bucket_market_unit") == frozen.get("bucket_market_unit")
        and row.get("bucket_interval_c") == frozen.get("bucket_interval_c")
        and row.get("side") == frozen.get("side")
        and abs(
            float(row.get("weather_probability") or 0.0)
            - float(frozen.get("weather_probability") or 0.0)
        ) <= 1e-12
    ]
    return matches[0] if len(matches) == 1 else None


def _trigger_id(
    family: str, key: str, previous: Mapping[str, Any] | None,
    current: Mapping[str, Any],
) -> str:
    payload = {
        "family": family,
        "event_key": key,
        "previous_model": (previous or {}).get("model_fingerprint"),
        "current_model": current.get("model_fingerprint"),
        "previous_max": (previous or {}).get("running_max_c"),
        "current_max": current.get("running_max_c"),
        "previous_phase": (previous or {}).get("phase"),
        "current_phase": current.get("phase"),
        "previous_verdict": (previous or {}).get("fifth_layer_verdict"),
        "current_verdict": current.get("fifth_layer_verdict"),
        "previous_book_reprice_fingerprint": (previous or {}).get("book_reprice_fingerprint"),
        "current_book_reprice_fingerprint": current.get("book_reprice_fingerprint"),
    }
    return sha256_json(payload)


def _new_triggers(
    event: Mapping[str, Any], previous: Mapping[str, Any] | None,
    current: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime,
) -> list[dict[str, Any]]:
    key = f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"
    phase = str(current.get("phase") or "")
    verdict = str(current.get("fifth_layer_verdict") or "")
    previous_max = number((previous or {}).get("running_max_c"))
    current_max = number(current.get("running_max_c"))
    previous_model = str((previous or {}).get("model_fingerprint") or "")
    current_model = str(current.get("model_fingerprint") or "")
    triggers: list[dict[str, Any]] = []

    def add(family: str, extra: Mapping[str, Any] | None = None) -> None:
        extra_fields = dict(extra or {})
        base_trigger_id = _trigger_id(family, key, previous, current)
        candidate_identity = extra_fields.get("candidate_snapshot")
        trigger_id = (
            sha256_json({"base_trigger_id": base_trigger_id, "candidate": candidate_identity})
            if family in TOKEN_SCOPED_SIGNAL_FAMILIES and candidate_identity
            else base_trigger_id
        )
        trigger = {
            "trigger_id": trigger_id,
            "signal_family": family,
            "station": str(event.get("icao") or "").upper(),
            "local_date": event.get("local_date"),
            "event_slug": event.get("event_slug"),
            "created_at_utc": reference.isoformat(),
            "expires_at_utc": datetime.fromtimestamp(
                reference.timestamp() + float(contract["entry"]["retry_window_seconds"]),
                tz=timezone.utc,
            ).isoformat(),
            "previous_context": dict(previous or {}),
            "trigger_context": dict(current),
        }
        trigger.update(extra_fields)
        triggers.append(trigger)

    previous_book = str((previous or {}).get("book_reprice_fingerprint") or "")
    current_book = str(current.get("book_reprice_fingerprint") or "")
    if previous is not None and current_book and current_book != previous_book:
        for reprice_family, reprice_candidate in _price_recheck_candidates(
            event, current, contract,
        ).items():
            add(reprice_family, {
                "price_recheck_scope": (
                    "calibrated_modal_next"
                    if reprice_family == "PRICE_RECHECK_MODAL_NEXT"
                    else "settlement_source_reached"
                ),
                "candidate_snapshot": {
                    "bucket_label": reprice_candidate.get("bucket_label"),
                    "bucket_market_unit": reprice_candidate.get("bucket_market_unit"),
                    "bucket_interval_c": reprice_candidate.get("bucket_interval_c"),
                    "weather_probability": reprice_candidate.get("weather_probability"),
                    "side": reprice_candidate.get("side"),
                    "token_id": reprice_candidate.get("token_id"),
                    "entry_average_ask": reprice_candidate.get("entry_average_ask"),
                    "expected_settlement_pnl_usd": reprice_candidate.get("expected_settlement_pnl_usd"),
                },
            })
        for persistent_candidate in _persistent_value_candidates(event, contract):
            add("PERSISTENT_VALUE_TOP2", {
                "price_recheck_scope": "calibrated_probability_top2",
                "candidate_snapshot": {
                    "bucket_label": persistent_candidate.get("bucket_label"),
                    "bucket_market_unit": persistent_candidate.get("bucket_market_unit"),
                    "bucket_interval_c": persistent_candidate.get("bucket_interval_c"),
                    "weather_probability": persistent_candidate.get("weather_probability"),
                    "side": persistent_candidate.get("side"),
                    "token_id": persistent_candidate.get("token_id"),
                    "entry_average_ask": persistent_candidate.get("entry_average_ask"),
                    "expected_settlement_pnl_usd": persistent_candidate.get(
                        "expected_settlement_pnl_usd"
                    ),
                },
            })

    if current_model and current_model != previous_model and phase in {
        "BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"
    }:
        add("EARLY_RUN_MATCHED")
    if (
        previous is not None and previous_max is not None and current_max is not None
        and current_max > previous_max + 1e-9
    ):
        add("STATION_JUMP_LAG")
        if phase in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"} and verdict == "HEATING_CONTINUES":
            add("HEATING_MOMENTUM")
    if previous_model and current_model and current_model != previous_model:
        add("MODEL_REVISION")
        previous_probabilities = (previous or {}).get("probabilities") or {}
        current_probabilities = current.get("probabilities") or {}
        previous_modal = (
            max(previous_probabilities, key=previous_probabilities.get)
            if previous_probabilities else None
        )
        current_modal = (
            max(current_probabilities, key=current_probabilities.get)
            if current_probabilities else None
        )
        if previous_modal and previous_modal == current_modal:
            add("RUN_CONSENSUS_PERSISTENCE")
    remaining_budget = (
        number(current.get("forecast_mean_c")) - current_max
        if number(current.get("forecast_mean_c")) is not None and current_max is not None
        else None
    )
    if (
        remaining_budget is not None
        and remaining_budget >= float(contract["entry"]["remaining_heat_budget_minimum_c"])
        and phase in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}
        and verdict == "HEATING_CONTINUES"
    ):
        add("REMAINING_HEAT_BUDGET")
    previous_phase = str((previous or {}).get("phase") or "")
    previous_verdict = str((previous or {}).get("fifth_layer_verdict") or "")
    terminal_now = phase == "AFTER_EXPECTED_WINDOW" or verdict == "COOLING_STARTED"
    terminal_before = previous_phase == "AFTER_EXPECTED_WINDOW" or previous_verdict == "COOLING_STARTED"
    if previous is not None and terminal_now and not terminal_before:
        add("PEAK_TRANSITION")
        add("ADJACENT_EXCLUSION")
    return triggers


def _calibration_reasons(event: Mapping[str, Any], contract: Mapping[str, Any]) -> list[str]:
    model = event.get("model") if isinstance(event.get("model"), Mapping) else {}
    compatibility = model.get("calibration_compatibility") if isinstance(model, Mapping) else {}
    reasons: list[str] = []
    if not isinstance(compatibility, Mapping) or compatibility.get("status") != "PROVEN":
        reasons.append("run_matched_calibration_not_proven")
    sample = number(model.get("calibration_sample_size")) if isinstance(model, Mapping) else None
    if sample is None or sample < float(contract["entry"]["minimum_calibration_sample_size"]):
        reasons.append("run_matched_calibration_sample_too_small")
    return reasons


def _evaluate_trigger(
    trigger: Mapping[str, Any], event: Mapping[str, Any], timing: Mapping[str, Any],
    timing_row: Mapping[str, Any] | None, contract: Mapping[str, Any],
    *, reference: datetime, atomic_generation: str,
    atomic_captured_at: datetime | None,
) -> dict[str, Any]:
    family = str(trigger.get("signal_family") or "")
    current = _event_context(event, timing_row)
    frozen = trigger.get("trigger_context") or {}
    reasons = _timing_reasons(
        timing, timing_row, event, reference=reference,
        max_age_seconds=float(contract["entry"]["timing_maximum_age_seconds"]),
    )
    reasons.extend(_event_integrity_reasons(
        event,
        atomic_generation=atomic_generation,
        atomic_captured_at=atomic_captured_at,
    ))
    if family in {
        "ADJACENT_EXCLUSION", "HEATING_MOMENTUM", "PEAK_TRANSITION",
        *TOKEN_SCOPED_SIGNAL_FAMILIES,
        "REMAINING_HEAT_BUDGET", "STATION_JUMP_LAG",
    }:
        reasons.extend(_weather_evidence_reasons(
            event,
            maximum_age_seconds=float(contract["entry"]["maximum_weather_source_age_seconds"]),
        ))
    if family in {
        "EARLY_RUN_MATCHED", "MODEL_REVISION", "REMAINING_HEAT_BUDGET",
        "RUN_CONSENSUS_PERSISTENCE", *TOKEN_SCOPED_SIGNAL_FAMILIES,
    }:
        if current.get("model_fingerprint") != frozen.get("model_fingerprint"):
            reasons.append("signal_superseded_by_new_model_run")
    candidate: dict[str, Any] | None = None
    if family in TOKEN_SCOPED_SIGNAL_FAMILIES:
        reasons.extend(_calibration_reasons(event, contract))
        if current.get("model_fingerprint") != frozen.get("model_fingerprint"):
            reasons.append("price_recheck_model_run_changed")
        candidate = _candidate_from_price_trigger(event, trigger)
        if candidate is None:
            reasons.append("price_recheck_candidate_changed")
        else:
            reasons.extend(_cross_bucket_source_race_reasons(
                event, candidate, trigger.get("previous_context") or {}, current,
                contract,
            ))
    elif family == "EARLY_RUN_MATCHED":
        reasons.extend(_calibration_reasons(event, contract))
        if current.get("phase") not in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}:
            reasons.append("early_signal_outside_prepeak_phase")
        candidate, selection_reasons = _best_early_candidate(event, contract)
        reasons.extend(selection_reasons)
    elif family == "HEATING_MOMENTUM":
        if current.get("phase") not in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}:
            reasons.append("heating_signal_outside_prepeak_phase")
        if current.get("fifth_layer_verdict") != "HEATING_CONTINUES":
            reasons.append("heating_no_longer_continues")
        candidate = _next_candidate(event, current)
    elif family == "STATION_JUMP_LAG":
        frozen_max = number(frozen.get("running_max_c"))
        if frozen_max is None or number(current.get("running_max_c")) is None:
            reasons.append("station_jump_max_missing")
        elif number(current.get("running_max_c")) + 1e-9 < frozen_max:
            reasons.append("station_jump_high_water_regressed")
        candidate = _current_candidate(event, frozen)
    elif family == "MODEL_REVISION":
        reasons.extend(_calibration_reasons(event, contract))
        old = trigger.get("previous_context") or {}
        old_mean = number(old.get("forecast_mean_c"))
        new_mean = number(frozen.get("forecast_mean_c"))
        if old_mean is None or new_mean is None or abs(new_mean - old_mean) < float(
            contract["entry"]["model_revision_minimum_mean_shift_c"]
        ):
            reasons.append("model_mean_revision_below_floor")
        old_probabilities = old.get("probabilities") or {}
        rows = _probability_rows(event)
        deltas = [
            (row["weather_probability"] - float(old_probabilities.get(row["bucket_label"], 0.0)), row)
            for row in rows
        ]
        if deltas:
            delta, candidate = max(deltas, key=lambda item: item[0])
            if delta < float(contract["entry"]["model_revision_minimum_probability_increase"]):
                reasons.append("model_probability_revision_below_floor")
        else:
            reasons.append("model_revision_surface_missing")
    elif family == "RUN_CONSENSUS_PERSISTENCE":
        reasons.extend(_calibration_reasons(event, contract))
        old = trigger.get("previous_context") or {}
        old_probabilities = old.get("probabilities") or {}
        current_probabilities = frozen.get("probabilities") or {}
        old_modal = (
            max(old_probabilities, key=old_probabilities.get)
            if old_probabilities else None
        )
        current_modal = (
            max(current_probabilities, key=current_probabilities.get)
            if current_probabilities else None
        )
        if not old_modal or old_modal != current_modal:
            reasons.append("run_consensus_modal_bucket_not_persistent")
        candidate = _modal_candidate(event)
        if candidate is None or candidate.get("bucket_label") != current_modal:
            reasons.append("run_consensus_current_surface_changed")
        if (
            candidate is None
            or number(candidate.get("weather_probability")) is None
            or float(candidate["weather_probability"]) < float(
                contract["entry"]["run_consensus_minimum_bucket_probability"]
            )
        ):
            reasons.append("run_consensus_probability_below_floor")
        old_mean = number(old.get("forecast_mean_c"))
        new_mean = number(frozen.get("forecast_mean_c"))
        if (
            old_mean is None or new_mean is None
            or abs(new_mean - old_mean) > float(
                contract["entry"]["run_consensus_maximum_mean_shift_c"]
            )
        ):
            reasons.append("run_consensus_mean_not_stable")
        model_values = [
            value for value in (
                number(item) for item in (frozen.get("model_values_c") or [])
            ) if value is not None
        ]
        if len(model_values) < int(contract["entry"]["run_consensus_minimum_model_count"]):
            reasons.append("run_consensus_model_count_too_small")
        elif max(model_values) - min(model_values) > float(
            contract["entry"]["run_consensus_maximum_model_spread_c"]
        ):
            reasons.append("run_consensus_model_spread_too_wide")
    elif family == "REMAINING_HEAT_BUDGET":
        reasons.extend(_calibration_reasons(event, contract))
        if current.get("phase") not in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}:
            reasons.append("remaining_heat_budget_outside_prepeak_phase")
        if current.get("fifth_layer_verdict") != "HEATING_CONTINUES":
            reasons.append("remaining_heat_budget_heating_not_proven")
        forecast_mean = number(frozen.get("forecast_mean_c"))
        frozen_max = number(frozen.get("running_max_c"))
        remaining = (
            forecast_mean - frozen_max
            if forecast_mean is not None and frozen_max is not None else None
        )
        if (
            remaining is None
            or remaining < float(contract["entry"]["remaining_heat_budget_minimum_c"])
        ):
            reasons.append("remaining_heat_budget_below_floor")
        candidate = _next_candidate_by_interval(event, frozen)
    elif family == "ADJACENT_EXCLUSION":
        terminal = (
            current.get("phase") == "AFTER_EXPECTED_WINDOW"
            or current.get("fifth_layer_verdict") == "COOLING_STARTED"
        )
        if not terminal:
            reasons.append("adjacent_exclusion_not_terminal")
        candidate = _adjacent_no_candidate(event, frozen)
    elif family == "PEAK_TRANSITION":
        terminal = current.get("phase") == "AFTER_EXPECTED_WINDOW" or current.get("fifth_layer_verdict") == "COOLING_STARTED"
        if not terminal:
            reasons.append("peak_transition_no_longer_terminal")
        candidate = _current_candidate(event, current)
    else:
        reasons.append("unknown_signal_family")
    if candidate is None:
        reasons.append("signal_candidate_bucket_missing")
        entry: dict[str, Any] = {}
    elif candidate.get("entry_status") in {"PAPER_ENTRY", "OBSERVATION_ONLY"}:
        entry = dict(candidate)
    else:
        entry = _entry_metrics(event, candidate, contract)
    reasons.extend(entry.get("entry_reasons") or [])
    evaluation = {
        "schema_version": EVALUATION_SCHEMA,
        "evaluation_id": trigger.get("trigger_id"),
        "signal_family": family,
        "station": trigger.get("station"),
        "local_date": trigger.get("local_date"),
        "event_slug": trigger.get("event_slug"),
        "evaluated_at_utc": reference.isoformat(),
        "status": "PAPER_ENTRY" if not reasons else "OBSERVATION_ONLY",
        "reasons": sorted(set(str(reason) for reason in reasons if reason)),
        "candidate": entry,
        "trigger_context": dict(frozen),
        "previous_context": dict(trigger.get("previous_context") or {}),
        "monetary_permission": False,
        **SAFETY,
    }
    return evaluation


def _position(
    trigger: Mapping[str, Any], evaluation: Mapping[str, Any], policy: str,
) -> dict[str, Any]:
    entry = evaluation["candidate"]
    group_id = sha256_json({
        "trigger_id": trigger.get("trigger_id"),
        "token_id": entry.get("token_id"),
        "signal_family": evaluation.get("signal_family"),
    })
    lane_id = f"{evaluation.get('signal_family')}__{policy}"
    position_id = sha256_json({"entry_group_id": group_id, "lane_id": lane_id})
    shares = entry.get("shares")
    position = {
        "schema_version": POSITION_SCHEMA,
        "position_id": position_id,
        "entry_group_id": group_id,
        "lane_id": lane_id,
        "signal_family": evaluation.get("signal_family"),
        "family_disposition": evaluation.get("family_disposition"),
        "family_disposition_epoch": evaluation.get("family_disposition_epoch"),
        "family_disposition_boundary_utc": evaluation.get(
            "family_disposition_boundary_utc"
        ),
        "exit_policy": policy,
        "trigger_id": trigger.get("trigger_id"),
        "cycle_id": evaluation.get("cycle_id") or "cycle3_legacy",
        "cycle_boundary_utc": evaluation.get("cycle_boundary_utc"),
        "station": evaluation.get("station"),
        "local_date": evaluation.get("local_date"),
        "event_slug": evaluation.get("event_slug"),
        "market_unit": entry.get("market_unit"),
        "side": str(entry.get("side") or "YES").upper(),
        "bucket_label": entry.get("bucket_label"),
        "bucket_market_unit": entry.get("bucket_market_unit"),
        "bucket_interval_c": entry.get("bucket_interval_c"),
        "token_id": entry.get("token_id"),
        "entry_at_utc": entry.get("quote_captured_at_utc"),
        "entry_capture_generation_id": entry.get("capture_generation_id"),
        "entry_best_ask": entry.get("entry_best_ask"),
        "entry_average_ask": entry.get("entry_average_ask"),
        "entry_best_bid": entry.get("entry_best_bid"),
        "entry_spread": entry.get("entry_spread"),
        "entry_fee_usd": entry.get("entry_fee_usd"),
        "entry_total_cost_usd": entry.get("entry_total_cost_usd"),
        "shares": shares,
        "order_min_size": entry.get("order_min_size"),
        "weather_probability": entry.get("weather_probability"),
        "expected_settlement_pnl_usd": entry.get("expected_settlement_pnl_usd"),
        "source_authority_receipt": dict(
            evaluation.get("source_authority_receipt") or {}
        ),
        "scale_10usd_entry": entry.get("scale_10usd_entry"),
        "status": "ACTIVE",
        "last_proven_observation": None,
        "maximum_proven_exit_pnl_usd": None,
        "first_positive_exit_at_utc": None,
        "paper_exit": None,
        "official_settlement": None,
        "counterfactual_official_settlement": None,
        "causal_invalidation_shadow": None,
        "causal_invalidation_shadow_last_check": None,
        "monetary_permission": False,
        **SAFETY,
    }
    if policy == SPLIT_EXIT_POLICY:
        position.update({
            "initial_shares": shares,
            "remaining_shares": shares,
            "partial_exit_receipts": [],
            "partial_exit_net_proceeds_usd": 0.0,
            "split_policy_completed_stages": [],
        })
    return position


def _position_exposure_key(row: Mapping[str, Any]) -> str:
    """Keep legacy lanes one-per-day; compare token-scoped ideas exactly."""

    base = f"{row.get('lane_id')}|{row.get('station')}|{row.get('local_date')}"
    if row.get("signal_family") in TOKEN_SCOPED_SIGNAL_FAMILIES:
        return f"{base}|{row.get('token_id')}"
    return base


def _evaluation_exposure_key(
    evaluation: Mapping[str, Any], policy: str, entry: Mapping[str, Any],
) -> str:
    lane_id = f"{evaluation.get('signal_family')}__{policy}"
    base = f"{lane_id}|{evaluation.get('station')}|{evaluation.get('local_date')}"
    if evaluation.get("signal_family") in TOKEN_SCOPED_SIGNAL_FAMILIES:
        return f"{base}|{entry.get('token_id')}"
    return base


def _coherent_bucket_exposure_key(row: Mapping[str, Any]) -> str:
    """Identify one physical station-day bucket across signal families.

    Exit-policy positions are deliberate accounting overlays for one entry and
    therefore share this key.  Side is deliberately excluded: simultaneous
    YES and NO paper exposure on the same physical bucket is contradictory,
    not diversification.  A token fallback keeps legacy rows fail-closed when
    their normalized interval is unavailable.
    """

    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    unit = str(row.get("market_unit") or "")
    interval = row.get("bucket_interval_c")
    if isinstance(interval, Mapping):
        low = number(interval.get("low"))
        high = number(interval.get("high"))
        identity = canonical({"low": low, "high": high})
    else:
        identity = f"token:{row.get('token_id') or ''}"
    return f"{station}|{local_date}|{unit}|{identity}"


def _persistent_value_token_count(
    rows: list[Mapping[str, Any]], station: str, local_date: str,
) -> tuple[int, set[str]]:
    tokens = {
        str(row.get("token_id") or "")
        for row in rows
        if row.get("signal_family") == "PERSISTENT_VALUE_TOP2"
        and str(row.get("station") or "").upper() == station.upper()
        and str(row.get("local_date") or "") == local_date
        and str(row.get("token_id") or "")
    }
    return len(tokens), tokens


def _bid_fill(bids: Any, shares: float) -> tuple[float, float] | None:
    if not isinstance(bids, list) or shares <= 0.0:
        return None
    levels: list[tuple[float, float]] = []
    for row in bids:
        if not isinstance(row, Mapping):
            continue
        price = number(row.get("price"))
        size = number(row.get("size"))
        if price is not None and size is not None and 0.0 < price < 1.0 and size > 0.0:
            levels.append((price, size))
    remaining = shares
    proceeds = 0.0
    filled = 0.0
    for price, size in sorted(levels, reverse=True):
        take = min(size, remaining)
        proceeds += take * price
        filled += take
        remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or filled <= 0.0:
        return None
    return proceeds / filled, proceeds


def _observe_position(
    atomic: Mapping[str, Any], position: Mapping[str, Any], contract: Mapping[str, Any],
    *, reference: datetime,
) -> dict[str, Any]:
    reasons = _validate_atomic(
        atomic, reference=reference,
        max_age_seconds=float(contract["exit"]["maximum_atomic_age_seconds"]),
    )
    generation = str(atomic.get("capture_generation_id") or "")
    events = [
        event for event in atomic.get("events") or []
        if isinstance(event, Mapping)
        and str(event.get("icao") or "").upper() == str(position.get("station") or "").upper()
        and str(event.get("local_date") or "") == str(position.get("local_date") or "")
    ]
    event: Mapping[str, Any] = events[0] if len(events) == 1 else {}
    if len(events) != 1:
        reasons.append("exit_event_missing_or_duplicate")
    if str(event.get("capture_generation_id") or "") != generation:
        reasons.append("exit_event_generation_mismatch")
    side = str(position.get("side") or "YES").upper()
    quotes = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping)
        and str(row.get("token_id") or "") == str(position.get("token_id") or "")
        and str(row.get("side") or "").upper() == side
        and str(row.get("bucket_label") or "") == str(position.get("bucket_label") or "")
    ]
    if not quotes:
        roles = event.get("strategy_roles")
        if isinstance(roles, Mapping):
            quotes = [
                row for row in roles.values()
                if isinstance(row, Mapping)
                and str(row.get("token_id") or "") == str(position.get("token_id") or "")
                and str(row.get("side") or "").upper() == side
                and str(row.get("bucket_label") or "") == str(position.get("bucket_label") or "")
            ]
    quote: Mapping[str, Any] = quotes[0] if len(quotes) == 1 else {}
    if len(quotes) != 1:
        reasons.append("exit_exact_token_book_missing_or_duplicate")
    if str(quote.get("capture_generation_id") or "") != generation:
        reasons.append("exit_quote_generation_mismatch")
    quote_time = parse_time(quote.get("captured_at_utc"))
    event_time = parse_time(event.get("captured_at_utc"))
    entry_time = parse_time(position.get("entry_at_utc"))
    if (
        quote_time is None or event_time is None or entry_time is None
        or quote_time < entry_time or quote_time > event_time
    ):
        reasons.append("exit_quote_clock_invalid")
    shares = number(position.get("shares"))
    if shares is None or shares <= 0.0:
        reasons.append("exit_position_shares_invalid")
    remaining_shares = (
        number(position.get("remaining_shares"))
        if position.get("exit_policy") == SPLIT_EXIT_POLICY else shares
    )
    if remaining_shares is None or remaining_shares < -1e-9 or (
        shares is not None and remaining_shares > shares + 1e-9
    ):
        reasons.append("exit_remaining_shares_invalid")
    fill = _bid_fill(quote.get("bids_top"), max(remaining_shares or 0.0, 0.0))
    full_fill = _bid_fill(quote.get("bids_top"), shares or 0.0)
    if fill is None:
        reasons.append("exit_full_bid_depth_unavailable")
    if full_fill is None:
        reasons.append("exit_original_size_bid_depth_unavailable")
    best_bid = number(quote.get("best_bid"))
    bid_prices = [
        number(row.get("price")) for row in quote.get("bids_top") or []
        if isinstance(row, Mapping) and number(row.get("price")) is not None
    ]
    if best_bid is None or not bid_prices or abs(best_bid - max(bid_prices)) > 1e-9:
        reasons.append("exit_bid_ladder_inconsistent")
    average_bid = fill[0] if fill else None
    gross = fill[1] if fill else None
    exit_fee = (
        taker_fee(remaining_shares, average_bid, float(contract["exit"]["fee_rate"]))
        if remaining_shares is not None and remaining_shares > 0.0 and average_bid is not None else 0.0
    )
    total_cost = number(position.get("entry_total_cost_usd"))
    partial_net = number(position.get("partial_exit_net_proceeds_usd")) or 0.0
    pnl = (
        partial_net + gross - exit_fee - total_cost
        if gross is not None and exit_fee is not None and total_cost is not None else None
    )
    full_average = full_fill[0] if full_fill else None
    full_gross = full_fill[1] if full_fill else None
    full_fee = (
        taker_fee(shares, full_average, float(contract["exit"]["fee_rate"]))
        if shares is not None and full_average is not None else None
    )
    full_equivalent_pnl = (
        full_gross - full_fee - total_cost
        if full_gross is not None and full_fee is not None and total_cost is not None else None
    )
    if pnl is None:
        reasons.append("exit_pnl_unavailable")
    if full_equivalent_pnl is None:
        reasons.append("exit_full_equivalent_pnl_unavailable")
    split_candidates: list[dict[str, Any]] = []
    if (
        position.get("exit_policy") == SPLIT_EXIT_POLICY
        and not reasons and full_equivalent_pnl is not None and total_cost is not None
        and shares is not None
    ):
        completed = set(position.get("split_policy_completed_stages") or [])
        due = [
            stage for stage in contract["exit"]["split_policy"]["stages"]
            if stage["stage_id"] not in completed
            and full_equivalent_pnl >= total_cost * float(stage["target_return_fraction"])
        ]
        due_fraction = sum(float(stage["sell_fraction_of_initial_shares"]) for stage in due)
        due_shares = shares * due_fraction
        due_fill = _bid_fill(quote.get("bids_top"), due_shares) if due_shares > 0.0 else None
        if due and due_fill is not None:
            due_average, due_gross = due_fill
            for stage in due:
                fraction = float(stage["sell_fraction_of_initial_shares"])
                stage_shares = shares * fraction
                stage_gross = due_gross * (fraction / due_fraction)
                stage_fee = taker_fee(
                    stage_shares, due_average, float(contract["exit"]["fee_rate"]),
                )
                split_candidates.append({
                    "stage_id": stage["stage_id"],
                    "target_return_fraction": stage["target_return_fraction"],
                    "sell_fraction_of_initial_shares": fraction,
                    "shares_sold": stage_shares,
                    "average_bid": due_average,
                    "gross_proceeds_usd": stage_gross,
                    "exit_fee_usd": stage_fee,
                    "net_proceeds_usd": stage_gross - stage_fee,
                })
    raw_scale_entry = position.get("scale_10usd_entry") or {}
    scale_entry = raw_scale_entry if isinstance(raw_scale_entry, Mapping) else {}
    scale_shares = number(scale_entry.get("shares"))
    scale_total_cost = number(scale_entry.get("entry_total_cost_usd"))
    scale_fill = _bid_fill(quote.get("bids_top"), scale_shares or 0.0)
    scale_average = scale_fill[0] if scale_fill else None
    scale_gross = scale_fill[1] if scale_fill else None
    scale_fee = (
        taker_fee(scale_shares, scale_average, float(contract["exit"]["fee_rate"]))
        if scale_shares is not None and scale_average is not None else None
    )
    scale_10usd_exit = {
        "status": (
            "PROVEN" if scale_entry.get("fully_filled") is True
            and scale_gross is not None and scale_fee is not None
            and scale_total_cost is not None else "NO_EVIDENCE"
        ),
        "shares": scale_shares,
        "average_bid": scale_average,
        "gross_proceeds_usd": scale_gross,
        "exit_fee_usd": scale_fee,
        "pnl_after_all_costs_usd": (
            scale_gross - scale_fee - scale_total_cost
            if scale_gross is not None and scale_fee is not None
            and scale_total_cost is not None else None
        ),
        "decision_influence": False,
    }
    observation_id = sha256_json({
        "position_id": position.get("position_id"),
        "capture_generation_id": generation,
        "captured_at_utc": event.get("captured_at_utc"),
    })
    return {
        "schema_version": OBSERVATION_SCHEMA,
        "observation_id": observation_id,
        "position_id": position.get("position_id"),
        "lane_id": position.get("lane_id"),
        "capture_generation_id": generation or None,
        "captured_at_utc": event.get("captured_at_utc"),
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "best_bid": best_bid,
        "exit_average_bid": average_bid,
        "exit_gross_proceeds_usd": gross,
        "exit_fee_usd": exit_fee,
        "exit_pnl_after_all_costs_usd": pnl,
        "full_position_equivalent_pnl_after_all_costs_usd": full_equivalent_pnl,
        "split_stage_candidates": split_candidates,
        "scale_10usd_exit": scale_10usd_exit,
        **SAFETY,
    }


def _apply_split_stage_candidates(
    position: dict[str, Any], observation: Mapping[str, Any], *,
    reference: datetime, actions: list[dict[str, Any]],
) -> None:
    if position.get("exit_policy") != SPLIT_EXIT_POLICY:
        return
    completed = set(position.get("split_policy_completed_stages") or [])
    receipts = list(position.get("partial_exit_receipts") or [])
    remaining = number(position.get("remaining_shares"))
    cumulative_net = number(position.get("partial_exit_net_proceeds_usd")) or 0.0
    if remaining is None:
        return
    for candidate in observation.get("split_stage_candidates") or []:
        if not isinstance(candidate, Mapping):
            continue
        stage_id = str(candidate.get("stage_id") or "")
        sold = number(candidate.get("shares_sold"))
        net = number(candidate.get("net_proceeds_usd"))
        if not stage_id or stage_id in completed or sold is None or net is None:
            continue
        if sold <= 0.0 or sold > remaining + 1e-9:
            continue
        receipt = {
            **dict(candidate),
            "status": "PROVEN",
            "closed_at_utc": observation.get("captured_at_utc"),
            "capture_generation_id": observation.get("capture_generation_id"),
            "observation_id": observation.get("observation_id"),
            "decision_influence": False,
        }
        receipts.append(receipt)
        completed.add(stage_id)
        remaining -= sold
        cumulative_net += net
        actions.append({
            "schema_version": ACTION_SCHEMA,
            "action_id": sha256_json({
                "action": stage_id,
                "position_id": position.get("position_id"),
                "observation_id": observation.get("observation_id"),
            }),
            "action": f"PAPER_PARTIAL_EXIT_{stage_id}",
            "position_id": position.get("position_id"),
            "entry_group_id": position.get("entry_group_id"),
            "lane_id": position.get("lane_id"),
            "station": position.get("station"),
            "local_date": position.get("local_date"),
            "shares_sold": sold,
            "net_proceeds_usd": net,
            "created_at_utc": reference.isoformat(),
            **SAFETY,
        })
    position["partial_exit_receipts"] = receipts
    position["split_policy_completed_stages"] = sorted(completed)
    position["remaining_shares"] = max(0.0, remaining)
    position["partial_exit_net_proceeds_usd"] = cumulative_net


def _official_receipt(position: Mapping[str, Any], payout: float, closed_at: str | None) -> dict[str, Any]:
    shares = float(position["shares"])
    settlement_shares = (
        float(position.get("remaining_shares") or 0.0)
        if position.get("exit_policy") == SPLIT_EXIT_POLICY else shares
    )
    partial_net = (
        float(position.get("partial_exit_net_proceeds_usd") or 0.0)
        if position.get("exit_policy") == SPLIT_EXIT_POLICY else 0.0
    )
    total = float(position["entry_total_cost_usd"])
    return {
        "status": "PROVEN",
        "token_id": position.get("token_id"),
        "payout": payout,
        "closed_at_utc": closed_at,
        "settlement_shares": settlement_shares,
        "partial_exit_net_proceeds_usd": partial_net,
        "hold_pnl_after_entry_costs_usd": round(
            partial_net + settlement_shares * payout - total, 8
        ),
        "decision_influence": False,
    }


def _realized_pnl(position: Mapping[str, Any]) -> float | None:
    paper_exit = position.get("paper_exit") or {}
    if isinstance(paper_exit, Mapping) and number(paper_exit.get("pnl_after_all_costs_usd")) is not None:
        return float(paper_exit["pnl_after_all_costs_usd"])
    official = position.get("official_settlement") or {}
    if isinstance(official, Mapping) and number(official.get("hold_pnl_after_entry_costs_usd")) is not None:
        return float(official["hold_pnl_after_entry_costs_usd"])
    return None


def _maximum_drawdown(positions: list[Mapping[str, Any]]) -> float | None:
    closed = []
    for row in positions:
        pnl = _realized_pnl(row)
        if pnl is None:
            continue
        closed_at = (
            (row.get("paper_exit") or {}).get("closed_at_utc")
            or (row.get("official_settlement") or {}).get("closed_at_utc")
            or ""
        )
        closed.append((str(closed_at), pnl))
    if not closed:
        return None
    cumulative = 0.0
    peak = 0.0
    drawdown = 0.0
    for _, pnl in sorted(closed):
        cumulative += pnl
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    return round(drawdown, 8)


def _fresh_active_mark_evidence(
    position: Mapping[str, Any], *, reference: datetime, max_age_seconds: float,
) -> dict[str, Any]:
    """Explain whether an active position has an executable current mark.

    Missing marks are liabilities with missing evidence, not zero-PnL rows.  A
    structured reason keeps the daily report honest and tells the operator
    which upstream repair (book coverage, freshness, identity, or economics)
    is actually required.
    """

    latest_attempt = position.get("last_mark_attempt") or {}
    if isinstance(latest_attempt, Mapping) and latest_attempt:
        attempt_position = str(latest_attempt.get("position_id") or "")
        attempt_captured = parse_time(
            latest_attempt.get("attempted_at_utc")
            or latest_attempt.get("captured_at_utc")
        )
        if attempt_position and attempt_position != str(position.get("position_id") or ""):
            return {"status": "NO_EVIDENCE", "reason": "mark_attempt_position_identity_mismatch"}
        if attempt_captured is None:
            return {"status": "NO_EVIDENCE", "reason": "mark_attempt_timestamp_invalid"}
        if attempt_captured > reference:
            return {"status": "NO_EVIDENCE", "reason": "mark_attempt_timestamp_after_report"}
        attempt_age = (reference - attempt_captured).total_seconds()
        if attempt_age <= max_age_seconds and latest_attempt.get("status") != "PROVEN":
            reasons = [str(value) for value in latest_attempt.get("reasons") or [] if value]
            return {
                "status": "NO_EVIDENCE",
                "reason": (
                    "current_mark_blocked:" + "|".join(sorted(set(reasons)))
                    if reasons else "current_mark_not_proven"
                ),
                "all_reasons": reasons,
                "age_seconds": round(attempt_age, 6),
                "maximum_age_seconds": max_age_seconds,
            }

    observation = position.get("last_proven_observation") or {}
    if not isinstance(observation, Mapping) or not observation:
        return {"status": "NO_EVIDENCE", "reason": "last_proven_observation_missing"}
    if observation.get("status") != "PROVEN":
        return {"status": "NO_EVIDENCE", "reason": "last_observation_not_proven"}
    if observation.get("reasons"):
        return {"status": "NO_EVIDENCE", "reason": "last_observation_has_rejection_reasons"}
    captured = parse_time(observation.get("captured_at_utc"))
    pnl = number(observation.get("exit_pnl_after_all_costs_usd"))
    if captured is None:
        return {"status": "NO_EVIDENCE", "reason": "mark_timestamp_invalid"}
    if pnl is None:
        return {"status": "NO_EVIDENCE", "reason": "mark_pnl_missing"}
    if captured > reference:
        return {"status": "NO_EVIDENCE", "reason": "mark_timestamp_after_report"}
    age_seconds = (reference - captured).total_seconds()
    if age_seconds > max_age_seconds:
        return {
            "status": "NO_EVIDENCE",
            "reason": "mark_stale",
            "age_seconds": round(age_seconds, 6),
            "maximum_age_seconds": max_age_seconds,
        }
    if str(observation.get("position_id") or "") != str(position.get("position_id") or ""):
        return {"status": "NO_EVIDENCE", "reason": "mark_position_identity_mismatch"}
    return {
        "status": "PROVEN",
        "reason": None,
        "pnl_usd": pnl,
        "captured_at_utc": captured.isoformat(),
        "age_seconds": round(age_seconds, 6),
        "maximum_age_seconds": max_age_seconds,
    }


def _fresh_active_mark(
    position: Mapping[str, Any], *, reference: datetime, max_age_seconds: float,
) -> float | None:
    """Return only a recent, executable, exact-position liquidation mark."""

    evidence = _fresh_active_mark_evidence(
        position, reference=reference, max_age_seconds=max_age_seconds,
    )
    return number(evidence.get("pnl_usd")) if evidence.get("status") == "PROVEN" else None


def _active_report_row(
    position: Mapping[str, Any], *, reference: datetime, max_age_seconds: float,
) -> dict[str, Any]:
    row = dict(position)
    evidence = _fresh_active_mark_evidence(
        position, reference=reference, max_age_seconds=max_age_seconds,
    )
    mark = number(evidence.get("pnl_usd"))
    row["fresh_executable_mark_status"] = evidence["status"]
    row["fresh_executable_mark_reason"] = evidence.get("reason")
    row["fresh_executable_mark_age_seconds"] = evidence.get("age_seconds")
    row["fresh_executable_mark_pnl_usd"] = (
        round(mark, 8) if mark is not None else None
    )
    return row


def _portfolio_truth(
    positions: list[Mapping[str, Any]], *, policy: str, reference: datetime,
    max_mark_age_seconds: float, acceptance_reached: bool = False,
) -> dict[str, Any]:
    """Describe one non-overlapping exit-policy portfolio without censoring loss."""

    active = [row for row in positions if row.get("status") == "ACTIVE"]
    closed = [row for row in positions if row.get("status") != "ACTIVE"]
    realized = [pnl for row in closed if (pnl := _realized_pnl(row)) is not None]
    mark_evidence = [
        _fresh_active_mark_evidence(
            row, reference=reference, max_age_seconds=max_mark_age_seconds,
        )
        for row in active
    ]
    marks = [
        float(evidence["pnl_usd"])
        for evidence in mark_evidence
        if evidence.get("status") == "PROVEN"
        and number(evidence.get("pnl_usd")) is not None
    ]
    mark_gap_reasons = Counter(
        str(evidence.get("reason") or "unknown_mark_gap")
        for evidence in mark_evidence
        if evidence.get("status") != "PROVEN"
    )
    mark_gap_atomic_reasons = Counter(
        str(reason)
        for evidence in mark_evidence
        if evidence.get("status") != "PROVEN"
        for reason in (
            evidence.get("all_reasons")
            or ([evidence.get("reason")] if evidence.get("reason") else [])
        )
    )
    realized_pnl = sum(realized)
    marked_open_pnl = sum(marks)
    partial_total = realized_pnl + marked_open_pnl
    positive_cases = [value for value in [*realized, *marks] if value > 0.0]
    largest_positive = max(positive_cases) if positive_cases else 0.0
    unmarked = len(active) - len(marks)
    reprice_closes = sum(
        isinstance(row.get("paper_exit"), Mapping) for row in closed
    )
    official_closes = sum(
        isinstance(row.get("official_settlement"), Mapping) for row in closed
    )
    evidence_reasons: list[str] = []
    if unmarked:
        evidence_reasons.append("active_positions_without_fresh_executable_mark")
    if not official_closes:
        evidence_reasons.append("official_settlement_closes_missing")
    if not acceptance_reached:
        evidence_reasons.append("frozen_acceptance_contract_not_reached")
    return {
        "exit_policy": policy,
        "entries": len(positions),
        "active_positions": len(active),
        "closed_positions": len(closed),
        "total_entry_capital_usd": round(sum(
            number(row.get("entry_total_cost_usd")) or 0.0 for row in positions
        ), 8),
        "active_entry_capital_usd": round(sum(
            number(row.get("entry_total_cost_usd")) or 0.0 for row in active
        ), 8),
        "realized_closed_count": len(realized),
        "realized_wins": sum(value > 0.0 for value in realized),
        "realized_losses": sum(value <= 0.0 for value in realized),
        "realized_pnl_usd": round(realized_pnl, 8),
        "marked_active_count": len(marks),
        "unmarked_active_count": unmarked,
        "marked_active_wins": sum(value > 0.0 for value in marks),
        "marked_active_losses": sum(value <= 0.0 for value in marks),
        "marked_open_pnl_usd": round(marked_open_pnl, 8),
        "realized_plus_marked_subset_pnl_usd": round(partial_total, 8),
        "largest_positive_case_usd": round(largest_positive, 8),
        "pnl_without_largest_positive_case_usd": round(
            partial_total - largest_positive, 8
        ),
        "mark_max_age_seconds": max_mark_age_seconds,
        "mark_coverage_status": "PROVEN" if unmarked == 0 else "NO_EVIDENCE",
        "mark_gap_reason_counts": dict(sorted(mark_gap_reasons.items())),
        "mark_gap_atomic_reason_counts": dict(sorted(mark_gap_atomic_reasons.items())),
        "closed_cohort_winner_selection_warning": (
            policy in FULL_REPRICE_POLICIES and reprice_closes > 0
        ),
        "closed_win_loss_is_not_weather_accuracy": True,
        "portfolio_profitability_status": (
            "PROVEN" if not evidence_reasons else "NO_EVIDENCE"
        ),
        "portfolio_profitability_reasons": sorted(set(evidence_reasons)),
        "decision_influence": False,
    }


def _causal_invalidation_shadow_truth(
    positions: list[Mapping[str, Any]], *, activation_boundary_utc: Any = None,
) -> dict[str, Any]:
    """Summarize one receipt per entry group using uncensored HOLD rows."""

    hold_rows = [
        row for row in positions if row.get("exit_policy") == "HOLD_OFFICIAL"
    ]
    triggered = [
        row for row in hold_rows
        if isinstance(row.get("causal_invalidation_shadow"), Mapping)
        and isinstance(
            row["causal_invalidation_shadow"].get("first_trigger"), Mapping
        )
    ]
    executable = [
        row for row in triggered
        if isinstance(
            row["causal_invalidation_shadow"].get("first_executable_exit"), Mapping
        )
        and number(
            row["causal_invalidation_shadow"]["first_executable_exit"].get(
                "exit_pnl_after_all_costs_usd"
            )
        ) is not None
    ]
    paired = [
        row for row in executable
        if isinstance(row.get("official_settlement"), Mapping)
        and _realized_pnl(row) is not None
    ]
    shadow_pnls = [
        float(
            row["causal_invalidation_shadow"]["first_executable_exit"][
                "exit_pnl_after_all_costs_usd"
            ]
        )
        for row in executable
    ]
    paired_shadow = [
        float(
            row["causal_invalidation_shadow"]["first_executable_exit"][
                "exit_pnl_after_all_costs_usd"
            ]
        )
        for row in paired
    ]
    paired_hold = [float(_realized_pnl(row)) for row in paired]
    trigger_gap_reasons = Counter(
        str(reason)
        for row in triggered
        for reason in (
            row["causal_invalidation_shadow"].get("first_trigger", {}).get(
                "exit_mark_reasons"
            ) or ["causal_exit_mark_unavailable"]
        )
        if not isinstance(
            row["causal_invalidation_shadow"].get("first_executable_exit"), Mapping
        )
    )
    reasons: list[str] = []
    if not triggered:
        reasons.append("no_causal_invalidation_triggers_yet")
    if len(executable) != len(triggered):
        reasons.append("causal_trigger_without_executable_exit_mark")
    if len(paired) != len(triggered):
        reasons.append("official_settlement_pending_for_triggered_entries")
    return {
        "contract": "settlement_high_water_above_exact_yes_bucket_v1",
        "activation_boundary_utc": activation_boundary_utc,
        "forward_only_no_backfill": True,
        "hold_entry_groups": len(hold_rows),
        "triggered_entry_groups": len(triggered),
        "executable_exit_entry_groups": len(executable),
        "unexecutable_trigger_entry_groups": len(triggered) - len(executable),
        "officially_paired_entry_groups": len(paired),
        "shadow_exit_pnl_usd": round(sum(shadow_pnls), 8),
        "paired_shadow_exit_pnl_usd": round(sum(paired_shadow), 8),
        "paired_official_hold_pnl_usd": round(sum(paired_hold), 8),
        "paired_shadow_minus_hold_pnl_usd": round(
            sum(paired_shadow) - sum(paired_hold), 8
        ),
        "exit_mark_gap_reason_counts": dict(sorted(trigger_gap_reasons.items())),
        "comparison_evidence_status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "comparison_evidence_reasons": reasons,
        "positions_were_not_closed_or_rewritten": True,
        "profit_proven": False,
        **SAFETY,
    }


def _official_hold_family_truth(
    rows: list[Mapping[str, Any]],
) -> dict[str, Any]:
    hold = [row for row in rows if row.get("exit_policy") == "HOLD_OFFICIAL"]
    official = [
        row for row in hold
        if isinstance(row.get("official_settlement"), Mapping)
        and row["official_settlement"].get("status") == "PROVEN"
        and _realized_pnl(row) is not None
    ]
    pnls = [float(_realized_pnl(row)) for row in official]
    largest_positive = max([value for value in pnls if value > 0.0], default=0.0)
    return {
        "entries": len(hold),
        "official_closed": len(official),
        "official_pending": len(hold) - len(official),
        "wins": sum(value > 0.0 for value in pnls),
        "losses": sum(value <= 0.0 for value in pnls),
        "official_pnl_usd": round(sum(pnls), 8),
        "largest_positive_case_usd": round(largest_positive, 8),
        "pnl_without_largest_positive_case_usd": round(
            sum(pnls) - largest_positive, 8
        ),
        "decision_influence": False,
    }


def _deduplicated_forward_hold_truth(
    rows: list[Mapping[str, Any]],
) -> dict[str, Any]:
    eligible = [
        row for row in rows
        if row.get("exit_policy") == "HOLD_OFFICIAL"
        and row.get("family_disposition_epoch") == FAMILY_DISPOSITION_EPOCH
        and row.get("family_disposition") in {"PRIMARY_FORWARD", "PROBATION"}
    ]
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for row in eligible:
        exposure = "|".join((
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("token_id") or ""),
            str(row.get("side") or "YES").upper(),
        ))
        groups.setdefault(exposure, []).append(row)
    selected: list[Mapping[str, Any]] = []
    exposures: list[dict[str, Any]] = []
    for exposure, candidates in sorted(groups.items()):
        chosen = min(
            candidates,
            key=lambda row: (
                str(row.get("entry_at_utc") or "9999"),
                0 if row.get("family_disposition") == "PRIMARY_FORWARD" else 1,
                str(row.get("signal_family") or ""),
            ),
        )
        selected.append(chosen)
        exposures.append({
            "exposure_key": exposure,
            "selected_signal_family": chosen.get("signal_family"),
            "signal_family_tags": sorted({
                str(row.get("signal_family") or "") for row in candidates
            } - {""}),
            "duplicate_family_rows_collapsed": max(0, len(candidates) - 1),
            "status": chosen.get("status"),
            "decision_influence": False,
        })
    truth = _official_hold_family_truth(selected)
    truth.update({
        "unique_token_exposures": len(selected),
        "raw_family_rows": len(eligible),
        "duplicate_family_rows_collapsed": len(eligible) - len(selected),
        "selection_rule": "earliest_causal_entry_then_primary_tie_break",
        "exposures": exposures,
        "profit_proven": False,
        "decision_influence": False,
    })
    return truth


def build_report(
    state: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    active = state.get("active_positions") or {}
    closed = state.get("closed_positions") or {}
    all_positions = [*active.values(), *closed.values()]
    evaluations = state.get("evaluations_by_trigger_id") or {}
    evaluation_summary = state.get("evaluation_summary") or _empty_evaluation_summary()
    max_mark_age_seconds = float(contract["exit"]["maximum_atomic_age_seconds"])
    lanes: dict[str, Any] = {}
    for family in SIGNAL_FAMILIES:
        for policy in EXIT_POLICIES:
            lane_id = f"{family}__{policy}"
            rows = [row for row in all_positions if row.get("lane_id") == lane_id]
            closed_rows = [row for row in rows if row.get("status") != "ACTIVE"]
            pnls = [pnl for row in closed_rows if (pnl := _realized_pnl(row)) is not None]
            dates = {str(row.get("local_date") or "") for row in closed_rows} - {""}
            reprice_exits = sum(isinstance(row.get("paper_exit"), Mapping) for row in closed_rows)
            reasons: list[str] = []
            acceptance = contract["acceptance"]
            if len(closed_rows) < int(acceptance["minimum_closed_positions_per_lane"]):
                reasons.append("minimum_closed_positions_not_reached")
            if len(dates) < int(acceptance["minimum_independent_local_dates_per_lane"]):
                reasons.append("minimum_independent_dates_not_reached")
            if policy in FULL_REPRICE_POLICIES and reprice_exits < int(acceptance["minimum_reprice_exits_per_reprice_lane"]):
                reasons.append("minimum_reprice_exits_not_reached")
            if not pnls or sum(pnls) <= 0.0 or (len(pnls) > 1 and sum(pnls) - max(pnls) <= 0.0):
                reasons.append("pnl_not_positive_without_best_case")
            portfolio_truth = _portfolio_truth(
                rows, policy=policy, reference=reference,
                max_mark_age_seconds=max_mark_age_seconds,
                acceptance_reached=not reasons,
            )
            lanes[lane_id] = {
                "signal_family": family,
                "exit_policy": policy,
                "entries": len(rows),
                "active": sum(row.get("status") == "ACTIVE" for row in rows),
                "closed": len(closed_rows),
                "wins": sum(pnl > 0.0 for pnl in pnls),
                "losses": sum(pnl <= 0.0 for pnl in pnls),
                "realized_pnl_usd": round(sum(pnls), 8),
                "pnl_without_best_case_usd": round(sum(pnls) - max(pnls), 8) if pnls else None,
                "maximum_drawdown_usd": _maximum_drawdown(rows),
                "reprice_exits": reprice_exits,
                "partial_exit_stages": sum(
                    len(row.get("partial_exit_receipts") or []) for row in rows
                ),
                "tp25_partial_exits": sum(
                    "TP25_PARTIAL" in (row.get("split_policy_completed_stages") or [])
                    for row in rows
                ),
                "tp90_partial_exits": sum(
                    "TP90_PARTIAL" in (row.get("split_policy_completed_stages") or [])
                    for row in rows
                ),
                "official_closes": sum(isinstance(row.get("official_settlement"), Mapping) for row in closed_rows),
                "scale_10usd_entry_proven": sum(
                    isinstance(row.get("scale_10usd_entry"), Mapping)
                    and row["scale_10usd_entry"].get("fully_filled") is True
                    for row in rows
                ),
                "scale_10usd_latest_exit_proven": sum(
                    isinstance(row.get("last_proven_observation"), Mapping)
                    and isinstance(row["last_proven_observation"].get("scale_10usd_exit"), Mapping)
                    and row["last_proven_observation"]["scale_10usd_exit"].get("status") == "PROVEN"
                    for row in rows if row.get("status") == "ACTIVE"
                ),
                "independent_closed_local_dates": len(dates),
                "promotion_evidence_status": "PROVEN" if not reasons else "NO_EVIDENCE",
                "promotion_evidence_reasons": sorted(set(reasons)),
                "promotion_authorized": False,
                "portfolio_truth": portfolio_truth,
                "decision_influence": False,
            }
    rejection_counts = Counter(evaluation_summary.get("rejection_counts") or {})
    rejection_counts.update(
        reason for row in evaluations.values()
        if row.get("status") != "PAPER_ENTRY"
        for reason in row.get("reasons") or []
    )
    portfolio_truth_by_exit_policy = {
        policy: _portfolio_truth(
            [row for row in all_positions if row.get("exit_policy") == policy],
            policy=policy, reference=reference,
            max_mark_age_seconds=max_mark_age_seconds,
            acceptance_reached=all(
                lanes[f"{family}__{policy}"]["promotion_evidence_status"]
                == "PROVEN"
                for family in SIGNAL_FAMILIES
            ),
        )
        for policy in EXIT_POLICIES
    }
    family_disposition_truth: dict[str, Any] = {}
    for family in SIGNAL_FAMILIES:
        family_rows = [
            row for row in all_positions
            if row.get("signal_family") == family
        ]
        forward_rows = [
            row for row in family_rows
            if row.get("family_disposition_epoch") == FAMILY_DISPOSITION_EPOCH
        ]
        family_disposition_truth[family] = {
            "disposition": FAMILY_DISPOSITIONS[family],
            "historical_official_hold": _official_hold_family_truth(family_rows),
            "post_boundary_official_hold": _official_hold_family_truth(forward_rows),
            "new_position_permission": (
                "BLOCKED_OBSERVATION_ONLY"
                if FAMILY_DISPOSITIONS[family] == "QUARANTINE"
                else "PAPER_COMPARISON_ONLY"
            ),
            "promotion_authorized": False,
            "decision_influence": False,
        }
    deduplicated_forward_hold = _deduplicated_forward_hold_truth(all_positions)
    causal_invalidation_shadow = _causal_invalidation_shadow_truth(
        all_positions,
        activation_boundary_utc=state.get(
            "causal_invalidation_shadow_activation_boundary_utc"
        ),
    )
    cycle_truth_by_local_date: dict[str, Any] = {}
    for local_date in sorted({str(row.get("local_date") or "") for row in all_positions} - {""}):
        date_rows = [row for row in all_positions if str(row.get("local_date") or "") == local_date]
        hold_rows = [
            row for row in date_rows
            if row.get("exit_policy") == "HOLD_OFFICIAL"
        ]
        official_hold_rows = [
            row for row in hold_rows
            if isinstance(row.get("official_settlement"), Mapping)
            and row["official_settlement"].get("status") == "PROVEN"
            and _realized_pnl(row) is not None
        ]
        official_hold_pnls = [
            float(_realized_pnl(row)) for row in official_hold_rows
        ]
        official_hold_by_signal_family: dict[str, Any] = {}
        for family in sorted({
            str(row.get("signal_family") or "") for row in hold_rows
        } - {""}):
            family_entries = [
                row for row in hold_rows
                if str(row.get("signal_family") or "") == family
            ]
            family_official = [
                row for row in official_hold_rows
                if str(row.get("signal_family") or "") == family
            ]
            family_pnls = [float(_realized_pnl(row)) for row in family_official]
            largest_positive = max(
                [value for value in family_pnls if value > 0.0],
                default=0.0,
            )
            official_hold_by_signal_family[family] = {
                "entries": len(family_entries),
                "official_closed": len(family_official),
                "official_pending": len(family_entries) - len(family_official),
                "wins": sum(value > 0.0 for value in family_pnls),
                "losses": sum(value <= 0.0 for value in family_pnls),
                "official_pnl_usd": round(sum(family_pnls), 8),
                "largest_positive_case_usd": round(largest_positive, 8),
                "pnl_without_largest_positive_case_usd": round(
                    sum(family_pnls) - largest_positive, 8
                ),
                "profit_proven": False,
                "decision_influence": False,
            }
        official_largest_positive = max(
            [value for value in official_hold_pnls if value > 0.0],
            default=0.0,
        )
        cycle_truth_by_local_date[local_date] = {
            "local_date": local_date,
            "unique_entry_groups": len({
                str(row.get("entry_group_id") or "") for row in date_rows
                if str(row.get("entry_group_id") or "")
            }),
            "unique_token_exposures": len({
                str(row.get("token_id") or "") for row in date_rows
                if str(row.get("token_id") or "")
            }),
            "policy_position_rows": len(date_rows),
            "official_hold_entries": len(hold_rows),
            "official_hold_closed": len(official_hold_rows),
            "official_hold_pending": len(hold_rows) - len(official_hold_rows),
            "official_hold_wins": sum(
                value > 0.0 for value in official_hold_pnls
            ),
            "official_hold_losses": sum(
                value <= 0.0 for value in official_hold_pnls
            ),
            "official_hold_pnl_usd": round(sum(official_hold_pnls), 8),
            "official_hold_largest_positive_case_usd": round(
                official_largest_positive, 8
            ),
            "official_hold_pnl_without_largest_positive_case_usd": round(
                sum(official_hold_pnls) - official_largest_positive, 8
            ),
            "official_settlement_coverage_status": (
                "PROVEN" if hold_rows and len(official_hold_rows) == len(hold_rows)
                else "NO_EVIDENCE"
            ),
            "official_hold_by_signal_family": official_hold_by_signal_family,
            "portfolio_truth_by_exit_policy": {
                policy: _portfolio_truth(
                    [row for row in date_rows if row.get("exit_policy") == policy],
                    policy=policy,
                    reference=reference,
                    max_mark_age_seconds=max_mark_age_seconds,
                    acceptance_reached=False,
                )
                for policy in EXIT_POLICIES
            },
            "cross_policy_not_additive": True,
            "profit_proven": False,
            "decision_influence": False,
        }
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "cohort_id": contract.get("cohort_id"),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "current_cycle_id": state.get("current_cycle_id") or "cycle3_legacy",
        "cycle_boundary_utc": state.get("cycle_boundary_utc"),
        "cycle_boundary_capture_generation_id": state.get(
            "cycle_boundary_capture_generation_id"
        ),
        "summary": {
            "entry_mode": state.get("entry_mode") or "FORWARD_ENTRIES_ENABLED",
            "closeout_only_input_diagnostics": state.get(
                "closeout_only_input_diagnostics"
            ),
            "strategy_lines": len(SIGNAL_FAMILIES) * len(EXIT_POLICIES),
            "signal_families": len(SIGNAL_FAMILIES),
            "exit_policies": len(EXIT_POLICIES),
            "evaluated_triggers": int(
                evaluation_summary.get("archived_unique_triggers") or 0
            ) + len(evaluations),
            "archived_evaluations": int(
                evaluation_summary.get("archived_unique_triggers") or 0
            ),
            "hot_pending_evaluations": len(evaluations),
            "evaluation_archive_committed_count": int(
                state.get("evaluation_archive_committed_count") or 0
            ),
            "evaluation_archive_missing_payload_count": (
                evaluation_archive_gap_count(state)
            ),
            "pending_triggers": len(state.get("pending_triggers") or {}),
            "entry_groups": len({str(row.get("entry_group_id")) for row in all_positions}),
            "paper_positions": len(all_positions),
            "active_positions": len(active),
            "closed_positions": len(closed),
            "positions_by_cycle_id": dict(sorted(Counter(
                str(row.get("cycle_id") or "cycle3_legacy")
                for row in all_positions
            ).items())),
            "entry_integrity_epoch": state.get("entry_integrity_epoch"),
            "entry_integrity_boundary_utc": state.get(
                "entry_integrity_boundary_utc"
            ),
            "source_authority_contract": state.get(
                "source_authority_contract"
            ),
            "coherent_exposure_contract": state.get(
                "coherent_exposure_contract"
            ),
            "active_physical_bucket_exposures": len({
                _coherent_bucket_exposure_key(row)
                for row in active.values()
            }),
            "raw_cross_lane_pnl_intentionally_not_reported": True,
            "reason": "the exit-policy lanes share entry groups and are comparison ledgers, not additive portfolios",
            "closed_win_loss_is_not_weather_accuracy": True,
            "winner_selection_warning": (
                "Full-TP policies close winners early while losing positions remain active; "
                "closed-only W/L and PnL are a censored cohort"
            ),
            "profit_proven": False,
            "primary_forward_families": list(PRIMARY_FORWARD_FAMILIES),
            "probation_families": list(PROBATION_FAMILIES),
            "quarantined_families": list(QUARANTINED_FAMILIES),
            "family_disposition_boundary_utc": state.get(
                "family_disposition_boundary_utc"
            ),
        },
        "evaluation_archive_gap_receipt": state.get(
            "evaluation_archive_gap_receipt"
        ),
        "family_disposition_truth": family_disposition_truth,
        "deduplicated_forward_hold_portfolio": deduplicated_forward_hold,
        "causal_invalidation_shadow": causal_invalidation_shadow,
        "portfolio_truth_by_exit_policy": portfolio_truth_by_exit_policy,
        "cycle_truth_by_local_date": cycle_truth_by_local_date,
        "lanes": lanes,
        "rejection_counts": dict(sorted(rejection_counts.items())),
        "active_positions": sorted(
            (
                _active_report_row(
                    row, reference=reference,
                    max_age_seconds=max_mark_age_seconds,
                )
                for row in active.values()
            ),
            key=lambda row: (str(row.get("lane_id")), str(row.get("station"))),
        ),
        "recent_closed_positions": sorted(
            closed.values(), key=lambda row: str(
                (row.get("paper_exit") or {}).get("closed_at_utc")
                or (row.get("official_settlement") or {}).get("closed_at_utc") or ""
            ), reverse=True,
        )[:50],
        "comparison_contract": {
            "same_weather_and_book_generation_per_entry_group": True,
            "reprice_and_hold_are_not_additive": True,
            "largest_winner_removed_metric_required": True,
            "forward_only_no_backfill": True,
            "paper_only": True,
        },
        **SAFETY,
    }


def render_markdown(report: Mapping[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Weather Reprice Strategy Lab v1",
        "",
        f"Generated: `{report.get('generated_at_utc')}`",
        "",
        f"**{summary['strategy_lines']} forward-paper lines · {summary['active_positions']} active · {summary['closed_positions']} closed**",
        "",
        "> Exit-policy rows share entry groups. Their PnL is never added as one portfolio.",
        "> Full-TP closed W/L is winner-selected: profitable TP positions close first while losses remain active. It is not weather accuracy.",
        "",
        "## Portfolio truth by exit policy",
        "",
        "| Policy | Entries | Active | Marked / missing | Entry capital | Realized | Open mark | Realized + marked subset | Ex largest positive | Evidence |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for policy, row in report["portfolio_truth_by_exit_policy"].items():
        lines.append(
            f"| {policy} | {row['entries']} | {row['active_positions']} | "
            f"{row['marked_active_count']} / {row['unmarked_active_count']} | "
            f"${row['total_entry_capital_usd']:.4f} | ${row['realized_pnl_usd']:+.4f} | "
            f"${row['marked_open_pnl_usd']:+.4f} | "
            f"${row['realized_plus_marked_subset_pnl_usd']:+.4f} | "
            f"${row['pnl_without_largest_positive_case_usd']:+.4f} | "
            f"{row['portfolio_profitability_status']} |"
        )
    lines.extend([
        "",
        "Missing marks are never counted as zero. Portfolio profitability remains NO_EVIDENCE until official closes and full mark coverage exist.",
        "",
        "## Daily cycle truth",
        "",
        "| Date | Official HOLD closed / pending | W/L | Official PnL | Ex largest positive | Coverage |",
        "|---|---:|---:|---:|---:|---|",
    ])
    for local_date, cycle in report.get("cycle_truth_by_local_date", {}).items():
        lines.append(
            f"| {local_date} | {cycle['official_hold_closed']} / "
            f"{cycle['official_hold_pending']} | {cycle['official_hold_wins']}/"
            f"{cycle['official_hold_losses']} | "
            f"${cycle['official_hold_pnl_usd']:+.4f} | "
            f"${cycle['official_hold_pnl_without_largest_positive_case_usd']:+.4f} | "
            f"{cycle['official_settlement_coverage_status']} |"
        )
    lines.extend([
        "",
        "> Official HOLD is the non-censored weather-selection result. TP rows below are exit-policy comparisons over the same entries.",
        "",
        "| Date | Unique entries | Unique tokens | Policy | Active | Closed | Marked / missing | Realized | Open mark | Ex largest positive | Evidence |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ])
    for local_date, cycle in report.get("cycle_truth_by_local_date", {}).items():
        for policy, row in cycle["portfolio_truth_by_exit_policy"].items():
            lines.append(
                f"| {local_date} | {cycle['unique_entry_groups']} | "
                f"{cycle['unique_token_exposures']} | {policy} | "
                f"{row['active_positions']} | {row['closed_positions']} | "
                f"{row['marked_active_count']} / {row['unmarked_active_count']} | "
                f"${row['realized_pnl_usd']:+.4f} | ${row['marked_open_pnl_usd']:+.4f} | "
                f"${row['pnl_without_largest_positive_case_usd']:+.4f} | "
                f"{row['portfolio_profitability_status']} |"
            )
    operator = report.get("deduplicated_forward_hold_portfolio") or {}
    invalidation = report.get("causal_invalidation_shadow") or {}
    lines.extend([
        "",
        "## Cycle-2 family disposition",
        "",
        f"Primary: `{', '.join(summary.get('primary_forward_families') or [])}` · "
        f"probation: `{', '.join(summary.get('probation_families') or [])}` · "
        f"quarantine: `{', '.join(summary.get('quarantined_families') or [])}`.",
        "",
        "| Family | Tier | Historical HOLD W/L | Historical PnL | Ex largest | New entries |",
        "|---|---|---:|---:|---:|---|",
    ])
    for family, row in report.get("family_disposition_truth", {}).items():
        truth = row["historical_official_hold"]
        lines.append(
            f"| {family} | {row['disposition']} | {truth['wins']}/{truth['losses']} | "
            f"${truth['official_pnl_usd']:+.4f} | "
            f"${truth['pnl_without_largest_positive_case_usd']:+.4f} | "
            f"{row['new_position_permission']} |"
        )
    lines.extend([
        "",
        "### Deduplicated forward HOLD portfolio",
        "",
        f"Unique token exposures: **{operator.get('unique_token_exposures', 0)}** · "
        f"raw family rows: **{operator.get('raw_family_rows', 0)}** · "
        f"collapsed duplicates: **{operator.get('duplicate_family_rows_collapsed', 0)}** · "
        f"official W/L: **{operator.get('wins', 0)}/{operator.get('losses', 0)}** · "
        f"PnL: **${float(operator.get('official_pnl_usd') or 0):+.4f}**.",
        "",
        "> Quarantined signals remain visible as evaluations but cannot open new paper positions. Existing positions are never rewritten.",
        "",
        "## Causal invalidation shadow",
        "",
        f"Settlement high-water invalidated **{invalidation.get('triggered_entry_groups', 0)}** "
        f"unique HOLD entries; **{invalidation.get('executable_exit_entry_groups', 0)}** "
        f"had an executable exact-token exit at/after the trigger; "
        f"**{invalidation.get('officially_paired_entry_groups', 0)}** already have official outcomes.",
        "",
        f"Shadow exit PnL: **${float(invalidation.get('shadow_exit_pnl_usd') or 0):+.4f}** · "
        f"paired shadow minus HOLD: **${float(invalidation.get('paired_shadow_minus_hold_pnl_usd') or 0):+.4f}** · "
        f"evidence: **{invalidation.get('comparison_evidence_status', 'NO_EVIDENCE')}**.",
        "",
        "> This observer never closes or rewrites a position. It measures a prospective certain-loss exit against official HOLD.",
    ])
    lines.extend([
        "",
        f"## {summary['strategy_lines']} comparison lanes",
        "",
        "| Lane | Entries | Active | Closed | W/L | PnL | PnL ex best | Full exits | Partial 25/90 | Status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for lane_id, row in report["lanes"].items():
        lines.append(
            f"| {lane_id} | {row['entries']} | {row['active']} | {row['closed']} | "
            f"{row['wins']}/{row['losses']} | {row['realized_pnl_usd']:+.4f} | "
            f"{row['pnl_without_best_case_usd'] if row['pnl_without_best_case_usd'] is not None else '—'} | "
            f"{row['reprice_exits']} | {row['tp25_partial_exits']}/{row['tp90_partial_exits']} | "
            f"{row['promotion_evidence_status']} |"
        )
    lines.extend(["", "## Active paper positions", ""])
    if not report.get("active_positions"):
        lines.append("No active positions.")
    for row in report.get("active_positions") or []:
        lines.append(
            f"- `{row.get('lane_id')}` · {row.get('station')} {row.get('local_date')} · "
            f"{str(row.get('side') or 'YES').upper()} {row.get('bucket_label')} · "
            f"entry {float(row.get('entry_average_ask') or 0):.4f} · "
            f"fresh executable PnL {row.get('fresh_executable_mark_pnl_usd')} "
            f"({row.get('fresh_executable_mark_status')}: "
            f"{row.get('fresh_executable_mark_reason') or 'exact current book'})"
        )
    lines.extend([
        "",
        "## Safety",
        "",
        "Paper/shadow only. No Telegram, orders, live permission, or risk changes.",
    ])
    return "\n".join(lines) + "\n"


def process_cycle(
    *, atomic: Mapping[str, Any], timing: Mapping[str, Any],
    source_authority: Mapping[str, Any],
    settlements: Mapping[str, tuple[float, str | None]], state: Mapping[str, Any],
    contract: Mapping[str, Any], contract_sha256: str, reference: datetime,
    new_entries_allowed: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    if state.get("hot_state_epoch") != HOT_STATE_EPOCH:
        raise ValueError("weather reprice bounded hot-state migration required")
    if not isinstance(state.get("evaluation_archive_outbox"), list):
        raise ValueError("weather reprice evaluation archive outbox invalid")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("weather reprice lab contract changed; prospective migration required")
    if (
        state.get("exit_policy_epoch") != "expanded_exit_policies_v2"
        or tuple(state.get("entry_policy_set_after_boundary") or ()) != EXIT_POLICIES
    ):
        raise ValueError("weather reprice expanded exit-policy migration required")
    if (
        state.get("signal_family_epoch") != "persistent_value_signal_family_v5"
        or tuple(state.get("entry_signal_set_after_boundary") or ()) != SIGNAL_FAMILIES
    ):
        raise ValueError("weather reprice expanded signal-family migration required")
    if (
        state.get("family_disposition_epoch") != FAMILY_DISPOSITION_EPOCH
        or state.get("family_dispositions_after_boundary") != FAMILY_DISPOSITIONS
    ):
        raise ValueError("weather reprice family-disposition migration required")
    if (
        state.get("entry_integrity_epoch") != ENTRY_INTEGRITY_EPOCH
        or state.get("source_authority_contract") != SOURCE_AUTHORITY_CONTRACT
        or state.get("coherent_exposure_contract") != COHERENT_EXPOSURE_CONTRACT
    ):
        raise ValueError("weather reprice entry-integrity migration required")
    if state.get("safety") != SAFETY:
        raise ValueError("weather reprice lab state safety mismatch")
    atomic_reasons = _validate_atomic(
        atomic, reference=reference,
        max_age_seconds=float(contract["entry"]["maximum_atomic_age_seconds"]),
    )
    if atomic_reasons and new_entries_allowed:
        raise ValueError("atomic input not proven: " + ",".join(atomic_reasons))
    atomic_generation = str(atomic.get("capture_generation_id") or "")
    atomic_captured_at = parse_time(atomic.get("captured_at_utc"))
    authority_reasons = _validate_source_authority_snapshot(
        source_authority,
        atomic_generation=atomic_generation,
        atomic_captured_at=atomic_captured_at,
        reference=reference,
    )
    if authority_reasons and new_entries_allowed:
        raise ValueError(
            "source authority input not proven: " + ",".join(authority_reasons)
        )
    active = {key: dict(value) for key, value in (state.get("active_positions") or {}).items()}
    closed = {key: dict(value) for key, value in (state.get("closed_positions") or {}).items()}
    invalidation_shadow_migration = (
        state.get("causal_invalidation_shadow_epoch")
        != CAUSAL_INVALIDATION_SHADOW_EPOCH
    )
    invalidation_boundary_utc = (
        reference.isoformat()
        if invalidation_shadow_migration
        else state.get("causal_invalidation_shadow_activation_boundary_utc")
    )
    invalidation_boundary = parse_time(invalidation_boundary_utc)
    if invalidation_shadow_migration:
        # The first installed generation is a baseline, never a historical
        # trigger.  Remove receipts created by pre-boundary candidate code,
        # while preserving every position, mark, action, and official result.
        for position_map in (active, closed):
            for position_id, row in list(position_map.items()):
                cleaned = dict(row)
                cleaned.pop("causal_invalidation_shadow", None)
                cleaned.pop("causal_invalidation_shadow_last_check", None)
                cleaned.pop("causal_invalidation_shadow_seen_monitoring", None)
                position_map[position_id] = cleaned
    observations: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    seen_market = set(state.get("seen_market_observation_ids") or [])

    for position_id, original in list(active.items()):
        position = dict(original)
        settlement = settlements.get(str(position.get("token_id") or ""))
        if settlement:
            receipt = _official_receipt(position, settlement[0], settlement[1])
            position["official_settlement"] = receipt
            position["status"] = "CLOSED_OFFICIAL"
        else:
            observation = _observe_position(atomic, position, contract, reference=reference)
            matching_events = [
                event for event in atomic.get("events") or []
                if isinstance(event, Mapping)
                and str(event.get("icao") or "").upper()
                == str(position.get("station") or "").upper()
                and str(event.get("local_date") or "")
                == str(position.get("local_date") or "")
                and str(event.get("event_slug") or "")
                == str(position.get("event_slug") or "")
            ]
            invalidation_check = _causal_invalidation_shadow_check(
                matching_events[0] if len(matching_events) == 1 else {},
                position,
                source_authority,
                observation,
                atomic_generation=atomic_generation,
                reference=reference,
            )
            seen_monitoring = (
                original.get("causal_invalidation_shadow_seen_monitoring") is True
            )
            if invalidation_check.get("status") == "MONITORING":
                seen_monitoring = True
            entry_time = parse_time(position.get("entry_at_utc"))
            entered_after_boundary = (
                invalidation_boundary is not None
                and entry_time is not None
                and entry_time > invalidation_boundary
            )
            eligible_trigger = (
                not invalidation_shadow_migration
                and invalidation_check.get("status") == "TRIGGERED"
                and (seen_monitoring or entered_after_boundary)
            )
            if eligible_trigger:
                _record_causal_invalidation_shadow(
                    position, invalidation_check,
                )
            else:
                baseline_check = dict(invalidation_check)
                if invalidation_shadow_migration:
                    baseline_check["baseline_only"] = True
                    baseline_check["eligible_as_trigger"] = False
                position["causal_invalidation_shadow_last_check"] = baseline_check
            position["causal_invalidation_shadow_seen_monitoring"] = seen_monitoring
            position["last_mark_attempt"] = {
                "status": observation.get("status"),
                "reasons": list(observation.get("reasons") or []),
                "position_id": position_id,
                "observation_id": observation.get("observation_id"),
                "capture_generation_id": observation.get("capture_generation_id"),
                # The exact event timestamp can legitimately be absent when
                # the current event/book is missing.  Attempt time is still
                # known and lets the report distinguish a fresh blocked mark
                # from a stale diagnostic record.
                "attempted_at_utc": reference.isoformat(),
                "captured_at_utc": observation.get("captured_at_utc"),
                "decision_influence": False,
            }
            if observation["observation_id"] not in seen_market:
                seen_market.add(observation["observation_id"])
                observations.append(observation)
            if observation["status"] == "PROVEN":
                pnl_value = number(observation.get("exit_pnl_after_all_costs_usd"))
                if pnl_value is None:
                    observation["status"] = "NO_EVIDENCE"
                    observation["reasons"] = sorted(set([
                        *(observation.get("reasons") or []),
                        "exit_pnl_unavailable",
                    ]))
                    active[position_id] = position
                    continue
                position["last_proven_observation"] = observation
                pnl = pnl_value
                previous_max = number(position.get("maximum_proven_exit_pnl_usd"))
                position["maximum_proven_exit_pnl_usd"] = max(previous_max if previous_max is not None else pnl, pnl)
                if pnl > 0.0 and not position.get("first_positive_exit_at_utc"):
                    position["first_positive_exit_at_utc"] = observation.get("captured_at_utc")
                policy = str(position.get("exit_policy") or "")
                fractions = contract["exit"]["full_reprice_return_fractions"]
                if policy in FULL_REPRICE_POLICIES:
                    threshold = float(position["entry_total_cost_usd"]) * float(
                        fractions[policy]
                    )
                else:
                    threshold = None
                if threshold is not None and pnl >= threshold:
                    position["status"] = f"CLOSED_{policy}"
                    position["paper_exit"] = {
                        "status": "PROVEN",
                        "closed_at_utc": observation.get("captured_at_utc"),
                        "observation_id": observation.get("observation_id"),
                        "average_bid": observation.get("exit_average_bid"),
                        "gross_proceeds_usd": observation.get("exit_gross_proceeds_usd"),
                        "exit_fee_usd": observation.get("exit_fee_usd"),
                        "pnl_after_all_costs_usd": round(pnl, 8),
                    }
                elif policy == SPLIT_EXIT_POLICY:
                    _apply_split_stage_candidates(
                        position, observation, reference=reference, actions=actions,
                    )
        if position.get("status") != "ACTIVE":
            active.pop(position_id, None)
            closed[position_id] = position
            actions.append({
                "schema_version": ACTION_SCHEMA,
                "action_id": sha256_json({"action": "CLOSE", "position_id": position_id, "status": position.get("status")}),
                "action": position.get("status"),
                "position_id": position_id,
                "lane_id": position.get("lane_id"),
                "created_at_utc": reference.isoformat(),
                **SAFETY,
            })
        else:
            active[position_id] = position

    for position_id, original in list(closed.items()):
        if original.get("counterfactual_official_settlement"):
            continue
        settlement = settlements.get(str(original.get("token_id") or ""))
        if settlement:
            row = dict(original)
            row["counterfactual_official_settlement"] = _official_receipt(row, settlement[0], settlement[1])
            closed[position_id] = row

    decision_timing = state.get("known_timing_state") or {}
    timing_rows = _timing_index(decision_timing)
    previous_contexts = dict(state.get("last_event_contexts") or {})
    current_contexts: dict[str, dict[str, Any]] = {}
    events_by_key: dict[str, Mapping[str, Any]] = {}
    new_triggers: list[dict[str, Any]] = []
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        key = f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"
        timing_row = timing_rows.get(key)
        current = _event_context(event, timing_row)
        current_contexts[key] = current
        events_by_key[key] = event
        new_triggers.extend(
            trigger for trigger in _new_triggers(
                event, previous_contexts.get(key), current, contract,
                reference=reference,
            )
            if _new_family_trigger_is_prospective(trigger, state)
        )
    if not new_entries_allowed:
        new_triggers = []

    pending = {key: dict(value) for key, value in (state.get("pending_triggers") or {}).items()}
    legacy_pending_trigger_ids = set(state.get("legacy_pending_trigger_ids") or [])
    legacy_disposition_pending_ids = set(
        state.get("legacy_disposition_pending_trigger_ids") or []
    )
    seen_triggers = set(state.get("seen_signal_trigger_ids") or [])
    for trigger in new_triggers:
        trigger_id = str(trigger["trigger_id"])
        if trigger_id not in seen_triggers and trigger_id not in pending:
            pending[trigger_id] = trigger
            if _trigger_precedes_exit_policy_boundary(trigger, state):
                legacy_pending_trigger_ids.add(trigger_id)
            if _trigger_precedes_family_disposition_boundary(trigger, state):
                legacy_disposition_pending_ids.add(trigger_id)
    evaluations = dict(state.get("evaluations_by_trigger_id") or {})
    if not new_entries_allowed:
        for trigger_id, trigger in list(pending.items()):
            evaluations[trigger_id] = {
                "schema_version": EVALUATION_SCHEMA,
                "evaluation_id": trigger_id,
                "signal_family": trigger.get("signal_family"),
                "station": trigger.get("station"),
                "local_date": trigger.get("local_date"),
                "evaluated_at_utc": reference.isoformat(),
                "status": "REJECTED_FINAL",
                "reasons": ["entry_cutoff_cycle5_closeout_only"],
                **SAFETY,
            }
            pending.pop(trigger_id, None)
            legacy_pending_trigger_ids.discard(trigger_id)
            legacy_disposition_pending_ids.discard(trigger_id)
            seen_triggers.add(trigger_id)
    exposure_keys = {
        _position_exposure_key(row)
        for row in [*active.values(), *closed.values()]
    }
    coherent_active_exposures = {
        _coherent_bucket_exposure_key(row)
        for row in active.values()
        if row.get("status") == "ACTIVE"
    }
    for trigger_id, trigger in list(pending.items()):
        expires = parse_time(trigger.get("expires_at_utc"))
        key = f"{str(trigger.get('station') or '').upper()}|{trigger.get('local_date') or ''}"
        event = events_by_key.get(key)
        if expires is None or reference > expires:
            previous = dict(evaluations.get(trigger_id) or {})
            previous.update({
                "schema_version": EVALUATION_SCHEMA,
                "evaluation_id": trigger_id,
                "signal_family": trigger.get("signal_family"),
                "station": trigger.get("station"),
                "local_date": trigger.get("local_date"),
                "evaluated_at_utc": reference.isoformat(),
                "status": "REJECTED_FINAL",
                "reasons": sorted(set([*(previous.get("reasons") or []), "signal_retry_window_expired"])),
                **SAFETY,
            })
            evaluations[trigger_id] = previous
            pending.pop(trigger_id, None)
            legacy_pending_trigger_ids.discard(trigger_id)
            legacy_disposition_pending_ids.discard(trigger_id)
            seen_triggers.add(trigger_id)
            continue
        if event is None:
            continue
        evaluation = _evaluate_trigger(
            trigger, event, decision_timing, timing_rows.get(key), contract,
            reference=reference,
            atomic_generation=atomic_generation,
            atomic_captured_at=atomic_captured_at,
        )
        evaluation.update({
            "cycle_id": state.get("current_cycle_id") or "cycle3_legacy",
            "cycle_boundary_utc": state.get("cycle_boundary_utc")
            or state.get("activation_boundary_utc"),
        })
        evaluation["attempt_count"] = int((evaluations.get(trigger_id) or {}).get("attempt_count") or 0) + 1
        family = str(evaluation.get("signal_family") or "")
        disposition = (
            "LEGACY_COMPARISON"
            if trigger_id in legacy_disposition_pending_ids
            else FAMILY_DISPOSITIONS[family]
        )
        evaluation.update({
            "family_disposition": disposition,
            "family_disposition_epoch": (
                None if disposition == "LEGACY_COMPARISON"
                else FAMILY_DISPOSITION_EPOCH
            ),
            "family_disposition_boundary_utc": state.get(
                "family_disposition_boundary_utc"
            ),
        })
        if evaluation["status"] == "PAPER_ENTRY":
            gate_reasons, authority_receipt = _source_authority_entry_gate(
                event, source_authority, atomic_generation=atomic_generation,
            )
            evaluation["source_authority_receipt"] = authority_receipt
            if gate_reasons:
                evaluation["status"] = "OBSERVATION_ONLY"
                evaluation["reasons"] = sorted(set([
                    *(evaluation.get("reasons") or []),
                    *gate_reasons,
                ]))
        evaluations[trigger_id] = evaluation
        if evaluation["status"] != "PAPER_ENTRY":
            if "signal_superseded_by_new_model_run" in evaluation["reasons"] or "peak_transition_no_longer_terminal" in evaluation["reasons"]:
                pending.pop(trigger_id, None)
                legacy_pending_trigger_ids.discard(trigger_id)
                legacy_disposition_pending_ids.discard(trigger_id)
                seen_triggers.add(trigger_id)
            continue
        if disposition == "QUARANTINE":
            evaluation["status"] = "OBSERVATION_ONLY"
            evaluation["reasons"] = sorted(set([
                *(evaluation.get("reasons") or []),
                "signal_family_quarantined_after_cycle2",
            ]))
            evaluation["opened_policy_count"] = 0
            pending.pop(trigger_id, None)
            legacy_pending_trigger_ids.discard(trigger_id)
            legacy_disposition_pending_ids.discard(trigger_id)
            seen_triggers.add(trigger_id)
            continue
        entry = evaluation["candidate"]
        entry.update({
            "market_unit": event.get("market_unit"),
            "capture_generation_id": event.get("capture_generation_id"),
        })
        coherent_exposure = _coherent_bucket_exposure_key({
            **entry,
            "station": evaluation.get("station"),
            "local_date": evaluation.get("local_date"),
        })
        if coherent_exposure in coherent_active_exposures:
            evaluation["status"] = "REJECTED_FINAL"
            evaluation["reasons"] = [
                "active_station_date_bucket_exposure_already_exists"
            ]
            evaluation["opened_policy_count"] = 0
            pending.pop(trigger_id, None)
            legacy_pending_trigger_ids.discard(trigger_id)
            legacy_disposition_pending_ids.discard(trigger_id)
            seen_triggers.add(trigger_id)
            continue
        if evaluation.get("signal_family") == "PERSISTENT_VALUE_TOP2":
            token_id = str(entry.get("token_id") or "")
            token_count, existing_tokens = _persistent_value_token_count(
                [*active.values(), *closed.values()],
                str(evaluation.get("station") or ""),
                str(evaluation.get("local_date") or ""),
            )
            if (
                token_id not in existing_tokens
                and token_count >= int(
                    contract["entry"]["persistent_value_maximum_candidates"]
                )
            ):
                evaluation["status"] = "REJECTED_FINAL"
                evaluation["reasons"] = ["persistent_value_station_day_cap_reached"]
                evaluation["opened_policy_count"] = 0
                pending.pop(trigger_id, None)
                legacy_pending_trigger_ids.discard(trigger_id)
                legacy_disposition_pending_ids.discard(trigger_id)
                seen_triggers.add(trigger_id)
                continue
        opened = 0
        policy_set = (
            LEGACY_EXIT_POLICIES if trigger_id in legacy_pending_trigger_ids
            else EXIT_POLICIES
        )
        policy_exposures = {
            policy: _evaluation_exposure_key(evaluation, policy, entry)
            for policy in policy_set
        }
        if policy_set == EXIT_POLICIES and any(
            exposure in exposure_keys for exposure in policy_exposures.values()
        ):
            evaluation["status"] = "REJECTED_FINAL"
            evaluation["reasons"] = ["paired_exit_policy_lane_occupied"]
            evaluation["opened_policy_count"] = 0
            pending.pop(trigger_id, None)
            legacy_pending_trigger_ids.discard(trigger_id)
            legacy_disposition_pending_ids.discard(trigger_id)
            seen_triggers.add(trigger_id)
            continue
        for policy in policy_set:
            lane_id = f"{evaluation.get('signal_family')}__{policy}"
            exposure = policy_exposures[policy]
            if exposure in exposure_keys:
                continue
            position = _position(trigger, evaluation, policy)
            active[position["position_id"]] = position
            exposure_keys.add(exposure)
            opened += 1
            actions.append({
                "schema_version": ACTION_SCHEMA,
                "action_id": sha256_json({"action": "OPEN", "position_id": position["position_id"]}),
                "action": "OPEN_PAPER",
                "position_id": position["position_id"],
                "entry_group_id": position["entry_group_id"],
                "lane_id": position["lane_id"],
                "station": position["station"],
                "local_date": position["local_date"],
                "token_id": position["token_id"],
                "entry_total_cost_usd": position["entry_total_cost_usd"],
                "cycle_id": position.get("cycle_id") or "cycle3_legacy",
                "created_at_utc": reference.isoformat(),
                **SAFETY,
            })
        evaluation["opened_policy_count"] = opened
        if opened:
            coherent_active_exposures.add(coherent_exposure)
        if opened == 0:
            evaluation["status"] = "REJECTED_FINAL"
            evaluation["reasons"] = ["one_entry_per_lane_station_date"]
        pending.pop(trigger_id, None)
        legacy_pending_trigger_ids.discard(trigger_id)
        legacy_disposition_pending_ids.discard(trigger_id)
        seen_triggers.add(trigger_id)

    next_known_timing = decision_timing
    timing_generated = parse_time(timing.get("generated_at_utc"))
    if (
        timing.get("schema_version") == "peak_timing_shadow_state_v2"
        and timing_generated is not None and timing_generated <= reference
    ):
        next_known_timing = _compact_timing_state(timing)
    evaluation_summary = dict(
        state.get("evaluation_summary") or _empty_evaluation_summary()
    )
    evaluation_outbox = [
        dict(row) for row in (state.get("evaluation_archive_outbox") or [])
    ]
    for trigger_id in sorted(set(evaluations) - set(pending)):
        evaluation = evaluations.pop(trigger_id)
        evaluation_outbox.append(
            _evaluation_archive_record(str(trigger_id), evaluation)
        )
        evaluation_summary = _add_evaluation_to_summary(
            evaluation_summary, evaluation,
        )
    next_state = dict(state)
    next_state.update({
        "updated_at_utc": reference.isoformat(),
        "last_capture_generation_id": atomic.get("capture_generation_id"),
        "entry_mode": (
            "FORWARD_ENTRIES_ENABLED" if new_entries_allowed
            else "CLOSEOUT_ONLY_CYCLE5_CUTOFF"
        ),
        "closeout_only_input_diagnostics": {
            "atomic_reasons": atomic_reasons if not new_entries_allowed else [],
            "source_authority_reasons": (
                authority_reasons if not new_entries_allowed else []
            ),
            "entry_influence": False,
        },
        "last_event_contexts": current_contexts,
        "known_timing_state": next_known_timing,
        "pending_triggers": pending,
        "legacy_pending_trigger_ids": sorted(legacy_pending_trigger_ids),
        "legacy_disposition_pending_trigger_ids": sorted(
            legacy_disposition_pending_ids
        ),
        "seen_signal_trigger_ids": sorted(seen_triggers),
        "evaluations_by_trigger_id": evaluations,
        "evaluation_summary": evaluation_summary,
        "evaluation_archive_outbox": evaluation_outbox,
        "active_positions": active,
        "closed_positions": closed,
        "seen_market_observation_ids": sorted(seen_market)[-50000:],
        "causal_invalidation_shadow_epoch": CAUSAL_INVALIDATION_SHADOW_EPOCH,
        "causal_invalidation_shadow_activation_boundary_utc": invalidation_boundary_utc,
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference=reference), observations, actions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/weather_reprice_strategy_lab_v1.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--timing", type=Path, default=ROOT / "outputs/peak_timing_shadow_v2/state.json")
    parser.add_argument(
        "--source-authority", type=Path,
        default=ROOT / "outputs/weather_source_authority_audit_v1/latest.json",
    )
    parser.add_argument("--settlement-cache", type=Path, default=ROOT / "outputs/pair_market_settlement_cache.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_reprice_strategy_lab_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--migrate-hot-state", action="store_true")
    parser.add_argument("--migrate-exit-policies", action="store_true")
    parser.add_argument("--migrate-signal-families", action="store_true")
    parser.add_argument("--migrate-family-dispositions", action="store_true")
    parser.add_argument("--migrate-entry-integrity", action="store_true")
    parser.add_argument("--adopt-evaluation-archive-gap", action="store_true")
    parser.add_argument("--archive-gap-reason")
    parser.add_argument("--archive-gap-source", type=Path)
    parser.add_argument("--start-cycle-id")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, digest = read_contract(args.config)
    atomic = read_json(args.atomic)
    timing = read_json(args.timing)
    state_path = args.output_dir / "state.json"
    evaluation_archive_path = args.output_dir / "evaluation_archive.sqlite3"
    migration_modes = sum(bool(value) for value in (
        args.initialize,
        args.migrate_hot_state,
        args.migrate_exit_policies,
        args.migrate_signal_families,
        args.migrate_family_dispositions,
        args.migrate_entry_integrity,
        args.adopt_evaluation_archive_gap,
        args.start_cycle_id,
    ))
    if migration_modes > 1:
        raise ValueError("choose exactly one weather reprice migration mode")
    if args.adopt_evaluation_archive_gap:
        if not state_path.exists():
            raise ValueError("weather reprice state missing")
        if args.archive_gap_source is None or not args.archive_gap_source.is_file():
            raise ValueError("archive gap source artifact missing")
        state = adopt_evaluation_archive_gap(
            read_json(state_path), evaluation_archive_path, reference=now,
            reason=str(args.archive_gap_reason or ""),
            source_artifact=str(args.archive_gap_source),
            source_sha256=sha256_file(args.archive_gap_source),
        )
        validate_evaluation_archive_accounting(evaluation_archive_path, state)
        atomic_json(state_path, state)
        report = build_report(state, contract, reference=now)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        receipt = state["evaluation_archive_gap_receipt"]
        print(canonical({
            "archive_gap_adopted": True,
            "recovered_sqlite_count": receipt["recovered_sqlite_count"],
            "missing_payload_count": receipt["missing_payload_count"],
            "positions_changed": False,
            "pnl_changed": False,
            "paper_only": True,
        }))
        return 0
    if args.start_cycle_id:
        if not state_path.exists():
            raise ValueError("weather reprice state missing; initialize instead")
        reasons = _validate_atomic(
            atomic, reference=now,
            max_age_seconds=float(contract["entry"]["maximum_atomic_age_seconds"]),
        )
        if reasons:
            raise ValueError(
                "cannot start cycle from unproven atomic input: "
                + ",".join(reasons)
            )
        state, receipt = migrate_cycle_boundary_state(
            read_json(state_path), atomic, timing, digest,
            args.start_cycle_id, reference=now,
        )
        # Make the boundary and its evaluation outbox durable first. A retry
        # is idempotent because both the cycle receipt and archive are sealed.
        atomic_json(state_path, state)
        commit_evaluation_archive(
            evaluation_archive_path,
            state.get("evaluation_archive_outbox") or [],
        )
        committed_count = validate_evaluation_archive_accounting(
            evaluation_archive_path, state,
        )
        state = clear_evaluation_archive_outbox(
            state, committed_total=committed_count,
        )
        atomic_json(state_path, state)
        receipt_path = (
            args.output_dir / "cycle_boundaries"
            / f"{_validate_cycle_id(args.start_cycle_id)}.json"
        )
        existing_receipt = read_json(receipt_path) if receipt_path.exists() else {}
        if existing_receipt and existing_receipt != receipt:
            raise ValueError("weather reprice public cycle receipt conflicts")
        atomic_json(receipt_path, receipt)
        report = build_report(state, contract, reference=now)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "cycle_started": True,
            "cycle_id": state.get("current_cycle_id"),
            "cycle_boundary_utc": state.get("cycle_boundary_utc"),
            "baseline_capture_generation_id": state.get(
                "cycle_boundary_capture_generation_id"
            ),
            "preserved_active_positions": receipt.get(
                "preserved_active_positions"
            ),
            "preserved_closed_positions": receipt.get(
                "preserved_closed_positions"
            ),
            "superseded_pending_evaluations": receipt.get(
                "superseded_pending_evaluations"
            ),
            "paper_only": True,
        }))
        return 0
    if args.migrate_hot_state:
        if not state_path.exists():
            raise ValueError("weather reprice state missing; initialize instead")
        state, rows = migrate_hot_state(read_json(state_path), reference=now)
        # Persist the outbox before touching the public state.  A repeated
        # migration is idempotent because evaluation_id is the archive key.
        commit_evaluation_archive(evaluation_archive_path, rows)
        committed_count = validate_evaluation_archive_accounting(
            evaluation_archive_path, state,
        )
        state = clear_evaluation_archive_outbox(
            state, committed_total=committed_count,
        )
        report = build_report(state, contract, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "migrated": True,
            "hot_state_epoch": HOT_STATE_EPOCH,
            "archived_evaluations": committed_count,
            "hot_pending_evaluations": len(
                state.get("evaluations_by_trigger_id") or {}
            ),
            "paper_only": True,
        }))
        return 0
    if args.migrate_exit_policies:
        if not state_path.exists():
            raise ValueError("weather reprice state missing; initialize instead")
        state = migrate_exit_policy_state(
            read_json(state_path), digest, reference=now,
        )
        report = build_report(state, contract, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "migrated": True,
            "exit_policy_expansion_boundary_utc": state.get("exit_policy_expansion_boundary_utc"),
            "legacy_pending_trigger_count": len(state.get("legacy_pending_trigger_ids") or []),
            "strategy_lines": len(SIGNAL_FAMILIES) * len(EXIT_POLICIES),
            "paper_only": True,
        }))
        return 0
    if args.migrate_signal_families:
        if not state_path.exists():
            raise ValueError("weather reprice state missing; initialize instead")
        state = migrate_signal_family_state(
            read_json(state_path), digest, reference=now,
        )
        report = build_report(state, contract, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "migrated": True,
            "signal_family_expansion_boundary_utc": state.get(
                "signal_family_expansion_boundary_utc"
            ),
            "price_recheck_expansion_boundary_utc": state.get(
                "price_recheck_expansion_boundary_utc"
            ),
            "persistent_value_expansion_boundary_utc": state.get(
                "persistent_value_expansion_boundary_utc"
            ),
            "strategy_lines": len(SIGNAL_FAMILIES) * len(EXIT_POLICIES),
            "paper_only": True,
        }))
        return 0
    if args.migrate_family_dispositions:
        if not state_path.exists():
            raise ValueError("weather reprice state missing; initialize instead")
        state = migrate_family_disposition_state(
            read_json(state_path), reference=now,
        )
        report = build_report(state, contract, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "migrated": True,
            "family_disposition_epoch": state.get("family_disposition_epoch"),
            "family_disposition_boundary_utc": state.get(
                "family_disposition_boundary_utc"
            ),
            "primary_forward_families": list(PRIMARY_FORWARD_FAMILIES),
            "probation_families": list(PROBATION_FAMILIES),
            "quarantined_families": list(QUARANTINED_FAMILIES),
            "legacy_pending_trigger_count": len(
                state.get("legacy_disposition_pending_trigger_ids") or []
            ),
            "paper_only": True,
        }))
        return 0
    if args.migrate_entry_integrity:
        if not state_path.exists():
            raise ValueError("weather reprice state missing; initialize instead")
        state = migrate_entry_integrity_state(
            read_json(state_path), reference=now,
        )
        report = build_report(state, contract, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "migrated": True,
            "entry_integrity_epoch": state.get("entry_integrity_epoch"),
            "entry_integrity_boundary_utc": state.get(
                "entry_integrity_boundary_utc"
            ),
            "preserved_active_positions": len(
                state.get("active_positions") or {}
            ),
            "preserved_closed_positions": len(
                state.get("closed_positions") or {}
            ),
            "paper_only": True,
        }))
        return 0
    if args.initialize:
        if state_path.exists():
            state = read_json(state_path)
            if (
                state.get("schema_version") != STATE_SCHEMA
                or state.get("contract_sha256") != digest
                or state.get("exit_policy_epoch") != "expanded_exit_policies_v2"
                or state.get("signal_family_epoch") != "persistent_value_signal_family_v5"
                or state.get("family_disposition_epoch")
                != FAMILY_DISPOSITION_EPOCH
                or state.get("entry_integrity_epoch") != ENTRY_INTEGRITY_EPOCH
            ):
                raise ValueError("refusing to overwrite or silently migrate weather reprice lab state")
        else:
            reasons = _validate_atomic(
                atomic, reference=now,
                max_age_seconds=float(contract["entry"]["maximum_atomic_age_seconds"]),
            )
            if reasons:
                raise ValueError("cannot initialize from unproven atomic input: " + ",".join(reasons))
            state = initialize_state(atomic, timing, digest, reference=now)
            atomic_json(state_path, state)
        report = build_report(state, contract, reference=now)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({"initialized": True, "activation_boundary_utc": state.get("activation_boundary_utc"), "strategy_lines": len(SIGNAL_FAMILIES) * len(EXIT_POLICIES), "paper_only": True}))
        return 0
    state = read_json(state_path)
    source_authority = read_json(args.source_authority)
    existing_outbox = state.get("evaluation_archive_outbox") or []
    if existing_outbox:
        commit_evaluation_archive(evaluation_archive_path, existing_outbox)
        committed_count = validate_evaluation_archive_accounting(
            evaluation_archive_path, state,
        )
        state = clear_evaluation_archive_outbox(
            state, committed_total=committed_count,
        )
        atomic_json(state_path, state)
    next_state, report, observations, actions = process_cycle(
        atomic=atomic,
        timing=timing,
        source_authority=source_authority,
        settlements=load_token_settlements(args.settlement_cache),
        state=state,
        contract=contract,
        contract_sha256=digest,
        reference=now,
        new_entries_allowed=not args.closeout_only,
    )
    rendered = render_markdown(report)
    append_jsonl(args.output_dir / f"market_observations_{now.date().isoformat()}.jsonl", observations)
    append_jsonl(args.output_dir / "actions.jsonl", actions)
    # First make the archive outbox durable in state.  If the process stops
    # before SQLite commit, the next cycle resumes it idempotently.
    atomic_json(state_path, next_state)
    commit_evaluation_archive(
        evaluation_archive_path,
        next_state.get("evaluation_archive_outbox") or [],
    )
    committed_count = validate_evaluation_archive_accounting(
        evaluation_archive_path, next_state,
    )
    next_state = clear_evaluation_archive_outbox(
        next_state, committed_total=committed_count,
    )
    atomic_json(state_path, next_state)
    report = build_report(next_state, contract, reference=now)
    rendered = render_markdown(report)
    atomic_json(args.output_dir / "latest.json", report)
    atomic_text(args.output_dir / "latest.md", rendered)
    print(canonical({
        "active": report["summary"]["active_positions"],
        "closed": report["summary"]["closed_positions"],
        "pending": report["summary"]["pending_triggers"],
        "new_observations": len(observations),
        "new_actions": len(actions),
        "decision_influence": False,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
