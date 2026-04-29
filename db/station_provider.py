from typing import Dict, List, Optional


def get_station_snapshot(stations: Dict, state: Dict, icao: str) -> Dict:
    cfg = stations[icao]
    st = state[icao]
    return {
        "icao": icao,
        "config": cfg,
        "state": st,
        "last_metar": st.get("last_metar"),
        "day_max": st.get("day_max"),
        "forecast_decision": st.get("forecast_decision"),
    }


def build_runtime_status_snapshots(stations: Dict, state: Dict, temp_formatter) -> List[Dict]:
    rows = []
    for icao, cfg in stations.items():
        st = state[icao]
        metar_ok = st.get("last_metar") is not None
        model_ok = st.get("model_max_avg") is not None
        age = st.get("metar_age_min")
        stale = age is not None and age > 30
        runtime_status = st.get("runtime_status")
        runtime_publish_status = st.get("runtime_publish_status")

        if metar_ok and model_ok and not stale and runtime_status in (None, "unknown", "fresh"):
            rows.append(
                {
                    "kind": "ok",
                    "name": cfg["name"],
                    "temperature_text": temp_formatter(st),
                    "age_text": f"{age}м" if age is not None else "?",
                    "model_value": st.get("model_max_avg"),
                }
            )
            continue

        problems = []
        station_pending = False
        if not metar_ok:
            problems.append(f"нет METAR ({st.get('metar_fail_count', 0)} сбоев)")
        if not model_ok:
            if st.get("model_fail_count", 0) >= 2:
                problems.append(f"нет модели ({st.get('model_fail_count', 0)} сбоев)")
            else:
                problems.append("модель ещё загружается")
                station_pending = True
        if stale:
            problems.append(f"METAR устарел {age}м")
        if runtime_status in {"partial", "failed", "blocked", "stale"}:
            stage = st.get("runtime_last_error_stage")
            reason = st.get("runtime_last_error")
            runtime_text = runtime_status
            if stage and reason:
                runtime_text = f"{runtime_status}: {stage} ({reason})"
            elif reason:
                runtime_text = f"{runtime_status}: {reason}"
            problems.append(f"minute pipeline {runtime_text}")
        if runtime_publish_status in {"blocked", "failed", "stale"}:
            problems.append(f"publish {runtime_publish_status}")

        rows.append(
            {
                "kind": "problem",
                "name": cfg["name"],
                "problems": problems,
                "mark": "⏳" if station_pending and metar_ok and not stale else "❌",
            }
        )
    return rows


def build_performance_snapshot(stations: Dict, state: Dict) -> Dict:
    stats_by_station = {
        icao: state[icao].get("stats_log", [])
        for icao in stations
        if state[icao].get("stats_log")
    }
    boundary_records = []
    for icao, logs in stats_by_station.items():
        for record in logs:
            enriched_record = dict(record)
            enriched_record["station_code"] = icao
            boundary_records.append(enriched_record)

    boundary_records.sort(
        key=lambda item: (
            str(item.get("date") or ""),
            str(item.get("station_code") or ""),
        )
    )
    return {
        "stats_by_station": stats_by_station,
        "boundary_records": boundary_records,
    }


def build_station_lines_for_performance(stations: Dict, summary: Optional[Dict]) -> List[str]:
    if not summary:
        return []

    lines = []
    for row in summary.get("station_rows", []):
        cfg = stations.get(row["station_code"], {"name": row["station_code"]})
        station_decisions = row.get("decision_counts", {})
        buy_good = row.get("verdict_counts", {}).get("BUY:good", 0)
        buy_bad = row.get("verdict_counts", {}).get("BUY:bad", 0)
        decision_text = []
        for key in ("BUY", "WAIT", "NO_TRADE"):
            count = station_decisions.get(key)
            if count:
                decision_text.append(f"{key.replace('_', ' ')} {count}")
        detail = " | ".join(decision_text) if decision_text else "решений мало"
        buy_text = f" | BUY {buy_good}/{buy_bad}" if (buy_good or buy_bad) else ""
        lines.append(f"  {cfg['name']}: MAE {row['mae']:.2f}°C | {detail}{buy_text}")
    return lines
