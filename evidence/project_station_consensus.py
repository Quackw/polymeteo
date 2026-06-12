from typing import Dict, List, Optional, Tuple


def _support_weight(row: Dict, default_weight: float = 1.0) -> float:
    weight = row.get("weight")
    if weight is not None:
        try:
            return max(0.2, float(weight))
        except (TypeError, ValueError):
            return default_weight

    dist_km = row.get("dist_km")
    if dist_km is None:
        return default_weight

    try:
        dist_km = float(dist_km)
    except (TypeError, ValueError):
        return default_weight

    # Ближайшие станции сильнее, дальние быстро теряют вес.
    return max(0.2, 1.0 / (1.0 + dist_km / 30.0))


def _weighted_mean(values: List[Tuple[float, float]]) -> float:
    total_weight = sum(weight for _, weight in values)
    if total_weight <= 0:
        return 0.0
    return sum(value * weight for value, weight in values) / total_weight


def compute_station_consensus(
    primary_temp: Optional[float],
    nearby: Optional[List[Dict]] = None,
    wu_temp: Optional[float] = None,
    pws_temp: Optional[float] = None,
) -> Optional[Dict]:
    if primary_temp is None:
        return None

    primary_temp = float(primary_temp)
    nearby = nearby or []
    nearby_temps = []
    weighted_support = []
    nearest_neighbor = None

    for row in nearby:
        if row.get("temp") is None:
            continue
        temp = float(row["temp"])
        weight = _support_weight(row)
        nearby_temps.append(temp)
        weighted_support.append((temp, weight))
        dist_km = row.get("dist_km")
        if dist_km is not None:
            try:
                dist_val = float(dist_km)
                if nearest_neighbor is None or dist_val < nearest_neighbor[0]:
                    nearest_neighbor = (dist_val, temp)
            except (TypeError, ValueError):
                pass

    support_temps = list(nearby_temps)
    support_weights = [weight for _, weight in weighted_support]
    if wu_temp is not None:
        support_temps.append(float(wu_temp))
        weighted_support.append((float(wu_temp), 1.4))
        support_weights.append(1.4)
    if pws_temp is not None:
        support_temps.append(float(pws_temp))
        weighted_support.append((float(pws_temp), 1.2))
        support_weights.append(1.2)

    if not support_temps:
        return {
            "status": "insufficient_data",
            "primary_temp": primary_temp,
            "neighbor_count": 0,
            "support_count": 0,
            "consensus_temp": None,
            "delta_from_consensus": None,
            "spread": None,
            "weighted_spread": None,
            "score": 0.5,
        }

    consensus_temp = _weighted_mean(weighted_support)
    min_temp = min(support_temps)
    max_temp = max(support_temps)
    spread = max_temp - min_temp
    delta = primary_temp - consensus_temp
    weighted_spread = sum(
        abs(temp - consensus_temp) * weight for temp, weight in weighted_support
    ) / max(sum(support_weights), 1e-6)

    nearest_neighbor_delta = None
    nearest_neighbor_dist_km = None
    if nearest_neighbor is not None:
        nearest_neighbor_dist_km, nearest_temp = nearest_neighbor
        nearest_neighbor_delta = round(primary_temp - float(nearest_temp), 1)

    if abs(delta) <= 0.45 and weighted_spread <= 0.6 and len(support_temps) >= 3:
        status = "confirmed"
        score = 0.9
    elif delta >= 1.0 and weighted_spread <= 1.3:
        status = "local_hotspot"
        score = 0.3
    elif delta <= -1.0 and weighted_spread <= 1.3:
        status = "local_cool_bias"
        score = 0.35
    elif weighted_spread >= 1.2 or (spread >= 2.0 and weighted_spread >= 0.9):
        status = "mixed"
        score = 0.45
    else:
        status = "soft_confirmed"
        score = 0.7

    if nearest_neighbor_dist_km is not None and nearest_neighbor_dist_km <= 15 and abs(delta) <= 0.8:
        score = min(0.95, score + 0.05)

    if status == "soft_confirmed" and nearest_neighbor_dist_km is not None and nearest_neighbor_dist_km <= 10 and abs(delta) <= 0.8 and weighted_spread <= 0.8:
        status = "confirmed"
        score = max(score, 0.85)

    return {
        "status": status,
        "primary_temp": round(primary_temp, 1),
        "consensus_temp": round(consensus_temp, 1),
        "delta_from_consensus": round(delta, 1),
        "spread": round(spread, 1),
        "weighted_spread": round(weighted_spread, 2),
        "neighbor_count": len(nearby_temps),
        "support_count": len(support_temps),
        "min_temp": round(min_temp, 1),
        "max_temp": round(max_temp, 1),
        "nearest_neighbor_dist_km": round(nearest_neighbor_dist_km, 1) if nearest_neighbor_dist_km is not None else None,
        "nearest_neighbor_delta": nearest_neighbor_delta,
        "score": score,
    }


def compute_reliability_aware_consensus_score(
    consensus_info: Optional[Dict],
    nearby: Optional[List[Dict]] = None,
) -> Dict[str, object]:
    info = dict(consensus_info or {})
    nearby = nearby or []
    status = str(info.get("status") or "insufficient_data")
    score = float(info.get("score") or 0.5)
    flags = []

    neighbor_count = int(info.get("neighbor_count") or 0)
    support_count = int(info.get("support_count") or 0)
    weighted_spread = info.get("weighted_spread")
    try:
        weighted_spread = None if weighted_spread is None else float(weighted_spread)
    except (TypeError, ValueError):
        weighted_spread = None

    if support_count < 2:
        score -= 0.20
        flags.append("sparse_support")
    elif support_count < 4:
        score -= 0.08

    if neighbor_count and len(nearby) >= 3:
        nearest = sorted(
            [float(row.get("dist_km")) for row in nearby if row.get("dist_km") is not None]
        )
        if len(nearest) >= 3 and nearest[2] <= 15.0:
            flags.append("clustered_nearby")
            score -= 0.05

    if weighted_spread is not None and weighted_spread >= 1.2:
        flags.append("wide_consensus_spread")
        score -= 0.10

    if status in {"local_hotspot", "local_cool_bias"}:
        flags.append("local_bias_detected")
    elif status == "mixed":
        flags.append("mixed_support")

    adjusted = max(0.0, min(1.0, round(score, 3)))
    return {
        "status": status,
        "score": adjusted,
        "support_count": support_count,
        "neighbor_count": neighbor_count,
        "flags": flags,
    }
