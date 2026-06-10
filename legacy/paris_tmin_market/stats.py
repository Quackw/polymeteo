from __future__ import annotations

"""Statistics and probability helpers for the Paris Tmin shadow archive."""

from collections import Counter, defaultdict
from statistics import mean, pstdev
from typing import Any, Dict, List, Optional, Sequence

from legacy.paris_tmin_market.io_format import _safe_float
from legacy.paris_tmin_market.paths import TMIN_BUCKETS


def build_night_type_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("night_type") or "unknown")].append(row)
    output: List[Dict[str, Any]] = []
    for night_type in sorted(grouped):
        items = grouped[night_type]
        tmins = [_safe_float(row.get("tmin_c")) for row in items]
        tmins = [v for v in tmins if v is not None]
        rcps = [_safe_float(row.get("rcp_c")) for row in items]
        rcps = [v for v in rcps if v is not None]
        peak_hours = [str(row.get("tmin_time_local") or "")[-5:-3] for row in items if row.get("tmin_time_local")]
        most_common_hour = Counter(peak_hours).most_common(1)
        output.append(
            {
                "night_type": night_type,
                "night_count": len(items),
                "avg_tmin_c": _round(mean(tmins), 2) if tmins else "",
                "std_tmin_c": _round(pstdev(tmins), 2) if len(tmins) > 1 else "",
                "avg_rcp_c": _round(mean(rcps), 2) if rcps else "",
                "std_rcp_c": _round(pstdev(rcps), 2) if len(rcps) > 1 else "",
                "typical_tmin_hour_local": most_common_hour[0][0] if most_common_hour else "",
            }
        )
    return output


def build_monthly_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        date = str(row.get("market_date") or "")
        if len(date) >= 7:
            grouped[date[5:7]].append(row)
    output = []
    for month in sorted(grouped):
        items = grouped[month]
        tmins = [_safe_float(row.get("tmin_c")) for row in items]
        tmins = [v for v in tmins if v is not None]
        rcps = [_safe_float(row.get("rcp_c")) for row in items]
        rcps = [v for v in rcps if v is not None]
        output.append(
            {
                "month": month,
                "night_count": len(items),
                "avg_tmin_c": _round(mean(tmins), 2) if tmins else "",
                "std_tmin_c": _round(pstdev(tmins), 2) if len(tmins) > 1 else "",
                "avg_rcp_c": _round(mean(rcps), 2) if rcps else "",
                "dominant_bucket": Counter(str(row.get("tmin_bucket") or "") for row in items).most_common(1)[0][0],
            }
        )
    return output


def build_bucket_probabilities(rows: Sequence[Dict[str, Any]], *, month: Optional[str] = None, night_type: Optional[str] = None) -> Dict[str, Any]:
    filtered = []
    for row in rows:
        if month and str(row.get("market_date") or "")[5:7] != month:
            continue
        if night_type and str(row.get("night_type") or "") != night_type:
            continue
        filtered.append(row)
    counts = Counter(str(row.get("tmin_bucket") or "") for row in filtered)
    total = sum(counts.values())
    probs = {bucket: (counts.get(bucket, 0) / total if total else None) for bucket in TMIN_BUCKETS}
    return {
        "sample_nights": total,
        "month": month or "all",
        "night_type": night_type or "all",
        "probabilities": probs,
        "counts": {bucket: counts.get(bucket, 0) for bucket in TMIN_BUCKETS},
    }


def build_quality_summary(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {
            "night_count": 0,
            "coverage_full_rate": 0.0,
            "duplicate_timestamp_note": "not_checked",
            "date_range": "",
        }
    coverage_full = sum(1 for row in rows if (_safe_float(row.get("coverage_rate")) or 0.0) >= 0.95)
    return {
        "night_count": len(rows),
        "coverage_full_rate": round(coverage_full / len(rows), 4),
        "date_range": f"{rows[0].get('market_date')}->{rows[-1].get('market_date')}",
        "thin_nights": sum(1 for row in rows if (_safe_float(row.get("coverage_rate")) or 0.0) < 0.75),
    }


def _round(value: Any, digits: int = 2) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{round(number, digits):.{digits}f}"
