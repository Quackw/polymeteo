#!/usr/bin/env python3
"""Incremental, paper-only adapter over temperature ladder-book JSONL files."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from core.degree_transition_shadow_contract import (  # noqa: E402
        Candidate,
        Position,
        Quote,
        TransitionPair,
        evaluate_replacement,
        evaluate_transition_pair,
        effective_peak_state,
        exit_policy_pair_pnl,
        exit_policy_pnl,
        select_candidate,
        taker_fee,
    )
except ModuleNotFoundError:
    from degree_transition_shadow_contract import (  # type: ignore[no-redef] # noqa: E402
        Candidate,
        Position,
        Quote,
        TransitionPair,
        evaluate_replacement,
        evaluate_transition_pair,
        effective_peak_state,
        exit_policy_pair_pnl,
        exit_policy_pnl,
        select_candidate,
        taker_fee,
    )

SCHEMA = "degree_transition_prospective_shadow_v1"
ENTRY_PASSPORT_SCHEMA = "degree_transition_entry_passport_v3"
COMPARISON_TRACK_SCHEMA = "degree_transition_comparison_track_v1"
CONTRACT_SCHEMA = "degree_transition_shadow_contract_v1"
COMPARISON_ROLES = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)
# The schema says how to read a passport; this fingerprint says exactly which
# adapter code created it.  It is evidence only and never changes selection.
ADAPTER_CODE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
CONTRACT_CODE_SHA256 = hashlib.sha256(
    (ROOT / "core" / "degree_transition_shadow_contract.py").read_bytes()
).hexdigest()
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "telegram_sent": False,
    "orders_sent": False,
    "live_flags_changed": False,
    "risk_limits_changed": False,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def append_event(path: Path, event: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def hash_and_count_committed_jsonl(path: Path) -> tuple[str, int]:
    """Hash a committed JSONL file without materializing it in memory."""

    digest = hashlib.sha256()
    emitted_rows = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            emitted_rows += chunk.count(b"\n")
    return digest.hexdigest(), emitted_rows


def _prefilter_cohort_id() -> str:
    return (
        "degree_transition_prefilter:"
        "v2:"
        f"{datetime.now(timezone.utc).date().isoformat()}"
    )


def rotate_prefilter_census_if_needed(
    signals_path: Path,
    manifest_path: Path,
    *,
    cohort_id: str,
) -> None:
    """Recoverably rotate a completed UTC-day census before the first append."""

    if not signals_path.exists() or signals_path.stat().st_size == 0:
        return
    if not manifest_path.exists():
        raise ValueError("non-empty census is missing its completeness manifest")
    try:
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("invalid census completeness manifest") from exc
    previous_cohort = str(previous.get("cohort_id") or "")
    if not previous_cohort:
        raise ValueError("census completeness manifest is missing cohort_id")
    if previous_cohort == cohort_id:
        return
    archive = signals_path.parent / "census_archive"
    archive.mkdir(parents=True, exist_ok=True)
    safe_cohort = "".join(
        character if character.isalnum() or character in "._-" else "_"
        for character in previous_cohort
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archived_signals = archive / f"{signals_path.stem}.{safe_cohort}.{stamp}.jsonl"
    archived_manifest = archive / (
        f"{manifest_path.stem}.{safe_cohort}.{stamp}.json"
    )
    os.replace(signals_path, archived_signals)
    os.replace(manifest_path, archived_manifest)


def append_prefilter_census(
    signals_path: Path,
    manifest_path: Path,
    rows: list[dict[str, Any]],
    *,
    source_books: list[Path],
) -> None:
    """Persist every concrete raw ladder row before any eligibility gate."""

    if not rows:
        return
    signals_path.parent.mkdir(parents=True, exist_ok=True)
    cohort_id = _prefilter_cohort_id()
    rotate_prefilter_census_if_needed(
        signals_path,
        manifest_path,
        cohort_id=cohort_id,
    )
    with signals_path.open("a", encoding="utf-8") as stream:
        for row in rows:
            interval = row.get("bucket_interval_market_unit") or {}
            probability = (
                (row.get("model_features") or {})
                .get("exact_bucket_probability", {})
                .get("probability")
            )
            facts = row.get("weather_facts") or {}
            payload = {
                "layer": 4,
                "generator": "degree_transition_prefilter_census",
                "fetch_status": row.get("fetch_status"),
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "market_id": row.get("market_id") or row.get("event_slug"),
                "event_slug": row.get("event_slug"),
                "market_unit": row.get("market_unit"),
                "bucket_c": row.get("bucket_c"),
                "bucket_interval_market_unit": {
                    "low": interval.get("low"),
                    "high": interval.get("high"),
                    "unit": interval.get("unit"),
                },
                "side": row.get("side"),
                "token_id": row.get("token_id"),
                "captured_at_utc": row.get("captured_at_utc"),
                "best_bid": row.get("best_bid"),
                "best_ask": row.get("best_ask"),
                "bid_depth_usd": row.get("bid_depth_usd"),
                "ask_depth_usd": row.get("ask_depth_usd"),
                "ask_levels": row.get("ask_levels") or row.get("asks_top"),
                "bid_levels": row.get("bid_levels") or row.get("bids_top"),
                "book_hash": row.get("book_hash"),
                "book_timestamp": row.get("book_timestamp"),
                "fill_1usd": row.get("fill_1usd"),
                "order_min_size": row.get("order_min_size"),
                "min_tick": row.get("min_tick"),
                "fees_enabled": row.get("fees_enabled"),
                "fee_schedule": row.get("fee_schedule"),
                "model_probability": probability,
                "weather_facts": {
                    "date_aligned": facts.get("date_aligned"),
                    "fresh": facts.get("fresh"),
                    "observed_max_market_unit": facts.get(
                        "observed_max_market_unit"
                    ),
                    "observed_max_time_local": facts.get("observed_max_time_local"),
                    "observed_max_observation_id": facts.get(
                        "observed_max_observation_id"
                    ),
                    "observed_max_confirmation": facts.get(
                        "observed_max_confirmation"
                    ),
                    "temperature_phase": facts.get("temperature_phase"),
                    "remaining_gain_c": facts.get("remaining_gain_c"),
                    "source_conflict": facts.get("source_conflict"),
                },
                "source_cutoff_utc": row.get("captured_at_utc"),
                "emitted_at_utc": row.get("captured_at_utc"),
            }
            stream.write(
                json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n"
            )
        stream.flush()
        os.fsync(stream.fileno())
    signals_sha256, emitted_rows = hash_and_count_committed_jsonl(signals_path)
    atomic_json(
        manifest_path,
        {
            "schema_version": "paper_signal_census_manifest_v1",
            "cohort_id": cohort_id,
            "generated_at_utc": utc_now(),
            "pre_filter_census": True,
            "emitted_rows": emitted_rows,
            "signals_sha256": signals_sha256,
            "source_books": [str(path) for path in source_books],
            "safety": SAFETY,
        },
    )


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        frozen_started_at = utc_now()
        return {
            "schema_version": SCHEMA,
            "prospective_started_at_utc": utc_now(),
            # This cohort begins only once every new position carries the
            # immutable model/weather/book snapshot required for a fair
            # forward comparison. It does not alter selection or execution.
            "passport_prospective_started_at_utc": utc_now(),
            # Financial evidence is allowed to accumulate only for one exact
            # adapter/core bundle. Historical positions remain in the state
            # for audit, but cannot silently enter the 20-case proof cohort.
            "frozen_evidence_started_at_utc": frozen_started_at,
            "frozen_evidence_adapter_code_sha256": ADAPTER_CODE_SHA256,
            "frozen_evidence_contract_code_sha256": CONTRACT_CODE_SHA256,
            "cursors": {},
            "active": {},
            "awaiting_settlement": {},
            "closed": {},
            "seen_decisions": [],
            "rejected_cases": {},
            "max_evidence": {},
            "execution": {
                "decision_snapshots": 0,
                "executable_selections": 0,
                "rejected_snapshots": 0,
            },
            "safety": SAFETY,
        }
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA:
        raise ValueError("unsupported state schema")
    payload.setdefault("max_evidence", {})
    payload.setdefault("passport_prospective_started_at_utc", utc_now())
    payload.setdefault("frozen_evidence_started_at_utc", utc_now())
    payload.setdefault(
        "frozen_evidence_adapter_code_sha256",
        ADAPTER_CODE_SHA256,
    )
    payload.setdefault(
        "frozen_evidence_contract_code_sha256",
        CONTRACT_CODE_SHA256,
    )
    payload.setdefault("awaiting_settlement", {})
    for collection in ("active", "awaiting_settlement", "closed"):
        for position in (payload.get(collection) or {}).values():
            normalize_entry_passport_status(position)
    return payload


def normalize_entry_passport_status(position: Any) -> None:
    """Label old entries without treating them as new evidence.

    Pair entries hold their immutable evidence per leg.  Their legacy legs
    need the same explicit label as a single old entry, otherwise reports
    misleadingly show an unexplained ``missing`` category.
    """
    if not isinstance(position, dict):
        return
    if position.get("position_type") == "transition_pair":
        for leg in (position.get("legs") or {}).values():
            normalize_entry_passport_status(leg)
        return
    position["entry_passport_status"] = entry_passport_status(
        position.get("entry_passport")
    )


def entry_passport_status(passport: Any) -> str:
    """Classify evidence completeness without affecting paper selection."""

    if not isinstance(passport, dict):
        return "legacy_unavailable"
    if passport.get("schema_version") != ENTRY_PASSPORT_SCHEMA:
        return "legacy_incomplete_ladder"
    comparison = passport.get("comparison_ladder_snapshot")
    if not isinstance(comparison, dict):
        return "incomplete_comparison_ladder"
    required = (
        "current_yes",
        "current_no",
        "higher_step_1_yes",
        "higher_step_2_yes",
    )
    if any(not isinstance(comparison.get(key), dict) for key in required):
        return "incomplete_comparison_ladder"
    code_hash = str(passport.get("adapter_code_sha256") or "")
    if len(code_hash) != 64 or any(
        char not in "0123456789abcdef" for char in code_hash.lower()
    ):
        return "incomplete_adapter_version"
    contract_hash = str(passport.get("contract_code_sha256") or "")
    if len(contract_hash) != 64 or any(
        char not in "0123456789abcdef" for char in contract_hash.lower()
    ):
        return "incomplete_contract_version"
    if parse_time(passport.get("captured_at_utc")) is None:
        return "incomplete_capture_time"
    candidate = passport.get("candidate")
    candidate_required = (
        "city",
        "market_date",
        "bucket",
        "unit",
        "side",
        "token_id",
    )
    if not isinstance(candidate, dict) or any(
        candidate.get(key) in (None, "") for key in candidate_required
    ):
        return "incomplete_candidate_identity"
    market_identity = passport.get("market_identity")
    if not isinstance(market_identity, dict):
        return "incomplete_market_identity"
    market_required = ("token_id", "event_slug", "event_url")
    if any(
        market_identity.get(key) in (None, "")
        for key in market_required
    ):
        return "incomplete_market_identity"
    if any(
        str(candidate.get(key) or "")
        != str(market_identity.get(key) or "")
        for key in market_required
    ):
        return "candidate_market_identity_mismatch"
    snapshots = (
        ("model", "model_snapshot", "model_snapshot_sha256"),
        ("weather", "weather_snapshot", "weather_snapshot_sha256"),
        ("book", "book_snapshot", "book_snapshot_sha256"),
        (
            "comparison_ladder",
            "comparison_ladder_snapshot",
            "comparison_ladder_snapshot_sha256",
        ),
    )
    for label, snapshot_key, hash_key in snapshots:
        snapshot = passport.get(snapshot_key)
        if not isinstance(snapshot, dict) or not snapshot:
            return f"incomplete_{label}_snapshot"
        if snapshot_hash(snapshot) != passport.get(hash_key):
            return f"invalid_{label}_snapshot_hash"
    book = passport["book_snapshot"]
    if str(book.get("token_id") or "") != str(candidate["token_id"]):
        return "book_candidate_token_mismatch"
    book_required = (
        "best_ask",
        "ask_depth_usd",
        "captured_at_utc",
    )
    if any(book.get(key) is None for key in book_required):
        return "incomplete_book_execution"
    return "complete"


def read_incremental(
    path: Path,
    offset: int,
    max_bytes: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    if not path.exists():
        return [], offset
    size = path.stat().st_size
    if offset > size:
        offset = 0
    rows: list[dict[str, Any]] = []
    committed_offset = offset
    last_capture: str | None = None
    with path.open("rb") as stream:
        stream.seek(offset)
        while True:
            line_start = stream.tell()
            raw_line = stream.readline()
            if not raw_line:
                break
            if not raw_line.endswith(b"\n"):
                break
            committed_offset = stream.tell()
            try:
                row = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(row, dict):
                capture = str(row.get("captured_at_utc") or "")
                if (
                    max_bytes is not None
                    and max_bytes > 0
                    and line_start - offset >= max_bytes
                    and last_capture is not None
                    and capture != last_capture
                ):
                    committed_offset = line_start
                    break
                rows.append(row)
                last_capture = capture
    return rows, committed_offset


def interval_market_unit(row: dict[str, Any]) -> tuple[float | None, float | None]:
    interval = row.get("bucket_interval_market_unit") or {}
    low = interval.get("low")
    high = interval.get("high")
    return (
        float(low) if low is not None else None,
        float(high) if high is not None else None,
    )


def observed_market_max(row: dict[str, Any]) -> float | None:
    facts = row.get("weather_facts") or {}
    direct = facts.get("observed_max_market_unit")
    if direct is not None:
        return float(direct)
    value_c = facts.get("observed_max_c")
    if value_c is None:
        return None
    if str(row.get("market_unit") or "C").upper() == "F":
        return float(value_c) * 9.0 / 5.0 + 32.0
    return float(value_c)


def maximum_observation_identity(row: dict[str, Any]) -> str | None:
    """Return the weather observation identity, never a market capture time."""

    facts = row.get("weather_facts") or {}
    for key in (
        "observed_max_observation_id",
        "observed_max_at_utc",
        "observed_max_time_local",
        "current_observed_at_utc",
        "observation_utc",
        "observation_time",
        "observed_at_utc",
        "weather_observed_at_utc",
        "wu_observed_at_utc",
    ):
        value = facts.get(key)
        if value:
            return str(value)
    for container_key in ("official_station", "source_qc", "observation"):
        container = facts.get(container_key)
        if not isinstance(container, dict):
            continue
        for key in ("observed_at_utc", "observation_time", "timestamp"):
            value = container.get(key)
            if value:
                return str(value)
    return None


def explicit_maximum_confirmation(row: dict[str, Any]) -> str | None:
    facts = row.get("weather_facts") or {}
    for key in (
        "max_confirmation",
        "maximum_confirmation",
        "observed_max_confirmation",
    ):
        value = str(facts.get(key) or "").lower()
        if value in {"provisional", "repeated", "official"}:
            return value
    if facts.get("official_max_confirmed") is True:
        return "official"
    if facts.get("observed_max_repeated") is True:
        return "repeated"
    return None


def update_max_evidence(
    state: dict[str, Any],
    case_id: str,
    rows: list[dict[str, Any]],
) -> str:
    """Promote a maximum only after two distinct weather observations.

    Repeated market-book snapshots of one weather report cannot promote it.
    """

    if not rows:
        return "provisional"
    observed = observed_market_max(rows[0])
    if observed is None:
        return "provisional"
    evidence = state.setdefault("max_evidence", {})
    record = evidence.get(case_id)
    if not isinstance(record, dict) or record.get("observed_max") != observed:
        record = {
            "observed_max": observed,
            "observation_ids": [],
            "confirmation": "provisional",
        }
    explicit_values = [
        value
        for row in rows
        if (value := explicit_maximum_confirmation(row)) is not None
    ]
    explicit = (
        max(
            explicit_values,
            key={"provisional": 0, "repeated": 1, "official": 2}.get,
        )
        if explicit_values
        else None
    )
    observation_ids = set(str(value) for value in record.get("observation_ids", []))
    observation_ids.update(
        value
        for row in rows
        if (value := maximum_observation_identity(row)) is not None
    )
    if explicit == "official":
        confirmation = "official"
    elif explicit == "repeated" or len(observation_ids) >= 2:
        confirmation = "repeated"
    else:
        confirmation = "provisional"
    record.update(
        {
            "observed_max": observed,
            "observation_ids": sorted(observation_ids)[-8:],
            "confirmation": confirmation,
            "updated_at_utc": utc_now(),
        }
    )
    evidence[case_id] = record
    return confirmation


def probability_yes(row: dict[str, Any]) -> float | None:
    value = (
        (row.get("model_features") or {})
        .get("exact_bucket_probability", {})
        .get("probability")
    )
    return float(value) if value is not None else None


def is_current_bucket(row: dict[str, Any], observed: float) -> bool:
    low, high = interval_market_unit(row)
    return (low is None or observed >= low) and (high is None or observed < high)


def candidate_from_row(
    row: dict[str, Any],
    *,
    observed: float,
    physically_confirmed: bool,
    captured_at: datetime,
    max_confirmation: str = "provisional",
) -> Candidate:
    now = datetime.now(timezone.utc)
    age = max(0.0, (now - captured_at).total_seconds())
    low, high = interval_market_unit(row)
    quote = Quote(
        bid=float(row["best_bid"]) if row.get("best_bid") is not None else None,
        ask=float(row["best_ask"]) if row.get("best_ask") is not None else None,
        bid_depth_usd=float(row.get("bid_depth_usd") or 0.0),
        ask_depth_usd=float(row.get("ask_depth_usd") or 0.0),
        age_seconds=age,
    )
    probability = probability_yes(row)
    facts = row.get("weather_facts") or {}
    peak_state = effective_peak_state(
        str(facts.get("temperature_phase") or ""),
        remaining_gain=(
            float(facts["remaining_gain_c"])
            if facts.get("remaining_gain_c") is not None
            else None
        ),
        cloud_cover=facts.get("cloud_cover_category"),
        current_temperature=(
            float(facts["current_temp_market_unit"])
            if facts.get("current_temp_market_unit") is not None
            else None
        ),
        observed_max=observed,
    )
    # The model probability is always P(YES bucket). Candidate ranking must use
    # the probability of the token actually being bought.
    selected_probability = (
        probability
        if str(row.get("side") or "YES").upper() == "YES"
        else (1.0 - probability if probability is not None else None)
    )
    score = selected_probability if selected_probability is not None else 0.0
    if not physically_confirmed and peak_state == "past_peak_reopened":
        score += 0.05
    return Candidate(
        city=str(row.get("city") or row.get("icao") or ""),
        market_date=str(row.get("local_date") or ""),
        bucket=float(row.get("bucket_c")),
        unit=str(row.get("market_unit") or "C"),
        side=str(row.get("side") or "YES"),
        quote=quote,
        expected_probability=probability,
        observed_max=observed,
        physically_confirmed=physically_confirmed,
        max_confirmation=max_confirmation,
        bucket_low=low,
        bucket_high=high,
        token_id=str(row.get("token_id") or ""),
        score=score,
        reason=f"prospective_ladder_snapshot:{peak_state}",
        captured_at_utc=captured_at.isoformat(),
    )


def best_transition_pair(
    candidates: list[Candidate],
    *,
    budget_usd: float,
    fee_rate: float,
    max_age_seconds: float,
    min_entry_ask: float = 0.005,
    max_entry_ask: float = 0.85,
):
    current_yes = next(
        (
            row
            for row in candidates
            if row.side == "YES"
            and row.observed_max is not None
            and row.bucket_contains(row.observed_max)
        ),
        None,
    )
    if current_yes is None:
        return None
    current_no = next(
        (
            row
            for row in candidates
            if row.side == "NO" and row.bucket == current_yes.bucket
        ),
        None,
    )
    next_yes = next(
        (
            row
            for row in sorted(candidates, key=lambda item: item.bucket)
            if row.side == "YES" and row.bucket > current_yes.bucket
        ),
        None,
    )
    if current_no is None or next_yes is None:
        return None
    decision = evaluate_transition_pair(
        current_no,
        next_yes,
        budget_usd=budget_usd,
        fee_rate=fee_rate,
        max_age_seconds=max_age_seconds,
        min_leg_ask=min_entry_ask,
        max_leg_ask=max_entry_ask,
    )
    return decision.pair if decision.accepted else None


def eligible_rows(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    latest: dict[tuple[str, str, str, float, str], dict[str, Any]] = {}
    for row in rows:
        if row.get("fetch_status") != "ok":
            continue
        facts = row.get("weather_facts") or {}
        if facts.get("date_aligned") is not True or facts.get("fresh") is not True:
            continue
        if observed_market_max(row) is None:
            continue
        key = (
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
            str(row.get("market_unit") or ""),
            float(row.get("bucket_c")),
            str(row.get("side") or ""),
        )
        previous = latest.get(key)
        if previous is None or str(row.get("captured_at_utc")) > str(previous.get("captured_at_utc")):
            latest[key] = row
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in latest.values():
        grouped[(str(row.get("icao")), str(row.get("local_date")))].append(row)
    return grouped


def ladder_candidates(
    rows: list[dict[str, Any]],
    *,
    max_confirmation: str = "provisional",
) -> list[Candidate]:
    if not rows:
        return []
    observed = observed_market_max(rows[0])
    if observed is None:
        return []
    exact_levels = sorted(
        {
            float(row.get("bucket_c"))
            for row in rows
            if row.get("bucket_c") is not None and row.get("side") == "YES"
        }
    )
    current_rows = [row for row in rows if is_current_bucket(row, observed)]
    if not current_rows:
        return []
    current_level = min(float(row["bucket_c"]) for row in current_rows)
    higher = [level for level in exact_levels if level > current_level][:2]
    allowed = {current_level, *higher}
    output: list[Candidate] = []
    for row in rows:
        if float(row.get("bucket_c")) not in allowed:
            continue
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None:
            continue
        current = is_current_bucket(row, observed)
        low, high = interval_market_unit(row)
        # An exact/range bucket containing the running maximum is provisional:
        # later heating can still invalidate it. Only a reached open upper tail
        # is irreversible before official settlement.
        irreversible_winner = (
            current
            and str(row.get("side") or "").upper() == "YES"
            and low is not None
            and high is None
            and observed >= low
        )
        output.append(
            candidate_from_row(
                row,
                observed=observed,
                physically_confirmed=irreversible_winner,
                captured_at=captured,
                max_confirmation=max_confirmation,
            )
        )
    return output


def position_from_state(payload: dict[str, Any]) -> Position:
    probability = payload.get(
        "probability_yes", payload.get("expected_probability")
    )
    score = payload.get("score", 0.0)
    if (
        payload.get("probability_semantics") != "yes_bucket_probability"
        and str(payload.get("side") or "YES").upper() == "NO"
        and probability is not None
    ):
        # Repair legacy v1 state in memory. Old NO rows stored P(YES) both as
        # expected_probability and score.
        score = 1.0 - float(probability)
    candidate = Candidate(
        city=payload["city"],
        market_date=payload["market_date"],
        bucket=payload["bucket"],
        unit=payload["unit"],
        side=payload["side"],
        quote=Quote(
            payload.get("latest_bid"),
            payload.get("latest_ask"),
            payload.get("latest_bid_depth_usd", 0.0),
            payload.get("latest_ask_depth_usd", 0.0),
            payload.get("quote_age_seconds", 0.0),
        ),
        expected_probability=probability,
        observed_max=payload.get("observed_max"),
        physically_confirmed=payload.get("physically_confirmed", False),
        max_confirmation=payload.get("max_confirmation", "provisional"),
        bucket_low=payload.get("bucket_low"),
        bucket_high=payload.get("bucket_high"),
        token_id=payload.get("token_id", ""),
        score=score,
        captured_at_utc=(
            payload.get("entry_quote_captured_at_utc")
            or payload.get("captured_at_utc")
            or (
                (payload.get("entry_passport") or {})
                .get("book_snapshot", {})
                .get("captured_at_utc")
            )
        ),
    )
    return Position(
        candidate,
        payload["stake_usd"],
        payload["entry_price"],
        payload["entry_fee_usd"],
    )


def candidate_payload(candidate: Candidate) -> dict[str, Any]:
    return {
        "city": candidate.city,
        "market_date": candidate.market_date,
        "bucket": candidate.bucket,
        "unit": candidate.unit,
        "side": candidate.side,
        "token_id": candidate.token_id,
        "expected_probability": candidate.expected_probability,
        "probability_semantics": "yes_bucket_probability",
        "probability_yes": candidate.probability_yes,
        "selected_side_probability": candidate.selected_side_probability,
        "market_edge": candidate.market_edge,
        "observed_max": candidate.observed_max,
        "physically_confirmed": candidate.physically_confirmed,
        "max_confirmation": candidate.max_confirmation,
        "bucket_low": candidate.bucket_low,
        "bucket_high": candidate.bucket_high,
        "score": candidate.score,
        "latest_bid": candidate.quote.bid,
        "latest_ask": candidate.quote.ask,
        "latest_bid_depth_usd": candidate.quote.bid_depth_usd,
        "latest_ask_depth_usd": candidate.quote.ask_depth_usd,
        "quote_age_seconds": candidate.quote.age_seconds,
        "captured_at_utc": candidate.captured_at_utc,
    }


def immutable_entry_quote_evidence(
    candidate: Candidate,
    *,
    captured_at_utc: Any = None,
) -> dict[str, Any]:
    """Keep entry-time quote evidence separate from mutable latest quotes."""

    return {
        "entry_quote_age_seconds": candidate.quote.age_seconds,
        "entry_quote_captured_at_utc": captured_at_utc,
        "entry_ask_depth_usd": candidate.quote.ask_depth_usd,
        "entry_bid_depth_usd": candidate.quote.bid_depth_usd,
    }


def immutable_pair_leg_entry_price(leg: dict[str, Any]) -> float | None:
    """Recover the actual entry ask without mistaking a later quote for it."""

    candidates = [
        leg.get("entry_price"),
        (
            (leg.get("entry_passport") or {}).get("book_snapshot") or {}
        ).get("best_ask"),
        # Compatibility only for old paper fixtures without a passport.
        leg.get("latest_ask"),
    ]
    for value in candidates:
        try:
            price = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(price) and 0.0 < price <= 1.0:
            return price
    return None


def comparison_ladder_snapshot(
    candidates: Iterable[Candidate],
) -> dict[str, Any]:
    """Freeze the requested alternatives without changing selection.

    Temperature markets do not always advance in literal one-degree buckets
    (US ranges often advance by 2°F), so the two higher steps mean the next
    two listed market buckets.
    """

    rows = list(candidates)
    yes_rows = sorted(
        (row for row in rows if row.side == "YES"),
        key=lambda row: row.bucket,
    )
    current_yes = next(
        (
            row
            for row in yes_rows
            if row.observed_max is not None
            and row.bucket_contains(row.observed_max)
        ),
        None,
    )
    current_anchor = current_yes or next(
        (
            row
            for row in rows
            if row.observed_max is not None
            and row.bucket_contains(row.observed_max)
        ),
        None,
    )
    current_no = None
    higher: list[Candidate] = []
    if current_anchor is not None:
        current_no = next(
            (
                row
                for row in rows
                if row.side == "NO" and row.bucket == current_anchor.bucket
            ),
            None,
        )
        higher = [
            row for row in yes_rows if row.bucket > current_anchor.bucket
        ][:2]

    def frozen(
        row: Candidate | None,
        *,
        role: str,
    ) -> dict[str, Any]:
        if row is None:
            return {
                "availability_status": "unavailable",
                "unavailable_reason": "missing_candidate",
                "comparison_role": role,
            }
        payload = candidate_payload(row)
        payload["availability_status"] = "captured"
        payload["comparison_role"] = role
        payload["delta_market_unit"] = (
            row.bucket - current_anchor.bucket
            if current_anchor is not None
            else None
        )
        return payload

    return {
        "schema_version": "degree_transition_comparison_ladder_v1",
        "observed_max": (
            current_anchor.observed_max
            if current_anchor is not None
            else None
        ),
        "market_unit": (
            current_anchor.unit if current_anchor is not None else None
        ),
        "current_yes": frozen(current_yes, role="current_yes"),
        "current_no": frozen(current_no, role="current_no"),
        "higher_step_1_yes": frozen(
            higher[0] if len(higher) > 0 else None,
            role="higher_step_1_yes",
        ),
        "higher_step_2_yes": frozen(
            higher[1] if len(higher) > 1 else None,
            role="higher_step_2_yes",
        ),
    }


def comparison_tracks_from_snapshot(
    snapshot: dict[str, Any] | None,
    *,
    stake_usd: float,
    fee_rate: float,
    max_age_seconds: float,
) -> dict[str, dict[str, Any]]:
    """Create normalized paper tracks for every requested alternative.

    These tracks never participate in candidate selection or replacement.
    They only answer the counterfactual question: what would the same $1
    paper stake have earned from the simultaneous executable ask?
    """

    tracks: dict[str, dict[str, Any]] = {}
    for role in COMPARISON_ROLES:
        frozen = snapshot.get(role) if isinstance(snapshot, dict) else None
        if not isinstance(frozen, dict):
            tracks[role] = {
                "schema_version": COMPARISON_TRACK_SCHEMA,
                "comparison_role": role,
                "entry_execution_status": "unavailable",
                "entry_rejection": "missing_candidate",
            }
            continue
        track = {
            **frozen,
            "schema_version": COMPARISON_TRACK_SCHEMA,
            "comparison_role": role,
            "stake_usd": float(stake_usd),
            "entry_price": frozen.get("latest_ask"),
            "entry_quote_age_seconds": frozen.get("quote_age_seconds"),
            "entry_quote_captured_at_utc": frozen.get("captured_at_utc"),
            "entry_ask_depth_usd": frozen.get("latest_ask_depth_usd"),
            "entry_bid_depth_usd": frozen.get("latest_bid_depth_usd"),
            "entry_fee_usd": 0.0,
            "tp_price": None,
        }
        ask = frozen.get("latest_ask")
        age = float(frozen.get("quote_age_seconds") or 0.0)
        depth = float(frozen.get("latest_ask_depth_usd") or 0.0)
        if ask is None:
            rejection = "missing_ask"
        elif not 0.0 < float(ask) < 1.0:
            rejection = "invalid_ask"
        elif age > max_age_seconds:
            rejection = "stale_quote"
        elif depth < stake_usd:
            rejection = "insufficient_ask_depth"
        else:
            rejection = None
        if rejection is not None:
            track["entry_execution_status"] = "unavailable"
            track["entry_rejection"] = rejection
        else:
            entry_price = float(ask)
            shares = float(stake_usd) / entry_price
            track["entry_price"] = entry_price
            track["entry_fee_usd"] = taker_fee(
                shares, entry_price, fee_rate
            )
            track["entry_execution_status"] = "executable"
            track["entry_rejection"] = None
        tracks[role] = track
    return tracks


def update_comparison_tracks(
    payload: dict[str, Any],
    by_token: dict[str, dict[str, Any]],
    *,
    journal: Path,
    case_key: str,
) -> None:
    """Update independent TP25 evidence without changing the real paper leg."""

    for role, track in (payload.get("comparison_tracks") or {}).items():
        if not isinstance(track, dict):
            continue
        if track.get("entry_execution_status") != "executable":
            continue
        token = str(track.get("token_id") or "")
        quote_row = by_token.get(token)
        if quote_row is None:
            continue
        track["latest_bid"] = quote_row.get("best_bid")
        track["latest_ask"] = quote_row.get("best_ask")
        track["latest_bid_depth_usd"] = float(
            quote_row.get("bid_depth_usd") or 0.0
        )
        track["latest_ask_depth_usd"] = float(
            quote_row.get("ask_depth_usd") or 0.0
        )
        captured = parse_time(quote_row.get("captured_at_utc"))
        track["quote_age_seconds"] = (
            max(0.0, (datetime.now(timezone.utc) - captured).total_seconds())
            if captured is not None
            else 1e9
        )
        bid = quote_row.get("best_bid")
        if (
            track.get("tp_price") is None
            and bid is not None
            and float(bid) >= float(track["entry_price"]) * 1.25
        ):
            shares = float(track["stake_usd"]) / float(track["entry_price"])
            proceeds = shares * float(bid)
            if float(quote_row.get("bid_depth_usd") or 0.0) >= proceeds:
                track["tp_price"] = float(bid)
                track["tp_at_utc"] = quote_row.get("captured_at_utc")
                append_event(
                    journal,
                    {
                        "schema_version": SCHEMA,
                        "at_utc": utc_now(),
                        "event": "comparison_tp25_depth_proven",
                        "case_key": case_key,
                        "comparison_role": role,
                        "token_id": token,
                        "price": float(bid),
                        "safety": SAFETY,
                    },
                )


def settle_comparison_tracks(
    payload: dict[str, Any],
    settlements: dict[str, float],
    *,
    fee_rate: float,
) -> dict[str, dict[str, Any]]:
    """Settle all four frozen alternatives independently when possible."""

    results: dict[str, dict[str, Any]] = {}
    tracks = payload.get("comparison_tracks") or {}
    for role in COMPARISON_ROLES:
        track = tracks.get(role)
        if not isinstance(track, dict):
            results[role] = {
                "status": "entry_unavailable",
                "reason": "missing_track",
            }
            continue
        if track.get("entry_execution_status") != "executable":
            results[role] = {
                "status": "entry_unavailable",
                "reason": track.get("entry_rejection") or "not_executable",
            }
            continue
        token = str(track.get("token_id") or "")
        if token not in settlements:
            results[role] = {
                "status": "awaiting_official_settlement",
                "token_id": token,
            }
            continue
        position = position_from_state(track)
        pnl = exit_policy_pnl(
            position,
            final_value_per_share=settlements[token],
            tp_price=track.get("tp_price"),
            fee_rate=fee_rate,
        )
        results[role] = {
            "status": "officially_settled",
            "token_id": token,
            "bucket": track.get("bucket"),
            "unit": track.get("unit"),
            "side": track.get("side"),
            "stake_usd": track.get("stake_usd"),
            "entry_price": track.get("entry_price"),
            "entry_fee_usd": track.get("entry_fee_usd"),
            "tp_price": track.get("tp_price"),
            "final_value_per_share": settlements[token],
            "pnl": {key: round(value, 6) for key, value in pnl.items()},
        }
    return results


def row_for_candidate(
    rows: Iterable[dict[str, Any]], candidate: Candidate
) -> dict[str, Any] | None:
    """Return the exact ladder snapshot that produced ``candidate``.

    The decision object deliberately carries only the fields needed to make a
    paper decision.  A separate lookup keeps the full evidence immutable in
    the ledger without letting it influence ranking.
    """

    matches = [
        row
        for row in rows
        if str(row.get("token_id") or "") == candidate.token_id
        and str(row.get("side") or "").upper() == candidate.side
        and str(row.get("market_unit") or "C").upper() == candidate.unit
    ]
    if not matches:
        return None
    return max(matches, key=lambda row: str(row.get("captured_at_utc") or ""))


def snapshot_hash(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def market_identity_from_row(row: dict[str, Any] | None) -> dict[str, str]:
    """Keep settlement identity beside the immutable entry evidence."""

    if row is None:
        return {}
    identity = {}
    for key in ("token_id", "event_slug", "event_url", "market_id"):
        value = str(row.get(key) or "").strip()
        if value:
            identity[key] = value
    return identity


def entry_passport_from_row(
    candidate: Candidate,
    row: dict[str, Any] | None,
    *,
    comparison_ladder_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Freeze the input evidence for a new paper position.

    A missing source snapshot is recorded honestly as unavailable; it never
    causes a rejection.  This preserves the no-new-filter contract while
    allowing the new cohort to be audited separately from legacy entries.
    """

    if row is None:
        return None
    market_identity = market_identity_from_row(row)
    model_snapshot = row.get("model_features") or {}
    weather_snapshot = row.get("weather_facts") or {}
    book_snapshot = {
        "token_id": row.get("token_id"),
        "side": row.get("side"),
        "best_bid": row.get("best_bid"),
        "best_ask": row.get("best_ask"),
        "bid_depth_usd": row.get("bid_depth_usd"),
        "ask_depth_usd": row.get("ask_depth_usd"),
        "asks_top": row.get("asks_top"),
        "bids_top": row.get("bids_top"),
        "spread": row.get("spread"),
        "book_hash": row.get("book_hash"),
        "book_timestamp": row.get("book_timestamp"),
        "captured_at_utc": row.get("captured_at_utc"),
    }
    return {
        "schema_version": ENTRY_PASSPORT_SCHEMA,
        "adapter_schema_version": SCHEMA,
        "adapter_code_sha256": ADAPTER_CODE_SHA256,
        "contract_schema_version": CONTRACT_SCHEMA,
        "contract_code_sha256": CONTRACT_CODE_SHA256,
        "captured_at_utc": row.get("captured_at_utc"),
        "candidate": {
            "city": candidate.city,
            "market_date": candidate.market_date,
            "bucket": candidate.bucket,
            "unit": candidate.unit,
            "side": candidate.side,
            "token_id": candidate.token_id,
            **market_identity,
        },
        "market_identity": market_identity,
        "model_snapshot": model_snapshot,
        "model_snapshot_sha256": snapshot_hash(model_snapshot),
        "weather_snapshot": weather_snapshot,
        "weather_snapshot_sha256": snapshot_hash(weather_snapshot),
        "book_snapshot": book_snapshot,
        "book_snapshot_sha256": snapshot_hash(book_snapshot),
        "comparison_ladder_snapshot": comparison_ladder_snapshot,
        "comparison_ladder_snapshot_sha256": snapshot_hash(
            comparison_ladder_snapshot
        ),
    }


