from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence


P0_CITIES = ["RJTT", "ZSPD", "UUWW", "EFHK", "LTFM", "EGLC", "LTAC", "LLBG"]
OFFICIAL_SPECI_AUTO_SOURCE = "AviationWeather official METAR data feed / Data API for raw METAR/SPECI/AUTO observations; WIFS only as optional approved-account path"
OFFICIAL_SPECI_AUTO_URL = "https://aviationweather.gov/data/api/"
OFFICIAL_SPECI_AUTO_TERMS = "official government aviation weather source; standard data feed is public, while WIFS may require approved account/API access"


def _load_csv_rows(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _count_auto_runtime_mentions(runtime_snapshot: Dict) -> Dict[str, int]:
    cities = (runtime_snapshot or {}).get("cities") or {}
    result = {}
    for icao in P0_CITIES:
        text = str((cities.get(icao) or {}).get("temperature_text") or "")
        result[icao] = 1 if " AUTO " in text else 0
    return result


def _count_auto_alert_mentions(alerts_path: Path) -> Dict[str, int]:
    counts = {icao: 0 for icao in P0_CITIES}
    if not alerts_path.exists():
        return counts
    with open(alerts_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            payload = row.get("payload") or {}
            city = payload.get("city") or {}
            icao = str(city.get("icao") or "")
            text = str(city.get("temperature_text") or "")
            if icao in counts and " AUTO " in text:
                counts[icao] += 1
    return counts


def _count_ltac_speci_archive(speci_path: Path) -> int:
    if not speci_path.exists():
        return 0
    text = speci_path.read_text(encoding="utf-8", errors="ignore")
    return len(re.findall(r"SPECI LTAC", text))


def build_speci_auto_pilot_rows(
    *,
    runtime_snapshot: Dict,
    alerts_path: Path,
    watchlist_rows: Sequence[Dict],
    city_reliability_rows: Sequence[Dict],
    ltac_speci_archive_path: Path,
) -> List[Dict]:
    watchlist_by_city = {row["icao"]: row for row in watchlist_rows}
    reliability_by_city = {row["icao"]: row for row in city_reliability_rows}
    auto_runtime = _count_auto_runtime_mentions(runtime_snapshot)
    auto_alerts = _count_auto_alert_mentions(alerts_path)
    ltac_speci_count = _count_ltac_speci_archive(ltac_speci_archive_path)
    rows: List[Dict] = []
    for icao in P0_CITIES:
        watch = watchlist_by_city.get(icao, {})
        reliability = reliability_by_city.get(icao, {})
        stale_rate = _safe_float(reliability.get("stale_metar_rate"))
        false_upside_rate = _safe_float(reliability.get("false_upside_after_closeout_rate"))
        latest_grade = watch.get("latest_verification_quality")
        weak_sources = str(watch.get("current_weak_sources") or "")
        city_fit = "low"
        if "METAR" in weak_sources or "PWS/nearby" in weak_sources:
            city_fit = "high"
        elif icao in {"RJTT", "UUWW", "ZSPD"}:
            city_fit = "medium"
        archival_speci_evidence = ltac_speci_count if icao == "LTAC" else 0
        runtime_auto_evidence = int(auto_runtime.get(icao) or 0)
        alert_auto_mentions = int(auto_alerts.get(icao) or 0)

        if city_fit == "high" and (runtime_auto_evidence or archival_speci_evidence or alert_auto_mentions):
            recommendation = "adopt"
            uplift_verdict = "availability uplift confirmed; forecast uplift not yet verified"
            pilot_result = "availability_uplift_yes_forecast_uplift_pending"
        elif city_fit in {"high", "medium"}:
            recommendation = "pilot"
            uplift_verdict = "source-fit is real, but verified uplift is not proven yet"
            pilot_result = "pilot_candidate_no_verified_uplift_yet"
        else:
            recommendation = "defer"
            uplift_verdict = "no clear uplift case; weakness is not observation-cadence-first"
            pilot_result = "no_uplift_case"

        best_use_case = "closeout / quick change"
        if icao == "LTAC":
            best_use_case = "convective quick changes and closeout stabilization"
        elif icao in {"EGLC", "LLBG"}:
            best_use_case = "airport-vs-local conflict resolution near closeout"

        fields_improved = "metar freshness, closeout trust, quick change detection"
        if icao in {"LTAC", "RJTT", "ZSPD"}:
            fields_improved = "closeout trust, rapid change detection, observation cadence in volatile regimes"
        elif icao in {"EGLC", "LLBG"}:
            fields_improved = "airport-vs-local conflict resolution, observation trust, closeout timing"

        source_access = "public AviationWeather METAR feed first; WIFS approved-account path only if richer OPMET access is needed"
        if recommendation == "adopt":
            uplift_class = "availability uplift"
        elif recommendation == "pilot":
            uplift_class = "candidate uplift"
        else:
            uplift_class = "no clear uplift"

        rows.append(
            {
                "icao": icao,
                "official_source": OFFICIAL_SPECI_AUTO_SOURCE,
                "official_source_url": OFFICIAL_SPECI_AUTO_URL,
                "terms_licensing_risk": OFFICIAL_SPECI_AUTO_TERMS,
                "current_weak_sources": weak_sources,
                "before_stale_metar_rate": stale_rate,
                "before_false_upside_after_closeout_rate": false_upside_rate,
                "after_verified_uplift_state": "pending_live_verified_rows" if recommendation in {"adopt", "pilot"} else "not_applicable",
                "latest_verification_quality": latest_grade,
                "runtime_auto_available_now": bool(runtime_auto_evidence),
                "runtime_auto_alert_mentions": alert_auto_mentions,
                "archival_speci_count": archival_speci_evidence,
                "fields_improved": fields_improved,
                "source_access": source_access,
                "pilot_use_case": best_use_case,
                "expected_uplift": "high" if city_fit == "high" else "medium" if city_fit == "medium" else "low",
                "uplift_class": uplift_class,
                "pilot_result": pilot_result,
                "uplift_verdict": uplift_verdict,
                "before_after_summary": (
                    "before = weak observation cadence / stale-closeout risk; after = availability support visible but forecast uplift not yet verified"
                    if recommendation in {"adopt", "pilot"}
                    else "before = weakness driven elsewhere; after = no pilot action"
                ),
                "recommendation": recommendation,
            }
        )
    return rows


def render_speci_auto_pilot_report(rows: Sequence[Dict]) -> str:
    lines = [
        "# SPECI / AUTO pilot assessment",
        "",
        "## Executive summary",
        f"- Recommended official source: **{OFFICIAL_SPECI_AUTO_SOURCE}**.",
        f"- Primary source path: **{OFFICIAL_SPECI_AUTO_URL}**.",
        "- Optional gated path: **https://aviationweather.gov/wifs/api.html**.",
        f"- Access / terms: **{OFFICIAL_SPECI_AUTO_TERMS}**.",
        "- Current evidence supports **observation-availability uplift**, not yet full forecast-uplift proof.",
        "- Best immediate fit: cities with closeout fragility, stale airport observations, or airport-vs-local conflict.",
        "- Strongest city fit right now: `RJTT`, `UUWW`, `EGLC`, `LLBG`, `LTAC`.",
        "",
        "## City verdicts",
        "| ICAO | Weak sources | AUTO now | AUTO alerts | SPECI archive | Fields improved | Stale rate | False upside | Recommendation | Uplift verdict |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {weak} | {auto_now} | {auto_alerts} | {speci} | {fields} | {stale} | {false_upside} | {rec} | {result} |".format(
                icao=row["icao"],
                weak=row["current_weak_sources"],
                auto_now="yes" if row["runtime_auto_available_now"] else "no",
                auto_alerts=row["runtime_auto_alert_mentions"],
                speci=row["archival_speci_count"],
                fields=row["fields_improved"],
                stale="" if row["before_stale_metar_rate"] is None else f"{float(row['before_stale_metar_rate'])*100:.1f}%",
                false_upside="" if row["before_false_upside_after_closeout_rate"] is None else f"{float(row['before_false_upside_after_closeout_rate'])*100:.1f}%",
                rec=row["recommendation"],
                result=row["uplift_verdict"],
            )
        )
    lines.extend(
        [
            "",
            "## Decision",
            "- `adopt` means: legal/official source path is clear enough and current city weakness is observation-cadence-first.",
            "- `pilot` means: source-fit is plausible, but forecast uplift is not yet verified on nightly rows.",
            "- `defer` means: city weakness is driven more by nowcast/models than by airport observation cadence.",
            "- Current package proves **availability/support fit**, not yet **verified before/after forecast uplift**.",
        ]
    )
    return "\n".join(lines) + "\n"
