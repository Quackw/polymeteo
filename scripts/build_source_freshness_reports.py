from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: canonical-analysis freshness/source-health builder invoked by the nightly contour.

import csv
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import data_file
from project_config import CHECKWX_API_KEY

RUNTIME_PATH = ROOT / "runtime" / "polymeteo_minute_state.json"
DAY_STATE_PATH = data_file("day_state.json")
OUT_DIR = ROOT / "reports" / "analysis"


SOURCE_SPECS = [
    {
        "source_id": "metar_pipeline",
        "label": "METAR pipeline",
        "role": "aggregate airport observation chain",
        "used_in": "today,tomorrow,trading,verification",
        "path_order": "NOAA -> AviationWeather -> CheckWX -> cache",
        "cadence_sec": 60,
        "runtime_stale_after_sec": 300,
        "signal_stale_window_min": 35,
        "allowed_stale_window": "<=35m observation age, otherwise degraded",
        "first_signal_capability": "high",
        "notes": "aggregate transport health; can hide stale underlying obs if fetch is recent",
    },
    {
        "source_id": "metar_noaa",
        "label": "NOAA txt METAR",
        "role": "primary airport observation",
        "used_in": "today,trading,verification",
        "path_order": "primary leg",
        "cadence_sec": 60,
        "runtime_stale_after_sec": 300,
        "signal_stale_window_min": 35,
        "allowed_stale_window": "<=35m observation age",
        "first_signal_capability": "high",
        "notes": "best first structured airport signal when healthy",
    },
    {
        "source_id": "metar_avwx",
        "label": "AviationWeather / fetch_avwx",
        "role": "fallback airport observation",
        "used_in": "today,trading,verification",
        "path_order": "fallback after NOAA",
        "cadence_sec": 60,
        "runtime_stale_after_sec": 180,
        "signal_stale_window_min": 35,
        "allowed_stale_window": "<=35m observation age",
        "first_signal_capability": "medium",
        "notes": "not a separate AVWX product layer in runtime; wrapper over AviationWeather fetch path",
    },
    {
        "source_id": "metar_checkwx",
        "label": "CheckWX METAR",
        "role": "secondary airport observation",
        "used_in": "today,trading,verification",
        "path_order": "secondary after NOAA and AviationWeather",
        "cadence_sec": 60,
        "runtime_stale_after_sec": 300,
        "signal_stale_window_min": 35,
        "allowed_stale_window": "<=35m observation age",
        "first_signal_capability": "medium",
        "notes": "implemented but may be disabled if CHECKWX_API_KEY is absent",
    },
    {
        "source_id": "metar_cache",
        "label": "Last-good METAR cache",
        "role": "bridge fallback only",
        "used_in": "today,trading,verification",
        "path_order": "final fallback",
        "cadence_sec": None,
        "runtime_stale_after_sec": None,
        "signal_stale_window_min": None,
        "allowed_stale_window": "current code: unbounded; recommended: <=60m bridge-only",
        "first_signal_capability": "none",
        "notes": "keeps pipeline alive, but should never be treated as fresh new signal",
    },
    {
        "source_id": "wu_local",
        "label": "Weather Underground local obs",
        "role": "local support / resolution signal",
        "used_in": "today,trading,nowcast support",
        "path_order": "parallel local support",
        "cadence_sec": 60,
        "runtime_stale_after_sec": None,
        "signal_stale_window_min": 25,
        "allowed_stale_window": "<=25m observation age",
        "first_signal_capability": "high on configured cities",
        "notes": "currently used in signal path but not represented as runtime source row",
    },
    {
        "source_id": "pws",
        "label": "PWS local station",
        "role": "local support / bias detector",
        "used_in": "today,trading,local conflict checks",
        "path_order": "parallel local support",
        "cadence_sec": 180,
        "runtime_stale_after_sec": 600,
        "signal_stale_window_min": 15,
        "allowed_stale_window": "<=15m observation age",
        "first_signal_capability": "medium on configured cities",
        "notes": "strong microclimate risk; useful only with explicit divergence guards",
    },
    {
        "source_id": "forecast",
        "label": "Open-Meteo full forecast",
        "role": "hourly/daily structure",
        "used_in": "today,tomorrow,trading",
        "path_order": "scheduled refresh",
        "cadence_sec": 3600,
        "runtime_stale_after_sec": 7200,
        "signal_stale_window_min": 180,
        "allowed_stale_window": "<=180m payload age",
        "first_signal_capability": "medium",
        "notes": "forecast transport can be fresh while semantic signal is already stale after closeout shifts",
    },
    {
        "source_id": "models",
        "label": "Multimodel ensemble",
        "role": "forecast run / spread signal",
        "used_in": "today,tomorrow,trading",
        "path_order": "scheduled refresh",
        "cadence_sec": 1800,
        "runtime_stale_after_sec": 3600,
        "signal_stale_window_min": 120,
        "allowed_stale_window": "<=120m model cycle age",
        "first_signal_capability": "medium",
        "notes": "good for repricing after model run; too slow for minute-by-minute obs edge",
    },
    {
        "source_id": "satellite",
        "label": "Satellite radiation",
        "role": "heating/cloud context",
        "used_in": "today,tomorrow",
        "path_order": "scheduled refresh",
        "cadence_sec": 600,
        "runtime_stale_after_sec": 1800,
        "signal_stale_window_min": 30,
        "allowed_stale_window": "<=30m",
        "first_signal_capability": "low",
        "notes": "context source, not primary first-move trigger",
    },
]


