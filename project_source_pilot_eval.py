from __future__ import annotations

from typing import Dict, Iterable, List


def build_source_pilot_rows(candidates: Iterable[Dict]) -> List[Dict]:
    rows: List[Dict] = []
    for candidate in candidates:
        row = dict(candidate)
        rows.append(
            {
                "source_name": row.get("source_name"),
                "free_freemium_paid": row.get("free_freemium_paid"),
                "terms_licensing_risk": row.get("terms_licensing_risk"),
                "integration_complexity": row.get("integration_complexity"),
                "best_cities": row.get("best_cities"),
                "best_regimes": row.get("best_regimes"),
                "expected_uplift": row.get("expected_uplift"),
                "verification_method": row.get("verification_method"),
                "backtestability": row.get("backtestability"),
                "operational_risk": row.get("operational_risk"),
                "priority": row.get("priority"),
                "pilot_recommendation": row.get("pilot_recommendation") or row.get("recommendation"),
                "reference_url": row.get("reference_url"),
            }
        )
    return rows
