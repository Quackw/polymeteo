#!/usr/bin/env python3
"""Read-only integrity audit for the prospective degree-transition cohort."""

from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


ROLES = {
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
}
POLICIES = {"fast_tp25", "partial_25_75", "hold"}
WEATHER_PASSPORT_CORE_FIELDS = (
    "source",
    "source_snapshot_utc",
    "weather_snapshot_utc",
    "current_temp_c",
    "observed_max_c",
    "dewpoint_c",
    "observation_age_minutes",
    "market_temperature_unit",
    "fresh",
    "date_aligned",
)
WEATHER_PASSPORT_DIAGNOSTIC_FIELDS = (
    "local_time",
    "observation_utc",
    "observation_local_time",
    "capture_local_time",
    "station_timezone",
    "source_status",
    "observation_time_status",
    "capture_schema_version",
    "capture_generation_id",
    "evidence_builder_sha256",
    "observed_max_time_local",
    "observed_max_observation_id",
    "day_state",
    "remaining_gain_c",
    "temperature_phase",
    "time_of_day_phase",
)
POST_REPAIR_WEATHER_IDENTITY_FIELDS = (
    "capture_generation_id",
    "evidence_builder_sha256",
    "capture_schema_version",
    "capture_local_time",
    "local_time",
    "station_timezone",
    "source_status",
    "observation_time_status",
)
COMPARISON_EXECUTABLE_ENTRY_FIELDS = (
    "entry_price",
    "entry_fee_usd",
    "entry_ask_depth_usd",
    "entry_bid_depth_usd",
    "entry_quote_age_seconds",
    "entry_quote_captured_at_utc",
    "token_id",
    "side",
    "bucket",
    "unit",
)
MODEL_PASSPORT_CORE_FIELDS = (
    "exact_bucket_probability",
    "aifs",
    "ifs",
    "herbie",
)
BOOK_PASSPORT_CORE_FIELDS = (
    "best_ask",
    "ask_depth_usd",
    "asks_top",
    "bid_depth_usd",
    "bids_top",
    "book_hash",
    "book_timestamp",
    "captured_at_utc",
)
KNOWN_REPORTING_ONLY_ADAPTER_VERSION_SETS = {
    frozenset(
        {
            # 9943617b: comparison entry-unavailable reporting.
            "59274f61d9df992be9e1be9ffc96020ad6c938808d446290b7caeb69747e42f2",
            # 4685b448: correct "without largest winner" aggregation.
            "7b38847e198c325b091d7c8c9f3b9b58a02a6890cecaa2e1272ac4da026b46af",
        }
    )
}


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        dir=path.parent,
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def position_passports(position: dict[str, Any]) -> list[dict[str, Any]]:
    if position.get("position_type") == "transition_pair":
        return [
            leg.get("entry_passport")
            for leg in (position.get("legs") or {}).values()
            if isinstance(leg, dict)
            and isinstance(leg.get("entry_passport"), dict)
        ]
    passport = position.get("entry_passport")
    return [passport] if isinstance(passport, dict) else []


def frozen_evidence_rows(
    rows: list[dict[str, Any]],
    report: dict[str, Any],
) -> list[dict[str, Any]]:
    frozen = report.get("frozen_evidence_cohort") or {}
    if frozen.get("version_locked") is not True:
        return []
    started_at = str(frozen.get("started_at_utc") or "")
    adapter_hash = str(frozen.get("adapter_code_sha256") or "")
    contract_hash = str(frozen.get("contract_code_sha256") or "")
    if not started_at or not adapter_hash or not contract_hash:
        return []

    selected: list[dict[str, Any]] = []
    for row in rows:
        position = row["position"]
        if str(position.get("opened_at_utc") or "") < started_at:
            continue
        passports = position_passports(position)
        if not passports:
            continue
        if all(
            str(passport.get("adapter_code_sha256") or "")
            == adapter_hash
            and str(passport.get("contract_code_sha256") or "")
            == contract_hash
            for passport in passports
        ):
            selected.append(row)
    return selected


