"""Operator-requested station pauses for new collection and model decisions.

Historical weather, settlement truth and position accounting retain their
original station identities. Remove an entry only when the operator resumes
that city. The executor's literal STATIONS roster must be restored as well.
"""

PAUSED_STATIONS = frozenset({"ZSJN", "ZHCC"})
PAUSE_REASON = "operator_request_2026-09-07_source_layer_review"


def station_is_active(station: object) -> bool:
    """Keep the existing eligibility rules for every non-paused station."""
    return str(station or "").strip().upper() not in PAUSED_STATIONS
