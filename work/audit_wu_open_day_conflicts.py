#!/usr/bin/env python3
"""Causally score open-day WU source conflicts against later official finals.

This is a paper/shadow, read-only audit.  Temperature-ladder archives repeat
the same weather passport for every market token.  The audit therefore keeps
one source observation per station/date/capture generation, rejects evidence
that was not available at capture time, and only uses a later finalized
official passport for scoring.  It never changes a trading decision.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable, Mapping


CONFLICT_STATUS = "operational_fast_available_history_conflict"
OPEN_HISTORY_STATUS = "current_day_summary_open"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
    "all_source_observations_retained_in_input_archive": True,
}


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _time(value: Any) -> datetime | None:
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


def _canonical_hash(value: Mapping[str, Any]) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _open_text(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def _iter_jsonl(paths: Iterable[Path]) -> Iterable[tuple[Path, int, dict[str, Any]]]:
    for path in paths:
        if not path.exists():
            continue
        with _open_text(path) as stream:
            for line_number, line in enumerate(stream, 1):
                # Multi-gigabyte book journals repeat the same weather block
                # for every token.  This exact literal is part of the frozen
                # source contract, so non-conflict lines cannot contribute to
                # this audit and need not be decoded.
                if CONFLICT_STATUS not in line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    yield path, line_number, {"_invalid_json": True}
                    continue
                if isinstance(row, dict):
                    yield path, line_number, row


def _project_bucket(value: float | None, rule: str) -> int | None:
    if value is None:
        return None
    if rule == "one_decimal_floor":
        return math.floor(value)
    if rule == "nearest_integer":
        return math.floor(value + 0.5)
    return None


def _extract_conflict(row: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str]:
    station = str(row.get("icao") or "").upper()
    market_date = str(row.get("local_date") or "")
    generation = str(row.get("capture_generation_id") or "")
    facts = row.get("weather_facts")
    contract = (
        facts.get("market_source_contract_v10")
        if isinstance(facts, Mapping)
        else None
    )
    if not isinstance(contract, Mapping) or contract.get("source_status") != CONFLICT_STATUS:
        return None, "not_open_day_conflict"
    if station == "HKO":
        return None, "hko_dedicated_contract_excluded"
    if not station or not market_date or not generation:
        return None, "station_date_or_generation_missing"
    if contract.get("date_aligned") is not True:
        return None, "contract_date_not_aligned"
    if str(contract.get("market_station") or "").upper() != station:
        return None, "contract_station_mismatch"
    if str(contract.get("market_date") or "") != market_date:
        return None, "contract_date_mismatch"
    provenance = contract.get("source_provenance")
    fast = provenance.get("wu_fast_current") if isinstance(provenance, Mapping) else None
    history = (
        provenance.get("wu_daily_history_confirm")
        if isinstance(provenance, Mapping)
        else None
    )
    if not isinstance(fast, Mapping) or not isinstance(history, Mapping):
        return None, "source_provenance_missing"
    if str(fast.get("station") or "").upper() != station:
        return None, "fast_station_mismatch"
    if str(fast.get("local_date") or "") != market_date:
        return None, "fast_date_mismatch"
    if str(history.get("icao") or "").upper() != station:
        return None, "history_station_mismatch"
    if str(history.get("target_local_date") or "") != market_date:
        return None, "history_date_mismatch"
    if history.get("finalized") is True or history.get("confirm_status") != OPEN_HISTORY_STATUS:
        return None, "history_not_open_preliminary"

    captured = _time(row.get("captured_at_utc"))
    fast_observed = _time(fast.get("observed_at_utc"))
    history_fetched = _time(history.get("fetched_at_utc"))
    if captured is None or fast_observed is None or history_fetched is None:
        return None, "source_time_missing"
    if fast_observed > captured:
        return None, "fast_observation_after_capture"
    if history_fetched > captured:
        return None, "history_fetch_after_capture"

    unit = str(contract.get("market_temperature_unit") or "")
    # This v1 audit proves whole-degree Celsius baskets.  Fahrenheit markets
    # use two-degree intervals and require the event's frozen interval map;
    # treating their integer readings as exact baskets would be false proof.
    if unit != "C":
        return None, "non_celsius_bucket_contract_not_supported_v1"
    fast_value = _number(fast.get("effective_running_daily_max_native"))
    if fast_value is None:
        fast_value = _number(fast.get("running_daily_max_native"))
    if unit == "C" and fast_value is None:
        fast_value = _number(fast.get("effective_running_daily_max_c"))
    history_value = _number(history.get("source_summary_max_market_unit"))
    if unit == "C" and history_value is None:
        # Older frozen Celsius passports predate the explicit native-market
        # field.  Celsius identity is lossless; Fahrenheit is deliberately not
        # inferred because its market ranges need their native contract.
        history_value = _number(history.get("source_summary_max_c"))
    if fast_value is None or history_value is None:
        return None, "source_value_missing"
    bucket_rule = str(contract.get("bucket_rule") or "")
    if _project_bucket(fast_value, bucket_rule) is None:
        return None, "bucket_rule_unsupported"

    evidence = {
        "station": station,
        "market_date": market_date,
        "capture_generation_id": generation,
        "captured_at_utc": captured.isoformat(),
        "market_temperature_unit": unit,
        "bucket_rule": bucket_rule,
        "fast_running_max_market_unit": fast_value,
        "history_open_max_market_unit": history_value,
        "fast_bucket": _project_bucket(fast_value, bucket_rule),
        "history_open_bucket": _project_bucket(history_value, bucket_rule),
        "fast_observed_at_utc": fast_observed.isoformat(),
        "history_fetched_at_utc": history_fetched.isoformat(),
        "fast_collector_sha256": fast.get("collector_sha256"),
        "history_source_url": history.get("source_url"),
        "source_status": contract.get("source_status"),
    }
    # A generation fetches token books sequentially, so row capture seconds
    # can differ while the frozen weather evidence is identical.  Capture time
    # is still checked above for every row, but it is not source identity.
    identity = {
        key: value for key, value in evidence.items()
        if key != "captured_at_utc"
    }
    evidence["evidence_sha256"] = _canonical_hash(identity)
    return evidence, "accepted"


def _official_index(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    passports = payload.get("passports") if isinstance(payload, Mapping) else None
    if not isinstance(passports, Mapping):
        return {}
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for passport in passports.values():
        if not isinstance(passport, Mapping):
            continue
        station = str(passport.get("station") or "").upper()
        market_date = str(passport.get("market_date") or "")
        if not station or not market_date:
            continue
        if (
            passport.get("status") != "PROVEN"
            or passport.get("source_finalized") is not True
            or passport.get("station_aligned") is not True
            or passport.get("date_aligned") is not True
        ):
            continue
        value = _number(passport.get("official_daily_max_market_unit"))
        if value is None:
            continue
        result[(station, market_date)] = {
            "official_daily_max_market_unit": value,
            "official_daily_max_c": _number(passport.get("official_daily_max_c")),
            "official_source_unit": passport.get("official_source_unit"),
            "source_kind": passport.get("source_kind"),
            "collected_at_utc": passport.get("collected_at_utc"),
            "passport_sha256": passport.get("passport_sha256"),
        }
    return result


def _snapshot_summary(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: row.get(key)
        for key in (
            "capture_generation_id",
            "captured_at_utc",
            "fast_running_max_market_unit",
            "history_open_max_market_unit",
            "fast_bucket",
            "history_open_bucket",
            "fast_observed_at_utc",
            "history_fetched_at_utc",
            "evidence_sha256",
        )
    }


def _snapshot_outcome(snapshot: Mapping[str, Any], final_bucket: int) -> str:
    fast_match = snapshot.get("fast_bucket") == final_bucket
    history_match = snapshot.get("history_open_bucket") == final_bucket
    if fast_match and history_match:
        return "both_match_final"
    if fast_match:
        return "fast_only_matches_final"
    if history_match:
        return "history_open_only_matches_final"
    return "neither_matches_final"


def _code_sha256() -> str:
    try:
        return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    except OSError:
        return "unavailable"


def build_payload(
    *,
    archives: Iterable[Path],
    closeouts: Path,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    archive_paths = [Path(path) for path in archives]
    official = _official_index(closeouts)
    accepted: dict[tuple[str, str, str], dict[str, Any]] = {}
    rejection_counts: Counter[str] = Counter()
    duplicate_market_rows = 0
    contradictory_generations: list[dict[str, Any]] = []
    input_rows = 0
    invalid_json_rows = 0

    for path, line_number, row in _iter_jsonl(archive_paths):
        input_rows += 1
        if row.get("_invalid_json"):
            invalid_json_rows += 1
            continue
        evidence, reason = _extract_conflict(row)
        if evidence is None:
            if reason != "not_open_day_conflict":
                rejection_counts[reason] += 1
            continue
        key = (
            evidence["station"], evidence["market_date"],
            evidence["capture_generation_id"],
        )
        previous = accepted.get(key)
        if previous is None:
            accepted[key] = evidence
        elif previous["evidence_sha256"] == evidence["evidence_sha256"]:
            duplicate_market_rows += 1
        else:
            contradictory_generations.append({
                "station": key[0],
                "market_date": key[1],
                "capture_generation_id": key[2],
                "first_evidence_sha256": previous["evidence_sha256"],
                "conflicting_evidence_sha256": evidence["evidence_sha256"],
                "archive": str(path),
                "line_number": line_number,
            })

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for evidence in accepted.values():
        grouped[(evidence["station"], evidence["market_date"])].append(evidence)

    station_days: list[dict[str, Any]] = []
    first_outcome_counts: Counter[str] = Counter()
    last_outcome_counts: Counter[str] = Counter()
    station_first_score: dict[str, Counter[str]] = defaultdict(Counter)
    station_last_score: dict[str, Counter[str]] = defaultdict(Counter)
    for key, snapshots in sorted(grouped.items()):
        snapshots.sort(key=lambda item: item["captured_at_utc"])
        first = snapshots[0]
        last = snapshots[-1]
        transitions: list[dict[str, Any]] = []
        previous_pair: tuple[Any, Any] | None = None
        for snapshot in snapshots:
            pair = (snapshot["fast_bucket"], snapshot["history_open_bucket"])
            if pair != previous_pair:
                transitions.append(_snapshot_summary(snapshot))
                previous_pair = pair
        final = official.get(key)
        if final is None:
            status = "NO_EVIDENCE"
            first_outcome = last_outcome = "official_final_missing"
            final_bucket = None
        elif str(final.get("official_source_unit") or "") != last["market_temperature_unit"]:
            status = "NO_EVIDENCE"
            first_outcome = last_outcome = "official_final_unit_mismatch"
            final_bucket = None
        elif _time(final.get("collected_at_utc")) is None:
            status = "NO_EVIDENCE"
            first_outcome = last_outcome = "official_final_collection_time_missing"
            final_bucket = None
        elif _time(final.get("collected_at_utc")) <= _time(last["captured_at_utc"]):
            status = "BROKEN"
            first_outcome = last_outcome = "official_final_not_later_than_conflict"
            final_bucket = None
        else:
            final_bucket = _project_bucket(
                final["official_daily_max_market_unit"], last["bucket_rule"]
            )
            first_outcome = _snapshot_outcome(first, final_bucket)
            last_outcome = _snapshot_outcome(last, final_bucket)
            status = "PROVEN"
            station_first_score[key[0]][first_outcome] += 1
            station_last_score[key[0]][last_outcome] += 1
        first_outcome_counts[first_outcome] += 1
        last_outcome_counts[last_outcome] += 1
        station_days.append({
            "status": status,
            "station": key[0],
            "market_date": key[1],
            "market_temperature_unit": last["market_temperature_unit"],
            "bucket_rule": last["bucket_rule"],
            "conflict_generation_count": len(snapshots),
            "distinct_value_pair_count": len(transitions),
            "first_conflict": _snapshot_summary(first),
            "last_conflict": _snapshot_summary(last),
            "value_pair_transitions": transitions,
            "official_final": final,
            "official_final_bucket": final_bucket,
            "first_conflict_outcome": first_outcome,
            "last_conflict_outcome": last_outcome,
            "outcome_changed_between_first_and_last": first_outcome != last_outcome,
            "decision_influence": False,
        })

    broken_days = sum(row["status"] == "BROKEN" for row in station_days)
    broken = len(contradictory_generations) + invalid_json_rows + broken_days
    proven_days = sum(row["status"] == "PROVEN" for row in station_days)
    no_evidence_days = sum(row["status"] == "NO_EVIDENCE" for row in station_days)
    station_rows = []
    for station in sorted(set(station_first_score) | set(station_last_score)):
        first_scores = station_first_score[station]
        last_scores = station_last_score[station]
        scored = sum(last_scores.values())
        station_rows.append({
            "station": station,
            "scored_station_days": scored,
            "first_conflict_outcome_counts": dict(first_scores),
            "last_conflict_outcome_counts": dict(last_scores),
            "first_conflict_fast_only_win_rate": (
                first_scores["fast_only_matches_final"] / scored if scored else None
            ),
            "last_conflict_fast_only_win_rate": (
                last_scores["fast_only_matches_final"] / scored if scored else None
            ),
            "first_conflict_history_open_only_win_rate": (
                first_scores["history_open_only_matches_final"] / scored if scored else None
            ),
            "last_conflict_history_open_only_win_rate": (
                last_scores["history_open_only_matches_final"] / scored if scored else None
            ),
            "status": "PROVEN" if scored else "NO_EVIDENCE",
            "decision_influence": False,
        })

    return {
        "schema_version": "wu_open_day_conflict_audit_v2",
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).isoformat(),
        "mode": "read_only_causal_source_conflict_scoring",
        "auditor_code_sha256": _code_sha256(),
        "safety": dict(SAFETY),
        "inputs": {
            "archives": [str(path) for path in archive_paths],
            "official_closeouts": str(closeouts),
        },
        "summary": {
            "status": "BROKEN" if broken else "PROVEN" if proven_days else "NO_EVIDENCE",
            "candidate_jsonl_rows_decoded": input_rows,
            "invalid_json_rows": invalid_json_rows,
            "accepted_unique_generations": len(accepted),
            "duplicate_market_rows_deduplicated": duplicate_market_rows,
            "station_days": len(station_days),
            "proven_station_days": proven_days,
            "no_evidence_station_days": no_evidence_days,
            "broken_station_days": broken_days,
            "broken_generation_count": len(contradictory_generations),
            "rejection_counts": dict(rejection_counts),
            "first_conflict_outcome_counts": dict(first_outcome_counts),
            "last_conflict_outcome_counts": dict(last_outcome_counts),
            "station_days_with_changed_outcome": sum(
                row["outcome_changed_between_first_and_last"]
                for row in station_days
            ),
            "profit_or_strategy_claim": False,
        },
        "station_scorecard": station_rows,
        "station_days": station_days,
        "contradictory_generations": contradictory_generations,
    }


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="append", type=Path, required=True)
    parser.add_argument("--closeouts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = build_payload(archives=args.archive, closeouts=args.closeouts)
    atomic_json(args.output, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 1 if payload["summary"]["status"] == "BROKEN" else 0


if __name__ == "__main__":
    raise SystemExit(main())