def hko_source_contract_audit(
    rows: list[dict[str, Any]],
    report: dict[str, Any],
) -> dict[str, Any]:
    """Partition damaged pre-repair HKO passports from proof accounting.

    Positions stay in state and journals.  This audit only controls which
    officially closed rows may support the 20-case evidence claim.
    """

    frozen = report.get("frozen_evidence_cohort") or {}
    applicable = bool(
        frozen.get("version_locked") is True
        and frozen.get("started_at_utc")
        and frozen.get("adapter_code_sha256")
        and frozen.get("contract_code_sha256")
    )
    if not applicable:
        return {
            "scope": "frozen_evidence_cohort",
            "applicable": False,
            "reason": "frozen_evidence_identity_unavailable",
            "invalid_hko_positions": [],
            "history_rewritten": False,
        }

    def is_hko(row: dict[str, Any]) -> bool:
        position = row["position"]
        if str(row["key"]).upper().startswith("HKO"):
            return True
        if "hong kong" in str(position.get("city") or "").lower():
            return True
        return any(
            str((passport.get("market_identity") or {}).get("station") or "").upper()
            == "HKO"
            for passport in position_passports(position)
        )

    def passport_is_valid(passport: dict[str, Any]) -> bool:
        weather = passport.get("weather_snapshot") or {}
        source = str(weather.get("source") or "").lower()
        hko_max = weather.get("hko_final_daily_max_c")
        if hko_max is None:
            hko_max = weather.get("hko_running_daily_max_c")
        return bool(
            isinstance(weather, dict)
            and weather.get("market_station") == "HKO"
            and weather.get("settlement_station") == "HKO"
            and weather.get("physical_pass_station") == "HKO"
            and weather.get("aviation_context_station") == "VHHH"
            and weather.get("bucket_rule") == "one_decimal_floor"
            and weather.get("observation_source_station") == "HKO"
            and weather.get("source_station") == "HKO"
            and "hong kong observatory" in source
            and hko_max is not None
            and (weather.get("aviation_context") or {}).get(
                "decision_influence"
            )
            is False
        )

    selected = frozen_evidence_rows(rows, report)
    official = [
        row
        for row in selected
        if row["lifecycle"] == "closed"
        and row["position"].get("official_result_confirmed") is True
        and row["position"].get("local_day_finished") is True
    ]
    invalid = [
        row
        for row in selected
        if is_hko(row)
        and (
            not position_passports(row["position"])
            or not all(
                passport_is_valid(passport)
                for passport in position_passports(row["position"])
            )
        )
    ]
    invalid_keys = {row["key"] for row in invalid}
    eligible_official = [row for row in official if row["key"] not in invalid_keys]
    official_invalid = [row for row in official if row["key"] in invalid_keys]
    independent_keys = {
        (
            str(row["position"].get("city") or ""),
            str(row["position"].get("market_date") or ""),
        )
        for row in eligible_official
        if row["position"].get("city") and row["position"].get("market_date")
    }
    independent_days = {market_date for _, market_date in independent_keys}

    def values(policy: str) -> list[float]:
        result = []
        for row in eligible_official:
            value = (row["position"].get("pnl") or {}).get(policy)
            if isinstance(value, (int, float)):
                result.append(float(value))
        return result

    def without_largest_winner(items: list[float]) -> float:
        ordered = sorted(items, reverse=True)
        if ordered and ordered[0] > 0:
            ordered = ordered[1:]
        return round(sum(ordered), 6)

    policies = sorted(POLICIES)
    return {
        "scope": "frozen_evidence_cohort",
        "applicable": True,
        "contract": "HKO official temperature and settlement; VHHH context only",
        "hko_positions_checked": sum(is_hko(row) for row in selected),
        "invalid_hko_positions": sorted(invalid_keys),
        "invalid_hko_positions_by_lifecycle": {
            lifecycle: sorted(
                row["key"] for row in invalid if row["lifecycle"] == lifecycle
            )
            for lifecycle in ("active", "awaiting_settlement", "closed")
        },
        "invalid_officially_closed_hko_positions": sorted(
            row["key"] for row in official_invalid
        ),
        "raw_officially_settled_closed": len(official),
        "eligible_officially_settled_closed": len(eligible_official),
        "eligible_independent_closed": len(independent_keys),
        "eligible_independent_days": len(independent_days),
        "eligible_pnl_after_costs": {
            policy: round(sum(values(policy)), 6) for policy in policies
        },
        "eligible_pnl_without_largest_winner": {
            policy: without_largest_winner(values(policy)) for policy in policies
        },
        "history_rewritten": False,
    }


