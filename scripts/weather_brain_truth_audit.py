#!/usr/bin/env python3
"""Truth audit for the weather-brain decision board.

This report answers one question: did the weather brain point at the right
bucket? It is weather/model QA only. It does not read market prices, strategy
boards, PnL, execution state, or order journals.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_thermal_core import infer_market_unit, market_bucket_for_c  # noqa: E402
from scripts.thermal_core_closeout_monitor import load_source_closeout_audit_facts  # noqa: E402

try:  # noqa: E402
    from scripts.quant_memory_core import STATION_PROFILES  # type: ignore
except Exception:  # pragma: no cover - truth audit must still run if memory registry is unavailable.
    STATION_PROFILES = {}


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
FEATURE_LOG_JSONL = data_file("weather_core_feature_log.jsonl")
JOURNAL_JSONL = data_file("weather_brain_decision_journal.jsonl")
PAPER_CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
SOURCE_CLOSEOUT_AUDIT_JSONL = data_file("source_closeout_audit.jsonl")

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_truth_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_truth_audit.csv"

CLAIM_VERDICTS = {
    "brain_primary_bucket_focus",
    "brain_primary_with_neighbor_watch",
    "brain_weather_watch",
    "brain_uncertain",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def snapshot_hour(value: Any) -> str:
    parsed = parse_dt(value) or datetime.now(timezone.utc)
    parsed = parsed.replace(minute=0, second=0, microsecond=0)
    return parsed.isoformat()


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_bucket(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def iter_jsonl(path: Path) -> Iterable[Mapping[str, Any]]:
    if not path.exists():
        return
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, Mapping):
                yield row


def truth_lookup(feature_log_jsonl: Path) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in iter_jsonl(feature_log_jsonl):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or row.get("target_local_date") or "")
        truth_bucket = safe_bucket(row.get("truth_bucket"))
        if truth_bucket is None:
            truth_bucket = safe_bucket(row.get("day_max_c") or row.get("truth_max_c"))
        if not icao or not local_date or truth_bucket is None:
            continue
        key = (icao, local_date)
        ts = str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")
        old_ts = str(out.get(key, {}).get("timestamp_utc") or "")
        if key not in out or ts >= old_ts:
            out[key] = {
                "icao": icao,
                "local_date": local_date,
                "truth_bucket": truth_bucket,
                "truth_status": row.get("truth_status") or row.get("temperature_truth_status"),
                "truth_max_c": safe_float(row.get("truth_max_c") or row.get("day_max_c")),
                "truth_source": "weather_core_feature_log",
                "timestamp_utc": ts,
            }
    return out


def closeout_truth_lookup(closeout_json: Path) -> dict[tuple[str, str], dict[str, Any]]:
    payload = read_json(closeout_json)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows(payload):
        status = str(row.get("status") or "")
        if status not in {"win", "loss"}:
            continue
        icao = str(row.get("icao") or row.get("source_icao") or "").upper()
        local_date = str(row.get("local_date") or row.get("target_local_date") or "")
        truth_bucket = safe_bucket(row.get("actual_market_bucket"))
        if truth_bucket is None:
            truth_bucket = safe_bucket(row.get("actual_bucket") or row.get("truth_bucket"))
        if not icao or not local_date or truth_bucket is None:
            continue
        key = (icao, local_date)
        ts = str(row.get("timestamp_utc") or payload.get("generated_at_utc") or "")
        old_ts = str(out.get(key, {}).get("timestamp_utc") or "")
        if key not in out or ts >= old_ts:
            out[key] = {
                "icao": icao,
                "local_date": local_date,
                "truth_bucket": truth_bucket,
                "truth_status": row.get("resolution_basis") or status,
                "truth_max_c": safe_float(row.get("actual_max_c")),
                "truth_source": "thermal_core_paper_order_closeout",
                "official_settlement": bool(row.get("official_settlement")),
                "timestamp_utc": ts,
            }
    return out


def source_closeout_truth_lookup(source_closeout_jsonl: Path) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, row in load_source_closeout_audit_facts(source_closeout_jsonl).items():
        actual_max_c = safe_float(row.get("actual_max_c"))
        if actual_max_c is None:
            continue
        out[key] = {
            "icao": row.get("icao"),
            "local_date": row.get("local_date"),
            "truth_bucket": None,
            "truth_status": "finalized_source_closeout",
            "truth_max_c": actual_max_c,
            "truth_source": "source_closeout_audit",
            "official_settlement": False,
            "timestamp_utc": row.get("timestamp_utc"),
            "verification_quality_grade": row.get("verification_quality_grade"),
        }
    return out


def station_daily_truth_lookup(station_profiles: Mapping[str, Any] | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    profiles = station_profiles if station_profiles is not None else STATION_PROFILES
    for icao, profile in profiles.items():
        station = str(getattr(profile, "station_id", icao) or icao).upper()
        daily_path = getattr(profile, "daily_path", None)
        date_column = str(getattr(profile, "daily_date_column", "local_date") or "local_date")
        tmax_column = str(getattr(profile, "daily_tmax_column", "daily_max_c") or "daily_max_c")
        if not isinstance(daily_path, Path) or not daily_path.exists():
            continue
        try:
            handle = daily_path.open("r", encoding="utf-8", newline="")
        except OSError:
            continue
        with handle:
            reader = csv.DictReader(handle)
            for row in reader:
                local_date = str(row.get(date_column) or row.get("local_date") or "").strip()
                actual_max_c = safe_float(row.get(tmax_column) or row.get("daily_max_c"))
                if not station or not local_date or actual_max_c is None:
                    continue
                out[(station, local_date)] = {
                    "icao": station,
                    "local_date": local_date,
                    "truth_bucket": None,
                    "truth_status": "finalized_station_daily_max",
                    "truth_max_c": actual_max_c,
                    "truth_source": "station_daily_max_series",
                    "official_settlement": False,
                    "timestamp_utc": None,
                    "city": row.get("city") or getattr(profile, "city", None),
                    "observation_count": safe_bucket(row.get("observation_count")),
                    "source": row.get("source"),
                }
    return out


def combined_truth_lookup(
    feature_log_jsonl: Path,
    closeout_json: Path,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_AUDIT_JSONL,
    station_profiles: Mapping[str, Any] | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    out = truth_lookup(feature_log_jsonl)
    for key, fact in closeout_truth_lookup(closeout_json).items():
        current = out.get(key)
        current_source = str((current or {}).get("truth_source") or "")
        current_status = str((current or {}).get("truth_status") or "")
        current_is_open_proxy = current_source == "weather_core_feature_log" and current_status in {
            "",
            "proxy_only_open_day",
            "current_temp_fallback",
        }
        if current is None or current_is_open_proxy:
            out[key] = fact
    for key, fact in source_closeout_truth_lookup(source_closeout_jsonl).items():
        current = out.get(key)
        current_source = str((current or {}).get("truth_source") or "")
        current_status = str((current or {}).get("truth_status") or "")
        current_is_missing = current is None
        current_is_open_proxy = current_source == "weather_core_feature_log" and current_status in {
            "",
            "proxy_only_open_day",
            "current_temp_fallback",
        }
        if current_is_missing or current_is_open_proxy:
            out[key] = fact
    for key, fact in station_daily_truth_lookup(station_profiles).items():
        current = out.get(key)
        current_source = str((current or {}).get("truth_source") or "")
        current_status = str((current or {}).get("truth_status") or "")
        current_is_missing = current is None
        current_is_open_proxy = current_source == "weather_core_feature_log" and current_status in {
            "",
            "proxy_only_open_day",
            "current_temp_fallback",
        }
        if current_is_missing or current_is_open_proxy:
            out[key] = fact
    return out


def truth_for_row(row: Mapping[str, Any], truth: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not truth:
        return None
    fact = dict(truth)
    if safe_bucket(fact.get("truth_bucket")) is None:
        truth_max_c = safe_float(fact.get("truth_max_c"))
        unit = str(row.get("market_unit") or "").strip().upper()
        if unit not in {"C", "F"}:
            unit = infer_market_unit(row.get("icao"), row.get("primary_bucket"))
        fact["truth_bucket"] = market_bucket_for_c(truth_max_c, unit) if truth_max_c is not None else None
    return fact


def snapshot_key(row: Mapping[str, Any], generated_at_utc: str) -> str:
    return "|".join(
        [
            snapshot_hour(generated_at_utc),
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("primary_bucket") or ""),
        ]
    )


def current_observations(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    generated = str(payload.get("generated_at_utc") or now_utc())
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        primary = safe_bucket(row.get("primary_bucket"))
        if not icao or not local_date:
            continue
        out.append(
            {
                "snapshot_key": snapshot_key(row, generated),
                "snapshot_hour_utc": snapshot_hour(generated),
                "detected_at_utc": generated,
                "icao": icao,
                "city": row.get("city"),
                "local_date": local_date,
                "market_unit": row.get("market_unit"),
                "brain_verdict": row.get("brain_verdict"),
                "primary_bucket": primary,
                "runner_up_buckets": row.get("runner_up_buckets") or [],
                "confidence": row.get("confidence"),
                "heating_path": row.get("heating_path"),
                "source_trust": row.get("source_trust"),
                "bucket_risk": row.get("bucket_risk"),
                "why_this_bucket": row.get("why_this_bucket"),
                "what_would_change_my_mind": row.get("what_would_change_my_mind") or [],
            }
        )
    return out


def append_first_snapshots(path: Path, observations: Iterable[Mapping[str, Any]]) -> int:
    existing = {str(row.get("snapshot_key") or "") for row in iter_jsonl(path)}
    path.parent.mkdir(parents=True, exist_ok=True)
    appended = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in observations:
            key = str(row.get("snapshot_key") or "")
            if not key or key in existing:
                continue
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")
            existing.add(key)
            appended += 1
    return appended


def runner_buckets(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    out: list[int] = []
    for item in value:
        if isinstance(item, Mapping):
            bucket = safe_bucket(item.get("bucket"))
            if bucket is not None:
                out.append(bucket)
    return out


def classify(row: Mapping[str, Any], truth: Mapping[str, Any] | None) -> tuple[str, str, int | None]:
    primary = safe_bucket(row.get("primary_bucket"))
    verdict = str(row.get("brain_verdict") or "")
    if not truth:
        return "pending_truth", "truth bucket not available yet", None
    truth_bucket = safe_bucket(truth.get("truth_bucket"))
    if primary is None or truth_bucket is None:
        return "missing_bucket", "primary or truth bucket missing", None
    error = primary - truth_bucket
    if verdict not in CLAIM_VERDICTS:
        return "context_only_not_claimed", f"brain verdict {verdict} did not claim a live bucket", error
    if error == 0:
        return "exact_hit", "primary bucket matched truth", error
    if truth_bucket in runner_buckets(row.get("runner_up_buckets")):
        return "runner_up_hit", "truth was in runner-up buckets", error
    if abs(error) == 1:
        return "neighbor_miss", "primary missed by one bucket", error
    return "wrong_bucket", "primary bucket missed truth by more than one bucket", error


def scored_rows(
    journal_jsonl: Path,
    feature_log_jsonl: Path,
    closeout_json: Path = PAPER_CLOSEOUT_JSON,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_AUDIT_JSONL,
    station_profiles: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    truth = combined_truth_lookup(feature_log_jsonl, closeout_json, source_closeout_jsonl, station_profiles)
    out: list[dict[str, Any]] = []
    for row in iter_jsonl(journal_jsonl):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        fact = truth_for_row(row, truth.get((icao, local_date)))
        audit_verdict, reason, error = classify(row, fact)
        scored = dict(row)
        scored.update(
            {
                "truth_bucket": (fact or {}).get("truth_bucket"),
                "truth_status": (fact or {}).get("truth_status"),
                "truth_max_c": (fact or {}).get("truth_max_c"),
                "truth_source": (fact or {}).get("truth_source"),
                "official_settlement": (fact or {}).get("official_settlement"),
                "audit_verdict": audit_verdict,
                "audit_reason": reason,
                "bucket_error": error,
                "abs_bucket_error": abs(error) if error is not None else None,
            }
        )
        out.append(scored)
    return out


def quality_for(rows_to_score: Sequence[Mapping[str, Any]]) -> str:
    claimed = [row for row in rows_to_score if row.get("audit_verdict") in {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}]
    if not claimed:
        return "waiting_for_truth"
    exact = sum(1 for row in claimed if row.get("audit_verdict") == "exact_hit")
    runner = sum(1 for row in claimed if row.get("audit_verdict") == "runner_up_hit")
    usable = exact + runner
    rate = usable / len(claimed)
    if len(claimed) < 5:
        return "too_few_scored_claims"
    if rate >= 0.75:
        return "brain_truth_good"
    if rate >= 0.55:
        return "brain_truth_watch"
    return "brain_truth_repair"


def group_summary(scored: Sequence[Mapping[str, Any]], field: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        grouped[str(row.get(field) or "unknown")].append(row)
    out: list[dict[str, Any]] = []
    for key, values in sorted(grouped.items()):
        exact = sum(1 for row in values if row.get("audit_verdict") == "exact_hit")
        runner = sum(1 for row in values if row.get("audit_verdict") == "runner_up_hit")
        wrong = sum(1 for row in values if row.get("audit_verdict") in {"neighbor_miss", "wrong_bucket"})
        claimed = exact + runner + wrong
        out.append(
            {
                field: key,
                "rows": len(values),
                "claimed_rows": claimed,
                "exact_hits": exact,
                "runner_up_hits": runner,
                "misses": wrong,
                "usable_hit_rate": None if claimed == 0 else round((exact + runner) / claimed, 6),
                "quality": quality_for(values),
            }
        )
    return out


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    feature_log_jsonl: Path = FEATURE_LOG_JSONL,
    journal_jsonl: Path = JOURNAL_JSONL,
    closeout_json: Path = PAPER_CLOSEOUT_JSON,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_AUDIT_JSONL,
    station_profiles: Mapping[str, Any] | None = None,
    append_current: bool = True,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_payload = read_json(brain_json)
    current = current_observations(brain_payload)
    appended = append_first_snapshots(journal_jsonl, current) if append_current else 0
    scored = scored_rows(journal_jsonl, feature_log_jsonl, closeout_json, source_closeout_jsonl, station_profiles)
    by_verdict = Counter(str(row.get("audit_verdict")) for row in scored)
    claimed = [row for row in scored if row.get("audit_verdict") in {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}]
    misses = [row for row in scored if row.get("audit_verdict") in {"neighbor_miss", "wrong_bucket"}]
    by_brain_verdict = group_summary(scored, "brain_verdict")
    by_icao = group_summary(scored, "icao")
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_truth_audit",
        "read_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "summary": {
            "current_observations": len(current),
            "new_snapshots_appended": appended,
            "scored_snapshots": len(scored),
            "claimed_scored_snapshots": len(claimed),
            "by_audit_verdict": dict(by_verdict),
            "by_truth_source": dict(Counter(str(row.get("truth_source") or "missing") for row in scored)),
            "usable_hit_rate": None
            if not claimed
            else round(
                sum(1 for row in claimed if row.get("audit_verdict") in {"exact_hit", "runner_up_hit"}) / len(claimed),
                6,
            ),
            "quality": quality_for(scored),
            "recent_misses": [
                {
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "primary_bucket": row.get("primary_bucket"),
                    "truth_bucket": row.get("truth_bucket"),
                    "audit_verdict": row.get("audit_verdict"),
                    "brain_verdict": row.get("brain_verdict"),
                    "confidence": row.get("confidence"),
                    "why_this_bucket": row.get("why_this_bucket"),
                }
                for row in sorted(misses, key=lambda item: str(item.get("detected_at_utc") or ""), reverse=True)[:20]
            ],
        },
        "by_brain_verdict": by_brain_verdict,
        "by_icao": by_icao,
        "rows": scored,
        "source_paths": {
            "brain_json": str(brain_json),
            "feature_log_jsonl": str(feature_log_jsonl),
            "journal_jsonl": str(journal_jsonl),
            "closeout_json": str(closeout_json),
            "source_closeout_jsonl": str(source_closeout_jsonl),
            "station_daily_profiles": str(len(station_profiles if station_profiles is not None else STATION_PROFILES)),
        },
    }


def pct(value: Any) -> str:
    parsed = safe_float(value)
    return "—" if parsed is None else f"{parsed * 100:.1f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Truth Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-brain truth QA only**. No market prices, strategy boards, PnL, or execution state are used.",
        "",
        f"- Current observations: **{summary.get('current_observations')}**",
        f"- New snapshots appended: **{summary.get('new_snapshots_appended')}**",
        f"- Scored snapshots: **{summary.get('scored_snapshots')}**",
        f"- Claimed scored snapshots: **{summary.get('claimed_scored_snapshots')}**",
        f"- Usable hit rate: **{pct(summary.get('usable_hit_rate'))}**",
        f"- Quality: **{summary.get('quality')}**",
        f"- By verdict: `{summary.get('by_audit_verdict')}`",
        "",
        "## Recent Misses",
        "",
        "| ICAO | Date | Primary | Truth | Verdict | Brain | Why |",
        "|---|---:|---:|---:|---|---|---|",
    ]
    for row in summary.get("recent_misses") or []:
        lines.append(
            "| `{icao}` | {date} | {primary} | {truth} | {verdict} | {brain} | {why} |".format(
                icao=row.get("icao"),
                date=row.get("local_date"),
                primary=row.get("primary_bucket"),
                truth=row.get("truth_bucket"),
                verdict=row.get("audit_verdict"),
                brain=row.get("brain_verdict"),
                why=row.get("why_this_bucket"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "snapshot_key",
    "detected_at_utc",
    "icao",
    "city",
    "local_date",
    "brain_verdict",
    "primary_bucket",
    "runner_up_buckets",
    "truth_bucket",
    "truth_source",
    "official_settlement",
    "audit_verdict",
    "bucket_error",
    "confidence",
    "heating_path",
    "source_trust",
    "bucket_risk",
    "why_this_bucket",
    "what_would_change_my_mind",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["runner_up_buckets"] = json.dumps(row.get("runner_up_buckets") or [], ensure_ascii=False)
            flat["what_would_change_my_mind"] = ";".join(str(item) for item in row.get("what_would_change_my_mind") or [])
            writer.writerow(flat)


def run_weather_brain_truth_audit() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_truth_audit()
    summary = payload["summary"]
    print(
        "weather_brain_truth_audit "
        f"current={summary['current_observations']} scored={summary['scored_snapshots']} "
        f"quality={summary['quality']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
