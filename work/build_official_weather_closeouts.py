#!/usr/bin/env python3
"""Build durable station/date official-weather closeout passports.

This is a paper/shadow evidence collector.  It never decides or executes a
trade.  Missing, partial, future, and mismatched source evidence is retained as
an explicit passport instead of being converted into a successful closeout.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import zlib
import io
import hashlib
import importlib
import json
import math
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
import urllib.error
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.wu_market_units import (
    api_units_for_market_unit,
    normalize_history_entry,
    wu_market_unit,
)
from core.peak_timing_advisory import ICAO_TIMEZONES
from core.hko_official_history import (
    DAILY_EXTRACT_URL as HKO_DAILY_EXTRACT_URL,
    HKO_FINAL_SOURCE_CONTRACT_VERSION,
    MONTHLY_METEOROLOGICAL_REPORT_URL as HKO_MONTHLY_REPORT_URL,
    parse_daily_extract as parse_hko_daily_extract,
    parse_monthly_meteorological_report,
)
from work.wu_registry import (
    WU_META,
    observation_url,
    settlement_observation_url,
)

SCHEMA_VERSION = "official_weather_closeout_board_v3"
PASSPORT_SCHEMA_VERSION = "official_weather_closeout_passport_v5"
JOURNAL_SCHEMA_VERSION = "official_weather_closeout_event_v1"
SAFETY = {
    "paper_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}
FIRST_SEEN_MAX_GAP_MINUTES = 30.0
WU_PEAK_TIMING_ENRICHMENT_BATCH = 8
STATION_PEAK_TIMING_ENRICHMENT_BATCH = 8
NONFINAL_PUBLICATION_REASONS = {
    "current_day_summary_open",
    "hko_final_not_published",
    "noaa_wrh_daily_max_preliminary_not_finalized",
    "station_day_registered_closeout_not_due",
}
TRANSIENT_CLOSEOUT_REASONS = NONFINAL_PUBLICATION_REASONS | {
    "hko_final_fetch_failed",
    "noaa_wrh_fetch_failed",
    "noaa_exact_event_rule_unproven",
    "noaa_deadline_wu_fallback_unavailable",
    "noaa_deadline_wu_fallback_not_proven",
    "noaa_api_success_unproven",
    "noaa_station_identity_unproven",
    "noaa_station_timezone_mismatch",
    "noaa_response_temperature_unit_mismatch",
    "noaa_observation_arrays_incomplete",
    "noaa_hourly_metadata_incomplete",
    "noaa_hourly_network_missing",
    "noaa_invalid_temperature",
    "noaa_wrh_station_or_date_observations_missing",
    "wu_fetch_failed",
    "station_timezone_unknown_closeout_due_unproven",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def station_day_collection_due(
    request: dict[str, Any],
    *,
    collected_at: str,
    stations: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Prove whether the requested station day has ended locally.

    Official closeout collection must follow the settlement station's civil
    day, not the collector's UTC date.  An unknown/invalid timezone is retained
    as missing evidence instead of silently falling back to UTC.
    """

    station = str(request.get("station") or "").strip().upper()
    configured = (stations or {}).get(station)
    configured_tz = (
        configured.get("tz")
        if isinstance(configured, dict)
        else None
    )
    timezone_name = str(
        request.get("station_timezone")
        or configured_tz
        or ICAO_TIMEZONES.get(station)
        or ""
    ).strip()
    try:
        observed = datetime.fromisoformat(collected_at.replace("Z", "+00:00"))
        if observed.tzinfo is None:
            observed = observed.replace(tzinfo=timezone.utc)
        market_day = date.fromisoformat(str(request.get("market_date") or ""))
    except ValueError:
        return {
            "status": "BROKEN",
            "reason": "station_day_collection_time_or_date_invalid",
            "station_timezone": timezone_name or None,
            "station_local_date": None,
            "collection_due": None,
        }
    if not timezone_name:
        return {
            "status": "NO_EVIDENCE",
            "reason": "station_timezone_unknown_closeout_due_unproven",
            "station_timezone": None,
            "station_local_date": None,
            "collection_due": None,
        }
    try:
        local_day = observed.astimezone(ZoneInfo(timezone_name)).date()
    except ZoneInfoNotFoundError:
        return {
            "status": "BROKEN",
            "reason": "station_timezone_invalid_closeout_due_unproven",
            "station_timezone": timezone_name,
            "station_local_date": None,
            "collection_due": None,
        }
    return {
        "status": "PROVEN",
        "reason": "station_local_date_compared_with_market_date",
        "station_timezone": timezone_name,
        "station_local_date": local_day.isoformat(),
        "collection_due": market_day < local_day,
    }