@dataclass
class LocalSignalRow:
    icao: str
    fastest_obs_source: Optional[str]
    fastest_obs_age_min: Optional[int]
    metar_age_min: Optional[int]
    wu_age_min: Optional[int]
    pws_age_min: Optional[int]
    fastest_forecast_source: Optional[str]
    fastest_forecast_age_min: Optional[int]
    forecast_age_min: Optional[int]
    model_cycle_age_min: Optional[int]
    lag_note: str


def load_json(path: Path) -> Dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def iso_minus_minutes(anchor_iso: Optional[str], minutes: Optional[int]) -> Optional[str]:
    if not anchor_iso or minutes is None:
        return None
    try:
        base = datetime.fromisoformat(str(anchor_iso).replace("Z", "+00:00"))
        return (base - timedelta(minutes=int(minutes))).isoformat(timespec="seconds")
    except Exception:
        return None


def read_runtime_sources(snapshot: Dict) -> Dict[str, Dict]:
    return dict((snapshot or {}).get("sources") or {})


def build_local_signal_rows(day_state: Dict) -> List[LocalSignalRow]:
    rows: List[LocalSignalRow] = []
    for icao, station in sorted(day_state.items()):
        qc = dict((station or {}).get("last_source_qc_info") or {})
        if not qc:
            continue
        obs_candidates = {
            "metar": qc.get("metar_age_min"),
            "wu": qc.get("wu_age_min") if qc.get("wu_present") else None,
            "pws": qc.get("pws_age_min") if qc.get("pws_present") else None,
        }
        forecast_candidates = {
            "forecast": qc.get("forecast_age_min") if qc.get("forecast_loaded") else None,
            "models": qc.get("model_cycle_age_min"),
        }
        obs_available = {k: v for k, v in obs_candidates.items() if isinstance(v, int)}
        forecast_available = {k: v for k, v in forecast_candidates.items() if isinstance(v, int)}
        fastest_obs = min(obs_available.items(), key=lambda item: item[1]) if obs_available else (None, None)
        fastest_fc = min(forecast_available.items(), key=lambda item: item[1]) if forecast_available else (None, None)

        lag_bits: List[str] = []
        metar_age = obs_candidates.get("metar")
        if metar_age is not None and metar_age >= 20:
            lag_bits.append("METAR signal already ageing while station remains runtime-fresh")
        if fastest_obs[0] == "wu" and metar_age is not None and fastest_obs[1] is not None and metar_age - fastest_obs[1] >= 2:
            lag_bits.append("WU is earlier local signal than airport METAR")
        if fastest_obs[0] == "pws":
            lag_bits.append("PWS is earliest local signal but must stay guarded")
        if fastest_fc[0] == "forecast" and fastest_fc[1] is not None and fastest_fc[1] <= 2:
            lag_bits.append("forecast payload refreshed very recently")
        if fastest_fc[0] == "models" and fastest_fc[1] is not None and fastest_fc[1] == 0:
            lag_bits.append("model cycle is newer than obs payloads")
        if not lag_bits:
            lag_bits.append("no immediate lag signal")

        rows.append(
            LocalSignalRow(
                icao=icao,
                fastest_obs_source=fastest_obs[0],
                fastest_obs_age_min=fastest_obs[1],
                metar_age_min=obs_candidates.get("metar"),
                wu_age_min=obs_candidates.get("wu"),
                pws_age_min=obs_candidates.get("pws"),
                fastest_forecast_source=fastest_fc[0],
                fastest_forecast_age_min=fastest_fc[1],
                forecast_age_min=forecast_candidates.get("forecast"),
                model_cycle_age_min=forecast_candidates.get("models"),
                lag_note="; ".join(lag_bits),
            )
        )
    return rows