def post_repair_evidence_gate(
    rows: list[dict[str, Any]],
    report: dict[str, Any],
    *,
    invalid_hko_keys: set[str] | None = None,
) -> dict[str, Any]:
    """Count fully repaired passports without changing entry eligibility.

    The frozen mechanics cohort may contain positions opened before atomic
    weather/book capture was deployed.  Those rows remain valid historical
    observations and may still support mechanics-level PnL, but they cannot
    prove the end-to-end repaired passport requested for the final 20-case
    acceptance gate.
    """

    selected = frozen_evidence_rows(rows, report)
    invalid_hko_keys = invalid_hko_keys or set()
    ineligible: dict[str, list[str]] = {}
    eligible: list[dict[str, Any]] = []

    def missing_values(
        snapshot: dict[str, Any],
        fields: tuple[str, ...],
    ) -> list[str]:
        return [
            field
            for field in fields
            if snapshot.get(field) is None or snapshot.get(field) == ""
        ]

    def passport_reasons(passport: dict[str, Any]) -> list[str]:
        weather = passport.get("weather_snapshot") or {}
        model = passport.get("model_snapshot") or {}
        book = passport.get("book_snapshot") or {}
        reasons = [
            f"weather:{field}"
            for field in missing_values(
                weather,
                WEATHER_PASSPORT_CORE_FIELDS
                + POST_REPAIR_WEATHER_IDENTITY_FIELDS,
            )
        ]
        reasons.extend(
            f"model:{field}"
            for field in missing_values(model, MODEL_PASSPORT_CORE_FIELDS)
        )
        reasons.extend(
            f"book:{field}"
            for field in missing_values(book, BOOK_PASSPORT_CORE_FIELDS)
        )
        builder = str(weather.get("evidence_builder_sha256") or "")
        if builder and len(builder) != 64:
            reasons.append("weather:evidence_builder_sha256_invalid")
        if "best_bid" not in book:
            reasons.append("book:best_bid")
        elif book.get("best_bid") is None and (
            book.get("bid_depth_usd") != 0 or book.get("bids_top") != []
        ):
            reasons.append("book:best_bid_inconsistent_empty_side")
        if weather.get("fresh") is not True:
            reasons.append("weather:fresh=true")
        if weather.get("date_aligned") is not True:
            reasons.append("weather:date_aligned=true")
        return sorted(set(reasons))

    def comparison_reasons(position: dict[str, Any]) -> list[str]:
        reasons: list[str] = []
        passports = position_passports(position)
        frozen_snapshots = [
            passport.get("comparison_ladder_snapshot") or {}
            for passport in passports
        ]
        tracks = position.get("comparison_tracks") or {}
        if not isinstance(tracks, dict):
            return ["comparison_tracks:not_object"]
        actual_roles = set(tracks)
        for role in sorted(ROLES - actual_roles):
            reasons.append(f"comparison_track:{role}:missing")
        for role in sorted(actual_roles - ROLES):
            reasons.append(f"comparison_track:{role}:unexpected")

        track_capture_times: set[str] = set()
        for role in sorted(ROLES & actual_roles):
            track = tracks.get(role) or {}
            if not isinstance(track, dict):
                reasons.append(f"comparison_track:{role}:not_object")
                continue
            if track.get("comparison_role") != role:
                reasons.append(f"comparison_track:{role}:role_mismatch")
            execution = str(track.get("entry_execution_status") or "")
            if execution == "executable":
                for field in COMPARISON_EXECUTABLE_ENTRY_FIELDS:
                    if track.get(field) is None or track.get(field) == "":
                        reasons.append(
                            f"comparison_track:{role}:{field}"
                        )
            elif execution == "unavailable":
                if not track.get("entry_rejection"):
                    reasons.append(
                        f"comparison_track:{role}:entry_rejection"
                    )
            else:
                reasons.append(
                    f"comparison_track:{role}:entry_execution_status"
                )
            captured = str(track.get("entry_quote_captured_at_utc") or "")
            if captured:
                track_capture_times.add(captured)

        if len(track_capture_times) > 1:
            reasons.append("comparison_tracks:mixed_capture_times")

        for index, snapshot in enumerate(frozen_snapshots):
            suffix = f":{index}" if len(frozen_snapshots) > 1 else ""
            if not isinstance(snapshot, dict):
                reasons.append(f"comparison_snapshot{suffix}:not_object")
                continue
            if snapshot.get("schema_version") != (
                "degree_transition_comparison_ladder_v1"
            ):
                reasons.append(f"comparison_snapshot{suffix}:schema_version")
            snapshot_times: set[str] = set()
            for role in sorted(ROLES):
                item = snapshot.get(role)
                if not isinstance(item, dict):
                    reasons.append(
                        f"comparison_snapshot{suffix}:{role}:missing"
                    )
                    continue
                availability = str(item.get("availability_status") or "")
                if availability not in {"captured", "unavailable"}:
                    reasons.append(
                        f"comparison_snapshot{suffix}:{role}:availability_status"
                    )
                captured = str(item.get("captured_at_utc") or "")
                if captured:
                    snapshot_times.add(captured)
            if len(snapshot_times) > 1:
                reasons.append(
                    f"comparison_snapshot{suffix}:mixed_capture_times"
                )
            book_time = str(
                (passports[index].get("book_snapshot") or {}).get(
                    "captured_at_utc"
                )
                or ""
            )
            if snapshot_times and book_time not in snapshot_times:
                reasons.append(
                    f"comparison_snapshot{suffix}:selected_book_time_mismatch"
                )
            if track_capture_times and snapshot_times != track_capture_times:
                reasons.append(
                    f"comparison_snapshot{suffix}:track_time_mismatch"
                )
        return sorted(set(reasons))

    for row in selected:
        reasons: list[str] = []
        passports = position_passports(row["position"])
        if not passports:
            reasons.append("entry_passport:missing")
        for index, passport in enumerate(passports):
            suffix = f":{index}" if len(passports) > 1 else ""
            reasons.extend(
                f"passport{suffix}:{reason}"
                for reason in passport_reasons(passport)
            )
        reasons.extend(comparison_reasons(row["position"]))
        if row["key"] in invalid_hko_keys:
            reasons.append("hko_source_contract:invalid")
        if reasons:
            ineligible[row["key"]] = sorted(set(reasons))
        else:
            eligible.append(row)

    official = [
        row
        for row in eligible
        if row["lifecycle"] == "closed"
        and row["position"].get("official_result_confirmed") is True
        and row["position"].get("local_day_finished") is True
    ]
    independent_keys = {
        (
            str(row["position"].get("city") or ""),
            str(row["position"].get("market_date") or ""),
        )
        for row in official
        if row["position"].get("city")
        and row["position"].get("market_date")
    }
    independent_days = {market_date for _, market_date in independent_keys}

    def policy_values(policy: str) -> list[float]:
        values: list[float] = []
        for row in official:
            value = (row["position"].get("pnl") or {}).get(policy)
            if isinstance(value, (int, float)):
                values.append(float(value))
        return values

    def without_largest_winner(values: list[float]) -> float:
        ordered = sorted(values, reverse=True)
        if ordered and ordered[0] > 0:
            ordered = ordered[1:]
        return round(sum(ordered), 6)

    required_closed = 20
    required_days = 3
    return {
        "scope": "frozen_evidence_cohort",
        "contract": "post_atomic_complete_passport_and_valid_source_contract",
        "reporting_only": True,
        "entry_eligibility_changed": False,
        "observations_removed": False,
        "positions_considered": len(selected),
        "eligible_positions": len(eligible),
        "ineligible_positions": ineligible,
        "independent_closed": len(independent_keys),
        "independent_days": len(independent_days),
        "required_independent_closed": required_closed,
        "required_independent_days": required_days,
        "met": (
            len(independent_keys) >= required_closed
            and len(independent_days) >= required_days
        ),
        "pnl_after_costs": {
            policy: round(sum(policy_values(policy)), 6)
            for policy in sorted(POLICIES)
        },
        "pnl_without_largest_winner": {
            policy: without_largest_winner(policy_values(policy))
            for policy in sorted(POLICIES)
        },
    }