def premature_finalization_evidence(
    passport: dict[str, Any] | None,
    request: dict[str, Any],
    *,
    stations: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return proof that a stored final was frozen before local rollover.

    Older collector versions could treat a complete intraday WU observation
    series as the final daily maximum.  Preserve that payload for forensics,
    but never let monotonic-final preservation promote it across the corrected
    station-day boundary.
    """

    prior = passport if isinstance(passport, dict) else {}
    if not (
        prior.get("status") == "PROVEN"
        and prior.get("source_finalized") is True
        and number(prior.get("official_daily_max_c")) is not None
        and prior.get("collected_at_utc")
    ):
        return None
    finalized_at = str(
        prior.get("market_contract_frozen_at_utc")
        or prior.get("collected_at_utc")
    )
    due = station_day_collection_due(
        request,
        collected_at=finalized_at,
        stations=stations,
    )
    if due.get("status") != "PROVEN" or due.get("collection_due") is not False:
        return None
    return {
        "status": "BROKEN",
        "reason": "stored_final_preceded_station_local_rollover",
        "prior_passport_sha256": prior.get("passport_sha256"),
        "prior_collected_at_utc": prior.get("collected_at_utc"),
        "prior_finalized_at_utc": finalized_at,
        "prior_official_daily_max_c": prior.get("official_daily_max_c"),
        "prior_source_payload_sha256": prior.get("source_payload_sha256"),
        "station_day_collection_due_evidence": due,
        "decision_influence": False,
    }


def canonical_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def streaming_canonical_hash(value: Any) -> str:
    digest = hashlib.sha256()
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    for fragment in encoder.iterencode(value):
        digest.update(fragment.encode("utf-8"))
    return digest.hexdigest()


def passport_identity_material(passport: dict[str, Any]) -> dict[str, Any]:
    """Return semantic evidence fields, excluding polling-time metadata."""

    material = {
        key: value
        for key, value in passport.items()
        if key
        not in {
            "collected_at_utc",
            "source_observed_at",
            "source_payload_sha256",
            "passport_sha256",
        }
    }
    detail = material.get("source_detail")
    if isinstance(detail, dict):
        material["source_detail"] = {
            key: value
            for key, value in detail.items()
            if key not in {"fetched_at_utc", "current_local_date"}
        }
    refresh = material.get("latest_refresh_observation")
    if isinstance(refresh, dict):
        material["latest_refresh_observation"] = {
            key: value
            for key, value in refresh.items()
            if key != "checked_at_utc"
        }
    return material


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def atomic_json(path: Path, payload: Any) -> None:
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


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def previous_board_with_journal_recovery(
    latest: dict[str, Any], journal: Path,
) -> dict[str, Any]:
    """Recover durable passport evidence that disappeared from ``latest``.

    ``latest`` is a current board, while the append-only journal is the
    evidence ledger.  A position leaving active accounting must not erase its
    already collected official final.  Fold journal events monotonically,
    then overlay the latest board through the same final-preservation rule.
    """

    recovered: dict[str, dict[str, Any]] = {}
    try:
        stream = journal.open(encoding="utf-8")
    except OSError:
        stream = None
    if stream is not None:
        with stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                fold_closeout_journal_event(recovered, event)

    return overlay_closeout_latest(latest, recovered)


def fold_closeout_journal_event(
    recovered: dict[str, dict[str, Any]], event: Any,
) -> bool:
    """Fold one durable row; False means its clock fallback is not cacheable."""
    if not isinstance(event, dict):
        return True
    key = str(event.get("position_key") or "")
    passport = event.get("passport")
    if not key or not isinstance(passport, dict):
        return True
    station, separator, market_date = key.partition("|")
    if (
        not separator
        or str(passport.get("station") or "").upper() != station.upper()
        or str(passport.get("market_date") or "") != market_date
    ):
        return True
    recorded = event.get("recorded_at_utc") or passport.get("collected_at_utc")
    collected_at = str(recorded or now_utc())
    prior = recovered.get(key)
    if (
        passport.get("wu_web_source_repair_status") == "PROVEN"
        and needs_wu_web_source_repair(prior)
    ):
        merged = freeze_market_contract_evidence(dict(passport), frozen_at=collected_at)
    elif (
        passport.get("native_unit_repair_status") == "PROVEN"
        and needs_native_unit_repair(prior)
    ):
        merged = freeze_market_contract_evidence(dict(passport), frozen_at=collected_at)
    else:
        merged = preserve_finalized_evidence(dict(passport), prior, collected_at=collected_at)
    merged["passport_sha256"] = canonical_hash(passport_identity_material(merged))
    recovered[key] = merged
    return bool(recorded)


def overlay_closeout_latest(
    latest: dict[str, Any], recovered: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Overlay latest only in the result, never into a journal checkpoint."""

    latest_passports = (
        latest.get("passports")
        if isinstance(latest, dict) and isinstance(latest.get("passports"), dict)
        else {}
    )
    for key, raw in latest_passports.items():
        if not isinstance(raw, dict):
            continue
        collected_at = str(raw.get("collected_at_utc") or now_utc())
        prior = recovered.get(str(key))
        if (
            raw.get("wu_web_source_repair_status") == "PROVEN"
            and needs_wu_web_source_repair(prior)
        ):
            merged = freeze_market_contract_evidence(
                dict(raw), frozen_at=collected_at
            )
        elif (
            raw.get("native_unit_repair_status") == "PROVEN"
            and needs_native_unit_repair(prior)
        ):
            merged = freeze_market_contract_evidence(
                dict(raw), frozen_at=collected_at
            )
        else:
            merged = preserve_finalized_evidence(
                dict(raw), prior, collected_at=collected_at,
            )
        merged["passport_sha256"] = canonical_hash(
            passport_identity_material(merged)
        )
        recovered[str(key)] = merged
    return {
        **(latest if isinstance(latest, dict) else {}),
        "passports": recovered,
        "journal_recovered_passports": max(
            0, len(recovered) - len(latest_passports)
        ),
    }


class CloseoutJournalHistory:
    """Disposable verified checkpoint owned by the existing locked collector."""

    SCHEMA = "official_closeout_journal_history_v1"
    MAX_BYTES = 8 * 1024 * 1024
    MAX_JSON_BYTES = 32 * 1024 * 1024

    def __init__(self, journal: Path, cache: Path):
        if journal.resolve() == cache.resolve():
            raise ValueError("history cache must not replace journal")
        self.journal, self.cache = journal, cache
        self.code_sha256 = file_hash(Path(__file__))
        self.rows: dict[str, dict[str, Any]] = {}
        self.identity: list[int] | None = None
        self.terminated = False
        self.mode = "cold"

    def signature(self) -> list[int] | None:
        try:
            stat = self.journal.stat()
        except OSError:
            return None
        return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]

    def load_cached(self, before) -> bool:
        hit = False
        try:
            with self.cache.open("rb") as stream:
                encoded = stream.read(self.MAX_BYTES + 1)
            if len(encoded) > self.MAX_BYTES:
                raise ValueError("oversize checkpoint")
            if encoded.startswith(b"\x1f\x8b"):
                with gzip.GzipFile(fileobj=io.BytesIO(encoded), mode="rb") as stream:
                    decoded = stream.read(self.MAX_JSON_BYTES + 1)
                if len(decoded) > self.MAX_JSON_BYTES:
                    raise ValueError("oversize expanded checkpoint")
                encoded = decoded
            envelope = json.loads(encoded)
            payload = envelope["payload"]
            rows = payload["rows"]
            hit = (
                before is not None
                and payload["schema"] == self.SCHEMA
                and payload["code_sha256"] == self.code_sha256
                and payload["journal"] == str(self.journal.resolve())
                and payload["identity"] == before
                and isinstance(payload["terminated"], bool)
                and isinstance(rows, dict)
                and all(
                    isinstance(row, dict)
                    and "|" in key
                    and str(row.get("station") or "").upper() == key.partition("|")[0].upper()
                    and str(row.get("market_date") or "") == key.partition("|")[2]
                    for key, row in rows.items()
                )
                and envelope["sha256"] == streaming_canonical_hash(payload)
                and self.signature() == before
            )
            if hit:
                self.rows, self.terminated = rows, payload["terminated"]
        except (OSError, EOFError, ValueError, KeyError, TypeError, zlib.error):
            pass
        return hit

    def load(self, latest: dict[str, Any]) -> dict[str, Any]:
        before = self.signature()
        # Drop rejected cache objects before replaying the journal.
        hit = self.load_cached(before)
        self.mode = "hit" if hit else "cold"
        if not hit:
            self.rows = {}
            cacheable = True
            try:
                stream = self.journal.open(encoding="utf-8")
            except OSError:
                stream = None
            if stream is None:
                cacheable = False
            else:
                with stream:
                    for line in stream:
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        cacheable = fold_closeout_journal_event(self.rows, event) and cacheable
                try:
                    with self.journal.open("rb") as stream:
                        stream.seek(0, os.SEEK_END)
                        self.terminated = stream.tell() == 0
                        if not self.terminated:
                            stream.seek(-1, os.SEEK_END)
                            self.terminated = stream.read(1) in (b"\n", b"\r")
                except OSError:
                    cacheable = False
            if not cacheable or self.signature() != before:
                before = None
        self.identity = before
        return overlay_closeout_latest(latest, copy.deepcopy(self.rows))

    def append(self, event: dict[str, Any]) -> None:
        before = self.signature()
        append_jsonl(self.journal, event)
        after = self.signature()
        size = len((json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
        if (
            before is None
            or before != self.identity
            or after is None
            or before[:2] != after[:2]
            or after[2] != before[2] + size
            or not self.terminated
        ):
            self.identity = None
            return
        if not fold_closeout_journal_event(self.rows, copy.deepcopy(event)):
            self.identity = None
            return
        self.identity = after

    def checkpoint(self) -> None:
        if self.identity is None or self.signature() != self.identity:
            return
        payload = dict(
            schema=self.SCHEMA,
            code_sha256=self.code_sha256,
            journal=str(self.journal.resolve()),
            identity=self.identity,
            terminated=self.terminated,
            rows=self.rows,
        )
        envelope = dict(payload=payload, sha256=streaming_canonical_hash(payload))
        try:
            with self.journal.open("rb") as stream:
                os.fsync(stream.fileno())
            if self.signature() == self.identity:
                self.write_compressed_checkpoint(envelope)
        except OSError:
            pass

    def write_compressed_checkpoint(self, envelope) -> None:
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{self.cache.name}.", dir=self.cache.parent)
        try:
            with os.fdopen(descriptor, "wb") as raw:
                with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=1) as stream:
                    count = 0
                    pending, pending_bytes = [], 0
                    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    for fragment in encoder.iterencode(envelope):
                        data = fragment.encode("utf-8")
                        count += len(data)
                        if count > self.MAX_JSON_BYTES - 1:
                            return
                        pending.append(data)
                        pending_bytes += len(data)
                        if pending_bytes >= 65536:
                            stream.write(b"".join(pending))
                            pending, pending_bytes = [], 0
                    if pending:
                        stream.write(b"".join(pending))
                    stream.write(b"\n")
                if raw.tell() > self.MAX_BYTES:
                    return
                raw.flush()
                os.fsync(raw.fileno())
            if self.signature() == self.identity:
                os.replace(temporary, self.cache)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def write_checkpoint(self, encoded: bytes) -> None:
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{self.cache.name}.", dir=self.cache.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.cache)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def position_contract(position: dict[str, Any]) -> dict[str, Any]:
    value = ((position.get("entry_passport") or {}).get("station_contract"))
    return value if isinstance(value, dict) else {}


def canonical_station_source_kind(station: str) -> str | None:
    """Resolve legacy generic contracts through today's station passport.

    Older paper positions stored ``market_station_contract`` instead of the
    concrete settlement source.  The closeout collector must not guess from a
    hard-coded station list when the canonical station passport is available.
    This only selects the evidence collector; it does not mutate the archived
    entry passport or influence a trading decision.
    """

    root = str(ROOT)
    inserted = root not in sys.path
    if inserted:
        sys.path.insert(0, root)
    try:
        from core.market_source_passports import market_source_passport

        settlement_source = str(
            market_source_passport(station).settlement_source or ""
        ).lower()
    except Exception:
        return None
    finally:
        if inserted and root in sys.path:
            sys.path.remove(root)
    if "weather underground" in settlement_source:
        return "wu_daily_history"
    if "noaa" in settlement_source:
        return "noaa_wrh_timeseries"
    if "hko daily extract" in settlement_source:
        return "hko_daily_extract"
    return None


def source_kind(position: dict[str, Any]) -> str:
    contract = position_contract(position)
    official = str((contract.get("source_roles") or {}).get("official_settlement") or "").lower()
    station = str(position.get("settlement_station") or contract.get("settlement_station") or "").upper()
    if station == "HKO" or "hko_daily_extract" in official:
        return "hko_daily_extract"
    if "weather_underground" in official:
        return "wu_daily_history"
    if "noaa" in official:
        return "noaa_wrh_timeseries"
    canonical_kind = canonical_station_source_kind(station)
    if canonical_kind is not None:
        return canonical_kind
    # Compatibility fallback if the canonical registry cannot be imported.
    if station in {"LLBG", "LTFM", "UUWW"}:
        return "noaa_wrh_timeseries"
    return "source_unknown"


def event_provider_source_kind(provider: Any) -> str | None:
    """Map one proven event-contract provider to its closeout adapter."""

    return {
        "NOAA_WRH": "noaa_wrh_timeseries",
        "WU": "wu_daily_history",
        "HKO": "hko_daily_extract",
    }.get(str(provider or "").strip().upper())


def bind_requests_to_event_source_contract(
    requests: list[dict[str, Any]],
    *,
    event_source_contract: dict[str, Any] | None,
    previous_passports: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Make the exact event contract authoritative for current market days.

    Legacy position/station passports remain available only outside the dates
    published by the supplied event contract.  A previously finalized result
    is immutable: a newly discovered provider mismatch is reported but never
    recollected or rewritten.  Non-final requests on published dates fail
    closed when exact authority cannot be proven.
    """

    from core.event_source_authority_v1 import exact_event_source_authority

    payload = event_source_contract if isinstance(event_source_contract, dict) else None
    strict_dates = {
        str(value)
        for value in (payload or {}).get("target_dates", [])
        if str(value)
    }
    bound: list[dict[str, Any]] = []
    exact_bound = 0
    fail_closed = 0
    legacy_finalized: list[dict[str, Any]] = []
    for raw in requests:
        request = dict(raw)
        station = str(request.get("station") or "").upper()
        market_date = str(request.get("market_date") or "")
        key = f"{station}|{market_date}"
        authority, reason = exact_event_source_authority(
            payload, station=station, local_date=market_date,
        )
        if authority is not None:
            exact_kind = event_provider_source_kind(authority.get("provider"))
            prior = previous_passports.get(key)
            prior_final = bool(
                isinstance(prior, dict)
                and prior.get("status") == "PROVEN"
                and prior.get("source_finalized") is True
            )
            if prior_final and prior.get("source_kind") != exact_kind:
                legacy_finalized.append({
                    "station": station,
                    "market_date": market_date,
                    "legacy_source_kind": prior.get("source_kind"),
                    "exact_source_kind": exact_kind,
                    "event_slug": authority.get("event_slug"),
                    "reason": "pre_boundary_finalized_closeout_preserved",
                    "historical_pnl_rewritten": False,
                })
                bound.append(request)
                continue
            if exact_kind is None:
                request["source_kind"] = "source_unknown"
                request["request_error"] = "event_source_provider_adapter_missing"
                fail_closed += 1
            else:
                request.update({
                    "source_kind": exact_kind,
                    "settlement_source": authority.get("resolution_source_url")
                    or authority.get("provider"),
                    "bucket_rule": authority.get("bucket_rule")
                    or request.get("bucket_rule"),
                    "market_temperature_unit": authority.get("market_unit"),
                    "station_timezone": authority.get("station_timezone")
                    or request.get("station_timezone"),
                    "event_source_authority": authority,
                    "event_source_authority_status": "PROVEN",
                    "event_source_authority_reason": reason,
                    "legacy_source_kind_ignored": raw.get("source_kind"),
                })
                origins = set(request.get("request_origins") or [])
                origins.add("exact_event_source_contract")
                request["request_origins"] = sorted(origins)
                request.pop("request_error", None)
                exact_bound += 1
        elif market_date in strict_dates:
            request.update({
                "source_kind": "source_unknown",
                "event_source_authority_status": "NO_EVIDENCE",
                "event_source_authority_reason": reason,
                "request_error": reason,
                "legacy_source_kind_ignored": raw.get("source_kind"),
            })
            fail_closed += 1
        else:
            request["legacy_source_fallback"] = True
            request["legacy_source_fallback_reason"] = (
                "station_day_outside_published_event_contract_dates"
            )
        bound.append(request)
    return bound, {
        "published_target_dates": sorted(strict_dates),
        "exact_event_authority_bound": exact_bound,
        "event_authority_fail_closed": fail_closed,
        "legacy_finalized_source_mismatch_count": len(legacy_finalized),
        "legacy_finalized_source_mismatches": legacy_finalized,
        "historical_settlement_or_pnl_rewritten": False,
    }


def exact_identity_enrichment_requests(
    previous_passports: dict[str, Any],
    event_source_contract: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Select proven finals that can gain exact event-contract identity.

    This never recollects or revises the official value. It only schedules a
    deterministic join between an existing final and the exact station/day
    contract supplied to this build.
    """

    from core.event_source_authority_v1 import exact_event_source_authority

    requests: list[dict[str, Any]] = []
    for key in sorted(previous_passports):
        passport = previous_passports[key]
        if not isinstance(passport, dict):
            continue
        if passport.get("settlement_source_identity_status") == "PROVEN":
            continue
        if not (
            passport.get("status") == "PROVEN"
            and passport.get("source_finalized") is True
            and passport.get("date_aligned") is True
            and passport.get("station_aligned") is True
        ):
            continue
        station = str(passport.get("station") or "").upper()
        market_date = str(passport.get("market_date") or "")
        authority, _ = exact_event_source_authority(
            event_source_contract,
            station=station,
            local_date=market_date,
        )
        if authority is None:
            continue
        requests.append({
            "station": station,
            "market_date": market_date,
            "source_kind": passport.get("source_kind"),
            "settlement_source": passport.get("settlement_source"),
            "bucket_rule": passport.get("bucket_rule"),
            "market_temperature_unit": passport.get("market_temperature_unit"),
            "station_timezone": authority.get("station_timezone"),
            "request_origins": ["exact_event_identity_enrichment"],
            "observed_event_slugs": passport.get("observed_event_slugs") or [],
            "exact_event_identity_enrichment": True,
        })
    return requests


def attach_exact_event_settlement_identity(
    passport: dict[str, Any], request: dict[str, Any],
) -> dict[str, Any]:
    """Attach identity only when event contract and collected source agree."""

    authority = request.get("event_source_authority")
    if not isinstance(authority, dict) or authority.get("status") != "PROVEN":
        return passport
    expected_kind = event_provider_source_kind(authority.get("provider"))
    station = str(passport.get("station") or "").upper()
    market_date = str(passport.get("market_date") or "")
    market_unit = str(passport.get("market_temperature_unit") or "").upper()
    source_url = str(passport.get("source_url") or "")
    parsed = urllib.parse.urlsplit(source_url)
    source_station = ""
    query = urllib.parse.parse_qs(parsed.query)
    if query.get("site"):
        source_station = str(query["site"][0]).upper()
    source_matches = bool(
        expected_kind
        and passport.get("source_kind") == expected_kind
        and station == str(authority.get("station") or "").upper()
        and market_date == str(authority.get("local_date") or "")
        and market_unit == str(authority.get("market_unit") or "").upper()
        and passport.get("status") == "PROVEN"
        and passport.get("source_finalized") is True
        and passport.get("date_aligned") is True
        and passport.get("station_aligned") is True
        and (
            source_station == station
            if expected_kind == "noaa_wrh_timeseries"
            else parsed.netloc.lower().endswith("weather.gov.hk")
            if expected_kind == "hko_daily_extract"
            else passport.get("settlement_source_identity_status") == "PROVEN"
        )
    )
    observed_slugs = {
        str(value) for value in passport.get("observed_event_slugs") or []
    }
    event_slug = str(authority.get("event_slug") or "")
    if observed_slugs and event_slug not in observed_slugs:
        source_matches = False
    if not source_matches:
        return passport
    passport["settlement_source_identity_status"] = "PROVEN"
    passport["settlement_source_identity_reason"] = (
        "exact_event_contract_matches_finalized_station_source"
    )
    passport["settlement_source_contract_hash"] = authority.get("contract_hash")
    passport["settlement_source_event_slug"] = event_slug
    passport["settlement_source_contract_fetched_at_utc"] = authority.get(
        "contract_fetched_at_utc"
    )
    passport["settlement_source_identity_decision_influence"] = False
    return passport


def required_station_dates(*states: dict[str, Any]) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for state in states:
        for lifecycle in ("active", "closed", "active_positions", "closed_positions"):
            collection = state.get(lifecycle)
            if not isinstance(collection, dict):
                continue
            for key, position in collection.items():
                if not isinstance(position, dict):
                    continue
                key_station, _, key_date = str(key).partition("|")
                station = str(
                    position.get("settlement_station")
                    or position_contract(position).get("settlement_station")
                    or key_station
                    or ""
                ).upper()
                market_date = str(position.get("market_date") or key_date or "")
                try:
                    date.fromisoformat(market_date)
                except ValueError:
                    continue
                if station:
                    inferred_kind = source_kind({
                        **position,
                        "settlement_station": station,
                        "market_date": market_date,
                    })
                    rows[f"{station}|{market_date}"] = {
                        "station": station,
                        "market_date": market_date,
                        "source_kind": inferred_kind,
                        "settlement_source": position_contract(position).get("source_roles", {}).get(
                            "official_settlement"
                        ),
                        "bucket_rule": position_contract(position).get("bucket_rule"),
                        "market_temperature_unit": position_contract(position).get(
                            "market_temperature_unit"
                        ),
                    }
    return [rows[key] for key in sorted(rows)]


def required_station_dates_from_files(paths: list[Path]) -> list[dict[str, Any]]:
    rows = {}
    for path in paths:
        for row in required_station_dates(read_json(path, {})):
            rows[f"{row['station']}|{row['market_date']}"] = row
    return [rows[key] for key in sorted(rows)]


def control_manifest_requests(payload: Any) -> list[dict[str, Any]]:
    """Build canonical closeout requests for permanent replay/control cases.

    A control case must collect its official station/day result even when no
    paper strategy opened a position.  Invalid configuration is a hard
    collector error: silently dropping a control case would create another
    false-green evidence gap.
    """

    if not isinstance(payload, dict) or not isinstance(payload.get("requests"), list):
        raise ValueError("control closeout manifest must contain a requests list")

    from core.market_source_passports import market_source_passport

    default_evidence_role = str(
        payload.get("evidence_role") or "market_control"
    ).strip()
    rows: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(payload["requests"]):
        if not isinstance(raw, dict):
            raise ValueError(f"control closeout request {index} must be an object")
        station = str(raw.get("station") or "").strip().upper()
        market_date = str(raw.get("market_date") or "").strip()
        market_unit = str(raw.get("market_temperature_unit") or "").strip().upper()
        case_id = str(raw.get("case_id") or "").strip()
        event_slug = str(raw.get("event_slug") or "").strip().strip("/")
        evidence_role = str(
            raw.get("evidence_role") or default_evidence_role
        ).strip()
        if not re.fullmatch(r"[A-Z0-9]{3,5}", station):
            raise ValueError(f"control closeout request {index} has invalid station")
        try:
            date.fromisoformat(market_date)
        except ValueError as exc:
            raise ValueError(
                f"control closeout request {index} has invalid market_date"
            ) from exc
        if market_unit not in {"C", "F"}:
            raise ValueError(
                f"control closeout request {index} has invalid market_temperature_unit"
            )
        if not case_id:
            raise ValueError(f"control closeout request {index} has no case_id")
        if evidence_role not in {"market_control", "peak_timing_profile"}:
            raise ValueError(
                f"control closeout request {index} has invalid evidence_role"
            )
        if evidence_role == "peak_timing_profile" and event_slug:
            raise ValueError(
                f"control closeout request {index} peak profile has event_slug"
            )
        if event_slug and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", event_slug):
            raise ValueError(
                f"control closeout request {index} has invalid event_slug"
            )

        contract = market_source_passport(station)
        inferred_kind = canonical_station_source_kind(station)
        if inferred_kind is None:
            raise ValueError(
                f"control closeout request {index} has no canonical source adapter"
            )
        key = f"{station}|{market_date}"
        if key in rows:
            raise ValueError(f"duplicate control closeout request: {key}")
        rows[key] = {
            "station": station,
            "market_date": market_date,
            "source_kind": inferred_kind,
            "settlement_source": contract.settlement_source,
            "bucket_rule": contract.market_bucket_rule,
            "market_temperature_unit": market_unit,
            "request_origins": [
                "peak_timing_profile"
                if evidence_role == "peak_timing_profile"
                else "control_manifest"
            ],
            "control_case_ids": (
                [] if evidence_role == "peak_timing_profile" else [case_id]
            ),
            "peak_profile_case_ids": (
                [case_id] if evidence_role == "peak_timing_profile" else []
            ),
            "observed_event_slugs": [event_slug] if event_slug else [],
        }
    return [rows[key] for key in sorted(rows)]


def load_control_manifest(path: Path) -> list[dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"control closeout manifest unavailable: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"control closeout manifest is not valid JSON: {path}") from exc
    return control_manifest_requests(payload)


def load_control_manifests(paths: list[Path]) -> list[dict[str, Any]]:
    """Load independent request cohorts without merging away provenance.

    The normal request merge in :func:`build` owns station/day de-duplication
    and combines every ``control_case_id``.  Keeping manifests independent at
    this boundary lets screenshot controls and forward peak-profile backfills
    evolve separately while preserving both origins on duplicate station days.
    """

    return [row for path in paths for row in load_control_manifest(path)]


def observation_board_requests(payload: Any) -> list[dict[str, Any]]:
    """Register every observed station/day, independently of paper entries."""

    from core.market_source_passports import market_source_passport

    rows: dict[str, dict[str, Any]] = {}
    events = payload.get("events") if isinstance(payload, dict) else []
    for raw in events if isinstance(events, list) else []:
        if not isinstance(raw, dict):
            continue
        weather = raw.get("weather") if isinstance(raw.get("weather"), dict) else {}
        station = str(
            weather.get("settlement_station") or raw.get("icao") or ""
        ).strip().upper()
        market_date = str(raw.get("local_date") or "").strip()
        try:
            date.fromisoformat(market_date)
        except ValueError:
            continue
        if not re.fullmatch(r"[A-Z0-9]{3,5}", station):
            continue
        market_unit = str(raw.get("market_unit") or "").strip().upper()
        contract = market_source_passport(station)
        key = f"{station}|{market_date}"
        row = rows.setdefault(key, {
            "station": station,
            "market_date": market_date,
            "source_kind": canonical_station_source_kind(station) or "source_unknown",
            "settlement_source": contract.settlement_source,
            "bucket_rule": str(raw.get("bucket_rule") or contract.market_bucket_rule),
            "market_temperature_unit": market_unit if market_unit in {"C", "F"} else None,
            "request_origins": ["observation_board"],
            "control_case_ids": [],
            "observed_event_slugs": [],
        })
        slug = str(raw.get("event_slug") or "").strip()
        if slug and slug not in row["observed_event_slugs"]:
            row["observed_event_slugs"].append(slug)
        if market_unit not in {"C", "F"}:
            row["request_error"] = "market_temperature_unit_missing"
    for row in rows.values():
        # A source-only station/day can legitimately be present on the
        # observation board before (or without) a Polymarket event.  Retain it
        # explicitly, but do not mislabel the absence of a market unit as a
        # failed official closeout.  If an event slug exists, a missing unit is
        # still a real market-contract gap.
        if (
            row.get("market_temperature_unit") not in {"C", "F"}
            and not row.get("observed_event_slugs")
        ):
            row["request_error"] = (
                "observation_only_station_day_without_market_contract"
            )
    return [rows[key] for key in sorted(rows)]


def unfinished_observation_requests(
    previous_passports: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw in previous_passports.values():
        if not isinstance(raw, dict):
            continue
        if "observation_board" not in set(raw.get("request_origins", [])):
            continue
        if raw.get("status") == "PROVEN" and raw.get("source_finalized") is True:
            continue
        request = {
            field: raw.get(field)
            for field in (
                "station", "market_date", "source_kind", "settlement_source",
                "bucket_rule", "market_temperature_unit", "request_origins",
                "control_case_ids", "observed_event_slugs", "request_error",
            )
        }
        if raw.get("peak_profile_case_ids"):
            request["peak_profile_case_ids"] = raw["peak_profile_case_ids"]
        rows.append(request)
    return rows


def unfinished_closeout_requests(
    previous_passports: dict[str, Any],
    *,
    collected_at: str,
    stations: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Retry retained, temporarily non-final closeouts after station rollover.

    A paper position can disappear from active state before an official source
    publishes its final daily value.  Retaining the last passport without
    polling it again would silently strand accounting at PARTIAL forever.

    Only known publication-lag reasons are retried, and only when the station's
    civil day is proven complete.  Permanent identity conflicts, malformed
    passports, current/future days, and unknown timezones remain evidence gaps.
    """

    rows: list[dict[str, Any]] = []
    for key, raw in previous_passports.items():
        if not isinstance(raw, dict):
            continue
        if raw.get("status") == "PROVEN" and raw.get("source_finalized") is True:
            continue
        if str(raw.get("reason") or "") not in TRANSIENT_CLOSEOUT_REASONS:
            continue
        station_from_key, separator, date_from_key = str(key).partition("|")
        station = str(raw.get("station") or station_from_key or "").strip().upper()
        market_date = str(raw.get("market_date") or date_from_key or "").strip()
        if not separator or not re.fullmatch(r"[A-Z0-9]{3,5}", station):
            continue
        request = {
            field: raw.get(field)
            for field in (
                "source_kind", "settlement_source", "bucket_rule",
                "market_temperature_unit", "station_timezone",
                "request_origins", "control_case_ids", "observed_event_slugs",
            )
        }
        if raw.get("peak_profile_case_ids"):
            request["peak_profile_case_ids"] = raw["peak_profile_case_ids"]
        request.update({
            "station": station,
            "market_date": market_date,
            "retained_nonfinal_retry": True,
        })
        due = station_day_collection_due(
            request,
            collected_at=collected_at,
            stations=stations,
        )
        if due.get("status") != "PROVEN" or due.get("collection_due") is not True:
            continue
        if not request.get("station_timezone"):
            request["station_timezone"] = due.get("station_timezone")
        origins = set(request.get("request_origins") or [])
        origins.add("retained_nonfinal_retry")
        request["request_origins"] = sorted(origins)
        rows.append(request)
    return rows


def official_market_buckets(
    replay_reports: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Index official winning YES buckets from read-only market replays."""

    candidates: dict[str, list[dict[str, Any]]] = {}
    for report in replay_reports:
        summary = report.get("summary") if isinstance(report, dict) else {}
        for row in report.get("rows", []) if isinstance(report, dict) else []:
            if not isinstance(row, dict):
                continue
            if (
                row.get("side") != "BUY YES"
                or number(row.get("official_final_value_per_share")) != 1.0
                or row.get("outcome_truth_status") != "official_token_settlement"
            ):
                continue
            station = str(row.get("station") or "").upper()
            market_date = str(row.get("date") or "")
            bucket = str(row.get("bucket") or "")
            if station and market_date and bucket:
                candidates.setdefault(f"{station}|{market_date}", []).append({
                    "bucket": bucket,
                    "event_url": row.get("event_url"),
                    "report_generated_at_utc": (
                        summary.get("generated_at_utc")
                        if isinstance(summary, dict) else None
                    ),
                })

    result: dict[str, dict[str, Any]] = {}
    for key, rows in candidates.items():
        buckets = sorted({row["bucket"] for row in rows})
        result[key] = {
            "status": "PROVEN" if len(buckets) == 1 else "BROKEN",
            "official_market_bucket": buckets[0] if len(buckets) == 1 else None,
            "observed_winning_buckets": buckets,
            "event_urls": sorted({str(row.get("event_url") or "") for row in rows}),
            "report_generated_at_utc": max(
                (str(row.get("report_generated_at_utc") or "") for row in rows),
                default="",
            ) or None,
        }
    return result


def official_market_buckets_from_settlement_cache(
    passports: dict[str, dict[str, Any]],
    settlement_cache: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Index official winning YES labels for explicitly identified controls.

    The pair settlement cache is populated from the official Gamma event API.
    A control manifest must carry the exact event slug; city/date inference is
    deliberately not accepted here.  This lets late-resolving markets become
    provable without rewriting historical quote replays.
    """

    result: dict[str, dict[str, Any]] = {}
    for key, passport in passports.items():
        candidates: list[dict[str, Any]] = []
        for slug in passport.get("observed_event_slugs") or []:
            record = settlement_cache.get(str(slug))
            if not isinstance(record, dict) or record.get("resolution_status") != "resolved":
                continue
            for market in record.get("winning_yes_markets") or []:
                if not isinstance(market, dict):
                    continue
                label = str(market.get("label") or "")
                match = re.search(r"-?\d+(?:\.\d+)?", label)
                if not match:
                    continue
                candidates.append({
                    "bucket": match.group(0),
                    "event_url": f"https://polymarket.com/event/{slug}",
                    "checked_at_utc": record.get("checked_at_utc"),
                    "market_slug": market.get("market_slug"),
                })
        if not candidates:
            continue
        buckets = sorted({row["bucket"] for row in candidates})
        result[key] = {
            "status": "PROVEN" if len(buckets) == 1 else "BROKEN",
            "official_market_bucket": buckets[0] if len(buckets) == 1 else None,
            "observed_winning_buckets": buckets,
            "event_urls": sorted({row["event_url"] for row in candidates}),
            "market_slugs": sorted({
                str(row.get("market_slug") or "") for row in candidates
                if row.get("market_slug")
            }),
            "report_generated_at_utc": max(
                (str(row.get("checked_at_utc") or "") for row in candidates),
                default="",
            ) or None,
            "settlement_evidence_source": "official_gamma_event_settlement_cache",
        }
    return result


def merge_official_market_buckets(
    *indexes: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Merge independent official settlement evidence without hiding conflict."""

    merged: dict[str, list[dict[str, Any]]] = {}
    for index in indexes:
        for key, row in index.items():
            merged.setdefault(key, []).append(row)
    result: dict[str, dict[str, Any]] = {}
    for key, rows in merged.items():
        buckets = sorted({
            str(bucket)
            for row in rows
            for bucket in (row.get("observed_winning_buckets") or [])
            if str(bucket)
        })
        urls = sorted({
            str(url)
            for row in rows
            for url in (row.get("event_urls") or [])
            if str(url)
        })
        result[key] = {
            "status": "PROVEN" if len(buckets) == 1 else "BROKEN",
            "official_market_bucket": buckets[0] if len(buckets) == 1 else None,
            "observed_winning_buckets": buckets,
            "event_urls": urls,
            "report_generated_at_utc": max(
                (str(row.get("report_generated_at_utc") or "") for row in rows),
                default="",
            ) or None,
            "settlement_evidence_sources": sorted({
                str(row.get("settlement_evidence_source") or "market_replay_report")
                for row in rows
            }),
        }
    return result


def source_market_bucket(passport: dict[str, Any]) -> str | None:
    value = number(
        passport.get("market_contract_frozen_official_daily_max_market_unit")
    )
    if value is None:
        value = number(passport.get("market_contract_frozen_official_daily_max_c"))
    if value is None:
        value = number(passport.get("official_daily_max_market_unit"))
    if value is None:
        value = number(passport.get("official_daily_max_c"))
    if value is None:
        return None
    rule = str(passport.get("bucket_rule") or "")
    if rule == "one_decimal_floor":
        bucket = math.floor(value)
    else:
        bucket = math.floor(value + 0.5)
    return str(bucket)


def market_bucket_matches_source(
    passport: dict[str, Any], market_bucket: Any,
) -> bool:
    """Compare a provider value with the actual native market bucket.

    Numeric US Fahrenheit replay labels retain the lower bound of a two-degree
    range (``88`` means ``88-89°F``).  Celsius labels remain exact here; HKO's
    decimal-floor contract is already normalized by ``source_market_bucket``.
    """

    source_value = number(
        passport.get("market_contract_frozen_official_daily_max_market_unit")
    )
    if source_value is None:
        source_value = number(passport.get("official_daily_max_market_unit"))
    market_value = number(market_bucket)
    if source_value is None or market_value is None:
        return False
    if str(passport.get("market_temperature_unit") or "").upper() == "F":
        rounded = math.floor(source_value + 0.5)
        return market_value <= rounded <= market_value + 1.0
    return source_market_bucket(passport) == str(market_bucket)


def attach_market_settlement_reconciliation(
    passports: dict[str, dict[str, Any]],
    replay_reports: list[dict[str, Any]],
    settlement_cache: dict[str, Any] | None = None,
) -> dict[str, int]:
    market = merge_official_market_buckets(
        official_market_buckets(replay_reports),
        official_market_buckets_from_settlement_cache(
            passports, settlement_cache or {},
        ),
    )
    counts = {"proven": 0, "broken": 0, "no_evidence": 0}
    for key, passport in passports.items():
        if not passport.get("control_case_ids"):
            continue
        payout = market.get(key)
        source_bucket = source_market_bucket(passport)
        if payout is None:
            reconciliation = {
                "status": "NO_EVIDENCE",
                "reason": "official_market_payout_replay_missing",
                "official_source_bucket": source_bucket,
                "official_market_bucket": None,
            }
        elif payout.get("status") != "PROVEN":
            reconciliation = {
                **payout,
                "status": "BROKEN",
                "reason": "multiple_official_market_winning_buckets",
                "official_source_bucket": source_bucket,
            }
        elif passport.get("status") != "PROVEN" or source_bucket is None:
            reconciliation = {
                **payout,
                "status": "NO_EVIDENCE",
                "reason": "official_weather_final_missing",
                "official_source_bucket": source_bucket,
            }
        elif not market_bucket_matches_source(
            passport, payout.get("official_market_bucket")
        ):
            reconciliation = {
                **payout,
                "status": "BROKEN",
                "reason": "official_weather_bucket_differs_from_market_payout",
                "official_source_bucket": source_bucket,
            }
        else:
            reconciliation = {
                **payout,
                "status": "PROVEN",
                "reason": "official_weather_bucket_matches_market_payout",
                "official_source_bucket": source_bucket,
            }
            if (
                str(passport.get("market_temperature_unit") or "").upper()
                == "F"
                and number(payout.get("official_market_bucket")) is not None
            ):
                low = int(float(payout["official_market_bucket"]))
                reconciliation["official_market_bucket_contract"] = (
                    f"{low}-{low + 1}F"
                )
        reconciliation["decision_influence"] = False
        passport["market_settlement_reconciliation"] = reconciliation
        counts[reconciliation["status"].lower()] += 1
        passport["passport_sha256"] = canonical_hash(
            passport_identity_material(passport)
        )
    return counts


def separate_peak_profile_case_ids(passport: dict[str, Any]) -> None:
    """Keep forward timing evidence out of market-settlement accounting.

    The first canary briefly used the legacy control-case field for peak
    backfill rows.  Move those explicit IDs to their observation-only field so
    retained passports self-heal without rewriting or deleting old journal
    events.  Genuine screenshot control IDs remain untouched.
    """

    control_ids = {
        str(value)
        for value in (passport.get("control_case_ids") or [])
        if str(value)
    }
    peak_ids = {
        str(value)
        for value in (passport.get("peak_profile_case_ids") or [])
        if str(value)
    }
    moved = {value for value in control_ids if value.startswith("PEAK_PROFILE_")}
    passport["control_case_ids"] = sorted(control_ids - moved)
    passport["peak_profile_case_ids"] = sorted(peak_ids | moved)
    if not passport["control_case_ids"]:
        origins = {
            str(value)
            for value in (passport.get("request_origins") or [])
            if str(value)
        }
        if passport["peak_profile_case_ids"]:
            origins.discard("control_manifest")
            origins.add("peak_timing_profile")
        passport["request_origins"] = sorted(origins)
        # Reconciliation is derived from a real market control.  A stale
        # value left by the first peak-backfill canary is not evidence and
        # must not keep a profile-only passport falsely red.
        passport.pop("market_settlement_reconciliation", None)


def base_passport(request: dict[str, Any], *, collected_at: str) -> dict[str, Any]:
    return {
        "schema_version": PASSPORT_SCHEMA_VERSION,
        "station": request["station"],
        "market_date": request["market_date"],
        "source_kind": request["source_kind"],
        "settlement_source": request.get("settlement_source"),
        "bucket_rule": request.get("bucket_rule"),
        "market_temperature_unit": request.get("market_temperature_unit"),
        "request_origins": request.get("request_origins", ["paper_position"]),
        "control_case_ids": request.get("control_case_ids", []),
        "peak_profile_case_ids": request.get("peak_profile_case_ids", []),
        "observed_event_slugs": request.get("observed_event_slugs", []),
        "collected_at_utc": collected_at,
        "status": "NO_EVIDENCE",
        "reason": "source_not_collected",
        "official_daily_max_c": None,
        "official_daily_max_market_unit": None,
        "official_daily_max_native": None,
        "official_source_unit": None,
        "source_finalized": False,
        "date_aligned": False,
        "station_aligned": False,
        "decision_influence": False,
        "safety": SAFETY,
    }


def needs_native_unit_repair(passport: dict[str, Any] | None) -> bool:
    row = passport if isinstance(passport, dict) else {}
    return bool(
        row.get("source_kind") == "wu_daily_history"
        and str(row.get("market_temperature_unit") or "").upper() == "F"
        and row.get("status") == "PROVEN"
        and (
            number(row.get("official_daily_max_market_unit")) is None
            or str(row.get("official_source_unit") or "").upper() != "F"
        )
    )


def needs_wu_web_source_repair(passport: dict[str, Any] | None) -> bool:
    """Identify legacy WU daily-summary finals that need source-aligned replay."""

    row = passport if isinstance(passport, dict) else {}
    legacy_web_proxy = bool(
        row.get("source_kind") == "wu_daily_history"
        and row.get("status") == "PROVEN"
        and row.get("official_source_family")
        != "wu_web_history_station_observations"
    )
    settlement_identity_contract = bool(
        row.get("source_kind") == "wu_daily_history"
        and row.get("status") == "PROVEN"
        and row.get("settlement_query_contract_version")
        != wu_settlement_query_contract_version(
            str(row.get("station") or "")
        )
    )
    settlement_identity_broken = bool(
        row.get("source_kind") == "wu_daily_history"
        and row.get("status") == "PROVEN"
        and row.get("settlement_source_identity_status") == "BROKEN"
    )
    return (
        legacy_web_proxy
        or settlement_identity_contract
        or settlement_identity_broken
    )


def wu_settlement_query_contract_version(station: str) -> str:
    """Return the station-specific identity contract for WU closeouts."""

    if str(station or "").strip().upper() == "ZGSZ":
        return "declared_wu_history_page_backend_plus_physical_station_v3"
    return "declared_wu_history_page_v1"


def wu_web_source_repair_requests(
    previous_passports: dict[str, Any],
) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    for key, raw in previous_passports.items():
        if not needs_wu_web_source_repair(raw):
            continue
        station, separator, market_date = str(key).partition("|")
        if not separator or not station or not market_date:
            continue
        requests.append({
            "station": station.upper(),
            "market_date": market_date,
            "source_kind": "wu_daily_history",
            "settlement_source": raw.get("settlement_source"),
            "bucket_rule": raw.get("bucket_rule"),
            "market_temperature_unit": raw.get("market_temperature_unit"),
            "wu_web_source_repair": True,
        })
    return requests


def needs_wu_peak_timing_enrichment(passport: dict[str, Any] | None) -> bool:
    """Identify valid WU finals that predate retained official peak timing."""

    row = passport if isinstance(passport, dict) else {}
    detail = row.get("source_detail") if isinstance(row.get("source_detail"), dict) else {}
    web = (
        detail.get("wu_web_history_observation")
        if isinstance(detail.get("wu_web_history_observation"), dict)
        else {}
    )
    return bool(
        row.get("source_kind") == "wu_daily_history"
        and row.get("status") == "PROVEN"
        and row.get("source_finalized") is True
        and row.get("official_source_family")
        == "wu_web_history_station_observations"
        and row.get("settlement_source_identity_status") == "PROVEN"
        and not web.get("first_daily_max_local_time")
    )


def wu_peak_timing_enrichment_requests(
    previous_passports: dict[str, Any],
    *,
    limit: int = WU_PEAK_TIMING_ENRICHMENT_BATCH,
) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    for key in sorted(previous_passports):
        raw = previous_passports[key]
        if not needs_wu_peak_timing_enrichment(raw):
            continue
        station, separator, market_date = str(key).partition("|")
        if not separator or not station or not market_date:
            continue
        requests.append({
            "station": station.upper(),
            "market_date": market_date,
            "source_kind": "wu_daily_history",
            "settlement_source": raw.get("settlement_source"),
            "bucket_rule": raw.get("bucket_rule"),
            "market_temperature_unit": raw.get("market_temperature_unit"),
            "wu_peak_timing_enrichment": True,
        })
        if len(requests) >= max(0, limit):
            break
    return requests


def needs_station_peak_timing_enrichment(
    passport: dict[str, Any] | None,
) -> bool:
    """Find finalized NOAA/HKO rows missing their station-specific peak time."""

    row = passport if isinstance(passport, dict) else {}
    detail = row.get("source_detail") if isinstance(row.get("source_detail"), dict) else {}
    source_kind = row.get("source_kind")
    source_identity_proven = bool(
        source_kind in {"noaa_wrh_timeseries", "hko_daily_extract"}
        and row.get("date_aligned") is True
        and row.get("station_aligned") is True
    )
    return bool(
        source_identity_proven
        and row.get("status") == "PROVEN"
        and row.get("source_finalized") is True
        and not detail.get("first_daily_max_local_time")
    )


def station_peak_timing_enrichment_requests(
    previous_passports: dict[str, Any],
    *,
    limit: int = STATION_PEAK_TIMING_ENRICHMENT_BATCH,
) -> list[dict[str, Any]]:
    """Bound refreshes that can add NOAA/HKO timing without changing finals."""

    requests: list[dict[str, Any]] = []
    for key in sorted(previous_passports):
        raw = previous_passports[key]
        if not needs_station_peak_timing_enrichment(raw):
            continue
        station, separator, market_date = str(key).partition("|")
        if not separator or not station or not market_date:
            continue
        requests.append({
            "station": station.upper(),
            "market_date": market_date,
            "source_kind": raw.get("source_kind"),
            "settlement_source": raw.get("settlement_source"),
            "bucket_rule": raw.get("bucket_rule"),
            "market_temperature_unit": raw.get("market_temperature_unit"),
            "station_peak_timing_enrichment": True,
        })
        if len(requests) >= max(0, limit):
            break
    return requests


def native_unit_repair_requests(
    previous_passports: dict[str, Any],
) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    for key, raw in previous_passports.items():
        if not needs_native_unit_repair(raw):
            continue
        station, separator, market_date = str(key).partition("|")
        if not separator or not station or not market_date:
            continue
        requests.append(
            {
                "station": station.upper(),
                "market_date": market_date,
                "source_kind": "wu_daily_history",
                "settlement_source": raw.get("settlement_source"),
                "bucket_rule": raw.get("bucket_rule"),
                "market_temperature_unit": "F",
                "native_unit_repair": True,
            }
        )
    return requests


def finalized_passport(
    request: dict[str, Any],
    *,
    collected_at: str,
    value_c: float,
    value_market_unit: float | None = None,
    source_unit: str | None = None,
    source_url: str,
    source_observed_at: Any,
    source_payload_hash: str,
    detail: dict[str, Any],
) -> dict[str, Any]:
    passport = {
        **base_passport(request, collected_at=collected_at),
        "status": "PROVEN",
        "reason": "official_station_date_daily_max_finalized",
        "official_daily_max_c": value_c,
        "official_daily_max_market_unit": (
            value_c if value_market_unit is None else value_market_unit
        ),
        "official_daily_max_native": (
            value_c if value_market_unit is None else value_market_unit
        ),
        "official_source_unit": source_unit or "C",
        "source_finalized": True,
        "date_aligned": True,
        "station_aligned": True,
        "source_url": source_url,
        "source_observed_at": source_observed_at,
        "source_payload_sha256": source_payload_hash,
        "source_detail": detail,
    }
    return freeze_market_contract_evidence(passport, frozen_at=collected_at)


def freeze_market_contract_evidence(
    passport: dict[str, Any],
    *,
    frozen_at: str,
) -> dict[str, Any]:
    """Stamp the first proven provider value used by the market contract.

    Polymarket weather contracts explicitly disregard provider revisions made
    after the value is initially published.  The frozen fields therefore form
    an immutable settlement boundary.  Later provider values remain evidence,
    but cannot silently replace this boundary.
    """

    if not (
        passport.get("status") == "PROVEN"
        and passport.get("source_finalized") is True
        and number(passport.get("official_daily_max_c")) is not None
    ):
        return passport
    passport.setdefault(
        "market_contract_freeze_policy",
        "first_published_value_no_later_revisions",
    )
    passport.setdefault(
        "market_contract_freeze_evidence_basis",
        "first_proven_provider_value_observed_by_collector",
    )
    passport.setdefault(
        "market_contract_initial_publication_status",
        "NO_EVIDENCE",
    )
    passport.setdefault("market_contract_frozen_at_utc", frozen_at)
    passport.setdefault(
        "market_contract_frozen_official_daily_max_c",
        passport.get("official_daily_max_c"),
    )
    passport.setdefault(
        "market_contract_frozen_official_daily_max_market_unit",
        passport.get("official_daily_max_market_unit"),
    )
    passport.setdefault(
        "market_contract_frozen_official_daily_max_native",
        passport.get("official_daily_max_native"),
    )
    passport.setdefault(
        "market_contract_frozen_source_payload_sha256",
        passport.get("source_payload_sha256"),
    )
    passport.setdefault(
        "market_contract_frozen_source_observed_at",
        passport.get("source_observed_at"),
    )
    return passport


def attach_collector_first_seen_transition(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
    *,
    collected_at: str,
) -> dict[str, Any]:
    """Record a bounded nonfinal-to-final polling transition.

    This proves when our collector first saw a final within a bounded interval.
    It deliberately does *not* claim the provider's exact initial publication
    timestamp, so ``market_contract_initial_publication_status`` remains
    ``NO_EVIDENCE`` unless a provider-native publication proof exists.
    """

    prior = previous if isinstance(previous, dict) else {}
    same_identity = all(
        str(prior.get(field) or "") == str(current.get(field) or "")
        for field in ("station", "market_date", "source_kind")
    )
    if not (
        same_identity
        and prior.get("status") != "PROVEN"
        and str(prior.get("reason") or "") in NONFINAL_PUBLICATION_REASONS
        and current.get("status") == "PROVEN"
        and current.get("source_finalized") is True
    ):
        return current
    try:
        before = datetime.fromisoformat(
            str(prior.get("collected_at_utc") or "").replace("Z", "+00:00")
        )
        after = datetime.fromisoformat(collected_at.replace("Z", "+00:00"))
        if before.tzinfo is None:
            before = before.replace(tzinfo=timezone.utc)
        if after.tzinfo is None:
            after = after.replace(tzinfo=timezone.utc)
        gap_minutes = (after - before).total_seconds() / 60.0
    except ValueError:
        return current
    if not 0.0 <= gap_minutes <= FIRST_SEEN_MAX_GAP_MINUTES:
        return current
    current["collector_first_seen_final_transition_status"] = "PROVEN"
    current["collector_first_seen_final_transition"] = {
        "nonfinal_observed_at_utc": before.astimezone(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "nonfinal_reason": prior.get("reason"),
        "final_first_seen_at_utc": after.astimezone(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "polling_gap_minutes": round(gap_minutes, 3),
        "maximum_proven_gap_minutes": FIRST_SEEN_MAX_GAP_MINUTES,
        "provider_exact_publication_time_proven": False,
        "decision_influence": False,
    }
    return current


def preserve_finalized_evidence(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
    *,
    collected_at: str,
) -> dict[str, Any]:
    """Keep a proven station-day final across transient refresh failures.

    Official closeouts are durable evidence.  A later provider outage,
    current-day-shaped response, or missing row must be retained as a refresh
    observation, but it cannot erase an already proven result.  A later
    *proven* provider revision is retained as a non-decision observation and
    cannot replace the first published value used by the market contract.
    """

    prior = previous if isinstance(previous, dict) else {}
    same_identity = all(
        str(prior.get(field) or "") == str(current.get(field) or "")
        for field in ("station", "market_date", "source_kind")
    )
    prior_proven = bool(
        same_identity
        and prior.get("status") == "PROVEN"
        and prior.get("source_finalized") is True
        and number(prior.get("official_daily_max_c")) is not None
    )
    current_proven = bool(
        current.get("status") == "PROVEN"
        and current.get("source_finalized") is True
        and number(current.get("official_daily_max_c")) is not None
    )

    if not prior_proven:
        current = freeze_market_contract_evidence(current, frozen_at=collected_at)
        return attach_collector_first_seen_transition(
            current,
            prior,
            collected_at=collected_at,
        )

    retained = {
        key: value for key, value in prior.items() if key != "passport_sha256"
    }
    retained.update({
        "schema_version": PASSPORT_SCHEMA_VERSION,
        "collected_at_utc": collected_at,
    })
    retained = freeze_market_contract_evidence(
        retained,
        frozen_at=str(prior.get("collected_at_utc") or collected_at),
    )
    for field in (
        "request_origins", "control_case_ids", "peak_profile_case_ids",
        "observed_event_slugs",
    ):
        retained[field] = sorted(
            {
                str(value)
                for value in (
                    list(retained.get(field) or []) + list(current.get(field) or [])
                )
                if str(value)
            }
        )
    for field in (
        "settlement_source",
        "bucket_rule",
        "market_temperature_unit",
    ):
        if retained.get(field) in (None, "") and current.get(field) not in (None, ""):
            retained[field] = current[field]
    if isinstance(current.get("market_settlement_reconciliation"), dict):
        # Reconciliation is derived evidence, but dropping it during journal
        # recovery makes an unchanged passport look new on every polling
        # cycle.  Keep the latest derived value; build() will recompute it from
        # the configured replay reports before publication.
        retained["market_settlement_reconciliation"] = dict(
            current["market_settlement_reconciliation"]
        )

    if current_proven:
        frozen_c = number(
            retained.get("market_contract_frozen_official_daily_max_c")
        )
        current_c = number(current.get("official_daily_max_c"))
        if frozen_c == current_c:
            # Older passport schemas stored only Celsius.  Filling the absent
            # native/market-unit representation of the same Celsius value is
            # evidence enrichment, not a provider revision.
            enrichment_fields = (
                (
                    "market_contract_frozen_official_daily_max_market_unit",
                    "official_daily_max_market_unit",
                ),
                (
                    "market_contract_frozen_official_daily_max_native",
                    "official_daily_max_native",
                ),
            )
            for frozen_field, current_field in enrichment_fields:
                if (
                    number(retained.get(frozen_field)) is None
                    and number(current.get(current_field)) is not None
                ):
                    retained[frozen_field] = current[current_field]
                if (
                    number(retained.get(current_field)) is None
                    and number(current.get(current_field)) is not None
                ):
                    retained[current_field] = current[current_field]
            if not retained.get("official_source_unit") and current.get(
                "official_source_unit"
            ):
                retained["official_source_unit"] = current["official_source_unit"]
            # Exact event identity is evidence enrichment of the same frozen
            # provider value.  Journal replay must be able to learn it from a
            # later event, while a normal refresh without that historical
            # contract must never erase it again.
            if current.get("settlement_source_identity_status") == "PROVEN":
                for field in (
                    "settlement_source_identity_status",
                    "settlement_source_identity_reason",
                    "settlement_source_contract_hash",
                    "settlement_source_event_slug",
                    "settlement_source_contract_fetched_at_utc",
                    "settlement_source_identity_decision_influence",
                ):
                    if current.get(field) is not None:
                        retained[field] = current[field]
            retained_detail = (
                dict(retained.get("source_detail"))
                if isinstance(retained.get("source_detail"), dict)
                else {}
            )
            current_detail = (
                current.get("source_detail")
                if isinstance(current.get("source_detail"), dict)
                else {}
            )
            retained_web = (
                retained_detail.get("wu_web_history_observation")
                if isinstance(retained_detail.get("wu_web_history_observation"), dict)
                else {}
            )
            current_web = (
                current_detail.get("wu_web_history_observation")
                if isinstance(current_detail.get("wu_web_history_observation"), dict)
                else {}
            )
            if (
                not retained_web.get("first_daily_max_local_time")
                and current_web.get("first_daily_max_local_time")
            ):
                retained_detail["wu_web_history_observation"] = dict(current_web)
                retained["source_detail"] = retained_detail
                retained["wu_peak_timing_enrichment_status"] = "PROVEN"
            if (
                not retained_detail.get("first_daily_max_local_time")
                and current_detail.get("first_daily_max_local_time")
                and current_detail.get("peak_timing_status") == "PROVEN"
            ):
                for field in (
                    "first_daily_max_local_time",
                    "first_daily_max_observation_local",
                    "first_daily_max_observation_utc",
                    "peak_timing_source",
                    "peak_timing_status",
                    "peak_timing_station",
                    "nearby_aviation_reference_excluded",
                ):
                    if current_detail.get(field) is not None:
                        retained_detail[field] = current_detail[field]
                retained["source_detail"] = retained_detail
                retained["station_peak_timing_enrichment_status"] = "PROVEN"
        frozen_values = (
            number(retained.get("market_contract_frozen_official_daily_max_c")),
            number(retained.get(
                "market_contract_frozen_official_daily_max_market_unit"
            )),
            number(retained.get("market_contract_frozen_official_daily_max_native")),
        )
        current_market_unit = number(current.get("official_daily_max_market_unit"))
        current_native = number(current.get("official_daily_max_native"))
        if frozen_c == current_c:
            if current_market_unit is None:
                current_market_unit = frozen_values[1]
            if current_native is None:
                current_native = frozen_values[2]
        current_values = (current_c, current_market_unit, current_native)
        if frozen_values != current_values:
            observation = {
                "observed_at_utc": collected_at,
                "official_daily_max_c": current.get("official_daily_max_c"),
                "official_daily_max_market_unit": current.get(
                    "official_daily_max_market_unit"
                ),
                "official_daily_max_native": current.get(
                    "official_daily_max_native"
                ),
                "official_source_unit": current.get("official_source_unit"),
                "source_observed_at": current.get("source_observed_at"),
                "source_payload_sha256": current.get("source_payload_sha256"),
                "source_url": current.get("source_url"),
                "source_detail": current.get("source_detail"),
                "decision_influence": False,
            }
            observations = list(
                retained.get("official_source_revision_observations") or []
            )
            revision_key = (
                current_values,
                str(observation.get("official_source_unit") or ""),
            )
            known = {
                (
                    (
                        number(row.get("official_daily_max_c")),
                        number(row.get("official_daily_max_market_unit")),
                        number(row.get("official_daily_max_native")),
                    ),
                    str(row.get("official_source_unit") or ""),
                )
                for row in observations
                if isinstance(row, dict)
            }
            if revision_key not in known:
                observations.append(observation)
                retained["latest_refresh_observation"] = {
                    "checked_at_utc": collected_at,
                    "status": "PROVEN",
                    "reason": "later_source_revision_retained_without_contract_effect",
                    "revised_official_daily_max_c": current.get(
                        "official_daily_max_c"
                    ),
                    "decision_influence": False,
                }
            retained["official_source_revision_observations"] = observations
            retained["market_contract_revision_ignored"] = True
        return retained

    retained.update({
        "finalization_monotonic_preserved": True,
        "latest_refresh_observation": {
            "checked_at_utc": collected_at,
            "status": current.get("status"),
            "reason": current.get("reason"),
            "date_aligned": current.get("date_aligned"),
            "station_aligned": current.get("station_aligned"),
            "source_error": current.get("source_error"),
        },
    })
    return retained


def collect_wu_web_history_observations(
    station: str,
    market_date: str,
    *,
    market_unit: str,
    api_key: str,
    opener: Callable[..., Any],
    query_role: str = "settlement",
) -> dict[str, Any]:
    """Collect the station observations rendered by WU's history surface.

    The separate daily-summary endpoint is retained as comparison evidence,
    but is not interchangeable with this airport observation series.
    """

    meta = WU_META.get(station)
    if not isinstance(meta, dict):
        return {
            "status": "NO_EVIDENCE",
            "reason": "wu_web_station_registry_missing",
        }
    timezone_name = str(meta.get("timezone") or "")
    if not timezone_name:
        return {
            "status": "NO_EVIDENCE",
            "reason": "wu_web_station_timezone_missing",
        }
    if not str(api_key or "").strip():
        return {
            "status": "NO_EVIDENCE",
            "reason": "wu_web_history_api_key_missing",
        }
    units = api_units_for_market_unit(market_unit)
    params = {
        "apiKey": api_key,
        "units": units,
        "startDate": market_date.replace("-", ""),
        "endDate": market_date.replace("-", ""),
    }
    if query_role not in {"settlement", "physical_airport"}:
        return {
            "status": "BROKEN",
            "reason": "wu_web_history_query_role_invalid",
            "query_role": query_role,
        }
    # Settlement reproduces the backend used by the market's declared WU page.
    # Physical-airport context follows the airport geocode and is never
    # interchangeable with settlement truth for a declared divergent station.
    base_url = (
        settlement_observation_url(meta, "historical")
        if query_role == "settlement"
        else observation_url(meta, "historical")
    )
    fetch_url = f"{base_url}?{urllib.parse.urlencode(params)}"
    public_url = (
        f"{base_url}?"
        + urllib.parse.urlencode({
            **params,
            "apiKey": "<redacted>",
        })
    )
    try:
        with opener(fetch_url, timeout=20) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return {
            "status": "NO_EVIDENCE",
            "reason": "wu_web_history_fetch_failed",
            "source_error": f"{type(exc).__name__}:{exc}",
            "source_url": public_url,
        }
    observations = raw.get("observations") if isinstance(raw, dict) else None
    if not isinstance(observations, list):
        return {
            "status": "NO_EVIDENCE",
            "reason": "wu_web_history_observations_missing",
            "source_url": public_url,
            "source_payload_sha256": canonical_hash(raw),
        }
    scoped: list[dict[str, Any]] = []
    for observation in observations:
        if not isinstance(observation, dict):
            continue
        valid_time = number(observation.get("valid_time_gmt"))
        if valid_time is None:
            continue
        local_date = datetime.fromtimestamp(
            valid_time, timezone.utc
        ).astimezone(ZoneInfo(timezone_name)).date().isoformat()
        if local_date == market_date:
            scoped.append(observation)
    temperatures = [
        value
        for value in (number(row.get("temp")) for row in scoped)
        if value is not None
    ]
    if not temperatures:
        return {
            "status": "NO_EVIDENCE",
            "reason": "wu_web_history_station_day_empty",
            "source_url": public_url,
            "source_payload_sha256": canonical_hash(raw),
            "observation_count": len(scoped),
        }
    native_max = max(temperatures)
    value_c = (
        (native_max - 32.0) * 5.0 / 9.0
        if market_unit == "F"
        else native_max
    )
    timestamps = sorted(
        int(value)
        for value in (number(row.get("valid_time_gmt")) for row in scoped)
        if value is not None
    )
    peak_timestamps = sorted(
        int(valid_time)
        for row in scoped
        if number(row.get("temp")) == native_max
        for valid_time in [number(row.get("valid_time_gmt"))]
        if valid_time is not None
    )
    first_peak_utc = (
        datetime.fromtimestamp(peak_timestamps[0], timezone.utc)
        if peak_timestamps else None
    )
    first_peak_local = (
        first_peak_utc.astimezone(ZoneInfo(timezone_name))
        if first_peak_utc is not None else None
    )
    names = sorted({
        str(row.get("obs_name") or "").strip()
        for row in scoped
        if str(row.get("obs_name") or "").strip()
    })
    observation_ids = sorted({
        str(row.get("obs_id") or "").strip()
        for row in scoped
        if str(row.get("obs_id") or "").strip()
    })
    observation_keys = sorted({
        str(row.get("key") or "").strip()
        for row in scoped
        if str(row.get("key") or "").strip()
    })
    expected_name_key = (
        "settlement_expected_observation_name"
        if query_role == "settlement"
        else "physical_expected_observation_name"
    )
    expected_id_key = (
        "settlement_expected_observation_id"
        if query_role == "settlement"
        else "physical_expected_observation_id"
    )
    expected_name = str(meta.get(expected_name_key) or "").strip()
    expected_id = str(meta.get(expected_id_key) or station).strip()
    identity_fields_complete = all(
        str(row.get("obs_id") or "").strip()
        and str(row.get("key") or "").strip()
        and str(row.get("obs_name") or "").strip()
        for row in scoped
    )
    query_matches_registry = bool(
        identity_fields_complete
        and observation_ids == [expected_id]
        and observation_keys == [expected_id]
        and len(names) == 1
        and (not expected_name or names == [expected_name])
    )
    return {
        "status": "PROVEN" if query_matches_registry else "NO_EVIDENCE",
        "reason": (
            "wu_web_history_station_day_observations_collected"
            if query_matches_registry else
            "wu_web_history_station_identity_not_exact"
        ),
        "official_source_family": "wu_web_history_station_observations",
        "value_c": value_c,
        "value_market_unit": native_max,
        "source_unit": market_unit,
        "source_url": public_url,
        "source_observed_at": (
            datetime.fromtimestamp(timestamps[-1], timezone.utc).isoformat(
                timespec="seconds"
            )
            if timestamps else None
        ),
        "source_payload_sha256": canonical_hash(raw),
        "observation_count": len(scoped),
        "observation_names": names,
        "observation_ids": observation_ids,
        "observation_keys": observation_keys,
        "first_observation_utc": (
            datetime.fromtimestamp(timestamps[0], timezone.utc).isoformat(
                timespec="seconds"
            )
            if timestamps else None
        ),
        "last_observation_utc": (
            datetime.fromtimestamp(timestamps[-1], timezone.utc).isoformat(
                timespec="seconds"
            )
            if timestamps else None
        ),
        "first_daily_max_observation_utc": (
            first_peak_utc.isoformat(timespec="seconds")
            if first_peak_utc is not None else None
        ),
        "first_daily_max_observation_local": (
            first_peak_local.isoformat(timespec="seconds")
            if first_peak_local is not None else None
        ),
        "first_daily_max_local_time": (
            first_peak_local.strftime("%H:%M")
            if first_peak_local is not None else None
        ),
        "daily_max_observation_count": len(peak_timestamps),
        "target_local_date": market_date,
        "station_timezone": timezone_name,
        "query_units": units,
        "query_role": query_role,
        "station_query_identity": (
            f"location:{meta.get('settlement_location_id')}"
            if query_role == "settlement"
            and meta.get("settlement_location_id")
            else f"geocode:{meta.get('latitude')},{meta.get('longitude')}"
            if meta.get("latitude") and meta.get("longitude")
            else f"location:{meta.get('location_id')}"
        ),
        "operational_station_query_identity": (
            f"geocode:{meta.get('latitude')},{meta.get('longitude')}"
            if meta.get("latitude") and meta.get("longitude")
            else f"location:{meta.get('location_id')}"
        ),
        "settlement_declared_page_url": meta.get("settlement_page_url"),
        "settlement_query_contract_version": (
            wu_settlement_query_contract_version(station)
        ),
        "settlement_query_matches_registry": query_matches_registry,
        "settlement_source_identity_status": (
            "PROVEN" if query_matches_registry else "NO_EVIDENCE"
        ) if query_role == "settlement" else None,
        "settlement_source_identity_reason": (
            "declared_wu_history_page_backend_identity_matched"
            if query_matches_registry else
            "declared_wu_history_page_observation_identity_unproven"
        ) if query_role == "settlement" else None,
        "physical_station_identity_status": (
            "PROVEN" if query_matches_registry else "NO_EVIDENCE"
        ) if query_role == "physical_airport" else None,
        "physical_station_identity_reason": (
            "physical_airport_observation_identity_matched"
            if query_matches_registry else
            "physical_airport_observation_identity_unproven"
        ) if query_role == "physical_airport" else None,
        "physical_settlement_role_divergence_declared": (
            str(meta.get("physical_settlement_role_divergence") or "").lower()
            == "true"
        ),
        "wu_registry_sha256": file_hash(
            Path(observation_url.__code__.co_filename).resolve()
        ),
    }


def collect_wu(
    request: dict[str, Any],
    *,
    collected_at: str,
    stations: dict[str, Any],
    wu_source: Any,
    web_opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    passport = base_passport(request, collected_at=collected_at)
    station = request["station"]
    config = stations.get(station)
    if not isinstance(config, dict):
        return {**passport, "reason": "station_missing_from_executor_registry"}
    market_unit = wu_market_unit(
        station, config, request.get("market_temperature_unit")
    )
    entry: dict[str, Any] | None = None
    daily_error: str | None = None
    try:
        if market_unit == "F":
            dedicated = getattr(
                wu_source, "fetch_wu_daily_history_summary_for_units", None
            )
            if callable(dedicated):
                raw = dedicated(station, api_units_for_market_unit(market_unit))
            else:
                params = {
                    "apiKey": wu_source.WU_HISTORY_API_KEY,
                    "icaoCode": station,
                    "units": api_units_for_market_unit(market_unit),
                    "language": "en-US",
                    "format": "json",
                }
                url = f"{wu_source.WU_HISTORY_API_URL}?{urllib.parse.urlencode(params)}"
                with urllib.request.urlopen(url, timeout=20) as response:
                    raw = json.loads(response.read().decode("utf-8"))
        else:
            raw = wu_source.fetch_wu_daily_history_summary(station)
        entry = wu_source.build_wu_history_confirm_entry(
            station,
            config,
            raw,
            target_local_date=request["market_date"],
            now_utc=datetime.now(timezone.utc),
        )
        entry = normalize_history_entry(entry, market_unit=market_unit)
    except Exception as exc:  # source failure must become evidence, not a crash
        daily_error = f"{type(exc).__name__}:{exc}"
    detail = {
        key: entry.get(key)
        for key in (
            "target_local_date",
            "current_local_date",
            "source_row_valid_local",
            "source_row_valid_utc",
            "source_summary_min_c",
            "source_summary_max_native",
            "source_summary_min_native",
            "source_summary_max_market_unit",
            "source_summary_min_market_unit",
            "source_summary_unit",
            "source_query_units",
            "source_summary_bucket",
            "source_summary_bucket_market_unit",
            "confirm_status",
            "fetched_at_utc",
        )
    } if entry is not None else {}
    maximum = number(entry.get("source_summary_max_c")) if entry else None
    aligned = bool(
        entry is not None
        and str(entry.get("icao") or "").upper() == station
        and str(entry.get("target_local_date") or "") == request["market_date"]
    )
    if web_opener is not None:
        web = collect_wu_web_history_observations(
            station,
            request["market_date"],
            market_unit=market_unit,
            api_key=str(getattr(wu_source, "WU_HISTORY_API_KEY", "")),
            opener=web_opener,
        )
        physical_airport = None
        if (
            str(WU_META.get(station, {}).get(
                "physical_settlement_role_divergence"
            ) or "").lower()
            == "true"
        ):
            physical_airport = collect_wu_web_history_observations(
                station,
                request["market_date"],
                market_unit=market_unit,
                api_key=str(getattr(wu_source, "WU_HISTORY_API_KEY", "")),
                opener=web_opener,
                query_role="physical_airport",
            )
        detail["wu_daily_summary_observation"] = {
            "status": "PROVEN" if entry is not None else "NO_EVIDENCE",
            "reason": (
                "wu_daily_summary_collected"
                if entry is not None
                else "wu_daily_summary_fetch_failed"
            ),
            "source_summary_max_c": maximum,
            "source_summary_max_market_unit": (
                entry.get("source_summary_max_market_unit") if entry else None
            ),
            "source_summary_unit": (
                entry.get("source_summary_unit") if entry else None
            ),
            "source_payload_sha256": (
                canonical_hash(entry) if entry is not None else None
            ),
            "source_error": daily_error,
            "decision_influence": False,
        }
        detail["wu_web_history_observation"] = {
            key: value
            for key, value in web.items()
            if key not in {"value_c", "value_market_unit"}
        }
        if physical_airport is not None:
            detail["physical_airport_history_observation"] = {
                **{
                    key: value
                    for key, value in physical_airport.items()
                    if key not in {"value_c", "value_market_unit"}
                },
                "physical_airport_daily_max_c": physical_airport.get(
                    "value_c"
                ),
                "physical_airport_daily_max_market_unit": (
                    physical_airport.get("value_market_unit")
                ),
                "decision_influence": False,
            }
        if web.get("status") != "PROVEN":
            return {
                **passport,
                "reason": str(web.get("reason") or "wu_web_history_missing"),
                "date_aligned": True,
                "station_aligned": True,
                "source_url": web.get("source_url"),
                "source_observed_at": web.get("source_observed_at"),
                "source_payload_sha256": web.get("source_payload_sha256"),
                "source_error": web.get("source_error"),
                "source_detail": detail,
            }
        web_c = number(web.get("value_c"))
        web_market = number(web.get("value_market_unit"))
        detail["source_selection"] = {
            "selected": "wu_web_history_station_observations",
            "daily_summary_retained_as_observation": True,
            "daily_summary_disagrees": (
                None
                if entry is None
                else web_market
                != number(entry.get("source_summary_max_market_unit"))
            ),
            "decision_influence": False,
        }
        result = finalized_passport(
            request,
            collected_at=collected_at,
            value_c=float(web_c),
            value_market_unit=web_market,
            source_unit=str(web.get("source_unit") or market_unit),
            source_url=str(web.get("source_url") or ""),
            source_observed_at=web.get("source_observed_at"),
            source_payload_hash=str(web.get("source_payload_sha256") or ""),
            detail=detail,
        )
        result["official_source_family"] = (
            "wu_web_history_station_observations"
        )
        result["settlement_query_contract_version"] = web.get(
            "settlement_query_contract_version"
        )
        result["settlement_source_identity_status"] = web.get(
            "settlement_source_identity_status"
        )
        result["settlement_source_identity_reason"] = web.get(
            "settlement_source_identity_reason"
        )
        result["settlement_source_observation_names"] = web.get(
            "observation_names"
        )
        result["settlement_source_observation_ids"] = web.get(
            "observation_ids"
        )
        result["operational_station_query_identity"] = web.get(
            "operational_station_query_identity"
        )
        if physical_airport is not None:
            physical_status = physical_airport.get(
                "physical_station_identity_status"
            )
            settlement_status = web.get("settlement_source_identity_status")
            role_separation_proven = bool(
                physical_airport.get("status") == "PROVEN"
                and web.get("status") == "PROVEN"
                and physical_status == "PROVEN"
                and settlement_status == "PROVEN"
                and physical_airport.get("station_query_identity")
                != web.get("station_query_identity")
            )
            result["settlement_backend_query_identity"] = web.get(
                "station_query_identity"
            )
            result["physical_station_query_identity"] = physical_airport.get(
                "station_query_identity"
            )
            result["physical_station_identity_status"] = physical_status
            result["physical_station_identity_reason"] = physical_airport.get(
                "physical_station_identity_reason"
            )
            result["physical_airport_daily_max_c"] = physical_airport.get(
                "value_c"
            )
            result["physical_airport_daily_max_market_unit"] = (
                physical_airport.get("value_market_unit")
            )
            settlement_c = number(web.get("value_c"))
            physical_c = number(physical_airport.get("value_c"))
            result["physical_settlement_delta_c"] = (
                settlement_c - physical_c
                if settlement_c is not None and physical_c is not None
                else None
            )
            result["physical_settlement_role_separation_status"] = (
                "PROVEN" if role_separation_proven else "NO_EVIDENCE"
            )
            result["physical_settlement_role_separation_reason"] = (
                "divergent_physical_and_settlement_series_collected_separately"
                if role_separation_proven else
                "divergent_physical_and_settlement_series_not_both_proven"
            )
        return result
    if entry is None:
        return {
            **passport,
            "reason": "wu_fetch_failed",
            "source_error": daily_error,
            "source_detail": detail,
        }
    if maximum is None or entry.get("finalized") is not True or not aligned:
        return {
            **passport,
            "reason": str(entry.get("confirm_status") or "wu_final_not_available"),
            "date_aligned": str(entry.get("target_local_date") or "") == request["market_date"],
            "station_aligned": str(entry.get("icao") or "").upper() == station,
            "source_url": entry.get("source_url"),
            "source_observed_at": entry.get("fetched_at_utc"),
            "source_payload_sha256": canonical_hash(entry),
            "source_detail": detail,
        }
    return finalized_passport(
        request,
        collected_at=collected_at,
        value_c=maximum,
        value_market_unit=number(entry.get("source_summary_max_market_unit")),
        source_unit=str(entry.get("source_summary_unit") or market_unit),
        source_url=str(entry.get("source_url") or ""),
        source_observed_at=entry.get("fetched_at_utc"),
        source_payload_hash=canonical_hash(entry),
        detail=detail,
    )


def hko_archive_rows(archive: Path) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not archive.exists():
        return result
    paths = sorted(archive.glob("*.jsonl")) if archive.is_dir() else [archive]
    for path in paths:
        start = len(result)
        try:
            with path.open(encoding="utf-8") as stream:
                for raw_line in stream:
                    for line in raw_line.splitlines():
                        try:
                            row = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(row, dict):
                            result.append(row)
        except OSError:
            del result[start:]
    return result


def hko_official_peak_timing(
    archive_rows: list[dict[str, Any]],
    *,
    market_date: str,
    official_final_c: float,
) -> dict[str, Any]:
    """Align HKO Regional Weather timing to the Daily Extract final value.

    VHHH is intentionally ignored.  The time is accepted only when the HKO
    running maximum reaches, and never exceeds, the finalized HKO value.
    """

    rows = [
        row
        for row in archive_rows
        if str(row.get("date") or "") == market_date
        and str(row.get("actual_observation_station") or row.get("station") or "").upper()
        == "HKO"
        and row.get("hko_source_day_epoch_confirmed") is True
        and number(row.get("hko_running_daily_max_c")) is not None
    ]
    running = [number(row.get("hko_running_daily_max_c")) for row in rows]
    if not running or max(value for value in running if value is not None) != official_final_c:
        return {}
    matching = [
        row for row in rows
        if number(row.get("hko_running_daily_max_c")) == official_final_c
        and row.get("observed_at_local")
        and row.get("observed_at_utc")
    ]
    if not matching:
        return {}
    first = min(matching, key=lambda row: str(row.get("observed_at_utc") or ""))
    observed_local = str(first["observed_at_local"])
    match = re.search(r"T(\d{2}:\d{2})", observed_local)
    if not match:
        return {}
    return {
        "first_daily_max_local_time": match.group(1),
        "first_daily_max_observation_local": observed_local,
        "first_daily_max_observation_utc": first.get("observed_at_utc"),
        "peak_timing_source": (
            "hko_regional_weather_aligned_to_daily_extract_final"
        ),
        "peak_timing_status": "PROVEN",
        "peak_timing_station": "HKO",
        "nearby_aviation_reference_excluded": "VHHH",
    }


def hko_peak_history_requests(
    archive_rows: list[dict[str, Any]],
    previous_passports: dict[str, Any],
    *,
    collected_at: str,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Register recent archived HKO days needed by the forward peak profile."""

    try:
        observed = datetime.fromisoformat(collected_at.replace("Z", "+00:00"))
        if observed.tzinfo is None:
            observed = observed.replace(tzinfo=timezone.utc)
        current_hko_date = observed.astimezone(ZoneInfo("Asia/Hong_Kong")).date()
    except ValueError:
        return []
    available_dates: set[str] = set()
    for row in archive_rows:
        raw_date = str(row.get("date") or "")
        try:
            archive_date = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if (
            row.get("hko_source_day_epoch_confirmed") is True
            and number(row.get("hko_running_daily_max_c")) is not None
            and str(
                row.get("actual_observation_station") or row.get("station") or ""
            ).upper() == "HKO"
            and archive_date < current_hko_date
        ):
            available_dates.add(raw_date)
    dates = sorted(available_dates, reverse=True)
    requests: list[dict[str, Any]] = []
    for market_date in dates:
        prior = previous_passports.get(f"HKO|{market_date}")
        detail = (
            prior.get("source_detail")
            if isinstance(prior, dict) and isinstance(prior.get("source_detail"), dict)
            else {}
        )
        if detail.get("first_daily_max_local_time"):
            continue
        requests.append({
            "station": "HKO",
            "market_date": market_date,
            "source_kind": "hko_daily_extract",
            "settlement_source": "HKO Daily Extract / Absolute Daily Max",
            "bucket_rule": "one_decimal_floor",
            "market_temperature_unit": "C",
            "request_origins": ["peak_timing_profile"],
            "hko_peak_history": True,
        })
        if len(requests) >= max(0, limit):
            break
    return requests


def collect_hko(
    request: dict[str, Any],
    *,
    collected_at: str,
    archive_rows: list[dict[str, Any]],
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> dict[str, Any]:
    passport = base_passport(request, collected_at=collected_at)
    matching = [
        row
        for row in archive_rows
        if str(row.get("date") or "") == request["market_date"]
        and str(row.get("settlement_station") or "").upper() == "HKO"
        and number(row.get("hko_final_daily_max_c")) is not None
        and row.get("final_published") is True
    ]
    if not matching:
        market_day = date.fromisoformat(request["market_date"])
        source_url = HKO_DAILY_EXTRACT_URL.format(
            year=market_day.year, month=market_day.month
        )
        try:
            source_request = urllib.request.Request(
                source_url,
                headers={"User-Agent": "polymeteo-official-closeout-shadow/1.0"},
            )
            with opener(source_request, timeout=20) as response:
                raw_text = response.read().decode("utf-8", errors="replace")
            raw = json.loads(raw_text)
            value = parse_hko_daily_extract(raw_text, market_day)
            if value is None:
                fallback_url = HKO_MONTHLY_REPORT_URL.format(
                    year=market_day.year, month=market_day.month
                )
                fallback_request = urllib.request.Request(
                    fallback_url,
                    headers={
                        "User-Agent": "polymeteo-official-closeout-shadow/1.0"
                    },
                )
                try:
                    with opener(fallback_request, timeout=20) as response:
                        fallback_html = response.read().decode(
                            "utf-8", errors="replace"
                        )
                    report = parse_monthly_meteorological_report(
                        fallback_html, market_day
                    )
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:
                        return {
                            **passport,
                            "reason": "hko_final_fetch_failed",
                            "source_url": fallback_url,
                            "source_error": str(exc),
                            "daily_extract_payload_sha256": canonical_hash(raw),
                        }
                    report = None
                if report is None:
                    return {
                        **passport,
                        "reason": "hko_final_not_published",
                        "source_url": source_url,
                        "source_payload_sha256": canonical_hash(raw),
                        "monthly_report_source_url": fallback_url,
                    }
                fallback_value = number(report.get("maximum_temp_c"))
                assert fallback_value is not None
                timing = hko_official_peak_timing(
                    archive_rows,
                    market_date=request["market_date"],
                    official_final_c=fallback_value,
                )
                return finalized_passport(
                    request,
                    collected_at=collected_at,
                    value_c=fallback_value,
                    source_url=fallback_url,
                    source_observed_at=collected_at,
                    source_payload_hash=canonical_hash(fallback_html),
                    detail={
                        **report,
                        **timing,
                        "final_published": True,
                        "final_source_status": (
                            "published_from_official_monthly_report_fallback"
                        ),
                        "daily_extract_missing_target_date": True,
                        "daily_extract_source_url": source_url,
                        "daily_extract_payload_sha256": canonical_hash(raw),
                        "final_source_contract_version": (
                            HKO_FINAL_SOURCE_CONTRACT_VERSION
                        ),
                        "bucket_rule": "one_decimal_floor",
                    },
                )
            timing = hko_official_peak_timing(
                archive_rows,
                market_date=request["market_date"],
                official_final_c=value,
            )
            return finalized_passport(
                request,
                collected_at=collected_at,
                value_c=value,
                source_url=source_url,
                source_observed_at=collected_at,
                source_payload_hash=canonical_hash(raw),
                detail={
                    "date": request["market_date"],
                    "final_published": True,
                    "final_source_status": "published_from_target_date_daily_extract",
                    "bucket_rule": "one_decimal_floor",
                    **timing,
                },
            )
        except urllib.error.HTTPError as exc:
            reason = "hko_final_not_published" if exc.code == 404 else "hko_final_fetch_failed"
            return {**passport, "reason": reason, "source_error": str(exc)}
        except Exception as exc:
            return {
                **passport,
                "reason": "hko_final_fetch_failed",
                "source_error": str(exc),
            }
    row = max(matching, key=lambda value: str(value.get("generated_at_utc") or ""))
    value = number(row.get("hko_final_daily_max_c"))
    assert value is not None
    detail = {
        key: row.get(key)
        for key in (
            "date",
            "final_published",
            "final_source_status",
            "collector_version",
            "collector_sha256",
            "bucket_rule",
        )
    }
    detail.update(hko_official_peak_timing(
        archive_rows,
        market_date=request["market_date"],
        official_final_c=value,
    ))
    return finalized_passport(
        request,
        collected_at=collected_at,
        value_c=value,
        source_url=str(row.get("final_source_url") or ""),
        source_observed_at=row.get("generated_at_utc"),
        source_payload_hash=canonical_hash(row),
        detail=detail,
    )


def fetch_noaa_token(opener: Callable[..., Any]) -> str:
    request = urllib.request.Request(
        "https://www.weather.gov/source/wrh/apiKey.js",
        headers={"User-Agent": "polymeteo-official-closeout-shadow/1.0"},
    )
    with opener(request, timeout=20) as response:
        text = response.read().decode("utf-8", errors="replace")
    match = re.search(r"mesoToken=['\"]([a-zA-Z0-9]+)", text)
    if not match:
        raise ValueError("NOAA WRH public API token not found")
    return match.group(1)


def noaa_request_with_rule(request, *, collected_at, opener):
    """Recover an exact historical event rule when the rolling authority expired."""
    authority = request.get('event_source_authority') or {}
    if authority.get('rule_excerpt'):
        return request
    from scripts.polymarket_weather_topology_watchdog import read_station_assignments
    from market.project_polymarket_client import make_weather_slug
    cfg = (read_station_assignments().get('STATIONS') or {}).get(request['station']) or {}
    city = cfg.get('polymarket_city')
    if not city:
        raise ValueError('noaa_exact_event_rule_missing')
    slug = make_weather_slug(city, date.fromisoformat(request['market_date']))
    with opener(urllib.request.Request('https://gamma-api.polymarket.com/events/slug/' + slug,
                headers={'User-Agent':'PolymeteoCloseout/1.0'}), timeout=20) as response:
        event = json.loads(response.read().decode('utf-8'))
    description = str(event.get('description') or '')
    markets = event.get('markets') or []
    unit = request.get('market_temperature_unit')
    expected_url = 'https://www.weather.gov/wrh/timeseries?site=' + request['station'].lower()
    if (event.get('slug') != slug or not markets
        or expected_url not in description.lower()
        or ('degrees fahrenheit' if unit == 'F' else 'degrees celsius') not in description.lower()
        or any(m.get('description') != description for m in markets)
        or any(str(m.get('resolutionSource') or expected_url).lower() != expected_url for m in markets)):
        raise ValueError('noaa_historical_event_rule_mismatch')
    # Keep the exact event body hash and retrieval time, never silently borrow today's rule.
    authority = dict(status='PROVEN', provider='NOAA_WRH', station=request['station'],
                     local_date=request['market_date'], market_unit=unit, event_slug=slug,
                     resolution_source_url=expected_url, rule_excerpt=description,
                     station_timezone=cfg.get('tz'), contract_hash=canonical_hash(event),
                     contract_fetched_at_utc=collected_at)
    return {**request, 'event_source_authority':authority,
            'station_timezone':request.get('station_timezone') or cfg.get('tz')}


def collect_noaa(
    request: dict[str, Any], *, collected_at: str,
    opener: Callable[..., Any] = urllib.request.urlopen,
    wu_source: Any = None, wu_web_opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    from core.noaa_wrh_settlement_v1 import contract_policy, select_table, utc_time
    passport = base_passport(request, collected_at=collected_at)
    try:
        request = noaa_request_with_rule(request, collected_at=collected_at, opener=opener)
        policy = contract_policy(request)
    except Exception as exc:
        return {**passport, 'reason':'noaa_exact_event_rule_unproven',
                'source_error_type':type(exc).__name__}
    public_url = 'https://www.weather.gov/wrh/timeseries?' + urllib.parse.urlencode({
        'site':policy['station'], 'units':'english' if policy['unit']=='F' else 'metric',
        'hourly':'true' if policy['hourly'] else 'false'})
    try:
        token = fetch_noaa_token(opener)
        query = urllib.parse.urlencode(dict(STID=policy['station'],showemptystations=1,
            units='temp|F,speed|mph,english' if policy['unit']=='F' else 'metric',
            start=policy['start'].strftime('%Y%m%d%H%M'), end=policy['end'].strftime('%Y%m%d%H%M'),
            complete=1,token=token,obtimezone='local'))
        source_request = urllib.request.Request('https://api.synopticdata.com/v2/stations/timeseries?' + query,
            headers={'User-Agent':'Mozilla/5.0 (compatible; PolymeteoCloseoutShadow/1.0)',
                     'Referer':'https://www.weather.gov/','Origin':'https://www.weather.gov'})
        with opener(source_request, timeout=30) as response:
            raw = json.loads(response.read().decode('utf-8'))
    except Exception as exc:
        # Exception URLs can contain provider credentials: retain type/status only.
        return {**passport, 'reason':'noaa_wrh_fetch_failed',
                'source_error_type':type(exc).__name__, 'source_http_status':getattr(exc,'code',None)}
    try:
        table = select_table(raw,policy,collected_at)
    except ValueError as exc:
        return {**passport,'reason':str(exc),'source_url':public_url,'source_payload_sha256':canonical_hash(raw)}
    deadline = policy['deadline'].astimezone(timezone.utc)
    expired = utc_time(collected_at) >= deadline
    peak = table['peak']
    trigger = table['first_next_day']
    detail = dict(selection_version=policy['version'], hourly_data=policy['hourly'],
        reported_station=policy['station'], timezone=str(policy['zone']),
        native_unit=policy['unit'], query_start_utc=policy['start'].isoformat(),
        query_end_utc=policy['end'].isoformat(), observations=table['selected_count'],
        raw_observations=table['raw_count'], deadline_utc=deadline.isoformat(), deadline_reached=expired,
        event_rule_hash=canonical_hash(request['event_source_authority']['rule_excerpt']),
        first_next_day_observation_local=trigger.astimezone(policy['zone']).isoformat() if trigger else None,
        market_contract_freeze_trigger_observed=bool(trigger),
        first_daily_max_observation_local=peak.isoformat() if peak else None,
        first_daily_max_observation_utc=peak.astimezone(timezone.utc).isoformat() if peak else None,
        first_daily_max_local_time=peak.strftime('%H:%M') if peak else None,
        peak_timing_source='noaa_wrh_station_timeseries',
        peak_timing_status='PROVEN' if peak else 'NO_EVIDENCE', peak_timing_station=policy['station'],
        publication_time_status='NO_EVIDENCE',
        source_note='Observation timestamps are not publication timestamps; late first collection cannot prove initial-publication contents.')
    native = table['maximum']
    if native is None:
        empty = {**passport,'reason':'noaa_wrh_station_or_date_observations_missing',
                 'station_aligned':True,'source_url':public_url,'source_payload_sha256':canonical_hash(raw),
                 'source_detail':detail}
        if not expired or not policy['fallback']:
            return empty
        if wu_web_opener is None or wu_source is None or isinstance(wu_source,Exception):
            return {**empty,'reason':'noaa_deadline_wu_fallback_unavailable'}
        fallback = collect_wu_web_history_observations(request['station'], request['market_date'],
            market_unit=policy['unit'],api_key=getattr(wu_source,'WU_HISTORY_API_KEY',''),opener=wu_web_opener)
        detail['fallback_evidence'] = {k:v for k,v in fallback.items() if k != 'source_error'}
        if fallback.get('status') != 'PROVEN':
            # Never invent a temperature for the contract's no-data lowest-bracket outcome.
            return {**empty,'reason':'noaa_deadline_wu_fallback_not_proven','source_detail':detail}
        detail['finalization_rule'] = 'polymarket_noaa_missing_after_et_deadline_wu_daily_observations'
        result = finalized_passport(request,collected_at=collected_at,
            value_c=fallback['value_c'],value_market_unit=fallback['value_market_unit'],source_unit=policy['unit'],
            source_url=fallback['source_url'],source_observed_at=fallback['source_observed_at'],
            source_payload_hash=fallback['source_payload_sha256'],detail=detail)
        result.update(official_source_family='wu_web_history_station_observations',
                      settlement_fallback='NOAA_WRH_TO_WU', fallback_trigger_status='PROVEN',
                      fallback_primary_payload_sha256=canonical_hash(raw),
                      settlement_source_contract_hash=request['event_source_authority']['contract_hash'],
                      settlement_source_identity_status='PROVEN',
                      settlement_source_identity_reason='exact_event_noaa_deadline_wu_fallback_station_observations',
                      settlement_source_event_slug=request['event_source_authority']['event_slug'],
                      settlement_source_contract_fetched_at_utc=request['event_source_authority'].get('contract_fetched_at_utc'),
                      settlement_source_identity_decision_influence=False)
        return result
    value_c = (native-32)*5/9 if policy['unit']=='F' else native
    if trigger or expired:
        detail['finalization_rule'] = ('polymarket_first_next_day_datapoint_freeze'
                                      if trigger and trigger <= deadline else 'polymarket_et_deadline_freeze')
        result = finalized_passport(request,collected_at=collected_at,value_c=value_c,
            value_market_unit=native,source_unit=policy['unit'],source_url=public_url,
            source_observed_at=trigger.isoformat() if trigger else table['values'][-1][0].isoformat(),
            source_payload_hash=canonical_hash(raw),detail=detail)
        return attach_exact_event_settlement_identity(result,request)
    return {**passport,'status':'PARTIAL','reason':'noaa_wrh_daily_max_preliminary_not_finalized',
            'official_daily_max_c':value_c,'official_daily_max_market_unit':native,
            'official_daily_max_native':native,'official_source_unit':policy['unit'],
            'station_aligned':True,'date_aligned':True,'source_url':public_url,
            'source_payload_sha256':canonical_hash(raw),'source_detail':detail}


def wu_station_registry() -> dict[str, dict[str, Any]]:
    """Build the closeout-only WU registry without importing the executor.

    Importing ``polymeteo_unified`` only to read ``STATIONS`` also runs its
    history-loader side effects.  The closeout collector needs just timezone,
    display identity, source URL, and market unit, all of which are already
    owned by the canonical WU registry.
    """

    stations: dict[str, dict[str, Any]] = {}
    for station, meta in WU_META.items():
        location_id = str(meta.get("location_id") or station)
        country = location_id.rsplit(":", 1)[-1].lower()
        source_url = str(meta.get("settlement_page_url") or "")
        if not source_url:
            source_url = (
                f"https://www.wunderground.com/history/daily/"
                f"{country}/{station}"
            )
        stations[station] = {
            "name": station,
            "tz": meta.get("timezone"),
            "source_url": source_url,
            "wu_location": location_id,
            "market_temperature_unit": (
                "F" if str(meta.get("units") or "").lower() == "e" else "C"
            ),
        }
    return stations


def load_executor(executor_root: Path) -> tuple[dict[str, Any], Any]:
    root = str(executor_root.resolve())
    sys.path.insert(0, root)
    try:
        source = importlib.import_module("project_wu_history_confirm")
        return wu_station_registry(), source
    finally:
        if root in sys.path:
            sys.path.remove(root)


def build(
    state: dict[str, Any],
    *,
    executor_root: Path,
    hko_archive: Path,
    previous: dict[str, Any] | None = None,
    prepared_station_requests: list[dict[str, Any]] | None = None,
    collected_at: str | None = None,
    wu_context: tuple[dict[str, Any], Any] | None = None,
    noaa_opener: Callable[..., Any] = urllib.request.urlopen,
    wu_web_opener: Callable[..., Any] | None = None,
    additional_states: list[dict[str, Any]] | None = None,
    additional_requests: list[dict[str, Any]] | None = None,
    market_replay_reports: list[dict[str, Any]] | None = None,
    market_settlement_cache: dict[str, Any] | None = None,
    event_source_contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    collected_at = collected_at or now_utc()
    previous_passports = (
        previous.get("passports")
        if isinstance(previous, dict) and isinstance(previous.get("passports"), dict)
        else {}
    )
    hko_rows = hko_archive_rows(hko_archive)
    requested_by_key = {
        f"{row['station']}|{row['market_date']}": row
        for row in (prepared_station_requests if prepared_station_requests is not None
                    else required_station_dates(state, *(additional_states or [])))
    }
    for row in additional_requests or []:
        key = f"{row['station']}|{row['market_date']}"
        existing = requested_by_key.get(key)
        if existing is None:
            requested_by_key[key] = dict(row)
            continue
        # The live paper position remains the primary contract.  The control
        # manifest only supplies provenance and fields missing from a legacy
        # position passport; it never changes the source behind that position.
        merged = dict(existing)
        for field in ("settlement_source", "bucket_rule", "market_temperature_unit"):
            if not merged.get(field) and row.get(field):
                merged[field] = row[field]
        merged["request_origins"] = sorted(
            set(existing.get("request_origins", ["paper_position"]))
            | set(row.get("request_origins", []))
        )
        merged["control_case_ids"] = sorted(
            set(existing.get("control_case_ids", []))
            | set(row.get("control_case_ids", []))
        )
        merged["peak_profile_case_ids"] = sorted(
            set(existing.get("peak_profile_case_ids", []))
            | set(row.get("peak_profile_case_ids", []))
        )
        merged["observed_event_slugs"] = sorted(
            set(existing.get("observed_event_slugs", []))
            | set(row.get("observed_event_slugs", []))
        )
        if not merged.get("request_error") and row.get("request_error"):
            merged["request_error"] = row["request_error"]
        requested_by_key[key] = merged
    for row in unfinished_observation_requests(previous_passports):
        requested_by_key.setdefault(
            f"{row['station']}|{row['market_date']}", row
        )
    for row in unfinished_closeout_requests(
        previous_passports,
        collected_at=collected_at,
    ):
        requested_by_key.setdefault(
            f"{row['station']}|{row['market_date']}", row
        )
    for row in native_unit_repair_requests(previous_passports):
        requested_by_key.setdefault(
            f"{row['station']}|{row['market_date']}", row
        )
    if wu_web_opener is not None:
        for row in wu_web_source_repair_requests(previous_passports):
            requested_by_key.setdefault(
                f"{row['station']}|{row['market_date']}", row
            )
        for row in wu_peak_timing_enrichment_requests(previous_passports):
            key = f"{row['station']}|{row['market_date']}"
            if key in requested_by_key:
                requested_by_key[key]["wu_peak_timing_enrichment"] = True
            else:
                requested_by_key[key] = row
    for row in station_peak_timing_enrichment_requests(previous_passports):
        key = f"{row['station']}|{row['market_date']}"
        if key in requested_by_key:
            requested_by_key[key]["station_peak_timing_enrichment"] = True
        else:
            requested_by_key[key] = row
    for row in hko_peak_history_requests(
        hko_rows,
        previous_passports,
        collected_at=collected_at,
    ):
        requested_by_key.setdefault(
            f"{row['station']}|{row['market_date']}", row
        )
    for row in exact_identity_enrichment_requests(
        previous_passports, event_source_contract,
    ):
        key = f"{row['station']}|{row['market_date']}"
        if key in requested_by_key:
            requested_by_key[key]["exact_event_identity_enrichment"] = True
            origins = set(requested_by_key[key].get("request_origins") or [])
            origins.add("exact_event_identity_enrichment")
            requested_by_key[key]["request_origins"] = sorted(origins)
        else:
            requested_by_key[key] = row
    requests, event_source_binding = bind_requests_to_event_source_contract(
        [requested_by_key[key] for key in sorted(requested_by_key)],
        event_source_contract=event_source_contract,
        previous_passports=previous_passports,
    )
    need_wu = any(row["source_kind"] in {"wu_daily_history", "noaa_wrh_timeseries"} for row in requests)
    stations: dict[str, Any] = {}
    wu_source: Any = None
    if need_wu:
        try:
            stations, wu_source = wu_context or load_executor(executor_root)
        except Exception as exc:
            wu_source = exc
    # Keep every earlier passport.  Current requests refresh a subset, but a
    # closed/quarantined paper position must not make its official evidence
    # disappear from the durable board.
    passports: dict[str, dict[str, Any]] = {
        str(key): dict(value)
        for key, value in previous_passports.items()
        if isinstance(value, dict)
    }
    for passport in passports.values():
        if (
            passport.get("status") == "PROVEN"
            and passport.get("source_finalized") is True
            and number(passport.get("official_daily_max_c")) is not None
        ):
            passport.pop("passport_sha256", None)
            passport["schema_version"] = PASSPORT_SCHEMA_VERSION
            freeze_market_contract_evidence(
                passport,
                frozen_at=str(passport.get("collected_at_utc") or collected_at),
            )
            passport["passport_sha256"] = canonical_hash(
                passport_identity_material(passport)
            )
    requested_keys: set[str] = set()
    cached_control_finals = 0
    cached_peak_profile_finals = 0
    exact_identity_enriched = 0
    for request in requests:
        position_key = f"{request['station']}|{request['market_date']}"
        requested_keys.add(position_key)
        prior_passport = previous_passports.get(position_key)
        premature_prior = premature_finalization_evidence(
            prior_passport,
            request,
            stations=stations,
        )
        observation_only = set(request.get("request_origins", [])) == {
            "observation_board"
        }
        due_evidence = station_day_collection_due(
            request,
            collected_at=collected_at,
            stations=stations,
        )
        collection_due = due_evidence.get("collection_due") is True
        request_origins = set(request.get("request_origins", []))
        if (
            request.get("exact_event_identity_enrichment") is True
            and isinstance(prior_passport, dict)
        ):
            passport = attach_exact_event_settlement_identity(
                dict(prior_passport), request,
            )
            passport["passport_sha256"] = canonical_hash(
                passport_identity_material(passport)
            )
            passports[position_key] = passport
            if passport.get("settlement_source_identity_status") == "PROVEN":
                exact_identity_enriched += 1
            continue
        immutable_manifest_only = request_origins in (
            {"control_manifest"}, {"peak_timing_profile"}
        )
        if (
            immutable_manifest_only
            and isinstance(prior_passport, dict)
            and prior_passport.get("status") == "PROVEN"
            and prior_passport.get("source_finalized") is True
            and not needs_native_unit_repair(prior_passport)
            and not (
                wu_web_opener is not None
                and needs_wu_web_source_repair(prior_passport)
            )
            and request.get("wu_peak_timing_enrichment") is not True
            and request.get("station_peak_timing_enrichment") is not True
            and (prior_passport.get("market_settlement_reconciliation") or {}).get(
                "status"
            ) != "BROKEN"
        ):
            # Historic permanent controls do not need to hit the provider
            # every 15 minutes forever.  Their proven passport is immutable
            # evidence and remains in the append-only journal.
            passport = {
                **prior_passport,
                "schema_version": PASSPORT_SCHEMA_VERSION,
            }
            for field in (
                "request_origins", "control_case_ids", "peak_profile_case_ids",
                "observed_event_slugs",
            ):
                passport[field] = sorted({
                    str(value)
                    for value in (
                        list(prior_passport.get(field) or [])
                        + list(request.get(field) or [])
                    )
                    if str(value)
                })
            passport.pop("passport_sha256", None)
            passport = freeze_market_contract_evidence(
                passport,
                frozen_at=str(prior_passport.get("collected_at_utc") or collected_at),
            )
            passport["passport_sha256"] = canonical_hash(
                passport_identity_material(passport)
            )
            passports[position_key] = passport
            if "control_manifest" in request_origins:
                cached_control_finals += 1
            else:
                cached_peak_profile_finals += 1
            continue
        kind = request["source_kind"]
        if request.get("request_error"):
            passport = {
                **base_passport(request, collected_at=collected_at),
                "reason": request["request_error"],
            }
        elif due_evidence.get("status") != "PROVEN":
            passport = {
                **base_passport(request, collected_at=collected_at),
                "reason": due_evidence["reason"],
                "station_day_collection_due_evidence": due_evidence,
            }
        elif not collection_due:
            passport = {
                **base_passport(request, collected_at=collected_at),
                "reason": "station_day_registered_closeout_not_due",
                "station_day_collection_due_evidence": due_evidence,
            }
        elif kind == "wu_daily_history":
            if isinstance(wu_source, Exception) or wu_source is None:
                passport = {
                    **base_passport(request, collected_at=collected_at),
                    "reason": "wu_executor_import_failed",
                    "source_error": str(wu_source),
                }
            else:
                passport = collect_wu(
                    request,
                    collected_at=collected_at,
                    stations=stations,
                    wu_source=wu_source,
                    web_opener=wu_web_opener,
                )
        elif kind == "hko_daily_extract":
            passport = collect_hko(
                request,
                collected_at=collected_at,
                archive_rows=hko_rows,
                opener=noaa_opener,
            )
        elif kind == "noaa_wrh_timeseries":
            passport = collect_noaa(
                request, collected_at=collected_at, opener=noaa_opener,
                wu_source=wu_source, wu_web_opener=wu_web_opener,
            )
        else:
            passport = {
                **base_passport(request, collected_at=collected_at),
                "reason": "official_source_adapter_missing",
            }
        passport["station_day_collection_due_evidence"] = due_evidence
        if premature_prior is not None:
            passport["premature_finalization_evidence_retained"] = premature_prior
            passport["premature_finalization_repair_status"] = (
                "PROVEN"
                if (
                    passport.get("status") == "PROVEN"
                    and passport.get("source_finalized") is True
                    and collection_due
                )
                else "NO_EVIDENCE"
            )
        if premature_prior is not None:
            # The old payload remains nested evidence, but cannot be restored
            # as the canonical final by monotonic-final preservation.
            pass
        elif (
            wu_web_opener is not None
            and needs_wu_web_source_repair(prior_passport)
        ):
            legacy_reason = (
                "legacy_physical_airport_series_used_as_settlement_truth"
                if (
                    str(prior_passport.get("station") or "").upper()
                    == "ZGSZ"
                    and prior_passport.get("official_source_family")
                    == "wu_web_history_station_observations"
                )
                else "daily_summary_not_interchangeable_with_"
                "wu_web_station_observations"
            )
            legacy_evidence = {
                "schema_version": prior_passport.get("schema_version"),
                "passport_sha256": prior_passport.get("passport_sha256"),
                "official_daily_max_c": prior_passport.get(
                    "official_daily_max_c"
                ),
                "official_daily_max_market_unit": prior_passport.get(
                    "official_daily_max_market_unit"
                ),
                "official_source_family": prior_passport.get(
                    "official_source_family"
                ),
                "settlement_query_contract_version": prior_passport.get(
                    "settlement_query_contract_version"
                ),
                "source_url": prior_passport.get("source_url"),
                "source_payload_sha256": prior_passport.get(
                    "source_payload_sha256"
                ),
                "market_contract_freeze_policy": prior_passport.get(
                    "market_contract_freeze_policy"
                ),
                "market_contract_frozen_at_utc": prior_passport.get(
                    "market_contract_frozen_at_utc"
                ),
                "market_contract_frozen_official_daily_max_c": (
                    prior_passport.get(
                        "market_contract_frozen_official_daily_max_c"
                    )
                ),
                "market_contract_initial_publication_status": (
                    prior_passport.get(
                        "market_contract_initial_publication_status"
                    )
                ),
                "collector_first_seen_final_transition_status": (
                    prior_passport.get(
                        "collector_first_seen_final_transition_status"
                    )
                ),
                "collector_first_seen_final_transition": prior_passport.get(
                    "collector_first_seen_final_transition"
                ),
                "official_source_revision_observations": prior_passport.get(
                    "official_source_revision_observations"
                ),
                "settlement_source_identity_status": prior_passport.get(
                    "settlement_source_identity_status"
                ),
                "settlement_source_observation_names": prior_passport.get(
                    "settlement_source_observation_names"
                ),
                "settlement_source_observation_ids": prior_passport.get(
                    "settlement_source_observation_ids"
                ),
                "physical_station_identity_status": prior_passport.get(
                    "physical_station_identity_status"
                ),
                "physical_airport_daily_max_c": prior_passport.get(
                    "physical_airport_daily_max_c"
                ),
                "reason": legacy_reason,
                "decision_influence": False,
            }
            passport["legacy_wu_source_evidence_retained"] = legacy_evidence
            if (
                prior_passport.get("official_source_family")
                != "wu_web_history_station_observations"
            ):
                passport["legacy_daily_summary_evidence_retained"] = (
                    legacy_evidence
                )
            if (
                passport.get("status") == "PROVEN"
                and passport.get("official_source_family")
                == "wu_web_history_station_observations"
            ):
                passport = freeze_market_contract_evidence(
                    passport, frozen_at=collected_at
                )
                passport["wu_web_source_repair_status"] = "PROVEN"
            else:
                passport["wu_web_source_repair_status"] = "NO_EVIDENCE"
        elif needs_native_unit_repair(prior_passport):
            passport["legacy_lossy_evidence_retained"] = {
                "schema_version": prior_passport.get("schema_version"),
                "official_daily_max_c": prior_passport.get("official_daily_max_c"),
                "reason": "whole_degree_celsius_cannot_prove_fahrenheit_bucket",
                "decision_influence": False,
            }
            if passport.get("status") == "PROVEN":
                # A native-unit recollection repairs evidence that could never
                # prove the original Fahrenheit bucket.  It is not a provider
                # revision of an already valid contract freeze.
                passport = freeze_market_contract_evidence(
                    passport, frozen_at=collected_at
                )
                passport["native_unit_repair_status"] = "PROVEN"
            else:
                passport["native_unit_repair_status"] = "NO_EVIDENCE"
        else:
            passport = preserve_finalized_evidence(
                passport,
                prior_passport,
                collected_at=collected_at,
            )
        passport = attach_exact_event_settlement_identity(passport, request)
        passport["passport_sha256"] = canonical_hash(
            passport_identity_material(passport)
        )
        passports[position_key] = passport
    for passport in passports.values():
        separate_peak_profile_case_ids(passport)
        passport["passport_sha256"] = canonical_hash(
            passport_identity_material(passport)
        )
    reconciliation = attach_market_settlement_reconciliation(
        passports, market_replay_reports or [], market_settlement_cache
    )
    proven = sum(row.get("status") == "PROVEN" for row in passports.values())
    monotonic_preserved = sum(
        row.get("finalization_monotonic_preserved") is True
        and (row.get("latest_refresh_observation") or {}).get("status") != "PROVEN"
        for row in passports.values()
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": collected_at,
        "collector_code_sha256": file_hash(Path(__file__).resolve()),
        "collector_dependencies_sha256": {
            "work/wu_registry.py": file_hash(
                Path(observation_url.__code__.co_filename).resolve()
            ),
        },
        "passports": passports,
        "summary": {
            "requested": len(requested_keys),
            "total_passports": len(passports),
            "retained_unrequested": len(set(passports) - requested_keys),
            "proven": proven,
            "no_evidence": len(passports) - proven,
            "finalized_preserved_across_refresh_failure": monotonic_preserved,
            "native_unit_repair_requests": sum(
                row.get("native_unit_repair") is True for row in requests
            ),
            "wu_peak_timing_enrichment_requests": sum(
                row.get("wu_peak_timing_enrichment") is True for row in requests
            ),
            "station_peak_timing_enrichment_requests": sum(
                row.get("station_peak_timing_enrichment") is True
                for row in requests
            ),
            "hko_peak_history_requests": sum(
                row.get("hko_peak_history") is True for row in requests
            ),
            "exact_event_identity_enriched": exact_identity_enriched,
            "cached_control_finals": cached_control_finals,
            "cached_peak_profile_finals": cached_peak_profile_finals,
            "market_settlement_reconciliation": reconciliation,
            "source_kinds": sorted({row.get("source_kind") for row in passports.values()}),
            "event_source_binding": event_source_binding,
        },
        "previous_board_sha256": (
            streaming_canonical_hash(previous) if isinstance(previous, dict) and previous else None
        ),
        "safety": SAFETY,
    }


def publish(
    output: Path, journal: Path, board: dict[str, Any], previous: dict[str, Any],
    *, history: CloseoutJournalHistory | None = None,
) -> None:
    if history is not None and (
        history.journal.resolve() != journal.resolve()
        or history.cache.resolve() in {output.resolve(), journal.resolve()}
    ):
        raise ValueError("history cache/journal publication identity mismatch")
    old = previous.get("passports") if isinstance(previous.get("passports"), dict) else {}
    for key, passport in board["passports"].items():
        prior = old.get(key) if isinstance(old.get(key), dict) else {}
        if prior.get("passport_sha256") == passport.get("passport_sha256"):
            continue
        event = {
            "schema_version": JOURNAL_SCHEMA_VERSION,
            "event": "official_weather_closeout_observed",
            "recorded_at_utc": board["generated_at_utc"],
            "position_key": key,
            "passport": passport,
            "safety": SAFETY,
        }
        if history is None:
            append_jsonl(journal, event)
        else:
            history.append(event)
    atomic_json(output, board)
    if history is not None:
        history.checkpoint()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--v11-state",
        type=Path,
        default=ROOT / "outputs/post_peak_upper_no_v11_forward/state.json",
    )
    parser.add_argument("--state", type=Path, action="append", default=[])
    parser.add_argument("--request-manifest", type=Path, action="append", default=[])
    parser.add_argument("--observation-board", type=Path)
    parser.add_argument("--market-replay-report", type=Path, action="append", default=[])
    parser.add_argument("--market-settlement-cache", type=Path)
    parser.add_argument("--event-source-contract", type=Path)
    parser.add_argument("--executor-root", type=Path, required=True)
    parser.add_argument(
        "--hko-archive",
        type=Path,
        default=ROOT / "outputs/hko_official_temperature_archive",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "outputs/official_weather_closeouts/latest.json",
    )
    parser.add_argument(
        "--journal",
        type=Path,
        default=ROOT / "outputs/official_weather_closeouts/journal.jsonl",
    )
    parser.add_argument(
        "--history-cache", type=Path,
        help="Optional disposable journal checkpoint; caller must hold collector lock",
    )
    args = parser.parse_args()
    if args.history_cache is not None and args.history_cache.resolve() in {
        args.output.resolve(), args.journal.resolve(),
    }:
        parser.error("history cache must not replace output or journal")
    history = (
        CloseoutJournalHistory(args.journal, args.history_cache)
        if args.history_cache is not None else None
    )
    station_requests = required_station_dates_from_files([args.v11_state, *args.state])
    latest = read_json(args.output, {})
    previous = (
        history.load(latest) if history is not None
        else previous_board_with_journal_recovery(latest, args.journal)
    )
    if history is not None:
        print(json.dumps({
            "component": "official_closeout_history",
            "cache_mode": history.mode,
            "history_rows": len(history.rows),
        }, sort_keys=True), file=sys.stderr)
    board = build(
        {},
        prepared_station_requests=station_requests,
        executor_root=args.executor_root,
        hko_archive=args.hko_archive,
        previous=previous,
        additional_requests=load_control_manifests(args.request_manifest) + (
            observation_board_requests(read_json(args.observation_board, {}))
            if args.observation_board is not None
            else []
        ),
        market_replay_reports=[read_json(path, {}) for path in args.market_replay_report],
        market_settlement_cache=(
            read_json(args.market_settlement_cache, {})
            if args.market_settlement_cache is not None
            else {}
        ),
        event_source_contract=(
            read_json(args.event_source_contract, {})
            if args.event_source_contract is not None
            else None
        ),
        wu_web_opener=urllib.request.urlopen,
    )
    del latest
    publish(args.output, args.journal, board, previous, history=history)
    print(json.dumps(board["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