def derive_row_for_spec(spec: Dict, runtime_sources: Dict[str, Dict], day_state: Dict, local_rows: List[LocalSignalRow]) -> Dict:
    source_id = spec["source_id"]
    runtime_row = dict(runtime_sources.get(source_id) or {})
    status = runtime_row.get("status")
    current_mode = runtime_row.get("current_mode")
    last_success_at = runtime_row.get("last_success_at")
    last_error = runtime_row.get("last_error")
    last_detail = runtime_row.get("last_detail")
    last_failure_at = runtime_row.get("last_attempt_at") if last_error else None
    health = runtime_row.get("health_state")

    if source_id in {"metar_avwx", "metar_checkwx"} and not runtime_row:
        pipeline = runtime_sources.get("metar_pipeline") or {}
        if source_id == "metar_checkwx" and not str(CHECKWX_API_KEY or "").strip():
            status = "disabled"
            health = "healthy"
            current_mode = "disabled"
        elif (pipeline.get("status") or "") == "fresh":
            status = "standby"
            health = "healthy"
            current_mode = "standby"
    if source_id == "metar_cache":
        # cache is not tracked as a separate runtime source; infer from saved day state
        latest_cache = None
        latest_source = None
        for station in day_state.values():
            ts = (station or {}).get("last_good_metar_at")
            if ts and (latest_cache is None or ts > latest_cache):
                latest_cache = ts
                latest_source = (station or {}).get("last_good_metar_source")
        status = "standby"
        current_mode = "cache_bridge_only"
        health = "degraded"
        last_success_at = latest_cache
        last_error = None
        last_detail = f"latest_saved_source={latest_source}" if latest_source else "no saved cache"
        last_failure_at = None
    if source_id == "wu_local":
        fresh_count = 0
        used_count = 0
        min_age = None
        max_age = None
        for station in day_state.values():
            qc = (station or {}).get("last_source_qc_info") or {}
            if not qc.get("wu_present"):
                continue
            used_count += 1
            age = qc.get("wu_age_min")
            if isinstance(age, int):
                min_age = age if min_age is None else min(min_age, age)
                max_age = age if max_age is None else max(max_age, age)
                if age < 25:
                    fresh_count += 1
        status = "not_runtime_tracked"
        current_mode = "local_support"
        health = "gap"
        last_success_at = None
        last_failure_at = None
        last_error = "not tracked as runtime source"
        last_detail = f"used_on={used_count} cities, fresh_under_qc={fresh_count}, age_range={min_age}-{max_age}m"
    return {
        "source_id": source_id,
        "label": spec["label"],
        "role": spec["role"],
        "used_in": spec["used_in"],
        "path_order": spec["path_order"],
        "cadence_sec": spec["cadence_sec"],
        "runtime_stale_after_sec": spec["runtime_stale_after_sec"],
        "signal_stale_window_min": spec["signal_stale_window_min"],
        "allowed_stale_window": spec["allowed_stale_window"],
        "current_status": status or "not_seen",
        "current_health": health or ("healthy" if status == "fresh" else "gap"),
        "current_mode": current_mode or "unknown",
        "last_success_at": last_success_at,
        "last_failure_at": last_failure_at or "not_tracked",
        "last_error": last_error,
        "last_detail": last_detail,
        "first_signal_capability": spec["first_signal_capability"],
        "timing_gap": spec["notes"],
        "fix_first": _fix_first_for_source(source_id),
    }


def _fix_first_for_source(source_id: str) -> str:
    fixes = {
        "metar_pipeline": "split transport freshness from observation freshness in runtime table",
        "metar_noaa": "keep primary, but expose obs_age alongside fetch success",
        "metar_avwx": "report explicit standby/fallback health even when unused",
        "metar_checkwx": "exercise live path only when API key exists; keep disabled explicit",
        "metar_cache": "bound cache as bridge-only and surface cache age separately",
        "wu_local": "add runtime health row or aggregated WU support row",
        "pws": "keep guarded; expose divergence and duplicate state next to freshness",
        "forecast": "show payload age and semantic stale status together",
        "models": "show run age and spread together; avoid treating hourly freshness as enough",
        "satellite": "keep as context-only; no need to treat as first signal source",
    }
    return fixes.get(source_id, "n/a")


