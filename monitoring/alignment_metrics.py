"""Alignment metrics for primary forecast vs shadow consensus.

ARCH_TAG: monitoring
ARCH_ROLE: shadow-only agreement monitor for future trading-bot integration;
never changes live forecast, alerts, settlement, or execution.
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from project_paths import data_file


HOURLY_LOG_FILE = data_file("alignment_metrics_hourly.jsonl")
DAILY_LOG_FILE = data_file("alignment_metrics_daily.jsonl")
RECENT_HISTORY_MAX_ROWS = 20_000
DEDUPE_TAIL_ROWS = 2_000
_recent_history_lock = threading.RLock()
_recent_history_cache: Dict[Path, Dict[str, Any]] = {}


@dataclass(frozen=True)
class AlignmentThresholds:
    strong_agreement_c: float = 0.7
    moderate_agreement_c: float = 1.5
    high_divergence_c: float = 2.5
    confidence_gap_points: float = 15.0
    anomaly_alignment_rate: float = 0.70
    healthy_shadow_alignment_rate: float = 0.80


@dataclass(frozen=True)
class AlignmentMetrics:
    timestamp_utc: str
    station: str
    local_date: str
    primary_forecast: Optional[float]
    consensus_forecast: Optional[float]
    primary_confidence: Optional[float]
    consensus_confidence: Optional[float]
    primary_regime: Optional[str]
    consensus_regime: Optional[str]
    forecast_delta_abs: Optional[float]
    confidence_delta_abs: Optional[float]
    directional_alignment: Optional[bool]
    regime_alignment: Optional[bool]
    source_cluster_strength: Optional[float]
    consensus_quality_score: Optional[float]
    primary_quality_score: Optional[float]
    agreement_bucket: str
    divergence_detected: bool
    high_divergence_detected: bool
    confidence_gap_significant: bool
    regime_mismatch: bool
    missing_data: bool
    anomaly_flag: bool
    alignment_rate_24h: Optional[float]
    alignment_rate_7d: Optional[float]
    shadow_mode: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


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


def _safe_bool(value: Any) -> Optional[bool]:
    if value is None:
        return None
    return bool(value)


def _parse_time(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value)
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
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


def _read_jsonl_tail(path: Path, max_rows: int) -> List[Dict[str, Any]]:
    """Read only the bounded JSONL tail, preserving row order."""
    if max_rows <= 0 or not path.exists():
        return []
    block_size = 64 * 1024
    chunks: List[bytes] = []
    newline_count = 0
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        position = fh.tell()
        while position > 0 and newline_count <= max_rows:
            size = min(block_size, position)
            position -= size
            fh.seek(position)
            chunk = fh.read(size)
            chunks.append(chunk)
            newline_count += chunk.count(b"\n")
    lines = b"".join(reversed(chunks)).decode("utf-8", errors="replace").splitlines()[-max_rows:]
    rows: List[Dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _compact_history_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "timestamp_utc": row.get("timestamp_utc"),
        "station": row.get("station"),
        "agreement_bucket": row.get("agreement_bucket"),
        "anomaly_flag": row.get("anomaly_flag"),
    }


def _path_signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _read_recent_history(path: Path) -> List[Dict[str, Any]]:
    """Return a compact bounded window and avoid rescanning the growing journal."""
    path = path.resolve()
    with _recent_history_lock:
        signature = _path_signature(path)
        cached = _recent_history_cache.get(path)
        if cached is not None and cached.get("signature") == signature:
            return [dict(row) for row in cached["rows"]]
        rows = [
            _compact_history_row(row)
            for row in _read_jsonl_tail(path, RECENT_HISTORY_MAX_ROWS)
        ]
        _recent_history_cache[path] = {"signature": signature, "rows": rows}
        return [dict(row) for row in rows]


def _update_recent_history_cache(path: Path, row: Mapping[str, Any]) -> None:
    path = path.resolve()
    with _recent_history_lock:
        cached = _recent_history_cache.get(path)
        if cached is None:
            return
        cached_rows = list(cached["rows"])
        cached_rows.append(_compact_history_row(row))
        cached["rows"] = cached_rows[-RECENT_HISTORY_MAX_ROWS:]
        cached["signature"] = _path_signature(path)


def _append_jsonl(path: Path, row: Mapping[str, Any], *, dedupe_key: Optional[str] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(row)
    if dedupe_key:
        payload["row_id"] = dedupe_key
        for existing in _read_jsonl_tail(path, DEDUPE_TAIL_ROWS):
            if existing.get("row_id") == dedupe_key:
                return
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_json_safe(payload), ensure_ascii=False, allow_nan=False) + "\n")
    _update_recent_history_cache(path, payload)


class AlignmentMonitor:
    def __init__(
        self,
        *,
        thresholds: Optional[AlignmentThresholds] = None,
        hourly_path: Optional[Path] = None,
        daily_path: Optional[Path] = None,
    ) -> None:
        self.thresholds = thresholds or AlignmentThresholds()
        self.hourly_path = Path(hourly_path or HOURLY_LOG_FILE)
        self.daily_path = Path(daily_path or DAILY_LOG_FILE)

    def compute(
        self,
        primary: Mapping[str, Any],
        consensus: Mapping[str, Any],
        *,
        station: Optional[str] = None,
        local_date: Optional[str] = None,
        timestamp_utc: Optional[str] = None,
        metrics_history: Optional[Iterable[Mapping[str, Any]]] = None,
    ) -> AlignmentMetrics:
        timestamp = timestamp_utc or datetime.now(timezone.utc).isoformat(timespec="seconds")
        primary_forecast = _safe_float(
            primary.get("forecast")
            or primary.get("predicted_max")
            or primary.get("primary_predicted_max")
            or primary.get("primary_max")
        )
        consensus_forecast = _safe_float(
            consensus.get("consensus_max")
            or consensus.get("consensus_predicted_max")
            or consensus.get("forecast")
        )
        primary_confidence = _safe_float(primary.get("confidence") or primary.get("primary_confidence"))
        consensus_confidence = _safe_float(
            consensus.get("consensus_confidence")
            or consensus.get("confidence")
        )
        primary_regime = primary.get("regime") or primary.get("primary_regime")
        consensus_regime = consensus.get("consensus_regime") or consensus.get("regime")

        missing_data = primary_forecast is None or consensus_forecast is None
        forecast_delta_abs = None if missing_data else round(abs(primary_forecast - consensus_forecast), 3)
        confidence_delta_abs = (
            None
            if primary_confidence is None or consensus_confidence is None
            else round(abs(primary_confidence - consensus_confidence), 3)
        )

        primary_direction = primary.get("direction") or primary.get("directional_bias")
        consensus_direction = consensus.get("direction") or consensus.get("directional_bias")
        directional_alignment = None
        if primary_direction and consensus_direction:
            directional_alignment = str(primary_direction) == str(consensus_direction)
        elif forecast_delta_abs is not None:
            directional_alignment = forecast_delta_abs <= self.thresholds.moderate_agreement_c

        regime_alignment = None
        if primary_regime and consensus_regime:
            regime_alignment = str(primary_regime) == str(consensus_regime)

        consensus_spread = _safe_float(consensus.get("consensus_spread"))
        source_cluster_strength = self._cluster_strength(consensus_spread)
        consensus_quality_score = self._quality_score(
            confidence=consensus_confidence,
            spread=consensus_spread,
            quality_flag=consensus.get("consensus_quality_flag"),
            missing_data=missing_data,
        )
        primary_quality_score = self._quality_score(
            confidence=primary_confidence,
            spread=_safe_float(primary.get("model_spread") or primary.get("spread")),
            quality_flag=primary.get("quality_flag"),
            missing_data=primary_forecast is None,
        )

        agreement_bucket = self.classify_alignment_delta(forecast_delta_abs, missing_data=missing_data)
        divergence_detected = agreement_bucket in {"divergence", "high_divergence"}
        high_divergence_detected = agreement_bucket == "high_divergence"
        confidence_gap_significant = bool(
            confidence_delta_abs is not None
            and confidence_delta_abs >= self.thresholds.confidence_gap_points
        )
        regime_mismatch = regime_alignment is False

        history = [dict(row) for row in (metrics_history if metrics_history is not None else self.load_recent_hourly_history())]
        alignment_rate_24h = self._alignment_rate(history, hours=24, station=station, now_timestamp=timestamp)
        alignment_rate_7d = self._alignment_rate(history, hours=24 * 7, station=station, now_timestamp=timestamp)
        anomaly_flag = self.detect_anomaly(history + [{"agreement_bucket": agreement_bucket, "station": station, "timestamp_utc": timestamp}])

        return AlignmentMetrics(
            timestamp_utc=timestamp,
            station=str(station or primary.get("station") or consensus.get("station") or "unknown"),
            local_date=str(local_date or primary.get("local_date") or consensus.get("local_date") or ""),
            primary_forecast=None if primary_forecast is None else round(primary_forecast, 3),
            consensus_forecast=None if consensus_forecast is None else round(consensus_forecast, 3),
            primary_confidence=None if primary_confidence is None else round(primary_confidence, 3),
            consensus_confidence=None if consensus_confidence is None else round(consensus_confidence, 3),
            primary_regime=None if primary_regime is None else str(primary_regime),
            consensus_regime=None if consensus_regime is None else str(consensus_regime),
            forecast_delta_abs=forecast_delta_abs,
            confidence_delta_abs=confidence_delta_abs,
            directional_alignment=directional_alignment,
            regime_alignment=regime_alignment,
            source_cluster_strength=source_cluster_strength,
            consensus_quality_score=consensus_quality_score,
            primary_quality_score=primary_quality_score,
            agreement_bucket=agreement_bucket,
            divergence_detected=divergence_detected,
            high_divergence_detected=high_divergence_detected,
            confidence_gap_significant=confidence_gap_significant,
            regime_mismatch=regime_mismatch,
            missing_data=missing_data,
            anomaly_flag=anomaly_flag,
            alignment_rate_24h=alignment_rate_24h,
            alignment_rate_7d=alignment_rate_7d,
            shadow_mode=True,
        )

    def classify_alignment(self, metrics: AlignmentMetrics) -> str:
        return metrics.agreement_bucket

    def classify_alignment_delta(self, delta_abs: Optional[float], *, missing_data: bool = False) -> str:
        if missing_data or delta_abs is None:
            return "missing_data"
        if delta_abs <= self.thresholds.strong_agreement_c:
            return "strong_agreement"
        if delta_abs <= self.thresholds.moderate_agreement_c:
            return "moderate_agreement"
        if delta_abs <= self.thresholds.high_divergence_c:
            return "divergence"
        return "high_divergence"

    def detect_anomaly(self, metrics_history: Iterable[Mapping[str, Any]]) -> bool:
        rows = list(metrics_history)
        if len(rows) < 3:
            return False
        recent = rows[-24:]
        aligned = [
            row for row in recent
            if row.get("agreement_bucket") in {"strong_agreement", "moderate_agreement"}
        ]
        rate = len(aligned) / len(recent)
        return rate < self.thresholds.anomaly_alignment_rate

    def build_alignment_summary(self, metrics_history: Optional[Iterable[Mapping[str, Any]]] = None) -> Dict[str, Any]:
        rows = [dict(row) for row in (metrics_history if metrics_history is not None else self.load_hourly_history())]
        rate_24h = self._alignment_rate(rows, hours=24)
        rate_7d = self._alignment_rate(rows, hours=24 * 7)
        divergence_count = sum(1 for row in rows if row.get("agreement_bucket") in {"divergence", "high_divergence"})
        anomalies = sum(1 for row in rows if _safe_bool(row.get("anomaly_flag")))
        station_breakdown: Dict[str, Dict[str, Any]] = {}
        for station in sorted({str(row.get("station") or "unknown") for row in rows}):
            station_rows = [row for row in rows if str(row.get("station") or "unknown") == station]
            station_breakdown[station] = {
                "rows": len(station_rows),
                "alignment_rate_24h": self._alignment_rate(station_rows, hours=24, station=station),
                "alignment_rate_7d": self._alignment_rate(station_rows, hours=24 * 7, station=station),
                "divergence_count": sum(
                    1 for row in station_rows
                    if row.get("agreement_bucket") in {"divergence", "high_divergence"}
                ),
            }
        return {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "current_health": self._health_from_rate(rate_24h),
            "alignment_rate_24h": rate_24h,
            "alignment_rate_7d": rate_7d,
            "divergence_count": divergence_count,
            "anomaly_count": anomalies,
            "station_breakdown": station_breakdown,
        }

    def log_hourly(self, metrics: AlignmentMetrics) -> None:
        timestamp = _parse_time(metrics.timestamp_utc) or datetime.now(timezone.utc)
        row_id = f"{metrics.station}:{metrics.local_date}:{timestamp.strftime('%Y-%m-%dT%H')}"
        _append_jsonl(self.hourly_path, metrics.to_dict(), dedupe_key=row_id)

    def log_daily(self, metrics: AlignmentMetrics) -> None:
        row = dict(metrics.to_dict())
        row["daily_summary"] = True
        row_id = f"{metrics.station}:{metrics.local_date}"
        _append_jsonl(self.daily_path, row, dedupe_key=row_id)

    def load_hourly_history(self) -> List[Dict[str, Any]]:
        return _read_jsonl(self.hourly_path)

    def load_recent_hourly_history(self) -> List[Dict[str, Any]]:
        return _read_recent_history(self.hourly_path)

    def load_daily_history(self) -> List[Dict[str, Any]]:
        return _read_jsonl(self.daily_path)

    def _cluster_strength(self, spread: Optional[float]) -> Optional[float]:
        if spread is None:
            return None
        if spread <= 0:
            return 100.0
        return round(max(0.0, 100.0 - spread * 35.0), 2)

    def _quality_score(
        self,
        *,
        confidence: Optional[float],
        spread: Optional[float],
        quality_flag: Any,
        missing_data: bool,
    ) -> Optional[float]:
        if missing_data:
            return None
        score = 50.0 if confidence is None else float(confidence)
        if spread is not None:
            score -= min(25.0, max(0.0, float(spread) - 0.7) * 8.0)
        flag = str(quality_flag or "").lower()
        if flag in {"conflict", "degraded"}:
            score -= 15.0
        if flag in {"low_data", "missing"}:
            score -= 25.0
        if flag in {"ok", "locked_actual"}:
            score += 3.0
        return round(max(0.0, min(100.0, score)), 2)

    def _alignment_rate(
        self,
        rows: Iterable[Mapping[str, Any]],
        *,
        hours: int,
        station: Optional[str] = None,
        now_timestamp: Optional[str] = None,
    ) -> Optional[float]:
        rows = list(rows)
        if not rows:
            return None
        now = _parse_time(now_timestamp) or datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=hours)
        filtered = []
        for row in rows:
            if station and str(row.get("station") or "") != str(station):
                continue
            ts = _parse_time(row.get("timestamp_utc"))
            if ts is not None and ts < cutoff:
                continue
            filtered.append(row)
        if not filtered:
            return None
        aligned = [
            row for row in filtered
            if row.get("agreement_bucket") in {"strong_agreement", "moderate_agreement"}
        ]
        return round(len(aligned) / len(filtered), 3)

    def _health_from_rate(self, rate: Optional[float]) -> str:
        if rate is None:
            return "pending"
        if rate >= self.thresholds.healthy_shadow_alignment_rate:
            return "healthy_shadow"
        if rate >= self.thresholds.anomaly_alignment_rate:
            return "watch"
        return "alignment_anomaly"