def frozen_entry_quote_age_audit(
    rows: list[dict[str, Any]],
    report: dict[str, Any],
    *,
    max_age_seconds: float,
) -> dict[str, Any]:
    ages: list[float] = []
    selected_ages: list[float] = []
    comparison_ages: list[float] = []
    missing: list[str] = []
    timestamps_checked: list[str] = []
    selected_timestamps_checked: list[str] = []
    comparison_timestamps_checked: list[str] = []
    missing_timestamps: list[str] = []
    invalid_timestamps: list[str] = []
    stale: dict[str, list[dict[str, Any]]] = {}
    unavailable_comparisons: dict[str, list[dict[str, Any]]] = {}

    def parse_timestamp(value: Any) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None

    def derived_entry_age(
        *,
        opened_at: Any,
        captured_at: Any,
    ) -> float | None:
        opened = parse_timestamp(opened_at)
        captured = parse_timestamp(captured_at)
        if opened is None or captured is None:
            return None
        try:
            return max(0.0, (opened - captured).total_seconds())
        except TypeError:
            return None

    def selected_entry_age(
        position: dict[str, Any],
        entry: dict[str, Any],
    ) -> float | None:
        explicit = entry.get("entry_quote_age_seconds")
        if explicit is not None:
            return explicit
        passport = entry.get("entry_passport") or {}
        book = passport.get("book_snapshot") or {}
        return derived_entry_age(
            opened_at=position.get("opened_at_utc"),
            captured_at=(
                entry.get("entry_quote_captured_at_utc")
                or book.get("captured_at_utc")
            ),
        )

    def comparison_entry_age(
        position: dict[str, Any],
        role: str,
        track: dict[str, Any],
    ) -> float | None:
        explicit = track.get("entry_quote_age_seconds")
        if explicit is not None:
            return explicit
        passports = position_passports(position)
        for passport in passports:
            ladder = passport.get("comparison_ladder_snapshot") or {}
            frozen = ladder.get(role)
            if not isinstance(frozen, dict):
                continue
            frozen_age = frozen.get("quote_age_seconds")
            if frozen_age is not None:
                return frozen_age
            derived = derived_entry_age(
                opened_at=position.get("opened_at_utc"),
                captured_at=frozen.get("captured_at_utc"),
            )
            if derived is not None:
                return derived
        return None

    def selected_entry_timestamp(entry: dict[str, Any]) -> Any:
        passport = entry.get("entry_passport") or {}
        book = passport.get("book_snapshot") or {}
        return (
            entry.get("entry_quote_captured_at_utc")
            or book.get("captured_at_utc")
        )

    def comparison_entry_timestamp(
        position: dict[str, Any],
        role: str,
        track: dict[str, Any],
    ) -> Any:
        direct = track.get("entry_quote_captured_at_utc")
        if direct:
            return direct
        for passport in position_passports(position):
            ladder = passport.get("comparison_ladder_snapshot") or {}
            frozen = ladder.get(role)
            if isinstance(frozen, dict) and frozen.get("captured_at_utc"):
                return frozen["captured_at_utc"]
        return None

    def record_timestamp(
        *,
        key: str,
        role: str,
        value: Any,
        kind: str,
    ) -> None:
        identity = f"{key}:{role}"
        if value is None or str(value).strip() == "":
            missing_timestamps.append(identity)
            return
        parsed = parse_timestamp(value)
        if parsed is None or parsed.utcoffset() is None:
            invalid_timestamps.append(identity)
            return
        timestamps_checked.append(identity)
        if kind == "selected":
            selected_timestamps_checked.append(identity)
        else:
            comparison_timestamps_checked.append(identity)

    def record_age(
        *,
        key: str,
        role: str,
        value: Any,
        kind: str,
    ) -> None:
        if value is None:
            missing.append(f"{key}:{role}")
            return
        try:
            age_seconds = float(value)
        except (TypeError, ValueError):
            missing.append(f"{key}:{role}")
            return
        if not math.isfinite(age_seconds) or age_seconds < 0:
            missing.append(f"{key}:{role}")
            return
        ages.append(age_seconds)
        if kind == "selected":
            selected_ages.append(age_seconds)
        else:
            comparison_ages.append(age_seconds)
        if age_seconds > max_age_seconds:
            stale.setdefault(key, []).append(
                {
                    "role": str(role),
                    "quote_age_seconds": age_seconds,
                    "quote_kind": kind,
                }
            )

    for row in frozen_evidence_rows(rows, report):
        key = row["key"]
        position = row["position"]
        if position.get("position_type") == "transition_pair":
            selected_entries = [
                (str(role), leg)
                for role, leg in (position.get("legs") or {}).items()
                if isinstance(leg, dict)
            ]
        else:
            selected_entries = [("selected_position", position)]
        for role, entry in selected_entries:
            record_timestamp(
                key=key,
                role=role,
                value=selected_entry_timestamp(entry),
                kind="selected",
            )
            record_age(
                key=key,
                role=role,
                value=selected_entry_age(position, entry),
                kind="selected",
            )

        tracks = position.get("comparison_tracks")
        if not isinstance(tracks, dict):
            continue
        for role in sorted(ROLES):
            track = tracks.get(role)
            if not isinstance(track, dict):
                continue
            status = str(track.get("entry_execution_status") or "")
            if (
                track.get("availability_status") == "captured"
                or track.get("token_id")
            ):
                record_timestamp(
                    key=key,
                    role=role,
                    value=comparison_entry_timestamp(
                        position, role, track
                    ),
                    kind="comparison",
                )
            if status != "executable":
                unavailable_comparisons.setdefault(key, []).append(
                    {
                        "role": role,
                        "entry_execution_status": status or "unavailable",
                        "entry_rejection": track.get("entry_rejection"),
                        "quote_age_seconds": track.get(
                            "quote_age_seconds"
                        ),
                    }
                )
                continue
            record_age(
                key=key,
                role=role,
                value=comparison_entry_age(position, role, track),
                kind="comparison",
            )

    return {
        "max_allowed_seconds": max_age_seconds,
        "captured_quotes_checked": len(ages),
        "selected_quotes_checked": len(selected_ages),
        "executable_comparison_quotes_checked": len(comparison_ages),
        "minimum_seconds": min(ages) if ages else None,
        "maximum_seconds": max(ages) if ages else None,
        "missing": sorted(set(missing)),
        "timestamps_checked": len(timestamps_checked),
        "selected_timestamps_checked": len(
            selected_timestamps_checked
        ),
        "comparison_timestamps_checked": len(
            comparison_timestamps_checked
        ),
        "missing_timestamps": sorted(set(missing_timestamps)),
        "invalid_timestamps": sorted(set(invalid_timestamps)),
        "stale": stale,
        "unavailable_comparisons": unavailable_comparisons,
    }


