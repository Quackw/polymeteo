#!/usr/bin/env python3
"""Causal, all-case replay for Airport Degree Transition Shadow v1.

Every supplied atomic snapshot is replayed in chronological order.  Missing
weather, books, timing, or official outcomes remain explicit NO_EVIDENCE rows;
the tool never selects only winners and never mutates runtime state.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_airport_degree_transition_shadow_v1 import (  # noqa: E402
    apply_official_settlements,
    attach_official_weather_to_closed_positions,
    atomic_json,
    build_health,
    build_payload,
    read_json,
)
from work.pair_settlement import (  # noqa: E402
    CACHE_NAME,
    LEGACY_CACHE_NAMES,
    token_settlements,
)


def _capture_key(path: Path) -> str:
    payload = read_json(path)
    return str(payload.get("captured_at_utc") or payload.get("generated_at_utc") or "")


def file_provenance(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return {"path": str(path), "status": "NO_EVIDENCE", "sha256": None}
    return {"path": str(path), "status": "PROVEN", "sha256": digest.hexdigest()}


def snapshot_set_provenance(paths: list[Path], root: Path) -> dict[str, Any]:
    """Fingerprint the exact ordered atomic snapshot set used by replay."""

    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: str(item)):
        try:
            relative = path.relative_to(root)
        except ValueError:
            relative = path
        digest.update(str(relative).encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update(path.read_bytes())
        except OSError:
            return {
                "path": str(root), "status": "NO_EVIDENCE",
                "snapshot_count": len(paths), "sha256": None,
            }
        digest.update(b"\0")
    return {
        "path": str(root), "status": "PROVEN",
        "snapshot_count": len(paths), "sha256": digest.hexdigest(),
    }


def timing_input_provenance(path: Path, timing: Mapping[str, Any]) -> dict[str, Any]:
    rows = [row for row in timing.get("rows") or [] if isinstance(row, Mapping)]
    cases = {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        for row in rows
        if row.get("station") and row.get("local_date")
    }
    return {
        **file_provenance(path),
        "format": "journal_jsonl" if path.suffix.lower() == ".jsonl" else "state_json",
        "loaded_row_count": len(rows),
        "loaded_case_count": len(cases),
    }


def atomic_export_manifest_provenance(root: Path) -> dict[str, Any]:
    """Verify that exported passports retain exact causal source identities.

    The snapshot-set hash proves the bytes consumed by replay, but not where
    those bytes came from.  Export manifest v3 records the exact readiness,
    cold-book, WU and optional model-history inputs.  Missing legacy manifests
    remain honest NO_EVIDENCE rather than being silently treated as proven.
    """

    path = root / "manifest.json"
    proof = file_provenance(path)
    if proof["status"] != "PROVEN":
        return {
            **proof,
            "source_input_provenance_status": "NO_EVIDENCE",
            "reason": "atomic_export_manifest_missing",
        }
    manifest = read_json(path)
    schema = str(manifest.get("schema_version") or "")
    inputs = (
        manifest.get("input_provenance")
        if isinstance(manifest.get("input_provenance"), Mapping)
        else {}
    )
    readiness = (
        inputs.get("readiness")
        if isinstance(inputs.get("readiness"), Mapping)
        else {}
    )

    def proven_rows(name: str) -> tuple[list[Mapping[str, Any]], bool]:
        value = inputs.get(name)
        rows = [row for row in value if isinstance(row, Mapping)] \
            if isinstance(value, list) else []
        return rows, bool(rows) and all(
            row.get("status") == "PROVEN" and bool(row.get("sha256"))
            for row in rows
        )

    archives, archives_proven = proven_rows("archives")
    wu_rows, wu_proven = proven_rows("wu_snapshots")
    model_rows = [
        row for row in inputs.get("model_histories") or []
        if isinstance(row, Mapping)
    ] if isinstance(inputs.get("model_histories"), list) else []
    model_proven = all(
        row.get("status") == "PROVEN" and bool(row.get("sha256"))
        for row in model_rows
    )
    allowed_cases = [
        row for row in manifest.get("allowed_cases") or []
        if isinstance(row, Mapping)
    ] if isinstance(manifest.get("allowed_cases"), list) else []
    strict_source_required = any(
        row.get("source_mode") == "strict_settlement_aligned"
        for row in allowed_cases
    )
    readiness_proven = (
        readiness.get("status") == "PROVEN" and bool(readiness.get("sha256"))
    )
    safety = manifest.get("safety") if isinstance(manifest.get("safety"), Mapping) else {}
    safety_proven = (
        safety.get("paper_only") is True
        and safety.get("shadow_only") is True
        and safety.get("decision_influence") is False
        and safety.get("orders_sent") is False
        and safety.get("telegram_sent") is False
        and safety.get("live_changed") is False
        and safety.get("risk_changed") is False
    )
    source_inputs_proven = (
        schema == "screenshot18_causal_replay_inputs_v3"
        and readiness_proven
        and archives_proven
        and model_proven
        and (wu_proven if strict_source_required else True)
        and bool(allowed_cases)
        and manifest.get("negative_set_preserved") is True
        and manifest.get("settlement_used_at_decision_time") is False
        and manifest.get("official_final_used_at_decision_time") is False
        and safety_proven
    )
    return {
        **proof,
        "schema_version": schema or None,
        "source_input_provenance_status": (
            "PROVEN" if source_inputs_proven else "NO_EVIDENCE"
        ),
        "readiness_status": readiness.get("status") or "NO_EVIDENCE",
        "archive_count": len(archives),
        "archive_proven_count": sum(
            row.get("status") == "PROVEN" and bool(row.get("sha256"))
            for row in archives
        ),
        "wu_snapshot_count": len(wu_rows),
        "wu_snapshot_proven_count": sum(
            row.get("status") == "PROVEN" and bool(row.get("sha256"))
            for row in wu_rows
        ),
        "model_history_count": len(model_rows),
        "model_history_proven_count": sum(
            row.get("status") == "PROVEN" and bool(row.get("sha256"))
            for row in model_rows
        ),
        "strict_source_required": strict_source_required,
        "allowed_case_count": len(allowed_cases),
        "safety_status": "PROVEN" if safety_proven else "NO_EVIDENCE",
    }
def read_timing_history(
    path: Path,
    wanted_cases: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Read only relevant rows from a timing state JSON or historical JSONL.

    The production journal is hundreds of megabytes.  Filtering while it is
    streamed keeps causal replay below the existing server memory limit and
    prevents unrelated station-days from affecting the replay input.
    """

    def wanted(row: Mapping[str, Any]) -> bool:
        if wanted_cases is None:
            return True
        key = (
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
        )
        return key in wanted_cases

    if path.suffix.lower() != ".jsonl":
        payload = read_json(path)
        if isinstance(payload.get("rows"), list):
            return {
                **payload,
                "rows": [
                    row for row in payload["rows"]
                    if isinstance(row, dict) and wanted(row)
                ],
            }
    rows = []
    try:
        handle = path.open(encoding="utf-8")
    except OSError:
        return {"rows": []}
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and wanted(row):
                rows.append(row)
    return {"rows": rows}


