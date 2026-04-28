"""Shadow decision interface for future trading-bot integration.

ARCH_TAG: shadow-trading
ARCH_ROLE: prepares primary-vs-consensus decision state; never executes trades
or overrides the live primary forecast path.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional

from monitoring.alignment_metrics import AlignmentMetrics, AlignmentMonitor
from project_paths import data_file


DECISION_LOG_FILE = data_file("trading_decisions_log.jsonl")
SHADOW_VERIFICATION_FILE = data_file("consensus_shadow_verification.jsonl")
DASHBOARD_FILE = data_file("trading_consensus_dashboard.json")


class ForecastSource(str, Enum):
    PRIMARY = "primary"
    CONSENSUS = "consensus"
    NONE = "none"


class DecisionState(str, Enum):
    PRIMARY_LOCK = "PRIMARY_LOCK"
    PRIMARY_WITH_CONSENSUS_SUPPORT = "PRIMARY_WITH_CONSENSUS_SUPPORT"
    DIVERGENCE_MONITOR = "DIVERGENCE_MONITOR"
    CONSENSUS_CANDIDATE = "CONSENSUS_CANDIDATE"
    BREAKDOWN_STATE = "BREAKDOWN_STATE"


@dataclass(frozen=True)
class TradingDecision:
    timestamp_utc: str
    station: str
    local_date: str
    state: DecisionState
    forecast_source_candidate: ForecastSource
    alignment_rate: Optional[float]
    alignment_rate_24h: Optional[float]
    alignment_rate_7d: Optional[float]
    forecast_delta_abs: Optional[float]
    confidence_delta_abs: Optional[float]
    divergence_detected: bool
    regime_mismatch: bool
    shadow_mode: bool
    reason_codes: list
    rollout_gate_passed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["state"] = self.state.value
        payload["forecast_source_candidate"] = self.forecast_source_candidate.value
        return payload

    def to_snapshot(self) -> Dict[str, Any]:
        return {
            "state": self.state.value,
            "forecast_source_candidate": self.forecast_source_candidate.value,
            "alignment_rate": self.alignment_rate,
            "alignment_rate_24h": self.alignment_rate_24h,
            "alignment_rate_7d": self.alignment_rate_7d,
            "forecast_delta_abs": self.forecast_delta_abs,
            "confidence_delta_abs": self.confidence_delta_abs,
            "divergence_detected": self.divergence_detected,
            "regime_mismatch": self.regime_mismatch,
            "shadow_mode": self.shadow_mode,
            "reason_codes": list(self.reason_codes),
            "rollout_gate_passed": self.rollout_gate_passed,
        }


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value


def _read_jsonl(path: Path) -> list:
    if not path.exists():
        return []
    rows = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def _append_jsonl(path: Path, row: Mapping[str, Any], *, dedupe_key: Optional[str] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(row)
    if dedupe_key:
        payload["row_id"] = dedupe_key
        for existing in _read_jsonl(path)[-2000:]:
            if existing.get("row_id") == dedupe_key:
                return
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_json_safe(payload), ensure_ascii=False, allow_nan=False) + "\n")


def _metrics_to_dict(metrics: Any) -> Dict[str, Any]:
    if isinstance(metrics, AlignmentMetrics):
        return metrics.to_dict()
    if isinstance(metrics, Mapping):
        return dict(metrics)
    return {}


class TradingDecisionEngine:
    def __init__(self, *, alignment_monitor: Optional[AlignmentMonitor] = None) -> None:
        self.alignment_monitor = alignment_monitor or AlignmentMonitor()

    def decide(self, trading_input: Mapping[str, Any]) -> TradingDecision:
        metrics = trading_input.get("metrics") or trading_input.get("alignment_metrics") or trading_input
        metric_row = _metrics_to_dict(metrics)
        timestamp = str(metric_row.get("timestamp_utc") or datetime.now(timezone.utc).isoformat(timespec="seconds"))
        station = str(metric_row.get("station") or trading_input.get("station") or "unknown")
        local_date = str(metric_row.get("local_date") or trading_input.get("local_date") or "")
        reason_codes = list(trading_input.get("reason_codes") or [])

        if self._rule_breakdown_state(metric_row):
            state = DecisionState.BREAKDOWN_STATE
            source = ForecastSource.NONE
            reason_codes.append("safe_breakdown_missing_or_invalid_forecast_path")
        elif self._rule_consensus_candidate(metric_row):
            state = DecisionState.CONSENSUS_CANDIDATE
            source = ForecastSource.CONSENSUS
            reason_codes.append("shadow_consensus_candidate_no_execution_override")
        elif self._rule_divergence_monitor(metric_row):
            state = DecisionState.DIVERGENCE_MONITOR
            source = ForecastSource.PRIMARY
            reason_codes.append("primary_consensus_divergence_monitor_only")
        elif self._rule_primary_with_consensus_support(metric_row):
            state = DecisionState.PRIMARY_WITH_CONSENSUS_SUPPORT
            source = ForecastSource.PRIMARY
            reason_codes.append("consensus_supports_primary")
        else:
            state = DecisionState.PRIMARY_LOCK
            source = ForecastSource.PRIMARY
            reason_codes.append("primary_remains_locked")

        alignment_rate_24h = _safe_float(metric_row.get("alignment_rate_24h"))
        alignment_rate_7d = _safe_float(metric_row.get("alignment_rate_7d"))
        alignment_rate = alignment_rate_24h if alignment_rate_24h is not None else alignment_rate_7d

        return TradingDecision(
            timestamp_utc=timestamp,
            station=station,
            local_date=local_date,
            state=state,
            forecast_source_candidate=source,
            alignment_rate=alignment_rate,
            alignment_rate_24h=alignment_rate_24h,
            alignment_rate_7d=alignment_rate_7d,
            forecast_delta_abs=_safe_float(metric_row.get("forecast_delta_abs")),
            confidence_delta_abs=_safe_float(metric_row.get("confidence_delta_abs")),
            divergence_detected=bool(metric_row.get("divergence_detected")),
            regime_mismatch=bool(metric_row.get("regime_mismatch")),
            shadow_mode=True,
            reason_codes=sorted(set(str(code) for code in reason_codes if code)),
            rollout_gate_passed=False,
        )

    def _rule_primary_lock(self, metrics: Mapping[str, Any]) -> bool:
        return str(metrics.get("agreement_bucket") or "") not in {"strong_agreement", "moderate_agreement"}

    def _rule_primary_with_consensus_support(self, metrics: Mapping[str, Any]) -> bool:
        bucket = str(metrics.get("agreement_bucket") or "")
        consensus_quality = _safe_float(metrics.get("consensus_quality_score"))
        primary_quality = _safe_float(metrics.get("primary_quality_score"))
        if bucket != "strong_agreement":
            return False
        if consensus_quality is None or primary_quality is None:
            return True
        return consensus_quality >= primary_quality - 10.0

    def _rule_divergence_monitor(self, metrics: Mapping[str, Any]) -> bool:
        return bool(metrics.get("divergence_detected")) or bool(metrics.get("regime_mismatch"))

    def _rule_consensus_candidate(self, metrics: Mapping[str, Any]) -> bool:
        if not bool(metrics.get("divergence_detected")):
            return False
        consensus_quality = _safe_float(metrics.get("consensus_quality_score"))
        primary_quality = _safe_float(metrics.get("primary_quality_score"))
        alignment_rate_7d = _safe_float(metrics.get("alignment_rate_7d"))
        if consensus_quality is None or primary_quality is None:
            return False
        if consensus_quality < primary_quality + 15.0:
            return False
        # In early rollout the 7d rate may be absent. That still allows a
        # candidate label, but never execution, because shadow_mode is hard true.
        return alignment_rate_7d is None or alignment_rate_7d >= self.alignment_monitor.thresholds.healthy_shadow_alignment_rate

    def _rule_breakdown_state(self, metrics: Mapping[str, Any]) -> bool:
        if bool(metrics.get("missing_data")):
            return True
        bucket = str(metrics.get("agreement_bucket") or "")
        return bucket == "missing_data"

    def log_decision(
        self,
        decision: TradingDecision,
        metrics: Any,
        *,
        decision_path: Optional[Path] = None,
        shadow_verification_path: Optional[Path] = None,
    ) -> None:
        metric_row = _metrics_to_dict(metrics)
        payload = dict(decision.to_dict())
        payload["metrics"] = metric_row
        timestamp = datetime.fromisoformat(decision.timestamp_utc.replace("Z", "+00:00"))
        row_id = f"{decision.station}:{decision.local_date}:{timestamp.strftime('%Y-%m-%dT%H')}"
        _append_jsonl(Path(decision_path or DECISION_LOG_FILE), payload, dedupe_key=row_id)
        _append_jsonl(Path(shadow_verification_path or SHADOW_VERIFICATION_FILE), payload, dedupe_key=row_id)


def build_trading_consensus_dashboard(
    *,
    current_metrics: Optional[Any] = None,
    current_decision: Optional[TradingDecision] = None,
    alignment_history: Optional[Iterable[Mapping[str, Any]]] = None,
    decision_history: Optional[Iterable[Mapping[str, Any]]] = None,
    alignment_monitor: Optional[AlignmentMonitor] = None,
) -> Dict[str, Any]:
    monitor = alignment_monitor or AlignmentMonitor()
    alignment_rows = [dict(row) for row in (alignment_history if alignment_history is not None else monitor.load_hourly_history())]
    decision_rows = [dict(row) for row in (decision_history if decision_history is not None else _read_jsonl(DECISION_LOG_FILE))]
    summary = monitor.build_alignment_summary(alignment_rows)

    breakdown_count = sum(1 for row in decision_rows if row.get("state") == DecisionState.BREAKDOWN_STATE.value)
    candidate_count = sum(1 for row in decision_rows if row.get("state") == DecisionState.CONSENSUS_CANDIDATE.value)
    winner_rows = [row for row in decision_rows if row.get("winner")]
    consensus_wins = sum(1 for row in winner_rows if row.get("winner") == "consensus")
    primary_wins = sum(1 for row in winner_rows if row.get("winner") == "primary")

    current_metrics_dict = _metrics_to_dict(current_metrics) if current_metrics is not None else None
    current_decision_dict = current_decision.to_dict() if current_decision is not None else None
    alerts = []
    if summary.get("alignment_rate_24h") is not None and summary["alignment_rate_24h"] < monitor.thresholds.anomaly_alignment_rate:
        alerts.append("alignment_rate_below_70pct")
    if breakdown_count >= 3:
        alerts.append("repeated_breakdown_states")
    if current_metrics_dict and current_metrics_dict.get("missing_data"):
        alerts.append("missing_consensus_data_on_active_station")

    first_ts = None
    if alignment_rows:
        first_ts = min(str(row.get("timestamp_utc") or "") for row in alignment_rows if row.get("timestamp_utc"))

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "shadow_mode": True,
        "current_health": summary.get("current_health"),
        "alignment_rate_24h": summary.get("alignment_rate_24h"),
        "alignment_rate_7d": summary.get("alignment_rate_7d"),
        "station_breakdown": summary.get("station_breakdown"),
        "divergence_count": summary.get("divergence_count"),
        "anomalies": summary.get("anomaly_count"),
        "breakdown_state_count": breakdown_count,
        "consensus_candidate_count": candidate_count,
        "verification_winner_stats": {
            "sample_size": len(winner_rows),
            "consensus_wins": consensus_wins,
            "primary_wins": primary_wins,
        },
        "rollout_gate_status": {
            "gate_1_engineering_ready": True,
            "gate_2_shadow_14d_ready": False,
            "gate_3_statistical_30d_ready": False,
            "gate_4_production_influence_approved": False,
            "first_seen_at_utc": first_ts,
        },
        "monitoring_alerts": alerts,
        "current_metrics": current_metrics_dict,
        "current_decision": current_decision_dict,
    }


def write_trading_consensus_dashboard(
    *,
    current_metrics: Optional[Any] = None,
    current_decision: Optional[TradingDecision] = None,
    path: Optional[Path] = None,
) -> Dict[str, Any]:
    payload = build_trading_consensus_dashboard(
        current_metrics=current_metrics,
        current_decision=current_decision,
    )
    target = Path(path or DASHBOARD_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(f"{target.suffix}.tmp")
    tmp.write_text(json.dumps(_json_safe(payload), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(target)
    return payload