def frozen_open_exit_evidence(
    rows: list[dict[str, Any]],
    report: dict[str, Any],
) -> dict[str, Any]:
    """Summarize live TP25 evidence without presenting it as realized PnL."""

    selected_rows = frozen_evidence_rows(rows, report)
    role_summary = {
        role: {
            "positions_considered": 0,
            "executable_entries": 0,
            "unavailable_entries": 0,
            "tp25_depth_proven": 0,
        }
        for role in sorted(ROLES)
    }
    selected_hits: list[dict[str, Any]] = []
    comparison_hits: list[dict[str, Any]] = []

    for row in selected_rows:
        position = row["position"]
        case = {
            "case_key": row["key"],
            "city": position.get("city"),
            "market_date": position.get("market_date"),
        }
        if (
            position.get("tp_price") is not None
            or position.get("tp_value_usd") is not None
        ):
            selected_hits.append(
                {
                    **case,
                    "tp_at_utc": position.get("tp_at_utc"),
                }
            )

        tracks = position.get("comparison_tracks") or {}
        for role in sorted(ROLES):
            summary = role_summary[role]
            summary["positions_considered"] += 1
            track = tracks.get(role)
            if not isinstance(track, dict):
                summary["unavailable_entries"] += 1
                continue
            if track.get("entry_execution_status") == "executable":
                summary["executable_entries"] += 1
            else:
                summary["unavailable_entries"] += 1
            if track.get("tp_price") is not None:
                summary["tp25_depth_proven"] += 1
                comparison_hits.append(
                    {
                        **case,
                        "comparison_role": role,
                        "tp_at_utc": track.get("tp_at_utc"),
                    }
                )

    return {
        "scope": "frozen_evidence_cohort",
        "status": "interim_open_evidence_not_realized_pnl",
        "positions_considered": len(selected_rows),
        "selected_position": {
            "tp25_depth_proven": len(selected_hits),
        },
        "comparison_roles": role_summary,
        "selected_position_hits": selected_hits,
        "comparison_role_hits": comparison_hits,
    }