def snapshot_cases(snapshots: list[Path]) -> set[tuple[str, str]]:
    result: set[tuple[str, str]] = set()
    for path in snapshots:
        payload = read_json(path)
        for event in payload.get("events") or []:
            if not isinstance(event, Mapping):
                continue
            key = (
                str(event.get("icao") or "").upper(),
                str(event.get("local_date") or ""),
            )
            if all(key):
                result.add(key)
    return result


def is_atomic_snapshot(payload: Mapping[str, Any]) -> bool:
    """Accept current passports and legacy replay fixtures, never manifests."""

    if payload.get("schema_version") == "atomic_probability_passport_v1":
        return True
    return bool(
        isinstance(payload.get("events"), list)
        and payload.get("capture_generation_id")
        and (payload.get("captured_at_utc") or payload.get("generated_at_utc"))
    )


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def causal_timing_at(timing: Mapping[str, Any], decision_at: Any) -> dict[str, Any]:
    """Select only timing rows already published at the decision boundary."""

    decision = _time(decision_at)
    if decision is None:
        return {"rows": []}
    latest: dict[tuple[str, str], tuple[datetime, dict[str, Any]]] = {}
    for raw in timing.get("rows") or []:
        if not isinstance(raw, dict):
            continue
        published = _time(raw.get("as_of_utc") or raw.get("generated_at_utc"))
        cutoff = _time(raw.get("source_cutoff_utc"))
        if (
            published is None or cutoff is None
            or published > decision or cutoff > decision
            or cutoff > published
        ):
            continue
        key = (
            str(raw.get("station") or "").upper(),
            str(raw.get("local_date") or ""),
        )
        if not all(key):
            continue
        current = latest.get(key)
        if current is None or published > current[0]:
            latest[key] = (published, raw)
    return {"rows": [row for _published, row in latest.values()]}