def migrate_probability_semantics(payload: dict[str, Any]) -> bool:
    """Make legacy paper state explicit without rewriting the entry decision."""

    changed = False
    if payload.get("position_type") == "transition_pair":
        for leg in (payload.get("legs") or {}).values():
            if isinstance(leg, dict):
                changed = migrate_probability_semantics(leg) or changed
        return changed
    probability = payload.get(
        "probability_yes", payload.get("expected_probability")
    )
    if probability is None:
        return changed
    probability = float(probability)
    selected = (
        probability
        if str(payload.get("side") or "YES").upper() == "YES"
        else 1.0 - probability
    )
    if payload.get("probability_semantics") != "yes_bucket_probability":
        payload["legacy_selection_under_v1"] = True
        payload["probability_semantics"] = "yes_bucket_probability"
        changed = True
    updates = {
        "probability_yes": probability,
        "selected_side_probability": selected,
        "market_edge": (
            selected - float(payload["latest_ask"])
            if payload.get("latest_ask") is not None
            else None
        ),
    }
    for key, value in updates.items():
        if payload.get(key) != value:
            payload[key] = value
            changed = True
    # Repair the v1 ranking score while preserving its documented +0.05
    # past-peak-reopened research boost.
    bonus = (
        0.05
        if str(payload.get("reason") or "").endswith(":past_peak_reopened")
        else 0.0
    )
    repaired_score = selected + bonus
    if payload.get("score") != repaired_score:
        payload["score"] = repaired_score
        changed = True
    return changed