def frozen_passport_coverage(
    rows: list[dict[str, Any]],
    report: dict[str, Any],
) -> dict[str, Any]:
    """Expose evidence coverage separately from entry eligibility."""

    selected_rows = frozen_evidence_rows(rows, report)
    missing_weather: dict[str, list[str]] = {}
    missing_model: dict[str, list[str]] = {}
    missing_book: dict[str, list[str]] = {}
    diagnostic_present = Counter()
    evidence_epochs = Counter()
    capture_generations = Counter()
    evidence_builders = Counter()
    passports_checked = 0

    def missing_fields(
        snapshot: dict[str, Any],
        fields: tuple[str, ...],
    ) -> list[str]:
        return [
            field
            for field in fields
            if snapshot.get(field) is None or snapshot.get(field) == ""
        ]

    def missing_book_fields(snapshot: dict[str, Any]) -> list[str]:
        """Validate captured evidence without inventing an opposite bid.

        A selected YES entry requires an ask.  The bid side can legitimately
        be empty; ``best_bid=None`` with zero depth and an empty ladder is
        complete evidence of that market state, not a missing field.
        """

        missing = missing_fields(snapshot, BOOK_PASSPORT_CORE_FIELDS)
        if "best_bid" not in snapshot:
            missing.append("best_bid")
        elif snapshot.get("best_bid") is None:
            if snapshot.get("bid_depth_usd") != 0:
                missing.append("best_bid")
            if snapshot.get("bids_top") != []:
                missing.append("best_bid")
        return sorted(set(missing))

    for row in selected_rows:
        passports = position_passports(row["position"])
        for index, passport in enumerate(passports):
            passports_checked += 1
            suffix = f":{index}" if len(passports) > 1 else ""
            key = f"{row['key']}{suffix}"
            weather = passport.get("weather_snapshot") or {}
            model = passport.get("model_snapshot") or {}
            book = passport.get("book_snapshot") or {}
            weather_missing = missing_fields(
                weather,
                WEATHER_PASSPORT_CORE_FIELDS,
            )
            model_missing = missing_fields(
                model,
                MODEL_PASSPORT_CORE_FIELDS,
            )
            book_missing = missing_book_fields(book)
            if weather.get("fresh") is not True:
                weather_missing.append("fresh=true")
            if weather.get("date_aligned") is not True:
                weather_missing.append("date_aligned=true")
            if weather_missing:
                missing_weather[key] = sorted(set(weather_missing))
            if model_missing:
                missing_model[key] = sorted(set(model_missing))
            if book_missing:
                missing_book[key] = sorted(set(book_missing))
            for field in WEATHER_PASSPORT_DIAGNOSTIC_FIELDS:
                if weather.get(field) is not None and weather.get(field) != "":
                    diagnostic_present[field] += 1
            generation_id = str(weather.get("capture_generation_id") or "")
            builder_sha = str(weather.get("evidence_builder_sha256") or "")
            if generation_id:
                capture_generations[generation_id] += 1
            if builder_sha:
                evidence_builders[builder_sha] += 1
            evidence_epochs[
                "post_atomic_capture_passport"
                if generation_id and len(builder_sha) == 64
                else "pre_atomic_capture_passport"
            ] += 1

    return {
        "scope": "frozen_evidence_cohort",
        "positions_considered": len(selected_rows),
        "passports_checked": passports_checked,
        "core_weather_complete": passports_checked - len(missing_weather),
        "core_model_complete": passports_checked - len(missing_model),
        "core_book_complete": passports_checked - len(missing_book),
        "missing_core_weather_by_passport": missing_weather,
        "missing_core_model_by_passport": missing_model,
        "missing_core_book_by_passport": missing_book,
        "diagnostic_weather_field_coverage": {
            field: {
                "present": int(diagnostic_present[field]),
                "total": passports_checked,
            }
            for field in WEATHER_PASSPORT_DIAGNOSTIC_FIELDS
        },
        "capture_passport_epochs": dict(sorted(evidence_epochs.items())),
        "capture_generation_coverage": {
            "present": sum(capture_generations.values()),
            "total": passports_checked,
            "distinct": len(capture_generations),
        },
        "evidence_builder_coverage": {
            "present": sum(evidence_builders.values()),
            "total": passports_checked,
            "distinct": len(evidence_builders),
            "sha256_counts": dict(sorted(evidence_builders.items())),
        },
        "note": (
            "diagnostic_fields_do_not_filter_entries_or_change_the_"
            "frozen_cohort"
        ),
    }