def _official_weather_index(closeouts: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    passports = (
        closeouts.get("passports")
        if isinstance(closeouts, Mapping)
        and isinstance(closeouts.get("passports"), Mapping)
        else {}
    )
    result: dict[str, dict[str, Any]] = {}
    for key, row in passports.items():
        if not (
            isinstance(row, Mapping)
            and row.get("status") == "PROVEN"
            and row.get("official_daily_max_c") is not None
        ):
            continue
        reconciliation = (
            row.get("market_settlement_reconciliation")
            if isinstance(row.get("market_settlement_reconciliation"), Mapping)
            else {}
        )
        result[str(key)] = {
            "official_final_c": row.get("official_daily_max_c"),
            "source_status": row.get("status"),
            "passport_sha256": row.get("passport_sha256"),
            "market_settlement_status": reconciliation.get("status"),
            "official_market_bucket": reconciliation.get(
                "official_market_bucket"
            ),
            "official_market_bucket_contract": reconciliation.get(
                "official_market_bucket_contract"
            ),
            "official_source_bucket": reconciliation.get(
                "official_source_bucket"
            ),
        }
    return result


def monetary_rejection_reasons(event: Mapping[str, Any]) -> list[str]:
    """Expose why observations did not become the one monetary shadow action."""

    reasons: set[str] = set()
    for candidate in event.get("strategy_candidates") or []:
        if not isinstance(candidate, Mapping):
            continue
        contract = candidate.get("monetary_shadow_contract")
        if not isinstance(contract, Mapping) or contract.get("status") == "ELIGIBLE":
            continue
        reasons.update(str(reason) for reason in contract.get("reasons") or [] if reason)
    return sorted(reasons)


def expected_cases_from_readiness(
    readiness: Mapping[str, Any] | None,
    *,
    mode: str = "strict",
) -> dict[tuple[str, str], dict[str, Any]]:
    """Retain the full control set, including cases with no replay input."""

    result: dict[tuple[str, str], dict[str, Any]] = {}
    if not isinstance(readiness, Mapping):
        return result
    status_field = (
        "operational_diagnostic_replay_status"
        if mode == "operational-diagnostic"
        else "causal_replay_readiness_status"
    )
    missing_field = (
        "operational_diagnostic_missing_evidence"
        if mode == "operational-diagnostic"
        else "missing_evidence"
    )
    generation_field = (
        "operational_diagnostic_same_generation_ready_generations"
        if mode == "operational-diagnostic"
        else "same_generation_replay_ready_generations"
    )
    for row in readiness.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
        )
        if not all(key):
            continue
        result[key] = {
            "status": str(
                row.get(status_field) or "NO_EVIDENCE"
            ),
            "missing_evidence": sorted(
                str(value) for value in row.get(missing_field) or []
            ),
            "same_generation_replay_ready_generations": int(
                row.get(generation_field) or 0
            ),
        }
    return result