def pair_payload(
    pair,
    *,
    source_rows: Iterable[dict[str, Any]] = (),
    comparison_ladder_snapshot: dict[str, Any] | None = None,
    fee_rate: float = 0.0,
    max_age_seconds: float = 180.0,
) -> dict[str, Any]:
    current_passport = entry_passport_from_row(
        pair.current_no,
        row_for_candidate(source_rows, pair.current_no),
        comparison_ladder_snapshot=comparison_ladder_snapshot,
    )
    next_passport = entry_passport_from_row(
        pair.next_yes,
        row_for_candidate(source_rows, pair.next_yes),
        comparison_ladder_snapshot=comparison_ladder_snapshot,
    )
    return {
        "position_type": "transition_pair",
        "city": pair.current_no.city,
        "market_date": pair.current_no.market_date,
        "unit": pair.current_no.unit,
        "stake_usd": pair.budget_usd,
        "entry_fee_usd": 0.0,
        "pair_cost": pair.pair_cost,
        "contracts": pair.contracts,
        "expected_pnl_usd": pair.expected_pnl_usd,
        "scenario_pnl": {
            "current_bucket": pair.current_bucket_loss_usd,
            "next_bucket": pair.next_bucket_pnl_usd,
            "overshoot": pair.overshoot_pnl_usd,
        },
        "legs": {
            "current_no": {
                **candidate_payload(pair.current_no),
                **immutable_entry_quote_evidence(
                    pair.current_no,
                    captured_at_utc=(
                        (current_passport or {}).get("book_snapshot") or {}
                    ).get("captured_at_utc"),
                ),
                "entry_price": pair.current_no.quote.ask,
                "entry_passport": current_passport,
                "entry_passport_status": entry_passport_status(
                    current_passport
                ),
            },
            "next_yes": {
                **candidate_payload(pair.next_yes),
                **immutable_entry_quote_evidence(
                    pair.next_yes,
                    captured_at_utc=(
                        (next_passport or {}).get("book_snapshot") or {}
                    ).get("captured_at_utc"),
                ),
                "entry_price": pair.next_yes.quote.ask,
                "entry_passport": next_passport,
                "entry_passport_status": entry_passport_status(next_passport),
            },
        },
        "comparison_tracks": comparison_tracks_from_snapshot(
            comparison_ladder_snapshot,
            stake_usd=pair.budget_usd,
            fee_rate=fee_rate,
            max_age_seconds=max_age_seconds,
        ),
        "opened_at_utc": utc_now(),
        "tp_value_usd": None,
    }


