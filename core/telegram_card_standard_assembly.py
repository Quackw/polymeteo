from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from core.telegram_card_primitives import _to_float
from evidence.project_temperature_truth import build_temperature_truth_note
from sources.project_wu_history_confirm import build_market_reference_display


def _build_market_reference_context(
    snapshot: Dict[str, Any],
) -> Tuple[Optional[Dict[str, str]], Optional[Dict[str, str]]]:
    market_reference = build_market_reference_display(
        market_reference_max_c=_to_float(snapshot.get("market_reference_max_c")),
        market_reference_bucket=snapshot.get("market_reference_bucket"),
        market_reference_source=snapshot.get("market_reference_source"),
        market_reference_status=snapshot.get("market_reference_status"),
        market_reference_finalized=bool(snapshot.get("market_reference_finalized")),
        proxy_day_max_c=_to_float(snapshot.get("day_max_c")),
    )
    truth_note = build_temperature_truth_note(
        {
            "resolution_mode": snapshot.get("resolution_mode"),
            "proxy_max_c": snapshot.get("day_max_c"),
            "settlement_source_max_c": snapshot.get("market_reference_max_c"),
            "settlement_source_status": snapshot.get("market_reference_status"),
            "decision_ladder": snapshot.get("temperature_decision_ladder"),
            "alert_status": snapshot.get("temperature_alert_status"),
            "source_divergence_status": snapshot.get("temperature_source_divergence_status"),
            "canonical_max_c": snapshot.get("temperature_truth_max_c"),
        },
        proxy_max_c=_to_float(snapshot.get("day_max_c")),
    )
    if market_reference and truth_note:
        market_reference = dict(market_reference)
        if truth_note.get("detail"):
            existing_detail = str(market_reference.get("detail") or "").strip()
            extra_detail = str(truth_note.get("detail") or "").strip()
            if extra_detail and extra_detail not in existing_detail:
                market_reference["detail"] = (existing_detail + " " + extra_detail).strip()
        if truth_note.get("status_line"):
            market_reference["status_line"] = str(truth_note["status_line"])
    return market_reference, truth_note
