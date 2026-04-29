from __future__ import annotations

import ast
import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo


CACHE_PATH = Path("data/ecmwf_ai/ecmwf_ai_shadow_cache.json")
SPEC_PATH = Path("reports/analysis/ecmwf_ai_benchmark_spec.md")
SINGLE_CSV_PATH = Path("reports/analysis/ecmwf_aifs_single_comparison.csv")
ENS_CSV_PATH = Path("reports/analysis/ecmwf_aifs_ens_comparison.csv")
LEADLAG_REPORT_PATH = Path("reports/analysis/ecmwf_ai_vs_internal_leadlag.md")
STATION_MATRIX_PATH = Path("reports/analysis/ecmwf_ai_station_matrix.csv")
SHADOW_REPORT_PATH = Path("reports/analysis/ecmwf_ai_shadow_report.md")
INTEGRATION_NOTES_PATH = Path("reports/analysis/ecmwf_ai_integration_notes.md")


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def write_csv(path: Path, rows: Sequence[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row.keys()})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def load_station_metadata(repo_root: Path) -> Dict[str, Dict[str, object]]:
    source = (repo_root / "polymeteo_unified.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    for node in module.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if not isinstance(target, ast.Name) or target.id != "STATIONS":
                continue
            if not isinstance(node.value, ast.Dict):
                continue
            stations: Dict[str, Dict[str, object]] = {}
            for key_node, value_node in zip(node.value.keys, node.value.values):
                if not isinstance(key_node, ast.Constant) or not isinstance(value_node, ast.Dict):
                    continue
                icao = str(key_node.value)
                data: Dict[str, object] = {}
                for field_node, field_value in zip(value_node.keys, value_node.values):
                    if not isinstance(field_node, ast.Constant):
                        continue
                    field_name = str(field_node.value)
                    if field_name not in {"name", "lat", "lon", "tz", "peak_local"}:
                        continue
                    if isinstance(field_value, ast.Constant):
                        data[field_name] = field_value.value
                    elif isinstance(field_value, ast.UnaryOp) and isinstance(field_value.operand, ast.Constant):
                        # Handles negative numeric constants.
                        if isinstance(field_value.op, ast.USub):
                            data[field_name] = -field_value.operand.value
                if data:
                    stations[icao] = data
            return stations
    raise RuntimeError("STATIONS metadata not found")


def load_ecmwf_cache(path: Path) -> Dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_forecast_history(repo_root: Path) -> Dict[str, Dict[str, Dict]]:
    path = repo_root / "forecast_history.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    by_city: Dict[str, Dict[str, Dict]] = {}
    for icao, rows in raw.items():
        city_rows: Dict[str, Dict] = {}
        for row in rows:
            date = str(row.get("date") or "")
            if date:
                city_rows[date] = row
        by_city[icao] = city_rows
    return by_city


def load_market_edge_summary(repo_root: Path) -> Dict[str, Dict[str, str]]:
    path = repo_root / "reports" / "analysis" / "market_edge_city_regime_matrix.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return {row["icao"]: row for row in csv.DictReader(handle)}


def load_backtest_reference(repo_root: Path, target_dates: Sequence[str]) -> Dict[Tuple[str, str], Dict]:
    backtest_dir = repo_root / "data" / "backtest_snapshots"
    references: Dict[Tuple[str, str], Dict] = {}
    for date in target_dates:
        path = backtest_dir / f"{date}.jsonl"
        if not path.exists():
            continue
        grouped: Dict[str, List[Dict]] = defaultdict(list)
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                icao = str(row.get("icao") or "")
                local_date = str(row.get("local_date") or "")
                if icao and local_date == date:
                    grouped[icao].append(row)
        for icao, rows in grouped.items():
            rows.sort(key=lambda item: str(item.get("timestamp_utc") or ""))
            first = rows[0]
            references[(icao, date)] = {
                "icao": icao,
                "local_date": date,
                "internal_issue_time_utc": first.get("timestamp_utc"),
                "internal_forecast_max": safe_float(first.get("forecast", {}).get("final_max")),
                "internal_confidence": safe_float(first.get("forecast", {}).get("confidence")),
                "internal_model_avg": safe_float(first.get("models", {}).get("avg")),
                "internal_model_spread": (
                    (lambda rng: safe_float(rng[1]) - safe_float(rng[0]) if isinstance(rng, list) and len(rng) == 2 and safe_float(rng[0]) is not None and safe_float(rng[1]) is not None else None)
                )(first.get("models", {}).get("range")),
                "internal_ecmwf_ifs025": safe_float(first.get("models", {}).get("maxes", {}).get("ecmwf_ifs025")),
                "regime": first.get("signals", {}).get("day_state"),
                "boundary_risk_status": first.get("signals", {}).get("boundary_risk_status"),
                "nowcast_status": first.get("signals", {}).get("nowcast_status"),
                "metar_temp_at_issue": safe_float(first.get("metar", {}).get("temp")),
                "metar_age_min": safe_float(first.get("metar", {}).get("age_min")),
            }
    return references


def _local_date_for_record(record: Dict, station_tz: str) -> str:
    valid_time = datetime.fromisoformat(str(record["valid_time_utc"]).replace("Z", "+00:00"))
    return valid_time.astimezone(ZoneInfo(station_tz)).date().isoformat()


def _lead_hours_for_record(record: Dict) -> float:
    run_time = datetime.fromisoformat(str(record["run_time_utc"]).replace("Z", "+00:00"))
    valid_time = datetime.fromisoformat(str(record["valid_time_utc"]).replace("Z", "+00:00"))
    return (valid_time - run_time).total_seconds() / 3600.0


def build_station_day_benchmark_rows(repo_root: Path) -> Dict[str, List[Dict]]:
    cache = load_ecmwf_cache(repo_root / CACHE_PATH)
    if not cache:
        return {"single_rows": [], "ens_rows": [], "station_rows": []}

    stations = cache.get("stations") or load_station_metadata(repo_root)
    forecast_history = load_forecast_history(repo_root)
    available_dates = sorted(
        {
            local_date
            for record in cache.get("single_records", [])
            for icao in record.get("station_values_c", {})
            if icao in stations
            for local_date in [_local_date_for_record(record, stations[icao]["tz"])]
            if local_date.replace("-", "") == str(record.get("run_date") or "")
        }
    )
    internal_refs = load_backtest_reference(repo_root, available_dates)
    market_edge = load_market_edge_summary(repo_root)

    single_grouped: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    for record in cache.get("single_records", []):
        for icao, value in (record.get("station_values_c") or {}).items():
            meta = stations.get(icao)
            if not meta:
                continue
            local_date = _local_date_for_record(record, str(meta["tz"]))
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            single_grouped[(icao, local_date)].append(
                {
                    "value_c": safe_float(value),
                    "lead_h": _lead_hours_for_record(record),
                    "valid_time_utc": record["valid_time_utc"],
                    "run_date": record["run_date"],
                    "run_cycle": record["run_cycle"],
                }
            )

    ens_cf_grouped: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    for record in cache.get("ens_cf_records", []):
        for icao, value in (record.get("station_values_c") or {}).items():
            meta = stations.get(icao)
            if not meta:
                continue
            local_date = _local_date_for_record(record, str(meta["tz"]))
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            ens_cf_grouped[(icao, local_date)].append(
                {
                    "value_c": safe_float(value),
                    "lead_h": _lead_hours_for_record(record),
                }
            )

    ens_pf_grouped: Dict[Tuple[str, str, str], List[Dict]] = defaultdict(list)
    for record in cache.get("ens_pf_records", []):
        member = str(record.get("member") or "")
        for icao, value in (record.get("station_values_c") or {}).items():
            meta = stations.get(icao)
            if not meta:
                continue
            local_date = _local_date_for_record(record, str(meta["tz"]))
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            ens_pf_grouped[(icao, local_date, member)].append(
                {
                    "value_c": safe_float(value),
                    "lead_h": _lead_hours_for_record(record),
                }
            )

    single_rows: List[Dict] = []
    ens_rows: List[Dict] = []
    station_summary_inputs: Dict[str, List[Tuple[Optional[float], Optional[float], Optional[float], Optional[float], str, str]]] = defaultdict(list)

    for (icao, local_date), records in sorted(single_grouped.items()):
        values = [item["value_c"] for item in records if item["value_c"] is not None]
        if not values:
            continue
        actual = safe_float((forecast_history.get(icao, {}).get(local_date) or {}).get("real_max"))
        internal = internal_refs.get((icao, local_date), {})
        aifs_single_max = round(max(values), 2)
        internal_forecast = safe_float(internal.get("internal_forecast_max"))
        row = {
            "icao": icao,
            "city": stations.get(icao, {}).get("name", icao),
            "local_date": local_date,
            "run_date": records[0]["run_date"],
            "run_cycle": records[0]["run_cycle"],
            "aifs_single_dailymax_c": aifs_single_max,
            "actual_daymax_c": actual,
            "internal_forecast_max_c": internal_forecast,
            "internal_model_avg_c": safe_float(internal.get("internal_model_avg")),
            "existing_ecmwf_ifs025_c": safe_float(internal.get("internal_ecmwf_ifs025")),
            "aifs_single_error_c": None if actual is None else round(aifs_single_max - actual, 2),
            "internal_error_c": None if actual is None or internal_forecast is None else round(internal_forecast - actual, 2),
            "aifs_vs_internal_delta_c": None if internal_forecast is None else round(aifs_single_max - internal_forecast, 2),
            "lead_hours_min": round(min(item["lead_h"] for item in records), 1),
            "lead_hours_max": round(max(item["lead_h"] for item in records), 1),
            "lead_hours_mean": round(mean(item["lead_h"] for item in records), 1),
            "step_count_used": len(values),
            "regime": internal.get("regime"),
            "boundary_risk_status": internal.get("boundary_risk_status"),
            "nowcast_status": internal.get("nowcast_status"),
            "metar_temp_at_issue_c": safe_float(internal.get("metar_temp_at_issue")),
            "metar_age_at_issue_min": safe_float(internal.get("metar_age_min")),
            "market_signal_led_days": safe_float((market_edge.get(icao) or {}).get("signal_led_days")),
            "market_market_led_days": safe_float((market_edge.get(icao) or {}).get("market_led_days")),
            "market_five_minute_reprice_windows": safe_float((market_edge.get(icao) or {}).get("five_minute_reprice_windows")),
        }
        row["aifs_single_vs_outcome_better_than_internal"] = (
            actual is not None
            and internal_forecast is not None
            and abs(aifs_single_max - actual) + 1e-9 < abs(internal_forecast - actual)
        )
        single_rows.append(row)

    ens_keys = sorted({(icao, date) for icao, date, _member in ens_pf_grouped} | set(ens_cf_grouped.keys()))
    for icao, local_date in ens_keys:
        control_values = [item["value_c"] for item in ens_cf_grouped.get((icao, local_date), []) if item["value_c"] is not None]
        control_dailymax = round(max(control_values), 2) if control_values else None
        member_dailymaxes: Dict[str, float] = {}
        member_leads: List[float] = []
        for (member_icao, member_date, member), records in ens_pf_grouped.items():
            if member_icao != icao or member_date != local_date:
                continue
            values = [item["value_c"] for item in records if item["value_c"] is not None]
            if values:
                member_dailymaxes[member] = round(max(values), 2)
                member_leads.extend(item["lead_h"] for item in records)
        sampled_member_values = list(member_dailymaxes.values())
        ens_mean = round(mean(([control_dailymax] if control_dailymax is not None else []) + sampled_member_values), 2) if (control_dailymax is not None or sampled_member_values) else None
        ens_spread = round(max(sampled_member_values + ([control_dailymax] if control_dailymax is not None else [])) - min(sampled_member_values + ([control_dailymax] if control_dailymax is not None else [])), 2) if len(sampled_member_values + ([control_dailymax] if control_dailymax is not None else [])) >= 2 else None
        actual = safe_float((forecast_history.get(icao, {}).get(local_date) or {}).get("real_max"))
        internal = internal_refs.get((icao, local_date), {})
        internal_forecast = safe_float(internal.get("internal_forecast_max"))
        row = {
            "icao": icao,
            "city": stations.get(icao, {}).get("name", icao),
            "local_date": local_date,
            "aifs_ens_control_dailymax_c": control_dailymax,
            "aifs_ens_mean_dailymax_c": ens_mean,
            "aifs_ens_spread_c": ens_spread,
            "actual_daymax_c": actual,
            "internal_forecast_max_c": internal_forecast,
            "aifs_ens_error_c": None if actual is None or ens_mean is None else round(ens_mean - actual, 2),
            "internal_error_c": None if actual is None or internal_forecast is None else round(internal_forecast - actual, 2),
            "sampled_member_count": len(sampled_member_values),
            "expected_member_count": cache.get("ens_expected_member_count", 51),
            "coverage_state": "partial_sample" if len(sampled_member_values) < int(cache.get("ens_expected_member_count", 51)) - 1 else "full",
            "lead_hours_mean": round(mean(member_leads), 1) if member_leads else None,
            "regime": internal.get("regime"),
            "boundary_risk_status": internal.get("boundary_risk_status"),
            "market_signal_led_days": safe_float((market_edge.get(icao) or {}).get("signal_led_days")),
            "market_market_led_days": safe_float((market_edge.get(icao) or {}).get("market_led_days")),
        }
        ens_rows.append(row)

    by_single = {(row["icao"], row["local_date"]): row for row in single_rows}
    by_ens = {(row["icao"], row["local_date"]): row for row in ens_rows}
    for icao, meta in stations.items():
        for local_date in sorted({date for city in forecast_history.values() for date in city.keys()}):
            single = by_single.get((icao, local_date))
            ens = by_ens.get((icao, local_date))
            actual = safe_float((forecast_history.get(icao, {}).get(local_date) or {}).get("real_max"))
            if single is None and ens is None and actual is None:
                continue
            internal = internal_refs.get((icao, local_date), {})
            single_err = safe_float((single or {}).get("aifs_single_error_c"))
            ens_err = safe_float((ens or {}).get("aifs_ens_error_c"))
            internal_err = safe_float((single or ens or {}).get("internal_error_c"))
            if single_err is not None or ens_err is not None or internal_err is not None:
                station_summary_inputs[icao].append(
                    (
                        single_err,
                        ens_err,
                        internal_err,
                        safe_float((ens or {}).get("aifs_ens_spread_c")),
                        str((single or internal).get("regime") or ""),
                        local_date,
                    )
                )

    station_rows: List[Dict] = []
    for icao, items in sorted(station_summary_inputs.items()):
        single_errors = [abs(item[0]) for item in items if item[0] is not None]
        ens_errors = [abs(item[1]) for item in items if item[1] is not None]
        internal_errors = [abs(item[2]) for item in items if item[2] is not None]
        bias_single = mean([item[0] for item in items if item[0] is not None]) if any(item[0] is not None for item in items) else None
        bias_ens = mean([item[1] for item in items if item[1] is not None]) if any(item[1] is not None for item in items) else None
        bias_internal = mean([item[2] for item in items if item[2] is not None]) if any(item[2] is not None for item in items) else None
        spread_values = [item[3] for item in items if item[3] is not None]
        better_days = 0
        worse_days = 0
        for single_err, ens_err, internal_err, _spread, _regime, _date in items:
            benchmark_err = min([abs(err) for err in [single_err, ens_err] if err is not None], default=None)
            if benchmark_err is None or internal_err is None:
                continue
            if benchmark_err + 1e-9 < abs(internal_err):
                better_days += 1
            elif benchmark_err > abs(internal_err) + 1e-9:
                worse_days += 1
        if better_days >= worse_days + 2 and (mean(single_errors) if single_errors else 999) <= (mean(internal_errors) if internal_errors else 999):
            verdict = "AIFS better"
        elif worse_days >= better_days + 2:
            verdict = "internal better"
        elif spread_values and mean(spread_values) > 2.0:
            verdict = "unstable"
        else:
            verdict = "mixed"
        station_rows.append(
            {
                "icao": icao,
                "city": stations.get(icao, {}).get("name", icao),
                "sample_days": len(items),
                "aifs_single_mae_c": None if not single_errors else round(mean(single_errors), 2),
                "aifs_ens_mae_c": None if not ens_errors else round(mean(ens_errors), 2),
                "internal_mae_c": None if not internal_errors else round(mean(internal_errors), 2),
                "aifs_single_bias_c": None if bias_single is None else round(bias_single, 2),
                "aifs_ens_bias_c": None if bias_ens is None else round(bias_ens, 2),
                "internal_bias_c": None if bias_internal is None else round(bias_internal, 2),
                "average_ens_spread_c": None if not spread_values else round(mean(spread_values), 2),
                "benchmark_better_days": better_days,
                "benchmark_worse_days": worse_days,
                "verdict": verdict,
            }
        )

    return {
        "single_rows": single_rows,
        "ens_rows": ens_rows,
        "station_rows": station_rows,
        "cache": cache,
    }


def render_benchmark_spec(cache: Dict) -> str:
    sample_dates = cache.get("run_dates") or []
    return "\n".join(
        [
            "# ECMWF AI benchmark spec",
            "",
            "## Mission",
            "- Add ECMWF AIFS Single and AIFS ENS as an independent benchmark layer for shadow-only forecast verification.",
            "- Use the AI models to compare skill, timing, and stability against the current internal stack, not as auto-action inputs.",
            "",
            "## Scope",
            "- Benchmarked models: `AIFS Single`, `AIFS ENS control`, `AIFS ENS perturbed-member sample`.",
            "- Internal comparison targets: `internal forecast final_max`, `existing model ensemble`, `ECMWF IFS 0.25`, `observed day max`.",
            "- Current benchmark sample dates: " + (", ".join(sample_dates) if sample_dates else "none"),
            "",
            "## Rules",
            "- ECMWF AI output remains `shadow-only` until it passes a separate policy gate.",
            "- Divergence between AIFS and the internal stack is logged; no automatic winner is chosen.",
            "- Partial ENS coverage is allowed, but missing members must be marked explicitly.",
        ]
    ) + "\n"


def render_leadlag_report(single_rows: Sequence[Dict], ens_rows: Sequence[Dict], station_rows: Sequence[Dict]) -> str:
    better_single = [row for row in single_rows if row.get("aifs_single_vs_outcome_better_than_internal")]
    mixed = [row for row in station_rows if row.get("verdict") == "mixed"]
    unstable = [row for row in station_rows if row.get("verdict") == "unstable"]
    best_rows = sorted(
        [row for row in single_rows if row.get("actual_daymax_c") is not None and row.get("internal_error_c") is not None and row.get("aifs_single_error_c") is not None],
        key=lambda row: abs(float(row["aifs_single_error_c"])) - abs(float(row["internal_error_c"])),
    )[:6]
    return "\n".join(
        [
            "# ECMWF AI vs internal lead/lag",
            "",
            "## Reading rule",
            "- This is a shadow benchmark. `Lead/lag` here means whether AIFS already points closer to the eventual outcome at the same decision timestamp where the internal stack is sampled.",
            "- It is not a permission to act; it is a way to see whether the AI benchmark would have offered an earlier or cleaner directional clue.",
            "",
            f"- Station-days where AIFS Single beats the internal snapshot on absolute error: **{len(better_single)}**.",
            f"- Mixed stations: **{', '.join(row['icao'] for row in mixed) if mixed else 'none'}**.",
            f"- Unstable stations: **{', '.join(row['icao'] for row in unstable) if unstable else 'none'}**.",
            "",
            "## Best same-timestamp AIFS gains",
            render_table(
                ["Station", "Date", "AIFS err", "Internal err", "AIFS lead window", "Regime"],
                [
                    [
                        row["icao"],
                        row["local_date"],
                        row["aifs_single_error_c"],
                        row["internal_error_c"],
                        f"{row['lead_hours_min']}-{row['lead_hours_max']}h",
                        row.get("regime") or "-",
                    ]
                    for row in best_rows
                ],
            ),
            "",
            "## Current verdict",
            "- Treat AIFS as an independent benchmark lens. Use it to flag divergence and potentially cleaner same-timestamp signals, but keep it outside live action until a dedicated policy gate exists.",
        ]
    ) + "\n"


def render_shadow_report(single_rows: Sequence[Dict], ens_rows: Sequence[Dict], station_rows: Sequence[Dict], cache: Dict) -> str:
    better = [row["icao"] for row in station_rows if row.get("verdict") == "AIFS better"]
    worse = [row["icao"] for row in station_rows if row.get("verdict") == "internal better"]
    unstable = [row["icao"] for row in station_rows if row.get("verdict") == "unstable"]
    partial_ens = sorted({row["icao"] for row in ens_rows if row.get("coverage_state") == "partial_sample"})
    return "\n".join(
        [
            "# ECMWF AI shadow report",
            "",
            "## Status",
            "- ECMWF AI is integrated in benchmark mode only.",
            f"- Cache generated at: `{cache.get('generated_at_utc') or 'unknown'}`.",
            f"- ENS expected members: `{cache.get('ens_expected_member_count', 51)}`; sampled perturbed members: `{len(cache.get('ens_sampled_members') or [])}`.",
            "",
            "## Verdict",
            f"- AIFS better on current benchmark sample: **{', '.join(better) if better else 'none'}**.",
            f"- Internal stack better: **{', '.join(worse) if worse else 'none'}**.",
            f"- Unstable / noisy benchmark stations: **{', '.join(unstable) if unstable else 'none'}**.",
            f"- ENS partial coverage stations: **{', '.join(partial_ens) if partial_ens else 'none'}**.",
            "",
            "## Policy",
            "- No ECMWF AI forecast is used for live action.",
            "- Any AIFS/internal divergence is logged first and treated as a shadow-only diagnostic.",
            "- ENS spread is useful as a stability lens, not as permission to act.",
        ]
    ) + "\n"


def render_integration_notes(cache: Dict) -> str:
    return "\n".join(
        [
            "# ECMWF AI integration notes",
            "",
            "## Source paths",
            "- AIFS Single: `https://data.ecmwf.int/forecasts/YYYYMMDD/00z/aifs-single/0p25/oper/...-STEP-oper-fc.grib2`",
            "- AIFS ENS control: `https://data.ecmwf.int/forecasts/YYYYMMDD/00z/aifs-ens/0p25/enfo/...-STEP-enfo-cf.grib2`",
            "- AIFS ENS perturbed: `https://data.ecmwf.int/forecasts/YYYYMMDD/00z/aifs-ens/0p25/enfo/...-STEP-enfo-pf.grib2`",
            "",
            "## Runtime mode",
            "- Current implementation is `shadow benchmark only`.",
            "- Fetch/decode happens via a dedicated local benchmark venv using `eccodes`.",
            "- The stdlib report builder reads the cache and never needs the decoder at render time.",
            "",
            "## Cache rules",
            "- If live ECMWF fetch fails, keep the last cache and mark the benchmark as cached shadow mode.",
            "- If ENS members are partially sampled, expose `coverage_state=partial_sample` and never overstate probabilistic skill.",
            "",
            "## Safety",
            "- ECMWF AI output is not wired into `today/tomorrow/trading` live action paths.",
            "- Promotion to any live policy would require a separate guardrail and explicit decision gate.",
            "",
            "## Current cache coverage",
            f"- Run dates in cache: `{', '.join(cache.get('run_dates') or [])}`.",
            f"- Sampled ENS members: `{', '.join(cache.get('ens_sampled_members') or [])}`.",
        ]
    ) + "\n"


def build_ecmwf_ai_benchmark_outputs(repo_root: Path) -> Dict[str, object]:
    results = build_station_day_benchmark_rows(repo_root)
    single_rows = results["single_rows"]
    ens_rows = results["ens_rows"]
    station_rows = results["station_rows"]
    cache = results["cache"]

    spec_path = repo_root / SPEC_PATH
    single_csv_path = repo_root / SINGLE_CSV_PATH
    ens_csv_path = repo_root / ENS_CSV_PATH
    leadlag_path = repo_root / LEADLAG_REPORT_PATH
    station_matrix_path = repo_root / STATION_MATRIX_PATH
    shadow_report_path = repo_root / SHADOW_REPORT_PATH
    integration_notes_path = repo_root / INTEGRATION_NOTES_PATH

    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(render_benchmark_spec(cache), encoding="utf-8")
    write_csv(single_csv_path, single_rows)
    write_csv(ens_csv_path, ens_rows)
    station_matrix_path.parent.mkdir(parents=True, exist_ok=True)
    write_csv(station_matrix_path, station_rows)
    leadlag_path.write_text(render_leadlag_report(single_rows, ens_rows, station_rows), encoding="utf-8")
    shadow_report_path.write_text(render_shadow_report(single_rows, ens_rows, station_rows, cache), encoding="utf-8")
    integration_notes_path.write_text(render_integration_notes(cache), encoding="utf-8")

    return {
        "spec_path": spec_path,
        "single_csv_path": single_csv_path,
        "ens_csv_path": ens_csv_path,
        "leadlag_report_path": leadlag_path,
        "station_matrix_path": station_matrix_path,
        "shadow_report_path": shadow_report_path,
        "integration_notes_path": integration_notes_path,
        "single_rows": single_rows,
        "ens_rows": ens_rows,
        "station_rows": station_rows,
    }