def position_has_complete_entry_passport(payload: dict[str, Any]) -> bool:
    if payload.get("position_type") == "transition_pair":
        legs = payload.get("legs") or {}
        return bool(legs) and all(
            isinstance(leg, dict)
            and leg.get("entry_passport_status") == "complete"
            for leg in legs.values()
        )
    return payload.get("entry_passport_status") == "complete"


def position_code_bundles(
    position: dict[str, Any],
) -> set[tuple[str, str]]:
    """Return every exact adapter/core bundle recorded at entry."""

    if position.get("position_type") == "transition_pair":
        passports = [
            leg.get("entry_passport")
            for leg in (position.get("legs") or {}).values()
            if isinstance(leg, dict)
        ]
    else:
        passports = [position.get("entry_passport")]
    return {
        (
            str(passport.get("adapter_code_sha256") or ""),
            str(passport.get("contract_code_sha256") or ""),
        )
        for passport in passports
        if isinstance(passport, dict)
        and passport.get("adapter_code_sha256")
        and passport.get("contract_code_sha256")
    }


def position_matches_frozen_evidence_version(
    position: dict[str, Any],
    *,
    adapter_hash: str,
    contract_hash: str,
) -> bool:
    """Require one exact bundle without changing paper selection."""

    return (
        position_has_complete_entry_passport(position)
        and position_code_bundles(position)
        == {(adapter_hash, contract_hash)}
    )


