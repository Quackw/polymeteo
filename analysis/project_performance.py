from collections import Counter
from typing import Dict, List, Optional


def classify_boundary_margin(boundary_margin) -> Optional[str]:
    if boundary_margin is None:
        return None
    margin = abs(float(boundary_margin))
    if margin < 0.2:
        return "near_boundary"
    if margin < 0.5:
        return "close_boundary"
    return "safe_boundary"


def build_pattern_tags(day_record: Dict) -> List[str]:
    tags = []

    consensus_status = day_record.get("consensus_status")
    nowcast_status = day_record.get("nowcast_status")
    anomaly_rarity = day_record.get("anomaly_rarity")
    boundary_tag = classify_boundary_margin(day_record.get("boundary_margin"))

    if consensus_status:
        tags.append(f"consensus:{consensus_status}")
    if nowcast_status:
        tags.append(f"nowcast:{nowcast_status}")
    if anomaly_rarity:
        tags.append(f"anomaly:{anomaly_rarity}")
    if boundary_tag:
        tags.append(f"boundary:{boundary_tag}")

    return tags


def evaluate_decision_record(day_record: Dict) -> Optional[Dict]:
    decision = day_record.get("decision")
    error = day_record.get("error")
    if decision is None or error is None:
        return None

    error = float(error)
    verdict = None

    if decision == "BUY":
        verdict = "good" if abs(error) <= 1.0 else "bad"
    elif decision == "WAIT":
        verdict = "good" if abs(error) > 1.0 or day_record.get("nowcast_status") == "high" else "bad"
    elif decision == "NO_TRADE":
        edge_pct = day_record.get("edge_pct")
        if edge_pct is not None and abs(float(edge_pct)) >= 0.12 and abs(error) <= 0.7:
            verdict = "bad"
        else:
            verdict = "good"
    elif decision == "REDUCE":
        verdict = "good" if error < 0 else "mixed"

    if verdict is None:
        return None

    return {
        "decision": decision,
        "verdict": verdict,
        "error": error,
        "consensus_status": day_record.get("consensus_status"),
        "nowcast_status": day_record.get("nowcast_status"),
        "anomaly_rarity": day_record.get("anomaly_rarity"),
        "boundary_tag": classify_boundary_margin(day_record.get("boundary_margin")),
        "pattern_tags": build_pattern_tags(day_record),
    }


def summarize_station_performance(stats_log: List[Dict]) -> Optional[Dict]:
    if not stats_log:
        return None

    errors = [float(item["error"]) for item in stats_log if item.get("error") is not None]
    if not errors:
        return None

    decision_records = [evaluate_decision_record(item) for item in stats_log]
    decision_records = [item for item in decision_records if item is not None]

    decision_counts = Counter(item["decision"] for item in decision_records)
    verdict_counts = Counter((item["decision"], item["verdict"]) for item in decision_records)
    consensus_failures = Counter(
        item["consensus_status"] for item in decision_records
        if item["verdict"] == "bad" and item.get("consensus_status")
    )
    nowcast_failures = Counter(
        item["nowcast_status"] for item in decision_records
        if item["verdict"] == "bad" and item.get("nowcast_status")
    )
    strong_patterns = Counter(
        tag for item in decision_records if item["verdict"] == "good" for tag in item.get("pattern_tags", [])
    )
    weak_patterns = Counter(
        tag for item in decision_records if item["verdict"] == "bad" for tag in item.get("pattern_tags", [])
    )
    external_veto_count = sum(
        1
        for raw in stats_log
        if str(raw.get("decision", "")).upper() == "NO_TRADE"
        and "внешний nowcast" in str(raw.get("decision_reason", "")).lower()
    )

    return {
        "sample_size": len(errors),
        "avg_error": round(sum(errors) / len(errors), 2),
        "mae": round(sum(abs(e) for e in errors) / len(errors), 2),
        "decision_counts": dict(decision_counts),
        "verdict_counts": {f"{k[0]}:{k[1]}": v for k, v in verdict_counts.items()},
        "top_consensus_failure": consensus_failures.most_common(1)[0] if consensus_failures else None,
        "top_nowcast_failure": nowcast_failures.most_common(1)[0] if nowcast_failures else None,
        "top_strong_patterns": strong_patterns.most_common(3),
        "top_weak_patterns": weak_patterns.most_common(3),
        "external_nowcast_veto_count": external_veto_count,
    }


def summarize_network_performance(stats_by_station: Dict[str, List[Dict]]) -> Optional[Dict]:
    if not stats_by_station:
        return None

    all_errors: List[float] = []
    decision_counts: Counter = Counter()
    verdict_counts: Counter = Counter()
    consensus_failures: Counter = Counter()
    nowcast_failures: Counter = Counter()
    strong_patterns: Counter = Counter()
    weak_patterns: Counter = Counter()
    external_veto_count = 0
    station_rows = []

    for station_code, stats_log in stats_by_station.items():
        station_summary = summarize_station_performance(stats_log)
        if not station_summary:
            continue

        errors = [float(item["error"]) for item in stats_log if item.get("error") is not None]
        all_errors.extend(errors)
        decision_counts.update(station_summary.get("decision_counts", {}))
        verdict_counts.update(station_summary.get("verdict_counts", {}))
        decision_records = [evaluate_decision_record(item) for item in stats_log]
        decision_records = [item for item in decision_records if item is not None]

        top_consensus = station_summary.get("top_consensus_failure")
        if top_consensus:
            consensus_failures[top_consensus[0]] += top_consensus[1]

        top_nowcast = station_summary.get("top_nowcast_failure")
        if top_nowcast:
            nowcast_failures[top_nowcast[0]] += top_nowcast[1]
        strong_patterns.update(
            tag for item in decision_records if item["verdict"] == "good" for tag in item.get("pattern_tags", [])
        )
        weak_patterns.update(
            tag for item in decision_records if item["verdict"] == "bad" for tag in item.get("pattern_tags", [])
        )
        external_veto_count += int(station_summary.get("external_nowcast_veto_count", 0))

        station_rows.append(
            {
                "station_code": station_code,
                "sample_size": station_summary["sample_size"],
                "avg_error": station_summary["avg_error"],
                "mae": station_summary["mae"],
                "decision_counts": station_summary.get("decision_counts", {}),
                "verdict_counts": station_summary.get("verdict_counts", {}),
            }
        )

    if not all_errors:
        return None

    station_rows.sort(key=lambda row: (row["mae"], -row["sample_size"], row["station_code"]))

    return {
        "sample_size": len(all_errors),
        "avg_error": round(sum(all_errors) / len(all_errors), 2),
        "mae": round(sum(abs(e) for e in all_errors) / len(all_errors), 2),
        "decision_counts": dict(decision_counts),
        "verdict_counts": dict(verdict_counts),
        "top_consensus_failure": consensus_failures.most_common(1)[0] if consensus_failures else None,
        "top_nowcast_failure": nowcast_failures.most_common(1)[0] if nowcast_failures else None,
        "top_strong_patterns": strong_patterns.most_common(5),
        "top_weak_patterns": weak_patterns.most_common(5),
        "external_nowcast_veto_count": external_veto_count,
        "station_rows": station_rows,
    }