def write_csv(path: Path, rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_source_health_policy(path: Path) -> None:
    lines = [
        "# Source Health Policy",
        "",
        "## Core rule",
        "Runtime health and signal freshness are not the same thing.",
        "",
        "- `healthy` means transport path is alive and last fetch/update is within runtime SLA.",
        "- `degraded` means data path is alive but signal quality is weakened by stale obs, fallback mode, divergence, or sparse support.",
        "- `down` means no usable live path remains.",
        "",
        "## Degradation rules",
        "",
        "1. A single live-source failure must not kill the minute loop.",
        "2. `metar_pipeline` stays alive if any live leg succeeds.",
        "3. `cached_last_good` keeps the city alive but must be marked degraded, not fresh.",
        "4. Observation age must downgrade a source even when fetch transport is fresh.",
        "5. Ambiguous state must be marked degraded, not dead.",
        "6. WU/PWS used in signal logic must have explicit freshness tracking; otherwise they remain operational gaps.",
        "",
        "## Source-specific rules",
        "",
        "- `NOAA primary`: healthy when fetch succeeds and METAR observation age is acceptable.",
        "- `AviationWeather fallback`: healthy as standby; degraded when active fallback is in use because resilience improved but dependency chain already weakened.",
        "- `CheckWX secondary`: healthy only if configured and exercised; otherwise explicit `disabled` or `standby`.",
        "- `last-good cache`: never counts as first fresh signal; only a bridge fallback.",
        "- `WU/PWS`: can be faster than airport obs locally, but must be downgraded on divergence or duplicate/lagged values.",
        "- `forecast/models`: freshness must use payload/run age, not only last successful HTTP transport.",
        "",
        "## Known current gaps",
        "",
        "- `last_failure_at` is not tracked for runtime sources; only current error state is visible.",
        "- `WU` currently participates in signal logic but has no standalone runtime source row.",
        "- top-level runtime can show `metar_pipeline=fresh` while station METAR observation is already 20–30 minutes old.",
        "- cache fallback currently has no hard code-level stale cap; it should remain bridge-only.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_freshness_sla_spec(path: Path) -> None:
    lines = [
        "# Freshness SLA Spec",
        "",
        "## Transport freshness vs signal freshness",
        "",
        "Every source must be evaluated on two clocks:",
        "",
        "1. `transport freshness` — how long since the last successful fetch/update path;",
        "2. `signal freshness` — how old the underlying observation/payload is for actual weather decision-making.",
        "",
        "A source may be transport-fresh and signal-stale at the same time.",
        "",
        "## Current SLA baselines",
        "",
        "| Source | Transport SLA | Signal stale threshold | Notes |",
        "| --- | --- | --- | --- |",
        "| METAR pipeline | 300s | 35m obs age | current runtime already tracks transport; obs age lives in station QC |",
        "| NOAA primary | 300s | 35m obs age | primary airport path |",
        "| AviationWeather fallback | 180s | 35m obs age | fallback-only leg |",
        "| CheckWX secondary | 300s | 35m obs age | only if configured |",
        "| WU local | not yet in runtime | 25m obs age | current gap: signal used, runtime health absent |",
        "| PWS | 600s | 15m obs age | must stay guarded for divergence |",
        "| Forecast payload | 7200s | 180m payload age | hourly refresh, but semantic stale may happen earlier after closeout |",
        "| Models | 3600s | 120m run age | 30m refresher in code |",
        "| Satellite | 1800s | 30m | context source, not primary edge trigger |",
        "| Cache | n/a | current code unbounded; recommended <=60m | bridge-only |",
        "",
        "## SLA interpretation",
        "",
        "- `within transport SLA` does not imply `actionable`.",
        "- `within signal stale threshold` is required before a source can count toward early weather edge.",
        "- fallback sources may preserve continuity without preserving edge quality.",
        "",
        "## Operational recommendation",
        "",
        "The runtime table should expose both clocks side by side: `last_fetch_success_at` and `signal_age_minutes`.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_runtime_report(path: Path, snapshot: Dict, matrix_rows: List[Dict], local_rows: List[LocalSignalRow]) -> None:
    def fmt_age(value: Optional[int]) -> str:
        return "n/a" if value is None else f"{value}m"

    generated_at = snapshot.get("generated_at") or "n/a"
    runtime_sources = read_runtime_sources(snapshot)
    lines = [
        "# Runtime Source Status Report",
        "",
        f"- generated_at: `{generated_at}`",
        f"- overall_status: `{snapshot.get('overall_status')}`",
        "",
        "## Current Source Table",
        "",
        "| Source | Status | Health | Mode | Last success | Last error | Timing note |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in matrix_rows:
        lines.append(
            f"| {row['source_id']} | {row['current_status']} | {row['current_health']} | {row['current_mode']} | "
            f"{row['last_success_at'] or 'n/a'} | {row['last_error'] or 'n/a'} | {row['timing_gap']} |"
        )

    lines.extend(
        [
            "",
            "## Earliest Current Signal By City",
            "",
            "| ICAO | Fastest obs source | Fastest obs age | METAR age | WU age | PWS age | Fastest forecast source | Forecast age | Model age | Note |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in local_rows:
        lines.append(
            f"| {row.icao} | {row.fastest_obs_source or 'n/a'} | {fmt_age(row.fastest_obs_age_min)} | "
            f"{fmt_age(row.metar_age_min)} | "
            f"{fmt_age(row.wu_age_min)} | "
            f"{fmt_age(row.pws_age_min)} | "
            f"{row.fastest_forecast_source or 'n/a'} | "
            f"{fmt_age(row.forecast_age_min)} | "
            f"{fmt_age(row.model_cycle_age_min)} | {row.lag_note} |"
        )

    city_rows = (snapshot.get("cities") or {})
    false_fresh = []
    for icao, city in sorted(city_rows.items()):
        metar_age = city.get("metar_age_min")
        if city.get("status") == "fresh" and isinstance(metar_age, int) and metar_age >= 20:
            false_fresh.append((icao, city))
    lines.extend(
        [
            "",
            "## Where The System Is Currently Late",
            "",
            "- The largest current structural lag is not primary-source failure. It is **fresh transport with ageing observation**.",
            "- Current runtime can still show `metar_pipeline=fresh` while station METAR age is already `20–30m`.",
            "- `WU` can beat airport obs on some cities, but this lead is not visible in the top-level runtime source table.",
            "- `forecast/models` refresh on 60m/30m cadences, so they are inherently slower than observation-driven minute signals on fast intraday days.",
            "",
            "### False-fresh risk examples",
            "",
            "| ICAO | City status | METAR age | Why this matters |",
            "| --- | --- | --- | --- |",
        ]
    )
    for icao, city in false_fresh:
        lines.append(
            f"| {icao} | {city.get('status') or 'n/a'} | {city.get('metar_age_min')}m | runtime stays fresh because fetch succeeded, but the weather signal itself is no longer truly fresh |"
        )

    lines.extend(
        [
            "",
            "## First Signal Verdict",
            "",
            "- **Primary airport signal path**: METAR pipeline is still the earliest structured signal globally when NOAA is healthy.",
            "- **Local edge path**: WU or PWS can beat airport obs on individual cities (`RJTT`, `LTAC`, `LLBG` right now), but those sources are not fully visible in runtime health.",
            "- **Forecast repricing path**: forecast/models are slower by design and should be treated as run-timing signals, not minute-by-minute first alerts.",
            "",
            "## Fix First",
            "",
            "1. Add `signal_age_minutes` next to source transport freshness in runtime health.",
            "2. Add explicit `WU` runtime source reporting or an aggregated `wu_local` health row.",
            "3. Track `last_failure_at` for sources; current runtime stores error reason but not failure timestamp.",
            "4. Cap cache fallback as bridge-only and expose cache age prominently.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    snapshot = load_json(RUNTIME_PATH)
    day_state = load_json(DAY_STATE_PATH)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    local_rows = build_local_signal_rows(day_state)
    runtime_sources = read_runtime_sources(snapshot)
    matrix_rows = [derive_row_for_spec(spec, runtime_sources, day_state, local_rows) for spec in SOURCE_SPECS]

    write_csv(OUT_DIR / "source_freshness_matrix.csv", matrix_rows)
    write_source_health_policy(OUT_DIR / "source_health_policy.md")
    write_freshness_sla_spec(OUT_DIR / "freshness_sla_spec.md")
    write_runtime_report(OUT_DIR / "runtime_source_status_report.md", snapshot, matrix_rows, local_rows)


if __name__ == "__main__":
    main()