def cohort_code_versions(
    positions: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Prove whether one immutable adapter/core bundle opened the cohort."""

    rows = list(positions)
    positions_by_adapter_hash: dict[str, int] = defaultdict(int)
    positions_by_contract_hash: dict[str, int] = defaultdict(int)
    positions_by_bundle: dict[str, int] = defaultdict(int)
    positions_missing_version = 0
    positions_with_mixed_versions = 0
    for position in rows:
        bundles = position_code_bundles(position)
        if not bundles:
            positions_missing_version += 1
            continue
        if len(bundles) > 1:
            positions_with_mixed_versions += 1
        for adapter_hash, contract_hash in bundles:
            positions_by_adapter_hash[adapter_hash] += 1
            positions_by_contract_hash[contract_hash] += 1
            positions_by_bundle[f"{adapter_hash}:{contract_hash}"] += 1
    distinct_versions = len(positions_by_bundle)
    single_version = (
        bool(rows)
        and positions_missing_version == 0
        and positions_with_mixed_versions == 0
        and distinct_versions == 1
    )
    return {
        "positions_considered": len(rows),
        "positions_with_version": len(rows) - positions_missing_version,
        "positions_missing_version": positions_missing_version,
        "positions_with_mixed_versions": positions_with_mixed_versions,
        "distinct_versions": distinct_versions,
        "single_version": single_version,
        "positions_by_adapter_code_sha256": dict(
            sorted(positions_by_adapter_hash.items())
        ),
        "positions_by_contract_code_sha256": dict(
            sorted(positions_by_contract_hash.items())
        ),
        "positions_by_code_bundle": dict(
            sorted(positions_by_bundle.items())
        ),
    }


def comparison_portfolios(
    positions: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Show the full clean comparison cohort and settled PnL separately."""

    policies = ("fast_tp25", "partial_25_75", "hold")
    output: dict[str, Any] = {
        "stake_basis": "same_stake_as_selected_position",
        "roles": {},
    }
    rows = list(positions)
    for role in COMPARISON_ROLES:
        status_counts: dict[str, int] = defaultdict(int)
        pnl_values: dict[str, list[float]] = {
            policy: [] for policy in policies
        }
        for position in rows:
            result = (position.get("comparison_results") or {}).get(role)
            track = (position.get("comparison_tracks") or {}).get(role)
            if isinstance(result, dict):
                status = str(result.get("status") or "missing_status")
            elif not isinstance(track, dict):
                status = "missing_track"
            elif track.get("entry_execution_status") != "executable":
                status = "entry_unavailable"
            elif position.get("_comparison_lifecycle") == "active":
                status = "tracking_open"
            elif position.get("_comparison_lifecycle") == "awaiting":
                status = "awaiting_official_settlement"
            else:
                status = "missing_result"
            status_counts[status] += 1
            if status != "officially_settled":
                continue
            for policy in policies:
                pnl_values[policy].append(float(result["pnl"][policy]))
        totals = {
            policy: round(sum(values), 6)
            for policy, values in pnl_values.items()
        }
        without_largest = {
            policy: pnl_without_largest_winner(values)
            for policy, values in pnl_values.items()
        }
        output["roles"][role] = {
            "positions_considered": len(rows),
            "status_counts": dict(sorted(status_counts.items())),
            "officially_settled": status_counts.get(
                "officially_settled", 0
            ),
            "total_stake_usd": round(
                sum(
                    float(
                        ((
                            (position.get("comparison_results") or {})
                            .get(role, {})
                            .get("stake_usd")
                        ) or (
                            (position.get("comparison_tracks") or {})
                            .get(role, {})
                            .get("stake_usd")
                            if (
                                (position.get("comparison_tracks") or {})
                                .get(role, {})
                                .get("entry_execution_status")
                                == "executable"
                            )
                            else 0.0
                        ))
                        or 0.0
                    )
                    for position in rows
                ),
                6,
            ),
            "pnl_after_costs": totals,
            "pnl_without_largest_winner": without_largest,
        }
    return output


def pnl_without_largest_winner(values: Iterable[float]) -> float:
    """Remove one largest positive winner, never remove a loss."""

    ordered = sorted((float(value) for value in values), reverse=True)
    if ordered and ordered[0] > 0:
        ordered = ordered[1:]
    return round(sum(ordered), 6)


def build_report(state: dict[str, Any], path: Path) -> dict[str, Any]:
    closed = list((state.get("closed") or {}).values())
    active = list((state.get("active") or {}).values())
    awaiting_settlement = list(
        (state.get("awaiting_settlement") or {}).values()
    )
    all_positions = [
        row
        for row in [*active, *awaiting_settlement, *closed]
        if isinstance(row, dict)
    ]
    final_closed = [
        row
        for row in closed
        if row.get("official_result_confirmed") is True
        and row.get("local_day_finished") is True
    ]
    provisional_closed = [
        row
        for row in closed
        if not (
            row.get("official_result_confirmed") is True
            and row.get("local_day_finished") is True
        )
    ]
    independent_keys = {
        (str(row.get("city") or ""), str(row.get("market_date") or ""))
        for row in final_closed
        if row.get("city") and row.get("market_date")
    }
    independent_days = {
        market_date for _, market_date in independent_keys if market_date
    }
    passport_started_at = str(
        state.get("passport_prospective_started_at_utc")
        or state.get("prospective_started_at_utc")
        or ""
    )
    passport_final_closed = [
        row
        for row in final_closed
        if position_has_complete_entry_passport(row)
        and str(row.get("opened_at_utc") or "") >= passport_started_at
    ]
    passport_comparison_positions: list[dict[str, Any]] = []
    for lifecycle, lifecycle_rows in (
        ("active", active),
        ("awaiting", awaiting_settlement),
        ("closed", passport_final_closed),
    ):
        for row in lifecycle_rows:
            if not (
                position_has_complete_entry_passport(row)
                and str(row.get("opened_at_utc") or "")
                >= passport_started_at
            ):
                continue
            passport_comparison_positions.append(
                {**row, "_comparison_lifecycle": lifecycle}
            )
    passport_independent_keys = {
        (str(row.get("city") or ""), str(row.get("market_date") or ""))
        for row in passport_final_closed
        if row.get("city") and row.get("market_date")
    }
    passport_independent_days = {
        market_date for _, market_date in passport_independent_keys if market_date
    }
    frozen_adapter_hash = str(
        state.get("frozen_evidence_adapter_code_sha256") or ""
    )
    frozen_contract_hash = str(
        state.get("frozen_evidence_contract_code_sha256") or ""
    )
    frozen_started_at = str(
        state.get("frozen_evidence_started_at_utc")
        or passport_started_at
    )
    frozen_version_locked = bool(
        frozen_adapter_hash and frozen_contract_hash
    )

    def belongs_to_frozen_evidence(row: dict[str, Any]) -> bool:
        if str(row.get("opened_at_utc") or "") < frozen_started_at:
            return False
        if not frozen_version_locked:
            # Backward-compatible report construction for old fixtures and
            # read-only historical files. Runtime state is migrated by
            # ``load_state`` and always has an exact frozen bundle.
            return position_has_complete_entry_passport(row)
        return position_matches_frozen_evidence_version(
            row,
            adapter_hash=frozen_adapter_hash,
            contract_hash=frozen_contract_hash,
        )

    frozen_final_closed = [
        row for row in final_closed if belongs_to_frozen_evidence(row)
    ]
    frozen_provisional_closed = [
        row for row in provisional_closed if belongs_to_frozen_evidence(row)
    ]
    if not frozen_version_locked:
        frozen_provisional_closed = provisional_closed
    frozen_comparison_positions: list[dict[str, Any]] = []
    frozen_counts = {
        "entries": 0,
        "open": 0,
        "awaiting_official_settlement": 0,
        "closed": 0,
    }
    for lifecycle, lifecycle_rows in (
        ("active", active),
        ("awaiting", awaiting_settlement),
        ("closed", closed),
    ):
        for row in lifecycle_rows:
            if not belongs_to_frozen_evidence(row):
                continue
            frozen_counts["entries"] += 1
            if lifecycle == "active":
                frozen_counts["open"] += 1
            elif lifecycle == "awaiting":
                frozen_counts["awaiting_official_settlement"] += 1
            else:
                frozen_counts["closed"] += 1
            if lifecycle != "closed" or row in frozen_final_closed:
                frozen_comparison_positions.append(
                    {**row, "_comparison_lifecycle": lifecycle}
                )
    frozen_independent_keys = {
        (str(row.get("city") or ""), str(row.get("market_date") or ""))
        for row in frozen_final_closed
        if row.get("city") and row.get("market_date")
    }
    frozen_independent_days = {
        market_date for _, market_date in frozen_independent_keys if market_date
    }
    complete_passports = sum(
        position_has_complete_entry_passport(row) for row in all_positions
    )
    passport_status_counts: dict[str, int] = defaultdict(int)
    for row in all_positions:
        if row.get("position_type") == "transition_pair":
            statuses = [
                str(leg.get("entry_passport_status") or "missing")
                for leg in (row.get("legs") or {}).values()
                if isinstance(leg, dict)
            ]
            status = "complete" if statuses and all(x == "complete" for x in statuses) else "+".join(sorted(set(statuses))) or "missing"
        else:
            status = str(row.get("entry_passport_status") or "missing")
        passport_status_counts[status] += 1
    required_closed = 20
    required_days = 3
    frozen_evidence_met = (
        len(frozen_independent_keys) >= required_closed
        and len(frozen_independent_days) >= required_days
    )
    policies = ("fast_tp25", "partial_25_75", "hold")
    legacy_totals = {
        policy: round(sum(float(row["pnl"][policy]) for row in final_closed), 6)
        for policy in policies
    }
    totals = {
        policy: round(
            sum(float(row["pnl"][policy]) for row in frozen_final_closed),
            6,
        )
        for policy in policies
    }
    provisional_totals = {
        policy: round(
            sum(
                float(row["pnl"][policy])
                for row in frozen_provisional_closed
            ),
            6,
        )
        for policy in policies
    }
    legacy_without_largest = {}
    without_largest = {}
    for policy in policies:
        legacy_without_largest[policy] = pnl_without_largest_winner(
            float(row["pnl"][policy]) for row in final_closed
        )
        without_largest[policy] = pnl_without_largest_winner(
            float(row["pnl"][policy])
            for row in frozen_final_closed
        )
    execution = state.get("execution", {})
    snapshots = int(execution.get("decision_snapshots", 0))
    executable = int(execution.get("executable_selections", 0))
    if not frozen_evidence_met:
        mechanic_decision = "insufficient_new_closed_cases"
    else:
        best_policy = max(totals, key=totals.get)
        if totals[best_policy] <= 0:
            mechanic_decision = "reject"
        elif without_largest[best_policy] <= 0:
            mechanic_decision = "change_winner_dependent"
        else:
            mechanic_decision = "keep"
    report = {
        "schema_version": SCHEMA,
        "generated_at_utc": utc_now(),
        "prospective_started_at_utc": state["prospective_started_at_utc"],
        "entries": (
            len(state.get("active", {}))
            + len(state.get("awaiting_settlement", {}))
            + len(closed)
        ),
        "open": len(state.get("active", {})),
        "awaiting_official_settlement": len(
            state.get("awaiting_settlement", {})
        ),
        "closed": len(closed),
        "officially_settled_closed": len(frozen_final_closed),
        "provisional_replacement_closed": len(provisional_closed),
        "evidence_gate": {
            "required_independent_closed": required_closed,
            "independent_closed": len(frozen_independent_keys),
            "required_independent_days": required_days,
            "independent_days": len(frozen_independent_days),
            "met": frozen_evidence_met,
        },
        "passport_evidence_gate": {
            "started_at_utc": passport_started_at,
            "required_independent_closed": required_closed,
            "independent_closed": len(passport_independent_keys),
            "required_independent_days": required_days,
            "independent_days": len(passport_independent_days),
            "met": (
                len(passport_independent_keys) >= required_closed
                and len(passport_independent_days) >= required_days
            ),
        },
        "frozen_evidence_cohort": {
            "started_at_utc": frozen_started_at,
            "adapter_code_sha256": frozen_adapter_hash or None,
            "contract_code_sha256": frozen_contract_hash or None,
            "version_locked": frozen_version_locked,
            **frozen_counts,
            "officially_settled_closed": len(frozen_final_closed),
            "provisional_replacement_closed": len(
                frozen_provisional_closed
            ),
            "excluded_historical_positions": (
                len(all_positions) - frozen_counts["entries"]
            ),
        },
        "legacy_all_history": {
            "officially_settled_closed": len(final_closed),
            "pnl_after_costs": legacy_totals,
            "pnl_without_largest_winner": legacy_without_largest,
            "evidence_gate": {
                "required_independent_closed": required_closed,
                "independent_closed": len(independent_keys),
                "required_independent_days": required_days,
                "independent_days": len(independent_days),
                "met": (
                    len(independent_keys) >= required_closed
                    and len(independent_days) >= required_days
                ),
            },
        },
        "entry_passports": {
            "positions_total": len(all_positions),
            "positions_complete": complete_passports,
            "positions_by_status": dict(sorted(passport_status_counts.items())),
        },
        "cohort_code_versions": cohort_code_versions(
            frozen_comparison_positions
        ),
        "comparison_portfolios": comparison_portfolios(
            frozen_comparison_positions
        ),
        "pnl_after_costs": totals,
        "pnl_without_largest_winner": without_largest,
        "provisional_replacement_pnl_after_costs": provisional_totals,
        "missed_entries": len(state.get("rejected_cases", {})),
        "extra_entries": state.get("extra_entries", 0),
        "execution": {
            **execution,
            "executable_selection_coverage": round(executable / snapshots, 6)
            if snapshots
            else 0.0,
        },
        "safety": SAFETY,
        "decision": mechanic_decision,
    }
    atomic_json(path, report)
    return report


def update_active_positions(
    state: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    journal: Path,
    fee_rate: float,
    settlement_cache: Path | None,
) -> None:
    by_token: dict[str, dict[str, Any]] = {}
    for row in rows:
        token = str(row.get("token_id") or "")
        if not token or row.get("fetch_status") != "ok":
            continue
        previous = by_token.get(token)
        if previous is None or str(row.get("captured_at_utc")) > str(previous.get("captured_at_utc")):
            by_token[token] = row
    settlements: dict[str, float] = {}
    if settlement_cache is not None and settlement_cache.exists():
        cache = json.loads(settlement_cache.read_text(encoding="utf-8"))
        for event in cache.values():
            if not isinstance(event, dict) or event.get("resolution_status") != "resolved":
                continue
            explicit_final = (
                event.get("official_result_confirmed") is True
                and event.get("local_day_finished") is True
            )
            exchange_closed = bool(event.get("closed_time"))
            if not (explicit_final or exchange_closed):
                continue
            for token, value in (event.get("token_settlements") or {}).items():
                settlements[str(token)] = float(value)
    for collection_name in ("active", "awaiting_settlement"):
        for case_key, payload in list(
            state.get(collection_name, {}).items()
        ):
            _update_one_open_position(
                state,
                collection_name=collection_name,
                case_key=case_key,
                payload=payload,
                by_token=by_token,
                settlements=settlements,
                journal=journal,
                fee_rate=fee_rate,
            )
    # A settlement cache can receive the remaining ladder tokens one cycle
    # after the selected token. Refresh already closed comparison tracks so
    # an initially missing neighbour is not lost forever.
    for payload in (state.get("closed") or {}).values():
        if not isinstance(payload, dict):
            continue
        if not (
            payload.get("official_result_confirmed") is True
            and payload.get("local_day_finished") is True
            and isinstance(payload.get("comparison_tracks"), dict)
        ):
            continue
        payload["comparison_results"] = settle_comparison_tracks(
            payload,
            settlements,
            fee_rate=fee_rate,
        )


def _update_one_open_position(
    state: dict[str, Any],
    *,
    collection_name: str,
    case_key: str,
    payload: dict[str, Any],
    by_token: dict[str, dict[str, Any]],
    settlements: dict[str, float],
    journal: Path,
    fee_rate: float,
) -> None:
        """Update one active or settlement-only paper position."""
        update_comparison_tracks(
            payload,
            by_token,
            journal=journal,
            case_key=case_key,
        )
        if payload.get("position_type") == "transition_pair":
            legs = payload.get("legs") or {}
            liquidation_value = 0.0
            depth_proven = True
            executable_leg_bids: dict[str, float] = {}
            executable_leg_bid_depth: dict[str, float] = {}
            settlement_values: list[float] = []
            for leg_name, leg in legs.items():
                entry_price = immutable_pair_leg_entry_price(leg)
                if entry_price is not None:
                    # Safe migration of accounting evidence for the current
                    # cohort. It does not alter selection or open a position.
                    leg["entry_price"] = entry_price
                token = str(leg.get("token_id") or "")
                quote_row = by_token.get(token)
                if quote_row is not None:
                    leg["latest_bid"] = quote_row.get("best_bid")
                    leg["latest_ask"] = quote_row.get("best_ask")
                    leg["latest_bid_depth_usd"] = float(
                        quote_row.get("bid_depth_usd") or 0.0
                    )
                    leg["latest_ask_depth_usd"] = float(
                        quote_row.get("ask_depth_usd") or 0.0
                    )
                bid = leg.get("latest_bid")
                if bid is None:
                    depth_proven = False
                else:
                    leg_value = float(payload["contracts"]) * float(bid)
                    liquidation_value += leg_value
                    bid_depth = float(
                        leg.get("latest_bid_depth_usd") or 0.0
                    )
                    if bid_depth < leg_value:
                        depth_proven = False
                    else:
                        executable_leg_bids[leg_name] = float(bid)
                        executable_leg_bid_depth[leg_name] = bid_depth
                if token in settlements:
                    settlement_values.append(settlements[token])
            if (
                payload.get("tp_value_usd") is None
                and depth_proven
                and liquidation_value >= float(payload["stake_usd"]) * 1.25
            ):
                payload["tp_value_usd"] = liquidation_value
                payload["tp_at_utc"] = utc_now()
                payload["tp_leg_bids"] = executable_leg_bids
                payload["tp_leg_bid_depth_usd"] = executable_leg_bid_depth
                append_event(journal, {
                    "schema_version": SCHEMA,
                    "at_utc": utc_now(),
                    "event": "pair_tp25_depth_proven",
                    "case_key": case_key,
                    "liquidation_value_usd": liquidation_value,
                    "safety": SAFETY,
                })
            if len(settlement_values) != len(legs):
                return
            entry_prices = {
                leg_name: immutable_pair_leg_entry_price(leg)
                for leg_name, leg in legs.items()
            }
            if any(value is None for value in entry_prices.values()):
                status = "missing_immutable_pair_entry_price"
                if payload.get("settlement_accounting_status") != status:
                    payload["settlement_accounting_status"] = status
                    append_event(journal, {
                        "schema_version": SCHEMA,
                        "at_utc": utc_now(),
                        "event": "pair_settlement_accounting_wait",
                        "case_key": case_key,
                        "reason": status,
                        "safety": SAFETY,
                    })
                return
            payload.pop("settlement_accounting_status", None)
            saved_tp_bids = payload.get("tp_leg_bids")
            if isinstance(saved_tp_bids, dict):
                accounting_bids = {
                    leg_name: saved_tp_bids.get(leg_name)
                    for leg_name in legs
                }
            elif payload.get("tp_value_usd") is not None:
                # Older TP evidence stores the executable total only. Passing
                # no leg bids activates the documented weighted fallback.
                accounting_bids = {leg_name: None for leg_name in legs}
            else:
                accounting_bids = {
                    leg_name: leg.get("latest_bid")
                    for leg_name, leg in legs.items()
                }
            current_no = position_from_state({
                **legs["current_no"],
                "stake_usd": payload["stake_usd"],
                "latest_bid": accounting_bids["current_no"],
                "latest_ask": entry_prices["current_no"],
                "entry_price": entry_prices["current_no"],
                "entry_fee_usd": 0.0,
            }).candidate
            next_yes = position_from_state({
                **legs["next_yes"],
                "stake_usd": payload["stake_usd"],
                "latest_bid": accounting_bids["next_yes"],
                "latest_ask": entry_prices["next_yes"],
                "entry_price": entry_prices["next_yes"],
                "entry_fee_usd": 0.0,
            }).candidate
            pair = TransitionPair(
                current_no=current_no,
                next_yes=next_yes,
                budget_usd=float(payload["stake_usd"]),
                contracts=float(payload["contracts"]),
                pair_cost=float(payload["pair_cost"]),
                expected_pnl_usd=float(payload["expected_pnl_usd"]),
                current_bucket_loss_usd=float(
                    payload["scenario_pnl"]["current_bucket"]
                ),
                next_bucket_pnl_usd=float(
                    payload["scenario_pnl"]["next_bucket"]
                ),
                overshoot_pnl_usd=float(
                    payload["scenario_pnl"]["overshoot"]
                ),
            )
            pnl = exit_policy_pair_pnl(
                pair,
                final_value_per_contract=sum(settlement_values),
                tp_value_usd=payload.get("tp_value_usd"),
                fee_rate=fee_rate,
            )
            closed = {
                **payload,
                "closed_at_utc": utc_now(),
                "final_value_per_contract": sum(settlement_values),
                "pnl": {key: round(value, 6) for key, value in pnl.items()},
                "comparison_results": settle_comparison_tracks(
                    payload,
                    settlements,
                    fee_rate=fee_rate,
                ),
                "official_result_confirmed": True,
                "local_day_finished": True,
            }
            state["closed"][f"{case_key}|{payload['market_date']}"] = closed
            del state[collection_name][case_key]
            append_event(journal, {
                "schema_version": SCHEMA,
                "at_utc": utc_now(),
                "event": "pair_closed",
                "case_key": case_key,
                "result": closed,
                "safety": SAFETY,
            })
            return
        token = str(payload.get("token_id") or "")
        quote_row = by_token.get(token)
        if quote_row is not None:
            payload["latest_bid"] = quote_row.get("best_bid")
            payload["latest_ask"] = quote_row.get("best_ask")
            payload["latest_bid_depth_usd"] = float(quote_row.get("bid_depth_usd") or 0.0)
            payload["latest_ask_depth_usd"] = float(quote_row.get("ask_depth_usd") or 0.0)
            captured = parse_time(quote_row.get("captured_at_utc"))
            payload["quote_age_seconds"] = (
                max(0.0, (datetime.now(timezone.utc) - captured).total_seconds())
                if captured is not None
                else 1e9
            )
            bid = quote_row.get("best_bid")
            if (
                payload.get("tp_price") is None
                and bid is not None
                and float(bid) >= float(payload["entry_price"]) * 1.25
            ):
                position = position_from_state(payload)
                proceeds = position.shares * float(bid)
                if float(quote_row.get("bid_depth_usd") or 0.0) >= proceeds:
                    payload["tp_price"] = float(bid)
                    payload["tp_at_utc"] = quote_row.get("captured_at_utc")
                    append_event(journal, {
                        "schema_version": SCHEMA, "at_utc": utc_now(),
                        "event": "tp25_depth_proven", "case_key": case_key,
                        "price": float(bid), "safety": SAFETY,
                    })
        if token not in settlements:
            return
        position = position_from_state(payload)
        pnl = exit_policy_pnl(
            position,
            final_value_per_share=settlements[token],
            tp_price=payload.get("tp_price"),
            fee_rate=fee_rate,
        )
        closed = {
            **payload,
            "closed_at_utc": utc_now(),
            "final_value_per_share": settlements[token],
            "pnl": {key: round(value, 6) for key, value in pnl.items()},
            "comparison_results": settle_comparison_tracks(
                payload,
                settlements,
                fee_rate=fee_rate,
            ),
            "official_result_confirmed": True,
            "local_day_finished": True,
        }
        closed_key = f"{case_key}|{payload['market_date']}"
        state["closed"][closed_key] = closed
        del state[collection_name][case_key]
        append_event(journal, {
            "schema_version": SCHEMA, "at_utc": utc_now(), "event": "closed",
            "case_key": case_key, "result": closed, "safety": SAFETY,
        })


def run(args: argparse.Namespace) -> dict[str, Any]:
    state = load_state(args.state)
    books = list(getattr(args, "books", None) or [])
    utc_date = datetime.now(timezone.utc).date().isoformat()
    books.extend(
        directory / f"books_{utc_date}.jsonl"
        for directory in (getattr(args, "book_dir", None) or [])
    )
    books = [book.resolve() for book in books]
    all_rows: list[dict[str, Any]] = []
    if args.initialize_at_eof and not state.get("initialized_at_eof"):
        for book in books:
            state["cursors"][str(book)] = book.stat().st_size if book.exists() else 0
        state["initialized_at_eof"] = utc_now()
        state["updated_at_utc"] = utc_now()
        atomic_json(args.state, state)
        return build_report(state, args.report)
    for book in books:
        rows, offset = read_incremental(
            book,
            int(state["cursors"].get(str(book), 0)),
            max_bytes=getattr(args, "max_incremental_bytes", None),
        )
        state["cursors"][str(book)] = offset
        all_rows.extend(rows)
    census_signals = getattr(args, "census_signals", None)
    census_manifest = getattr(args, "census_manifest", None)
    if census_signals is not None or census_manifest is not None:
        if census_signals is None or census_manifest is None:
            raise ValueError(
                "census_signals and census_manifest must be configured together"
            )
        append_prefilter_census(
            census_signals,
            census_manifest,
            all_rows,
            source_books=books,
        )
    migrations = sum(
        migrate_probability_semantics(payload)
        for collection in ("active", "awaiting_settlement")
        for payload in (state.get(collection) or {}).values()
        if isinstance(payload, dict)
    )
    if migrations:
        state.setdefault("execution", {})[
            "legacy_probability_semantics_migrated"
        ] = int(
            state.setdefault("execution", {}).get(
                "legacy_probability_semantics_migrated", 0
            )
        ) + migrations
    update_active_positions(
        state,
        all_rows,
        journal=args.journal,
        fee_rate=args.fee_rate,
        settlement_cache=args.settlement_cache,
    )
    for case_key, rows in eligible_rows(all_rows).items():
        case_id = "|".join(case_key)
        max_confirmation = update_max_evidence(state, case_id, rows)
        candidates = ladder_candidates(
            rows,
            max_confirmation=max_confirmation,
        )
        comparison_snapshot = comparison_ladder_snapshot(candidates)
        decision_key = "|".join(case_key) + "|" + str(max((r.get("captured_at_utc", "") for r in rows), default=""))
        if decision_key in state["seen_decisions"]:
            continue
        state["seen_decisions"].append(decision_key)
        execution = state.setdefault("execution", {})
        execution["decision_snapshots"] = int(execution.get("decision_snapshots", 0)) + 1
        decision = select_candidate(
            candidates,
            budget_usd=args.stake_usd,
            max_age_seconds=args.max_age_seconds,
            fee_rate=args.fee_rate,
            min_entry_ask=getattr(args, "min_entry_ask", 0.005),
            max_entry_ask=getattr(args, "max_entry_ask", 0.85),
        )
        city_key = case_key[0]
        if not decision.accepted or decision.candidate is None:
            execution["rejected_snapshots"] = int(execution.get("rejected_snapshots", 0)) + 1
            state.setdefault("rejected_cases", {})[case_id] = decision.reason
            append_event(args.journal, {
                "schema_version": SCHEMA, "at_utc": utc_now(), "event": "rejected",
                "case_key": case_id, "reason": decision.reason, "safety": SAFETY,
            })
            continue
        execution["executable_selections"] = int(
            execution.get("executable_selections", 0)
        ) + 1
        candidate = decision.candidate
        active_payload = state["active"].get(city_key)
        if active_payload is not None:
            active_market_date = str(
                active_payload.get("market_date") or ""
            )
            candidate_market_date = str(candidate.market_date or "")
            if candidate_market_date > active_market_date:
                awaiting_key = f"{city_key}|{active_market_date}"
                if awaiting_key in state["awaiting_settlement"]:
                    awaiting_key = (
                        f"{awaiting_key}|"
                        f"{active_payload.get('token_id') or utc_now()}"
                    )
                state["awaiting_settlement"][awaiting_key] = (
                    state["active"].pop(city_key)
                )
                append_event(args.journal, {
                    "schema_version": SCHEMA,
                    "at_utc": utc_now(),
                    "event": "rolled_to_awaiting_settlement",
                    "case_key": city_key,
                    "old_market_date": active_market_date,
                    "new_market_date": candidate_market_date,
                    "position": state["awaiting_settlement"][awaiting_key],
                    "safety": SAFETY,
                })
                active_payload = None
            elif candidate_market_date < active_market_date:
                append_event(args.journal, {
                    "schema_version": SCHEMA,
                    "at_utc": utc_now(),
                    "event": "stale_market_date_ignored",
                    "case_key": case_id,
                    "active_market_date": active_market_date,
                    "candidate_market_date": candidate_market_date,
                    "safety": SAFETY,
                })
                continue
        pair = best_transition_pair(
            candidates,
            budget_usd=args.stake_usd,
            fee_rate=args.fee_rate,
            max_age_seconds=args.max_age_seconds,
            min_entry_ask=getattr(args, "min_entry_ask", 0.005),
            max_entry_ask=getattr(args, "max_entry_ask", 0.85),
        )
        if active_payload is None and pair is not None:
            single_edge = candidate.market_edge
            single_expected_pnl = (
                (single_edge / candidate.quote.ask) * args.stake_usd
                if single_edge is not None and candidate.quote.ask
                else 0.0
            )
            if pair.expected_pnl_usd > single_expected_pnl:
                payload = pair_payload(
                    pair,
                    source_rows=rows,
                    comparison_ladder_snapshot=comparison_snapshot,
                    fee_rate=args.fee_rate,
                    max_age_seconds=args.max_age_seconds,
                )
                payload["entry_fee_usd"] = (
                    taker_fee(
                        pair.contracts,
                        pair.current_no.quote.ask or 0.0,
                        args.fee_rate,
                    )
                    + taker_fee(
                        pair.contracts,
                        pair.next_yes.quote.ask or 0.0,
                        args.fee_rate,
                    )
                )
                state["active"][city_key] = payload
                append_event(args.journal, {
                    "schema_version": SCHEMA,
                    "at_utc": utc_now(),
                    "event": "pair_opened",
                    "case_key": case_id,
                    "position": payload,
                    "safety": SAFETY,
                })
                continue
        if active_payload is not None:
            if active_payload.get("position_type") == "transition_pair":
                continue
            active = position_from_state(active_payload)
            replacement = evaluate_replacement(
                active, candidate, budget_usd=args.stake_usd,
                fee_rate=args.fee_rate, max_age_seconds=args.max_age_seconds,
            )
            append_event(args.journal, {
                "schema_version": SCHEMA,
                "at_utc": utc_now(),
                "event": "replacement_considered",
                "case_key": case_id,
                "accepted": replacement.accepted,
                "reason": replacement.reason,
                "max_confirmation": candidate.max_confirmation,
                "candidate": candidate_payload(candidate),
                "switch_cost_usd": replacement.switch_cost_usd,
                "safety": SAFETY,
            })
            if not replacement.accepted:
                continue
            realized_pnl = (
                replacement.exit_value_usd
                - float(active_payload["stake_usd"])
                - float(active_payload.get("entry_fee_usd") or 0.0)
                - taker_fee(
                    active.shares,
                    float(active.candidate.quote.bid or 0.0),
                    args.fee_rate,
                )
            )
            replacement_key = (
                f"{city_key}|{active_payload['market_date']}|replacement|"
                f"{active_payload.get('token_id', '')}|{utc_now()}"
            )
            replaced_result = {
                **active_payload,
                "closed_at_utc": utc_now(),
                "close_reason": "replacement",
                "exit_value_usd": replacement.exit_value_usd,
                "pnl": {
                    "fast_tp25": round(realized_pnl, 6),
                    "partial_25_75": round(realized_pnl, 6),
                    "hold": round(realized_pnl, 6),
                },
            }
            state["closed"][replacement_key] = replaced_result
            append_event(args.journal, {
                "schema_version": SCHEMA, "at_utc": utc_now(), "event": "replaced",
                "case_key": case_id, "reason": replacement.reason,
                "switch_cost_usd": replacement.switch_cost_usd,
                "result": replaced_result, "safety": SAFETY,
            })
        entry_price = float(candidate.quote.ask)
        assert candidate.quote.ask is not None
        entry_fee = taker_fee(
            args.stake_usd / candidate.quote.ask,
            candidate.quote.ask,
            args.fee_rate,
        )
        passport = entry_passport_from_row(
            candidate,
            row_for_candidate(rows, candidate),
            comparison_ladder_snapshot=comparison_snapshot,
        )
        market_identity = (
            (passport or {}).get("market_identity") or {}
        )
        state["active"][city_key] = {
            **candidate_payload(candidate),
            **immutable_entry_quote_evidence(
                candidate,
                captured_at_utc=(
                    (passport or {}).get("book_snapshot") or {}
                ).get("captured_at_utc"),
            ),
            **market_identity,
            "entry_passport": passport,
            "entry_passport_status": entry_passport_status(passport),
            "comparison_tracks": comparison_tracks_from_snapshot(
                comparison_snapshot,
                stake_usd=args.stake_usd,
                fee_rate=args.fee_rate,
                max_age_seconds=args.max_age_seconds,
            ),
            "stake_usd": args.stake_usd,
            "entry_price": entry_price,
            "entry_fee_usd": entry_fee,
            "opened_at_utc": utc_now(),
            "tp_price": None,
        }
        append_event(args.journal, {
            "schema_version": SCHEMA, "at_utc": utc_now(), "event": "opened",
            "case_key": case_id, "position": state["active"][city_key],
            "safety": SAFETY,
        })
    state["seen_decisions"] = state["seen_decisions"][-10000:]
    state["updated_at_utc"] = utc_now()
    atomic_json(args.state, state)
    return build_report(state, args.report)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    result.add_argument("--books", type=Path, action="append")
    result.add_argument("--book-dir", type=Path, action="append")
    result.add_argument("--state", type=Path, required=True)
    result.add_argument("--journal", type=Path, required=True)
    result.add_argument("--report", type=Path, required=True)
    result.add_argument("--settlement-cache", type=Path)
    result.add_argument("--initialize-at-eof", action="store_true")
    result.add_argument("--stake-usd", type=float, default=1.0)
    result.add_argument("--fee-rate", type=float, default=0.01)
    result.add_argument("--max-age-seconds", type=float, default=300.0)
    result.add_argument("--min-entry-ask", type=float, default=0.005)
    result.add_argument("--max-entry-ask", type=float, default=0.85)
    result.add_argument(
        "--max-incremental-bytes",
        type=int,
        default=None,
        help="bound each source read while preserving complete capture groups",
    )
    result.add_argument("--census-signals", type=Path)
    result.add_argument("--census-manifest", type=Path)
    return result


if __name__ == "__main__":
    payload = run(parser().parse_args())
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