def replay(
    snapshots: list[Path], timing: dict[str, Any], *, stake_usd: float, fee_rate: float,
    settlements: Mapping[str, tuple[float, str | None]] | None = None,
    official_weather_closeouts: Mapping[str, Any] | None = None,
    expected_cases: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    state: dict[str, Any] = {}
    receipts: list[dict[str, Any]] = []
    health_counts = {"PROVEN": 0, "NO_EVIDENCE": 0, "BROKEN": 0}
    health_invariant_status_counts: Counter[str] = Counter()
    broken_invariant_counts: Counter[str] = Counter()
    ordered = sorted(snapshots, key=lambda path: (_capture_key(path), str(path)))
    for path in ordered:
        atomic = read_json(path)
        replay_provenance = (
            atomic.get("historical_replay_provenance")
            if isinstance(atomic.get("historical_replay_provenance"), Mapping)
            else {}
        )
        decision_timing = causal_timing_at(timing, _capture_key(path))
        payload, state = build_payload(
            atomic, decision_timing, state, stake_usd=stake_usd, fee_rate=fee_rate
        )
        health = build_health(payload, state)
        health_counts[health["overall_status"]] += 1
        for invariant in health.get("invariants") or []:
            if not isinstance(invariant, Mapping):
                continue
            name = str(invariant.get("invariant") or "unknown")
            status = str(invariant.get("status") or "NO_EVIDENCE")
            health_invariant_status_counts[f"{name}|{status}"] += 1
            if status == "BROKEN":
                broken_invariant_counts[name] += 1
        actions_by_key = {
            str(action.get("exposure_key") or ""): action
            for action in payload.get("portfolio_actions") or []
            if isinstance(action, Mapping)
        }
        for event in payload["events"]:
            exposure_key = (
                f"{str(event.get('icao') or '').upper()}|"
                f"{str(event.get('local_date') or '')}"
            )
            portfolio_action = actions_by_key.get(exposure_key) or {}
            receipts.append({
                "snapshot_path": str(path),
                "capture_generation_id": event.get("capture_generation_id"),
                "icao": event.get("icao"),
                "city": event.get("city"),
                "local_date": event.get("local_date"),
                "source_status": event.get("source_status"),
                "timing_status": (event.get("timing_evidence") or {}).get("status"),
                "strategy_statuses": {
                    name: row.get("status")
                    for name, row in (event.get("strategy_observations") or {}).items()
                },
                "selected_strategy": (event.get("single_monetary_shadow_selection") or {}).get("strategy"),
                "selected_role": (event.get("single_monetary_shadow_selection") or {}).get("role"),
                "selection_status": event.get("selection_status"),
                "portfolio_action": portfolio_action.get("action"),
                "portfolio_action_reason": portfolio_action.get("reason"),
                "money_moved": portfolio_action.get("action") in {"OPEN", "REPLACE"},
                "monetary_rejection_reasons": monetary_rejection_reasons(event),
                "official_weather_final_status": (
                    "available" if (event.get("weather") or {}).get("official_final_c") is not None
                    else "NO_EVIDENCE"
                ),
                "official_token_settlement_status": "NO_EVIDENCE",
                "paper_pnl_status": "NO_EVIDENCE",
                "replay_source_mode": replay_provenance.get(
                    "replay_source_mode", "strict_settlement_aligned"
                ),
                "strict_settlement_source_aligned": replay_provenance.get(
                    "strict_settlement_source_aligned", True
                ),
                "diagnostic_only": replay_provenance.get(
                    "diagnostic_only", False
                ),
            })
    # Settlement and official final evidence are deliberately applied only
    # after the final historical decision.  They can score a frozen action,
    # but can never influence which action was selected.
    official_weather = _official_weather_index(official_weather_closeouts)
    settlement_actions = apply_official_settlements(
        state,
        settlements or {},
        official_weather,
    )
    attach_official_weather_to_closed_positions(state, official_weather)
    unique_cases = {(row["icao"], row["local_date"]) for row in receipts}
    expected = dict(expected_cases or {})
    all_cases = unique_cases | set(expected)
    selected_cases = {(row["icao"], row["local_date"]) for row in receipts if row["selected_strategy"]}
    source_missing_cases = {(row["icao"], row["local_date"]) for row in receipts if row["source_status"] != "complete"}
    closed = state.get("closed_positions") or {}
    active = state.get("active_positions") or {}
    case_results = []
    receipt_counts = Counter((row["icao"], row["local_date"]) for row in receipts)
    case_action_counts: dict[tuple[str, str], Counter[str]] = {}
    for receipt in receipts:
        key = (receipt["icao"], receipt["local_date"])
        case_action_counts.setdefault(key, Counter())[str(
            receipt.get("portfolio_action") or "missing"
        )] += 1
    receipt_source_modes: dict[tuple[str, str], set[str]] = {}
    for receipt in receipts:
        key = (receipt["icao"], receipt["local_date"])
        receipt_source_modes.setdefault(key, set()).add(
            str(receipt.get("replay_source_mode") or "unknown")
        )
    for icao, local_date in sorted(all_cases):
        key = f"{icao}|{local_date}"
        position = closed.get(key) or active.get(key)
        official_case_weather = official_weather.get(key) or {}
        input_evidence = expected.get((icao, local_date)) or {}
        input_status = str(
            input_evidence.get("status")
            or ("PROVEN" if (icao, local_date) in unique_cases else "NO_EVIDENCE")
        )
        case_results.append({
            "icao": icao,
            "local_date": local_date,
            "causal_replay_input_status": input_status,
            "causal_snapshot_count": receipt_counts[(icao, local_date)],
            "portfolio_action_counts": dict(sorted(
                case_action_counts.get((icao, local_date), Counter()).items()
            )),
            "money_movement_count": sum(
                count for action, count in
                case_action_counts.get((icao, local_date), Counter()).items()
                if action in {"OPEN", "REPLACE"}
            ),
            "replay_source_modes": sorted(
                receipt_source_modes.get((icao, local_date), set())
            ),
            "missing_input_evidence": list(
                input_evidence.get("missing_evidence") or []
            ),
            "selected_position_status": (
                "NO_EVIDENCE" if not isinstance(position, Mapping)
                else str(position.get("status") or "open")
            ),
            "token_id": position.get("token_id") if isinstance(position, Mapping) else None,
            "official_token_settlement_status": (
                "PROVEN" if key in closed else "NO_EVIDENCE"
            ),
            "official_weather_final_status": (
                "PROVEN"
                if official_case_weather.get("source_status") == "PROVEN"
                else "NO_EVIDENCE"
            ),
            "official_weather_final_c": official_case_weather.get(
                "official_final_c"
            ),
            "official_market_settlement_status": (
                official_case_weather.get("market_settlement_status")
                or "NO_EVIDENCE"
            ),
            "official_market_bucket": official_case_weather.get(
                "official_market_bucket"
            ),
            "official_market_bucket_contract": official_case_weather.get(
                "official_market_bucket_contract"
            ),
            "official_source_bucket": official_case_weather.get(
                "official_source_bucket"
            ),
            "paper_pnl_status": "PROVEN" if key in closed else "NO_EVIDENCE",
            "pnl_after_costs_usd": (
                closed[key].get("position_pnl_after_costs_usd")
                if key in closed else None
            ),
        })
    proven_pnls = [
        float(row["pnl_after_costs_usd"])
        for row in case_results
        if row.get("paper_pnl_status") == "PROVEN"
        and row.get("pnl_after_costs_usd") is not None
    ]
    selection_status_counts = Counter(
        str(row.get("selection_status") or "missing") for row in receipts
    )
    portfolio_action_counts = Counter(
        str(row.get("portfolio_action") or "missing") for row in receipts
    )
    money_movement_counts = Counter(
        (row["icao"], row["local_date"])
        for row in receipts if row.get("money_moved") is True
    )
    monetary_rejection_reason_counts = Counter(
        reason
        for row in receipts
        for reason in row.get("monetary_rejection_reasons") or []
    )
    return {
        "schema_version": "airport_degree_transition_shadow_causal_replay_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "snapshot_count": len(snapshots),
        "receipt_count": len(receipts),
        "case_count": len(all_cases),
        "snapshot_case_count": len(unique_cases),
        "causal_input_proven_cases": sum(
            row.get("causal_replay_input_status") == "PROVEN"
            for row in case_results
        ),
        "causal_input_no_evidence_cases": sum(
            row.get("causal_replay_input_status") != "PROVEN"
            for row in case_results
        ),
        "selected_case_count": len(selected_cases),
        "source_missing_case_count": len(source_missing_cases),
        "strict_settlement_aligned_snapshot_count": sum(
            row.get("strict_settlement_source_aligned") is True for row in receipts
        ),
        "operational_diagnostic_snapshot_count": sum(
            row.get("diagnostic_only") is True for row in receipts
        ),
        "operational_diagnostic_is_not_v12_proof": True,
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "health_counts": health_counts,
        "health_invariant_status_counts": dict(
            sorted(health_invariant_status_counts.items())
        ),
        "broken_invariant_counts": dict(sorted(broken_invariant_counts.items())),
        "selection_status_counts": dict(sorted(selection_status_counts.items())),
        "portfolio_action_counts": dict(sorted(portfolio_action_counts.items())),
        "money_movement_count": sum(money_movement_counts.values()),
        "money_movement_counts_by_case": {
            f"{icao}|{local_date}": count
            for (icao, local_date), count in sorted(money_movement_counts.items())
        },
        "monetary_rejection_reason_counts": dict(
            sorted(monetary_rejection_reason_counts.items())
        ),
        "receipts": receipts,
        "case_results": case_results,
        "settlement_actions": settlement_actions,
        "officially_scored_cases": len(proven_pnls),
        "wins": sum(value > 0 for value in proven_pnls),
        "losses": sum(value < 0 for value in proven_pnls),
        "pnl_after_costs_usd": round(sum(proven_pnls), 8),
        "final_shadow_state": state,
        "acceptance": {
            "status": "NO_EVIDENCE",
            "reason": (
                "historical replay is not forward proof; forward 20/3 gate not satisfied"
                if proven_pnls else
                "no monetary selection was causally eligible; forward 20/3 gate not satisfied"
                if not selected_cases else
                "official token settlement evidence missing and forward 20/3 gate not satisfied"
            ),
            "requires_new_official_closures": 20,
            "requires_independent_days": 3,
        },
        "safety": {
            "paper_only": True, "shadow_only": True, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic-dir", type=Path, required=True)
    parser.add_argument("--timing", type=Path, required=True)
    parser.add_argument("--settlement-cache", type=Path)
    parser.add_argument("--official-weather-closeouts", type=Path)
    parser.add_argument("--readiness", type=Path)
    parser.add_argument(
        "--readiness-mode",
        choices=("strict", "operational-diagnostic"),
        default="strict",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    snapshots = sorted(
        path for path in args.atomic_dir.rglob("*.json")
        if path.is_file()
        and is_atomic_snapshot(read_json(path))
    )
    wanted_cases = snapshot_cases(snapshots)
    timing_history = read_timing_history(args.timing, wanted_cases)
    report = replay(
        snapshots,
        timing_history,
        stake_usd=args.stake_usd,
        fee_rate=args.fee_rate,
        settlements=(
            token_settlements(args.settlement_cache.parent)
            if args.settlement_cache and args.settlement_cache.exists()
            else {}
        ),
        official_weather_closeouts=(
            read_json(args.official_weather_closeouts)
            if args.official_weather_closeouts else {}
        ),
        expected_cases=expected_cases_from_readiness(
            read_json(args.readiness) if args.readiness else {},
            mode=args.readiness_mode,
        ),
    )
    settlement_inputs = []
    if args.settlement_cache:
        settlement_inputs = [
            file_provenance(args.settlement_cache.parent / name)
            for name in (*LEGACY_CACHE_NAMES, CACHE_NAME)
            if (args.settlement_cache.parent / name).exists()
        ]
    report["input_provenance"] = {
        "atomic_snapshot_set": snapshot_set_provenance(snapshots, args.atomic_dir),
        "atomic_export_manifest": atomic_export_manifest_provenance(
            args.atomic_dir
        ),
        "timing": timing_input_provenance(args.timing, timing_history),
        "readiness": (
            file_provenance(args.readiness) if args.readiness else None
        ),
        "settlement_caches": settlement_inputs,
        "official_weather_closeouts": (
            file_provenance(args.official_weather_closeouts)
            if args.official_weather_closeouts else None
        ),
        "readiness_mode": args.readiness_mode,
    }
    atomic_json(args.output, report)
    print(json.dumps({
        "snapshots": report["snapshot_count"], "cases": report["case_count"],
        "status": report["acceptance"]["status"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
