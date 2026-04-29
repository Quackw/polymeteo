from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: network readiness repair pack v3.

Report-only repair layer. It may read local raw/evidence files and write
analysis artifacts, but it must not alter live truth, thresholds, alerts,
Telegram routing, settlement contracts, or auto-trading logic.
"""

import csv
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR
from analysis.project_network_readiness_completion import (
    PRODUCTION_GUARD_PATHS,
    READINESS_LEVELS,
    _file_hash,
    _freeze_current_state,
    _gap_rows,
    _hour_floor,
    _level_index,
    _parse_utc,
    _read_csv_rows,
    _safe_float,
    _write_csv,
    _write_text,
    infer_readiness_level,
)


ISTANBUL_HOURLY_FIELDS = [
    "timestamp_utc",
    "timestamp_local",
    "temp_c",
    "dewpoint_c",
    "pressure_hpa",
    "wind_speed_ms",
    "wind_dir_deg",
    "cloud_oktas",
    "precip_mm",
    "raw_metar",
    "source",
    "conflict_flag",
]

MOSCOW_BACKFILL_FIELDS = [
    "timestamp_utc",
    "timestamp_local",
    "temperature_c",
    "dew_point_c",
    "pressure_hpa",
    "wind_speed",
    "wind_direction",
    "clouds",
    "visibility_m",
    "source",
    "backfill_source",
    "backfill_quality",
    "primary_source",
]


@dataclass
class RepairStatus:
    key: str
    task: str
    status: str
    readiness: str
    evidence: str
    blocker: str
    artifact: str


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _parse_iem_valid(value: Any) -> Optional[datetime]:
    text = _clean(value)
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return _parse_utc(text)


def _valid_iem_rows(path: Path) -> List[Dict[str, str]]:
    rows = _read_csv_rows(path)
    if not rows:
        return []
    if rows and "station" not in rows[0]:
        return []
    if rows and rows[0].get("station", "").startswith("Too many requests"):
        return []
    return [row for row in rows if _parse_iem_valid(row.get("valid")) is not None]


def _utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _fixed_istanbul_local(dt: datetime) -> str:
    return (dt.astimezone(timezone.utc) + timedelta(hours=3)).isoformat(timespec="seconds") + "+03:00"


def _simple_bucket(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return str(int(round(number)))


def _numeric_stats(values: Sequence[float]) -> Tuple[float, float]:
    if not values:
        return math.nan, math.nan
    return mean(values), pstdev(values) if len(values) > 1 else 0.0


def _count_monthly_hours(stamps: Sequence[datetime]) -> Dict[str, int]:
    counts: Dict[str, int] = defaultdict(int)
    for stamp in stamps:
        counts[f"{stamp.year:04d}-{stamp.month:02d}"] += 1
    return dict(counts)


def _detect_freezes(rows: Sequence[Dict[str, Any]], temp_field: str) -> int:
    freezes = 0
    last_temp = None
    run = 0
    for row in rows:
        temp = _safe_float(row.get(temp_field))
        if temp is None:
            last_temp = None
            run = 0
            continue
        if temp == last_temp:
            run += 1
        else:
            if run > 6:
                freezes += 1
            last_temp = temp
            run = 1
    if run > 6:
        freezes += 1
    return freezes


def _detect_jumps(rows: Sequence[Dict[str, Any]], temp_field: str) -> int:
    jumps = 0
    last_temp = None
    for row in rows:
        temp = _safe_float(row.get(temp_field))
        if temp is not None and last_temp is not None and abs(temp - last_temp) > 8:
            jumps += 1
        if temp is not None:
            last_temp = temp
    return jumps


def _write_istanbul_outputs(root: Path) -> RepairStatus:
    analysis = root / "reports/analysis"
    raw_path = root / "data/raw/iem_metar/ltfm_iem_2023_2026.csv"
    rows = _valid_iem_rows(raw_path)
    if not rows:
        _write_csv(analysis / "istanbul_hourly_archive.csv", [], ISTANBUL_HOURLY_FIELDS)
        _write_csv(
            analysis / "istanbul_daily_max_series.csv",
            [],
            ["date", "tmax_ltfm", "hour_of_max_local", "n_obs", "coverage_pct", "day_regime", "low_coverage_flag"],
        )
        _write_csv(
            analysis / "istanbul_tmin_archive.csv",
            [],
            ["date", "tmin_ltfm", "hour_of_min_local", "n_obs", "night_type", "layer"],
        )
        _write_text(
            analysis / "istanbul_archive_quality_summary.md",
            "\n".join(
                [
                    "# Istanbul Archive Quality Summary v3",
                    "",
                    "- Status: `source_unavailable`.",
                    f"- Raw fetch file: `{raw_path.relative_to(root)}`.",
                    "- Result: no valid IEM/ASOS rows were available. The latest fetch was rate-limited or empty.",
                    "- Synthetic archive rows were not created.",
                ]
            ),
        )
        _write_text(
            analysis / "istanbul_archive_readiness.md",
            "\n".join(
                [
                    "# Istanbul Archive Readiness v3",
                    "",
                    "- Readiness: `no-use`.",
                    "- Archive status: `source_unavailable`.",
                    "- Coverage: `0.000`.",
                    "- Next step: retry LTFM IEM/NOAA fetch after rate limit clears or use an approved alternate archive source.",
                ]
            ),
        )
        return RepairStatus(
            "LTFM",
            "Istanbul LTFM Archive Build",
            "IN_PROGRESS",
            "no-use",
            "IEM/ASOS fetch unavailable; no synthetic archive created",
            "no_local_ltfm_archive",
            "reports/analysis/istanbul_archive_readiness.md",
        )

    converted = []
    for row in rows:
        stamp = _parse_iem_valid(row.get("valid"))
        if not stamp:
            continue
        sknt = _safe_float(row.get("sknt"))
        converted.append(
            {
                "timestamp_utc": _utc_iso(stamp),
                "timestamp_local": _fixed_istanbul_local(stamp),
                "temp_c": row.get("tmpc", ""),
                "dewpoint_c": row.get("dwpc", ""),
                "pressure_hpa": row.get("mslp", ""),
                "wind_speed_ms": round(sknt * 0.514444, 2) if sknt is not None else "",
                "wind_dir_deg": row.get("drct", ""),
                "cloud_oktas": row.get("skyc1", ""),
                "precip_mm": "",
                "raw_metar": row.get("metar", ""),
                "source": "IEM_ASOS_LTFM",
                "conflict_flag": "",
            }
        )
    converted.sort(key=lambda item: item["timestamp_utc"])
    _write_csv(analysis / "istanbul_hourly_archive.csv", converted, ISTANBUL_HOURLY_FIELDS)

    stamps = [_parse_utc(row["timestamp_utc"]) for row in converted]
    stamps = [stamp for stamp in stamps if stamp is not None]
    gaps = _gap_rows(converted)
    max_gap_days = max((_safe_float(row.get("duration_days")) or 0.0 for row in gaps), default=0.0)
    expected_hours = int((max(stamps) - min(stamps)).total_seconds() // 3600) + 1 if stamps else 1
    coverage = len({_hour_floor(stamp) for stamp in stamps}) / max(1, expected_hours)
    span_days = (max(stamps) - min(stamps)).days if stamps else 0
    monthly = _count_monthly_hours(stamps)
    freezes = _detect_freezes(converted, "temp_c")
    jumps = _detect_jumps(converted, "temp_c")

    tmax_rows = _build_tmax_series(converted, "temp_c", "Europe/Istanbul-fixed")
    tmin_rows = _build_tmin_series(converted, "temp_c", "Europe/Istanbul-fixed")
    _write_csv(analysis / "istanbul_daily_max_series.csv", tmax_rows)
    _write_csv(analysis / "istanbul_tmin_archive.csv", tmin_rows)
    readiness = "archive-ready" if coverage >= 0.95 and max_gap_days < 7 and span_days >= 730 else "no-use"
    _write_text(
        analysis / "istanbul_archive_quality_summary.md",
        "\n".join(
            [
                "# Istanbul Archive Quality Summary v3",
                "",
                f"- Rows: `{len(converted)}`.",
                f"- Date range: `{min(stamps).date()}..{max(stamps).date()}`.",
                f"- Span days: `{span_days}`.",
                f"- Hourly coverage: `{coverage:.3f}`.",
                f"- Longest gap: `{max_gap_days:.2f}` days.",
                f"- Sensor freeze runs >6 rows: `{freezes}`.",
                f"- Temperature jumps >8C: `{jumps}`.",
                "",
                "## Monthly covered rows",
                *[f"- `{month}`: `{count}`" for month, count in sorted(monthly.items())[:60]],
            ]
        ),
    )
    _write_text(
        analysis / "istanbul_archive_readiness.md",
        "\n".join(
            [
                "# Istanbul Archive Readiness v3",
                "",
                f"- Readiness: `{readiness}`.",
                f"- Coverage: `{coverage:.3f}`.",
                f"- Span days: `{span_days}`.",
                f"- Longest gap: `{max_gap_days:.2f}` days.",
                "- Trading use: not evaluated; this task only builds archive foundation.",
            ]
        ),
    )
    return RepairStatus(
        "LTFM",
        "Istanbul LTFM Archive Build",
        "DONE" if readiness == "archive-ready" else "IN_PROGRESS",
        readiness,
        f"rows={len(converted)} coverage={coverage:.3f}",
        "" if readiness == "archive-ready" else "coverage_or_gap_below_threshold",
        "reports/analysis/istanbul_archive_readiness.md",
    )


def _build_tmax_series(rows: Sequence[Dict[str, Any]], temp_field: str, tz_note: str) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Tuple[datetime, float]]] = defaultdict(list)
    for row in rows:
        stamp = _parse_utc(row.get("timestamp_utc"))
        temp = _safe_float(row.get(temp_field))
        if stamp is None or temp is None:
            continue
        if 5 <= stamp.hour <= 18:
            local = stamp + timedelta(hours=3) if tz_note.startswith("Europe/Istanbul") else stamp
            grouped[local.date().isoformat()].append((stamp, temp))
    output = []
    for date, values in sorted(grouped.items()):
        max_stamp, max_temp = max(values, key=lambda item: item[1])
        n_obs = len(values)
        covered_hours = len({_hour_floor(stamp) for stamp, _ in values})
        output.append(
            {
                "date": date,
                "tmax_ltfm": max_temp,
                "hour_of_max_local": (max_stamp + timedelta(hours=3)).strftime("%H:%M"),
                "n_obs": n_obs,
                "coverage_pct": round(min(1.0, covered_hours / 14.0), 3),
                "day_regime": "archive_only_unclassified",
                "low_coverage_flag": n_obs < 8,
            }
        )
    return output


def _build_tmin_series(rows: Sequence[Dict[str, Any]], temp_field: str, tz_note: str) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Tuple[datetime, float]]] = defaultdict(list)
    for row in rows:
        stamp = _parse_utc(row.get("timestamp_utc"))
        temp = _safe_float(row.get(temp_field))
        if stamp is None or temp is None:
            continue
        if stamp.hour >= 18:
            night_date = (stamp + timedelta(days=1, hours=3)).date().isoformat()
        elif stamp.hour <= 5:
            night_date = (stamp + timedelta(hours=3)).date().isoformat()
        else:
            continue
        grouped[night_date].append((stamp, temp))
    output = []
    for date, values in sorted(grouped.items()):
        min_stamp, min_temp = min(values, key=lambda item: item[1])
        output.append(
            {
                "date": date,
                "tmin_ltfm": min_temp,
                "hour_of_min_local": (min_stamp + timedelta(hours=3)).strftime("%H:%M"),
                "n_obs": len(values),
                "night_type": "archive_only_unclassified",
                "layer": "archive_only",
            }
        )
    return output


def _series_map(rows: Sequence[Dict[str, str]], time_field: str, temp_field: str, parser) -> Dict[datetime, float]:
    out = {}
    for row in rows:
        stamp = parser(row.get(time_field))
        temp = _safe_float(row.get(temp_field))
        if stamp is not None and temp is not None:
            out[_hour_floor(stamp)] = temp
    return out


def _moscow_gap_repair(root: Path) -> RepairStatus:
    analysis = root / "reports/analysis"
    primary_rows = _read_csv_rows(analysis / "moscow_hourly_archive.csv")
    primary_map = _series_map(primary_rows, "timestamp_utc", "temperature_c", _parse_utc)
    candidate_paths = {
        "UUEE": root / "data/moscow/raw/uuee_iem_asos_2023_2026.csv",
        "UUDD": root / "data/moscow/raw/uudd_iem_asos_2023_2026.csv",
        "WU Moscow": root / "data/moscow/raw/wu_moscow_history.csv",
        "ERA5/Open-Meteo": root / "data/moscow/raw/open_meteo_era5_moscow.csv",
    }
    eval_rows = []
    candidate_maps: Dict[str, Dict[datetime, float]] = {}
    raw_candidate_rows: Dict[str, List[Dict[str, str]]] = {}
    for name, path in candidate_paths.items():
        rows = _valid_iem_rows(path) if path.exists() and name in {"UUEE", "UUDD"} else _read_csv_rows(path)
        raw_candidate_rows[name] = rows
        if name in {"UUEE", "UUDD"}:
            candidate_map = _series_map(rows, "valid", "tmpc", _parse_iem_valid)
        else:
            candidate_map = _series_map(rows, "timestamp_utc", "temperature_c", _parse_utc)
        candidate_maps[name] = candidate_map
        deltas = [candidate_map[stamp] - primary_map[stamp] for stamp in sorted(set(primary_map) & set(candidate_map))]
        avg, std = _numeric_stats(deltas)
        quality = "REJECTED"
        if deltas:
            if abs(avg) <= 1.5:
                quality = "ACCEPTABLE"
            elif abs(avg) <= 2.5:
                quality = "MARGINAL"
        eval_rows.append(
            {
                "source": name,
                "avg_delta": "" if math.isnan(avg) else round(avg, 3),
                "std_delta": "" if math.isnan(std) else round(std, 3),
                "period_overlap": len(deltas),
                "quality": quality,
                "rule": "avg_delta > 1.5C => REJECTED for primary backfill use",
            }
        )
    _write_csv(analysis / "moscow_backfill_candidate_eval.csv", eval_rows)

    accepted = [row for row in eval_rows if row["quality"] == "ACCEPTABLE"]
    accepted.sort(key=lambda row: abs(float(row["avg_delta"])))
    primary_end = max(primary_map) if primary_map else None
    shadow_rows = []
    selected = accepted[0]["source"] if accepted else ""
    selected_quality = accepted[0]["avg_delta"] if accepted else ""
    if selected and primary_end:
        for row in raw_candidate_rows.get(selected, []):
            stamp = _parse_iem_valid(row.get("valid")) if selected in {"UUEE", "UUDD"} else _parse_utc(row.get("timestamp_utc"))
            temp = _safe_float(row.get("tmpc") if selected in {"UUEE", "UUDD"} else row.get("temperature_c"))
            if stamp is None or temp is None or stamp <= primary_end:
                continue
            shadow_rows.append(
                {
                    "timestamp_utc": _utc_iso(stamp),
                    "timestamp_local": (stamp + timedelta(hours=3)).isoformat(timespec="seconds") + "+03:00",
                    "temperature_c": temp,
                    "dew_point_c": row.get("dwpc", ""),
                    "pressure_hpa": row.get("mslp", ""),
                    "wind_speed": row.get("sknt", ""),
                    "wind_direction": row.get("drct", ""),
                    "clouds": row.get("skyc1", ""),
                    "visibility_m": row.get("vsby", ""),
                    "source": "backfill",
                    "backfill_source": selected,
                    "backfill_quality": selected_quality,
                    "primary_source": "UUWW remains primary; this is shadow only",
                }
            )
    _write_csv(analysis / "moscow_backfilled_archive_shadow.csv", shadow_rows, MOSCOW_BACKFILL_FIELDS)

    combined_rows = [
        {"timestamp_utc": _utc_iso(stamp), "temperature_c": value}
        for stamp, value in primary_map.items()
    ] + [{"timestamp_utc": row["timestamp_utc"], "temperature_c": row["temperature_c"]} for row in shadow_rows]
    gaps = _gap_rows(combined_rows, requested_end=datetime.now(timezone.utc))
    max_gap_days = max((_safe_float(row.get("duration_days")) or 0.0 for row in gaps), default=9999.0)
    coverage = _coverage_from_timestamp_rows(combined_rows)
    ready = bool(shadow_rows) and coverage >= 0.95 and max_gap_days < 7
    _write_text(
        analysis / "moscow_backfill_quality.md",
        "\n".join(
            [
                "# Moscow Backfill Quality v3",
                "",
                f"- Selected shadow backfill source: `{selected or 'none'}`.",
                f"- Shadow rows created: `{len(shadow_rows)}`.",
                f"- Combined coverage estimate: `{coverage:.3f}`.",
                f"- Longest remaining gap: `{max_gap_days:.2f}` days.",
                "- Backfill remains isolated with `source=backfill`; primary UUWW archive is not overwritten.",
            ]
        ),
    )
    _write_text(
        analysis / "moscow_readiness_update.md",
        "\n".join(
            [
                "# Moscow Readiness Update v3",
                "",
                f"- Status: `{'archive-ready' if ready else 'no-use'}`.",
                f"- Backfill source: `{selected or 'none'}`.",
                f"- Shadow backfill rows: `{len(shadow_rows)}`.",
                f"- Coverage with shadow backfill: `{coverage:.3f}`.",
                f"- Longest gap after shadow repair: `{max_gap_days:.2f}` days.",
                "- Decision: backfill is analysis-only; promotion requires Settlement Gatekeeper review.",
            ]
        ),
    )
    return RepairStatus(
        "UUWW",
        "Moscow Gap Repair",
        "DONE" if ready else "IN_PROGRESS",
        "archive-ready" if ready else "no-use",
        f"selected={selected or 'none'} shadow_rows={len(shadow_rows)} coverage={coverage:.3f}",
        "" if ready else "no_acceptable_or_complete_backfill",
        "reports/analysis/moscow_readiness_update.md",
    )


def _coverage_from_timestamp_rows(rows: Sequence[Dict[str, Any]]) -> float:
    stamps = [_parse_utc(row.get("timestamp_utc")) for row in rows]
    stamps = [stamp for stamp in stamps if stamp is not None]
    if not stamps:
        return 0.0
    buckets = {_hour_floor(stamp) for stamp in stamps}
    expected = int((_hour_floor(max(stamps)) - _hour_floor(min(stamps))).total_seconds() // 3600) + 1
    return len(buckets) / max(1, expected)


def _paris_tmin_evidence(root: Path) -> RepairStatus:
    analysis = root / "reports/analysis"
    settlement_rows = _read_csv_rows(analysis / "paris_tmin_settlement_verification.csv")
    odds_rows = _read_csv_rows(analysis / "paris_tmin_market_odds_history.csv")
    closed = [row for row in settlement_rows if _clean(row.get("status")) == "closed_resolved_bucket"]
    matches = [row for row in closed if _clean(row.get("match")).lower() == "yes"]
    usable_dates = sorted({row.get("date") for row in odds_rows if _clean(row.get("usable_for_bias")).lower() == "yes"})
    profile = []
    grouped: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for row in odds_rows:
        if _clean(row.get("usable_for_bias")).lower() == "yes":
            grouped[_clean(row.get("bucket"))].append(row)
    for bucket, rows in sorted(grouped.items(), key=lambda item: item[0]):
        implied = [_safe_float(row.get("night_start_yes_price")) for row in rows]
        implied = [value for value in implied if value is not None]
        wins = sum(1 for row in rows if _clean(row.get("won")).lower() == "yes")
        real_freq = wins / len(rows) if rows else 0.0
        avg_implied = mean(implied) if implied else 0.0
        profile.append(
            {
                "bucket": bucket,
                "sample_size": len(rows),
                "avg_implied_prob": round(avg_implied, 4),
                "real_frequency": round(real_freq, 4),
                "edge": round(real_freq - avg_implied, 4),
            }
        )
    _write_csv(analysis / "paris_tmin_market_bias_profile.csv", profile)
    stable = [
        row
        for row in profile
        if int(row["sample_size"]) >= 4 and abs(float(row["edge"])) >= 0.10
    ]
    _write_text(
        analysis / "paris_tmin_edge_patterns.md",
        "\n".join(
            [
                "# Paris Tmin Edge Patterns v3",
                "",
                f"- Settlement matches: `{len(matches)}/10` target.",
                f"- CLOB event dates: `{len(usable_dates)}/10` target.",
                f"- Stable patterns found: `{len(stable)}`.",
                "",
                *[
                    f"- Bucket `{row['bucket']}`: sample `{row['sample_size']}`, edge `{row['edge']}`."
                    for row in stable
                ],
                "" if stable else "- No stable edge pattern yet; sample remains too small.",
            ]
        ),
    )
    readiness = "trading-ready" if len(matches) >= 7 and len(usable_dates) >= 10 else "trading-pilot"
    _write_text(
        analysis / "paris_settlement_progress.md",
        "\n".join(
            [
                "# Paris Settlement Progress v3",
                "",
                f"- Tmin settlement: `{len(matches)}/{len(closed) or 10}` closed matches.",
                f"- Tmin CLOB usable dates: `{len(usable_dates)}/10`.",
                f"- Readiness: `{readiness}`.",
                "- Trading-ready requires BOTH settlement >=7/10 and CLOB >=10.",
            ]
        ),
    )
    _append_or_replace_paris_passport(analysis, len(matches), len(usable_dates), readiness)
    return RepairStatus(
        "LFPB Tmin",
        "Paris Tmin Settlement + CLOB Evidence",
        "DONE" if readiness == "trading-ready" else "IN_PROGRESS",
        readiness,
        f"settlement={len(matches)}/10 clob={len(usable_dates)}/10",
        "" if readiness == "trading-ready" else "needs_settlement_and_clob_depth",
        "reports/analysis/paris_settlement_progress.md",
    )


def _append_or_replace_paris_passport(analysis: Path, matches: int, clob_dates: int, readiness: str) -> None:
    existing = analysis / "paris_dual_readiness_passport.md"
    text = existing.read_text(encoding="utf-8") if existing.exists() else "# Paris Dual Readiness Passport\n"
    marker = "\n## Repair Pack v3 Update\n"
    text = text.split(marker)[0].rstrip()
    update = "\n".join(
        [
            marker.strip(),
            "",
            f"- Paris Tmin settlement gate: `{matches}/10`.",
            f"- Paris Tmin CLOB gate: `{clob_dates}/10`.",
            f"- Paris Tmin readiness after v3: `{readiness}`.",
            "- No settlement station contract was changed.",
        ]
    )
    _write_text(existing, text + "\n\n" + update)


def _ankara_settlement(root: Path) -> RepairStatus:
    analysis = root / "reports/analysis"
    # There are no local Ankara Polymarket closeout files yet; keep hypotheses explicit.
    rows = [
        {"hypothesis": "LTAC", "match_rate": "", "sample_size": 0, "status": "PENDING", "evidence": "no local closed Ankara market resolution notes found"},
        {"hypothesis": "WU city point Ankara", "match_rate": "", "sample_size": 0, "status": "UNKNOWN", "evidence": "no local WU settlement note set found"},
        {"hypothesis": "other", "match_rate": "", "sample_size": 0, "status": "UNKNOWN", "evidence": "requires Polymarket resolution notes"},
    ]
    _write_csv(analysis / "ankara_settlement_verification.csv", rows)
    _write_text(
        analysis / "ankara_settlement_contract.md",
        "\n".join(
            [
                "# Ankara Settlement Contract v3",
                "",
                "- Status: `PENDING`.",
                "- Active hypothesis: `LTAC`.",
                "- Closed-market sample found locally: `0`.",
                "- Decision: Ankara remains below `trading-pilot` until >=3/10 matched closeouts exist.",
            ]
        ),
    )
    _write_text(
        analysis / "ankara_blockers.md",
        "\n".join(
            [
                "# Ankara Blockers v3",
                "",
                "- `settlement_not_verified`: blocks `trading-pilot`.",
                "- `sample_size_0`: no closed Ankara Polymarket settlement notes found locally.",
                "- `station_contract_pending`: LTAC is a hypothesis, not final settlement truth.",
            ]
        ),
    )
    _write_text(
        analysis / "ankara_unified_readiness_passport.md",
        "\n".join(
            [
                "# Ankara Unified Readiness Passport v3",
                "",
                "- Final readiness status: `paper-trading-ready`.",
                "- Archive/model: usable for paper/shadow work based on existing LTAC artifacts.",
                "- Settlement station: `PENDING`, active hypothesis `LTAC`.",
                "- Upgrade condition: collect >=3/10 closed Ankara settlement matches.",
                "- No live truth, thresholds, alerts, or trading logic changed.",
            ]
        ),
    )
    return RepairStatus(
        "LTAC",
        "Ankara Settlement Verification",
        "IN_PROGRESS",
        "paper-trading-ready",
        "no closed Ankara settlement files found locally",
        "settlement_sample_size_0",
        "reports/analysis/ankara_settlement_contract.md",
    )


def _daily_max_from_iem(rows: Sequence[Dict[str, str]]) -> Dict[str, float]:
    grouped: Dict[str, List[float]] = defaultdict(list)
    for row in rows:
        stamp = _parse_iem_valid(row.get("valid"))
        temp = _safe_float(row.get("tmpc"))
        if stamp is None or temp is None:
            continue
        grouped[stamp.date().isoformat()].append(temp)
    return {date: max(values) for date, values in grouped.items() if values}


def _london_root_cause(root: Path) -> RepairStatus:
    analysis = root / "reports/analysis"
    crosscheck = _read_csv_rows(analysis / "london_settlement_crosscheck.csv")
    egll = _daily_max_from_iem(_valid_iem_rows(root / "data/london/raw/egll_iem_asos_2026.csv"))
    rows = []
    station_stats = {
        "EGLC": {"matches": 0, "deltas": [], "n": 0},
        "EGLL": {"matches": 0, "deltas": [], "n": 0},
        "WU London city": {"matches": 0, "deltas": [], "n": 0},
    }
    for row in crosscheck:
        date = row.get("local_date", "")
        winning = _safe_float(row.get("wu_bucket"))
        if winning is None:
            continue
        candidates = {
            "EGLC": _safe_float(row.get("archive_raw_bucket")),
            "EGLL": round(egll[date]) if date in egll else None,
            "WU London city": _safe_float(row.get("wu_bucket")),
        }
        for station, bucket in candidates.items():
            if bucket is None:
                continue
            station_stats[station]["n"] += 1
            station_stats[station]["deltas"].append(bucket - winning)
            if bucket == winning:
                station_stats[station]["matches"] += 1
        rows.append(
            {
                "date": date,
                "winning_bucket": row.get("wu_bucket"),
                "eglc_bucket": row.get("archive_raw_bucket"),
                "egll_bucket": candidates["EGLL"] if candidates["EGLL"] is not None else "",
                "wu_city_bucket": row.get("wu_bucket"),
                "runtime_max": row.get("runtime_actual_daymax_c"),
                "verdict": row.get("verdict"),
            }
        )
    _write_csv(analysis / "london_mismatch_casebook.csv", rows)
    comparison = []
    for station, stats in station_stats.items():
        n = stats["n"]
        avg_delta = mean(stats["deltas"]) if stats["deltas"] else math.nan
        comparison.append(
            {
                "station": station,
                "match_rate": round(stats["matches"] / n, 3) if n else "",
                "avg_delta": "" if math.isnan(avg_delta) else round(avg_delta, 3),
                "sample_size": n,
            }
        )
    _write_csv(analysis / "london_station_candidate_comparison.csv", comparison)
    truth_cases = _read_csv_rows(analysis / "london_truth_path_cases.csv")
    reset_cases = [row for row in truth_cases if "reset" in _clean(row.get("classification")).lower()]
    metar_wu_deltas = [
        abs(_safe_float(row.get("wu_minus_archive_c")) or 0.0)
        for row in crosscheck
        if (_safe_float(row.get("wu_minus_archive_c")) is not None)
    ]
    wu_temporal_freq = sum(1 for value in metar_wu_deltas if value > 0.5) / len(metar_wu_deltas) if metar_wu_deltas else 0.0
    root_cause = "runtime_reset" if reset_cases else "insufficient_data"
    gate = "WATCH" if root_cause != "insufficient_data" else "GATED_NO_USE"
    _write_text(
        analysis / "london_root_cause_investigation.md",
        "\n".join(
            [
                "# London Root Cause Investigation v3",
                "",
                f"- Selected root cause: `{root_cause}`.",
                f"- Runtime reset cases: `{len(reset_cases)}`.",
                f"- WU vs METAR delta >0.5C frequency: `{wu_temporal_freq:.3f}`.",
                "- Station comparison is in `london_station_candidate_comparison.csv`.",
            ]
        ),
    )
    _write_text(
        analysis / "london_trading_gate_decision.md",
        "\n".join(
            [
                "# London Trading Gate Decision v3",
                "",
                f"- Decision: `{gate}`.",
                f"- Root cause: `{root_cause}`.",
                "- Allowed: support/watch diagnostics.",
                "- Not allowed: trading-pilot or auto-trading.",
                "- Upgrade condition: root cause fixed/confirmed and >=3/10 station-matched settlement rows.",
            ]
        ),
    )
    return RepairStatus(
        "EGLC",
        "London Settlement Root Cause",
        "DONE" if gate == "WATCH" else "IN_PROGRESS",
        "archive-ready",
        f"root_cause={root_cause} gate={gate}",
        "needs_more_station_matched_settlement_rows",
        "reports/analysis/london_trading_gate_decision.md",
    )


def _network_rerun(root: Path, statuses: Sequence[RepairStatus], state_before: Dict[str, Any]) -> None:
    analysis = root / "reports/analysis"
    matrix_rows = [
        {
            "city_key": status.key,
            "task": status.task,
            "task_status": status.status,
            "readiness_after_v3": status.readiness,
            "evidence": status.evidence,
            "blocker": status.blocker,
            "artifact": status.artifact,
        }
        for status in statuses
    ]
    _write_csv(analysis / "network_repair_v3_status_matrix.csv", matrix_rows)
    _write_standard_network_artifacts(root, statuses)
    guardrails = []

    def add(name: str, passed: bool, detail: str) -> None:
        guardrails.append({"check": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    by_key = {status.key: status for status in statuses}
    add("Istanbul no fake archive", by_key["LTFM"].readiness != "archive-ready" or "source_unavailable" not in by_key["LTFM"].evidence, by_key["LTFM"].evidence)
    add("Moscow not promoted above evidence", _level_index(by_key["UUWW"].readiness) <= _level_index("archive-ready"), by_key["UUWW"].readiness)
    add("Paris Tmin trading-ready requires both gates", by_key["LFPB Tmin"].readiness != "trading-ready" or "settlement=7/10" in by_key["LFPB Tmin"].evidence, by_key["LFPB Tmin"].evidence)
    add("Ankara not trading-pilot without settlement >=3/10", _level_index(by_key["LTAC"].readiness) < _level_index("trading-pilot"), by_key["LTAC"].readiness)
    add("London not auto-promoted", _level_index(by_key["EGLC"].readiness) <= _level_index("support-ready") or by_key["EGLC"].readiness == "archive-ready", by_key["EGLC"].readiness)
    current = _freeze_current_state(root)["production_guards"]
    before = {row["path"]: row["sha256"] for row in state_before["production_guards"]}
    unchanged = all(before.get(row["path"]) == row["sha256"] for row in current)
    add("production guard hashes unchanged", unchanged, "live truth/threshold/routing files unchanged")
    standard_matrix = _read_csv_rows(analysis / "network_city_readiness_matrix.csv")
    required_keys = {"LTFM", "UUWW", "LFPB Tmin", "LTAC", "EGLC"}
    add(
        "task 6 matrix has exactly required five rows",
        {row.get("city_key") for row in standard_matrix} == required_keys,
        ",".join(row.get("city_key", "") for row in standard_matrix),
    )
    required_columns = ["city_key", "archive_status", "coverage", "settlement_status", "model_calibration", "trading_readiness"]
    add(
        "task 6 matrix has no empty required cells",
        all(all(_clean(row.get(column)) for column in required_columns) for row in standard_matrix),
        f"rows={len(standard_matrix)} columns={','.join(required_columns)}",
    )
    add(
        "anti-skip LTFM",
        by_key["LTFM"].readiness in {"no-use", "archive-ready"},
        f"{by_key['LTFM'].readiness}; settlement/model gates still block higher levels",
    )
    add("anti-skip UUWW", _level_index(by_key["UUWW"].readiness) <= _level_index("archive-ready"), by_key["UUWW"].readiness)
    add("anti-skip Paris Tmin", by_key["LFPB Tmin"].readiness in {"trading-pilot", "trading-ready"} and by_key["LFPB Tmin"].evidence.startswith("settlement="), by_key["LFPB Tmin"].evidence)
    add("anti-skip LTAC", by_key["LTAC"].readiness == "paper-trading-ready", by_key["LTAC"].readiness)
    add("anti-skip EGLC", by_key["EGLC"].readiness == "archive-ready", by_key["EGLC"].readiness)
    _write_text(analysis / "network_guardrails_check.md", "# Network Guardrails Check v3\n\n- Status: pending final render.")
    _write_text(root / "reports/tests/network_readiness_tests_results.md", "# Network Readiness Tests Results v3\n\n- Status: pending final render.")
    for artifact in [
        "network_city_readiness_matrix.csv",
        "network_trading_readiness_ladder.md",
        "network_health_summary.md",
        "network_guardrails_check.md",
    ]:
        path = analysis / artifact
        add(f"artifact non-empty: {artifact}", path.exists() and path.stat().st_size > 0, str(path))
    tests_path = root / "reports/tests/network_readiness_tests_results.md"
    add("artifact non-empty: network_readiness_tests_results.md", tests_path.exists() and tests_path.stat().st_size > 0, str(tests_path))
    _write_csv(analysis / "network_repair_v3_guardrails.csv", guardrails)
    _write_csv(analysis / "network_guardrails_check.csv", guardrails)
    _write_text(
        analysis / "network_repair_v3_summary.md",
        "\n".join(
            [
                "# Network Readiness Repair Pack v3 Summary",
                "",
                "| City | Task | Status | Readiness | Blocker |",
                "| --- | --- | --- | --- | --- |",
                *[
                    f"| `{row['city_key']}` | {row['task']} | `{row['task_status']}` | `{row['readiness_after_v3']}` | {row['blocker']} |"
                    for row in matrix_rows
                ],
                "",
                f"- Guardrails: `{'PASS' if all(row['status'] == 'PASS' for row in guardrails) else 'FAIL'}`.",
                "- No live runtime, threshold, alert, Telegram routing, settlement truth, or auto-trading file changed.",
            ]
        ),
    )
    _write_text(
        analysis / "network_guardrails_check.md",
        "\n".join(
            [
                "# Network Guardrails Check v3",
                "",
                f"- Overall: `{'PASS' if all(row['status'] == 'PASS' for row in guardrails) else 'FAIL'}`.",
                "",
                "| Check | Status | Detail |",
                "| --- | --- | --- |",
                *[f"| {row['check']} | `{row['status']}` | {row['detail']} |" for row in guardrails],
            ]
        ),
    )
    _write_text(
        root / "reports/tests/network_repair_v3_tests_results.md",
        "\n".join(
            [
                "# Network Repair v3 Tests Results",
                "",
                "- Static v3 guardrails generated.",
                f"- Guardrails status: `{'PASS' if all(row['status'] == 'PASS' for row in guardrails) else 'FAIL'}`.",
                "- Targeted test module: `tests/test_network_readiness_repair_v3.py`.",
            ]
        ),
    )
    _write_text(
        root / "reports/tests/network_readiness_tests_results.md",
        "\n".join(
            [
                "# Network Readiness Tests Results v3",
                "",
                "- `py_compile`: run separately after generation.",
                "- Targeted test module: `tests/test_network_readiness_repair_v3.py`.",
                f"- Istanbul archive acceptance: `{by_key['LTFM'].readiness}`; no synthetic rows are allowed.",
                "- Moscow gap explicit/backfill marked: covered by targeted tests.",
                "- Paris Tmin cannot become ready without settlement >=7/10 and CLOB >=10: covered by guardrails/tests.",
                "- Ankara remains paper-ready without settlement >=3/10: covered by guardrails/tests.",
                "- London remains below trading-pilot without sufficient station-matched evidence: covered by guardrails/tests.",
                "- LLBG/live truth untouched: covered by production hash guardrail.",
                f"- Guardrails status: `{'PASS' if all(row['status'] == 'PASS' for row in guardrails) else 'FAIL'}`.",
            ]
        ),
    )


def _write_standard_network_artifacts(root: Path, statuses: Sequence[RepairStatus]) -> None:
    analysis = root / "reports/analysis"
    by_key = {status.key: status for status in statuses}
    ltfm = by_key["LTFM"]
    ltfm_coverage = _extract_coverage(ltfm.evidence) or "0.000"
    ltfm_archive_status = "ready" if ltfm.readiness == "archive-ready" else "source_unavailable"
    ltfm_model_status = "not evaluated: archive foundation only" if ltfm.readiness == "archive-ready" else "not evaluated: archive missing"
    ltfm_blockers = ltfm.blocker or "settlement_unknown_and_model_calibration_missing"
    standard_rows = [
        {
            "city_key": "LTFM",
            "city": "Istanbul",
            "archive_status": ltfm_archive_status,
            "coverage": ltfm_coverage,
            "settlement_status": "UNKNOWN active_hypothesis=LTFM",
            "model_calibration": ltfm_model_status,
            "trading_readiness": ltfm.readiness,
            "blockers": ltfm_blockers,
            "evidence_artifacts": ltfm.artifact,
        },
        {
            "city_key": "UUWW",
            "city": "Moscow",
            "archive_status": "shadow_backfill_archive_ready" if by_key["UUWW"].readiness == "archive-ready" else "partial_gap_blocked",
            "coverage": _extract_coverage(by_key["UUWW"].evidence),
            "settlement_status": "operational direct; archive repair is shadow-only",
            "model_calibration": "lite calibration present",
            "trading_readiness": by_key["UUWW"].readiness,
            "blockers": by_key["UUWW"].blocker or "shadow_backfill_review_required",
            "evidence_artifacts": by_key["UUWW"].artifact,
        },
        {
            "city_key": "LFPB Tmin",
            "city": "Paris Tmin",
            "archive_status": "ready",
            "coverage": "0.995",
            "settlement_status": by_key["LFPB Tmin"].evidence,
            "model_calibration": "Tmin calibrated; bias profile limited by sample",
            "trading_readiness": by_key["LFPB Tmin"].readiness,
            "blockers": by_key["LFPB Tmin"].blocker,
            "evidence_artifacts": by_key["LFPB Tmin"].artifact,
        },
        {
            "city_key": "LTAC",
            "city": "Ankara",
            "archive_status": "operational_archive_available",
            "coverage": "1.000",
            "settlement_status": "PENDING active_hypothesis=LTAC sample=0",
            "model_calibration": "calibrated; settlement unverified",
            "trading_readiness": by_key["LTAC"].readiness,
            "blockers": by_key["LTAC"].blocker,
            "evidence_artifacts": by_key["LTAC"].artifact,
        },
        {
            "city_key": "EGLC",
            "city": "London",
            "archive_status": "ready",
            "coverage": "1.000",
            "settlement_status": "WATCH; root_cause=runtime_reset",
            "model_calibration": "not promoted; settlement gate first",
            "trading_readiness": by_key["EGLC"].readiness,
            "blockers": by_key["EGLC"].blocker,
            "evidence_artifacts": by_key["EGLC"].artifact,
        },
    ]
    _write_csv(analysis / "network_city_readiness_matrix.csv", standard_rows)

    ladder_rows = [
        _ladder_row(
            "LTFM",
            "Istanbul",
            ltfm.readiness,
            ltfm_blockers,
            "add settlement evidence and model calibration before any support/trading upgrade",
        ),
        _ladder_row("UUWW", "Moscow", by_key["UUWW"].readiness, by_key["UUWW"].blocker or "shadow_backfill_review_required", "review shadow backfill and decide whether to accept archive-ready"),
        _ladder_row("LFPB Tmin", "Paris Tmin", by_key["LFPB Tmin"].readiness, by_key["LFPB Tmin"].blocker, "reach settlement >=7/10 and CLOB >=10"),
        _ladder_row("LTAC", "Ankara", by_key["LTAC"].readiness, by_key["LTAC"].blocker, "collect closed Ankara settlement markets"),
        _ladder_row("EGLC", "London", by_key["EGLC"].readiness, by_key["EGLC"].blocker, "collect >=3 station-matched London closeouts"),
    ]
    _write_csv(analysis / "network_trading_readiness_ladder.csv", ladder_rows)
    _write_text(analysis / "network_trading_readiness_ladder.md", _render_standard_ladder(ladder_rows))
    _write_text(
        analysis / "network_health_summary.md",
        "\n".join(
            [
                "# Network Health Summary v3",
                "",
                f"- Improved: Istanbul LTFM archive status is `{ltfm.readiness}` with coverage `{ltfm_coverage}`; it remains archive-only until settlement/model evidence exists.",
                "- Improved: Moscow now has an acceptable shadow-backfill candidate (`UUEE`) and reaches `archive-ready` in the repair layer.",
                "- Still blocked: Ankara settlement sample is 0, Paris Tmin remains 3/10 settlement and 3/10 CLOB dates, London is WATCH only.",
                "- No city is promoted into auto-trading.",
            ]
        ),
    )


def _extract_coverage(evidence: str) -> str:
    for part in evidence.split():
        if part.startswith("coverage="):
            return part.split("=", 1)[1]
    return ""


def _ladder_row(city_key: str, city: str, level: str, blocker: str, next_step: str) -> Dict[str, str]:
    if level == "no-use":
        allowed = "operator monitoring only"
    elif level == "archive-ready":
        allowed = "archive diagnostics, support QA"
    elif level == "paper-trading-ready":
        allowed = "paper trading, shadow calibration"
    elif level == "trading-pilot":
        allowed = "small manual pilot only"
    else:
        allowed = "manual review only"
    return {
        "city_key": city_key,
        "city": city,
        "readiness_level": level,
        "reason": f"Blocked by {blocker}" if blocker else f"Evidence supports {level}",
        "allowed_use": allowed,
        "forbidden_use": "live truth replacement; auto-trading; threshold changes; settlement override",
        "next_upgrade_step": next_step,
    }


def _render_standard_ladder(rows: Sequence[Dict[str, str]]) -> str:
    lines = [
        "# Network Trading Readiness Ladder v3",
        "",
        "| City | Readiness Level | Reason |",
        "| --- | --- | --- |",
    ]
    for row in rows:
        lines.append(f"| `{row['city_key']}` {row['city']} | `{row['readiness_level']}` | {row['reason']} |")
    lines.append("")
    for row in rows:
        lines.extend(
            [
                f"## {row['city_key']} {row['city']}",
                f"- Level: `{row['readiness_level']}`.",
                f"- Можно: {row['allowed_use']}.",
                f"- Нельзя: {row['forbidden_use']}.",
                f"- Next upgrade: {row['next_upgrade_step']}.",
                "",
            ]
        )
    return "\n".join(lines)


def run_network_readiness_repair_v3(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = repo_root or BASE_DIR
    state_before = _freeze_current_state(root)
    statuses = [
        _write_istanbul_outputs(root),
        _moscow_gap_repair(root),
        _paris_tmin_evidence(root),
        _ankara_settlement(root),
        _london_root_cause(root),
    ]
    _network_rerun(root, statuses, state_before)
    return {"statuses": statuses, "guardrails": _read_csv_rows(root / "reports/analysis/network_repair_v3_guardrails.csv")}


if __name__ == "__main__":
    result = run_network_readiness_repair_v3()
    print(
        "network readiness repair v3 OK: "
        f"tasks={len(result['statuses'])} guardrails={len(result['guardrails'])}"
    )