def audit_cohort(
    state: dict[str, Any],
    report: dict[str, Any],
    *,
    max_entry_quote_age_seconds: float = 300.0,
) -> dict[str, Any]:
    collections = {
        name: state.get(name) or {}
        for name in ("active", "awaiting_settlement", "closed")
    }
    errors: list[str] = []
    warnings: list[str] = []

    for name, collection in collections.items():
        if not isinstance(collection, dict):
            errors.append(f"{name}_is_not_object")
            collections[name] = {}

    key_sets = {
        name: set(collection)
        for name, collection in collections.items()
    }
    overlaps = {
        f"{left}_and_{right}": sorted(key_sets[left] & key_sets[right])
        for left, right in (
            ("active", "awaiting_settlement"),
            ("active", "closed"),
            ("awaiting_settlement", "closed"),
        )
        if key_sets[left] & key_sets[right]
    }
    if overlaps:
        errors.append("position_exists_in_multiple_lifecycle_collections")

    rows: list[dict[str, Any]] = []
    for lifecycle, collection in collections.items():
        for key, position in collection.items():
            if not isinstance(position, dict):
                errors.append(f"invalid_position:{lifecycle}:{key}")
                continue
            rows.append(
                {
                    "key": str(key),
                    "lifecycle": lifecycle,
                    "position": position,
                }
            )

    expected_entries = len(rows)
    if int(report.get("entries") or 0) != expected_entries:
        errors.append("report_entry_count_mismatch")
    for report_key, lifecycle in (
        ("open", "active"),
        ("awaiting_official_settlement", "awaiting_settlement"),
        ("closed", "closed"),
    ):
        if int(report.get(report_key) or 0) != len(collections[lifecycle]):
            errors.append(f"report_{report_key}_count_mismatch")

    city_dates = Counter()
    missing_passports: list[str] = []
    missing_roles: dict[str, list[str]] = {}
    extra_roles: dict[str, list[str]] = {}
    contract_hashes: Counter[str] = Counter()
    adapter_hashes: Counter[str] = Counter()
    incomplete_closed_policies: list[str] = []
    incomplete_comparison_settlement: dict[str, list[str]] = {}

    for row in rows:
        key = row["key"]
        position = row["position"]
        city = str(position.get("city") or position.get("station") or key)
        market_date = str(position.get("market_date") or "")
        if row["lifecycle"] in {"active", "awaiting_settlement"}:
            city_dates[(city, market_date)] += 1

        passports = position_passports(position)
        if (
            position.get("entry_passport_status") != "complete"
            and position.get("position_type") != "transition_pair"
        ):
            missing_passports.append(key)
        if not passports:
            missing_passports.append(key)
        for passport in passports:
            adapter_hash = str(passport.get("adapter_code_sha256") or "")
            contract_hash = str(passport.get("contract_code_sha256") or "")
            if adapter_hash:
                adapter_hashes[adapter_hash] += 1
            if contract_hash:
                contract_hashes[contract_hash] += 1

        tracks = position.get("comparison_tracks")
        actual_roles = set(tracks) if isinstance(tracks, dict) else set()
        if ROLES - actual_roles:
            missing_roles[key] = sorted(ROLES - actual_roles)
        if actual_roles - ROLES:
            extra_roles[key] = sorted(actual_roles - ROLES)

        if (
            row["lifecycle"] == "closed"
            and position.get("official_result_confirmed") is True
            and position.get("local_day_finished") is True
        ):
            pnl = position.get("pnl")
            if not isinstance(pnl, dict) or not POLICIES.issubset(pnl):
                incomplete_closed_policies.append(key)
            results = position.get("comparison_results")
            unsettled_roles = []
            for role in ROLES:
                result = (
                    results.get(role)
                    if isinstance(results, dict)
                    else None
                )
                status = (
                    result.get("status")
                    if isinstance(result, dict)
                    else None
                )
                if status not in {
                    "officially_settled",
                    "entry_unavailable",
                }:
                    unsettled_roles.append(role)
            if unsettled_roles:
                incomplete_comparison_settlement[key] = sorted(
                    unsettled_roles
                )

    duplicate_open_city_dates = {
        f"{city}|{market_date}": count
        for (city, market_date), count in city_dates.items()
        if count > 1
    }
    if duplicate_open_city_dates:
        errors.append("multiple_open_monetary_positions_per_city_date")
    if missing_passports:
        errors.append("missing_or_incomplete_entry_passport")
    if missing_roles:
        errors.append("missing_comparison_role")
    if extra_roles:
        errors.append("unexpected_comparison_role")
    if len(contract_hashes) > 1:
        errors.append("mixed_trading_contract_versions")
    if incomplete_closed_policies:
        errors.append("official_close_missing_exit_policy")
    if incomplete_comparison_settlement:
        warnings.append("official_close_waiting_for_comparison_settlement")
    entry_quote_age = frozen_entry_quote_age_audit(
        rows,
        report,
        max_age_seconds=max_entry_quote_age_seconds,
    )
    open_exit_evidence = frozen_open_exit_evidence(rows, report)
    passport_coverage = frozen_passport_coverage(rows, report)
    hko_source_contract = hko_source_contract_audit(rows, report)
    repaired_evidence_gate = post_repair_evidence_gate(
        rows,
        report,
        invalid_hko_keys=set(
            hko_source_contract.get("invalid_hko_positions") or []
        ),
    )
    if hko_source_contract.get("invalid_hko_positions"):
        warnings.append("frozen_hko_source_contract_invalid")
    if (
        passport_coverage["missing_core_weather_by_passport"]
        or passport_coverage["missing_core_model_by_passport"]
        or passport_coverage["missing_core_book_by_passport"]
    ):
        warnings.append("frozen_passport_core_evidence_incomplete")
    if entry_quote_age["missing"]:
        errors.append("frozen_entry_quote_age_missing")
    if (
        entry_quote_age["missing_timestamps"]
        or entry_quote_age["invalid_timestamps"]
    ):
        errors.append("frozen_entry_quote_timestamp_missing_or_invalid")
    if entry_quote_age["stale"]:
        errors.append("frozen_entry_quote_stale")
    adapter_version_set = frozenset(adapter_hashes)
    frozen_evidence = report.get("frozen_evidence_cohort") or {}
    frozen_version_locked = (
        frozen_evidence.get("version_locked") is True
        and bool(frozen_evidence.get("adapter_code_sha256"))
        and bool(frozen_evidence.get("contract_code_sha256"))
    )
    if len(adapter_hashes) > 1:
        if frozen_version_locked:
            warnings.append(
                "multiple_historical_adapter_versions_partitioned"
            )
            adapter_version_classification = (
                "frozen_evidence_version_locked"
            )
        elif (
            adapter_version_set
            in KNOWN_REPORTING_ONLY_ADAPTER_VERSION_SETS
        ):
            warnings.append(
                "multiple_exact_adapter_versions_reporting_only"
            )
            adapter_version_classification = (
                "same_trading_mechanics_reporting_only_change"
            )
        else:
            warnings.append(
                "multiple_exact_adapter_versions_unreviewed"
            )
            adapter_version_classification = "review_required"
    elif adapter_hashes:
        adapter_version_classification = "single_exact_version"
    else:
        adapter_version_classification = "missing_version_evidence"

    safety = report.get("safety") or {}
    unsafe = {
        key: safety.get(key)
        for key in (
            "paper_only",
            "shadow_only",
            "telegram_sent",
            "orders_sent",
            "live_flags_changed",
            "risk_limits_changed",
        )
        if (
            (key in {"paper_only", "shadow_only"} and safety.get(key) is not True)
            or (
                key
                not in {"paper_only", "shadow_only"}
                and safety.get(key) is not False
            )
        )
    }
    if unsafe:
        errors.append("paper_safety_contract_broken")

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "schema_version": "degree_transition_cohort_audit_v1",
        "status": status,
        "positions": {
            "total": expected_entries,
            "active": len(collections["active"]),
            "awaiting_settlement": len(
                collections["awaiting_settlement"]
            ),
            "closed": len(collections["closed"]),
        },
        "errors": sorted(set(errors)),
        "warnings": sorted(set(warnings)),
        "details": {
            "lifecycle_overlaps": overlaps,
            "duplicate_open_city_dates": duplicate_open_city_dates,
            "missing_passports": sorted(set(missing_passports)),
            "missing_comparison_roles": missing_roles,
            "unexpected_comparison_roles": extra_roles,
            "closed_missing_exit_policies": incomplete_closed_policies,
            "closed_waiting_comparison_settlement": (
                incomplete_comparison_settlement
            ),
            "frozen_entry_quote_age": entry_quote_age,
            "frozen_open_exit_evidence": open_exit_evidence,
            "frozen_passport_coverage": passport_coverage,
            "frozen_hko_source_contract": hko_source_contract,
            "post_repair_evidence_gate": repaired_evidence_gate,
            "adapter_versions": dict(sorted(adapter_hashes.items())),
            "adapter_version_classification": (
                adapter_version_classification
            ),
            "trading_contract_versions": dict(
                sorted(contract_hashes.items())
            ),
            "unsafe_flags": unsafe,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--max-entry-quote-age-seconds",
        type=float,
        default=300.0,
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    audit = audit_cohort(
        load_json(args.state),
        load_json(args.report),
        max_entry_quote_age_seconds=args.max_entry_quote_age_seconds,
    )
    if args.output is not None:
        atomic_json(args.output, audit)
    print(json.dumps(audit, ensure_ascii=False, sort_keys=True))
    return 1 if audit["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
