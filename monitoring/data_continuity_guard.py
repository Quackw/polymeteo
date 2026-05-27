"""Runtime data continuity guard for legacy and shadow data layouts.

ARCH_TAG: monitoring
ARCH_ROLE: read-only operational guard for persistence continuity; never rewrites
live paths, schemas, settlement truth, alerts, or trading execution.
"""

from __future__ import annotations

import hashlib
import json
import sys
from argparse import ArgumentParser
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

try:
    from project_paths import BASE_DIR
except ModuleNotFoundError:  # Allows `python monitoring/data_continuity_guard.py`.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from project_paths import BASE_DIR


RUNTIME_STATUS_PATH = Path("runtime/data_continuity_guard.json")
REPORT_PATH = Path("reports/analysis/data_continuity_guard.md")
SHADOW_REFRESH_LOG_PATH = Path("data/data_layout_shadow_refresh_log.jsonl")


@dataclass(frozen=True)
class ContinuityThresholds:
    live_state_max_age_minutes: float = 180.0
    runtime_export_max_age_minutes: float = 45.0
    healthcheck_max_age_minutes: float = 30.0
    source_verification_max_age_hours: float = 36.0
    shadow_lag_warn_hours: float = 2.0
    previous_backtest_min_rows: int = 100


@dataclass
class ContinuityCheck:
    name: str
    status: str
    severity: str
    message: str
    path: str = ""
    age_minutes: Optional[float] = None
    line_count: Optional[int] = None
    blocks_migration: bool = False
    blocks_trading: bool = False
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_datetime(value: Any) -> Optional[datetime]:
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


def _file_age_minutes(path: Path, now: datetime) -> Optional[float]:
    if not path.exists():
        return None
    modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return round(max(0.0, (now - modified).total_seconds() / 60.0), 3)


def _read_json(path: Path) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except Exception as exc:  # noqa: BLE001 - diagnostics should capture exact failure.
        return None, str(exc)


def _read_jsonl(path: Path) -> Tuple[List[Dict[str, Any]], int]:
    rows: List[Dict[str, Any]] = []
    bad_rows = 0
    if not path.exists():
        return rows, bad_rows
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                bad_rows += 1
    return rows, bad_rows


def _normalized_payload(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _normalized_payload(item)
            for key, item in value.items()
            if not str(key).startswith("_") and str(key) != "row_id"
        }
    if isinstance(value, list):
        return [_normalized_payload(item) for item in value]
    return value


def _payload_hash(value: Any) -> str:
    payload = json.dumps(_normalized_payload(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _safe_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _safe_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class DataContinuityGuard:
    """Read-only guard for runtime persistence and shadow-layout continuity."""

    SHADOW_PAIRS = {
        "forecast_history": ("forecast_history.json", "data/forecasts/forecast_history.jsonl"),
        "day_state": ("data/day_state.json", "data/state/day_state.jsonl"),
    }

    LIVE_STATE_FILES = {
        "forecast_history": "forecast_history.json",
        "day_state": "data/day_state.json",
    }

    RUNTIME_EXPORTS = {
        "settlement_alignment": "runtime/settlement_alignment.json",
        "polytrade_signals": "runtime/polytrade_signals.json",
    }

    def __init__(
        self,
        *,
        base_dir: Optional[Path] = None,
        thresholds: Optional[ContinuityThresholds] = None,
        status_path: Optional[Path] = None,
        report_path: Optional[Path] = None,
        shadow_refresh_log_path: Optional[Path] = None,
    ) -> None:
        self.base_dir = Path(base_dir or BASE_DIR)
        self.thresholds = thresholds or ContinuityThresholds()
        self.status_path = self._resolve(status_path or RUNTIME_STATUS_PATH)
        self.report_path = self._resolve(report_path or REPORT_PATH)
        self.shadow_refresh_log_path = self._resolve(shadow_refresh_log_path or SHADOW_REFRESH_LOG_PATH)

    def run(
        self,
        *,
        now: Optional[datetime] = None,
        write_outputs: bool = True,
        refresh_shadow: bool = False,
    ) -> Dict[str, Any]:
        now_utc = (now or _now_utc()).astimezone(timezone.utc)
        refresh_result = self.refresh_shadow_snapshots(now_utc) if refresh_shadow else None
        checks: List[ContinuityCheck] = []
        checks.extend(self.check_live_state_files(now_utc))
        checks.extend(self.check_shadow_pairs(now_utc))
        checks.append(self.check_source_verification(now_utc))
        checks.append(self.check_backtest_snapshot(now_utc.date()))
        checks.append(self.check_contract_health())
        checks.extend(self.check_runtime_exports(now_utc))
        checks.append(self.check_healthcheck(now_utc))

        payload = self._build_payload(checks, now_utc)
        if refresh_result is not None:
            payload["shadow_refresh"] = refresh_result
        if write_outputs:
            _safe_write_json(self.status_path, payload)
            _safe_write_text(self.report_path, self.render_markdown(payload))
        return payload

    def refresh_shadow_snapshots(self, now: datetime) -> Dict[str, Any]:
        """Append current legacy payloads to shadow JSONL when they drift.

        This is intentionally non-destructive: legacy/live files are only read, and
        shadow JSONL files are append-only. Existing consumers still read legacy.
        """
        rows: List[Dict[str, Any]] = []
        for key, (legacy_rel, shadow_rel) in self.SHADOW_PAIRS.items():
            legacy_path = self._resolve(legacy_rel)
            shadow_path = self._resolve(shadow_rel)
            row: Dict[str, Any] = {
                "file_key": key,
                "legacy_path": legacy_rel,
                "shadow_path": shadow_rel,
                "refreshed_at_utc": now.isoformat(timespec="seconds"),
                "applied": False,
                "status": "SKIP",
            }
            if not legacy_path.exists():
                row.update({"status": "FAIL", "reason": "legacy_missing"})
                rows.append(row)
                continue
            legacy_payload, legacy_error = _read_json(legacy_path)
            if legacy_error or legacy_payload is None:
                row.update({"status": "FAIL", "reason": "legacy_invalid_json", "error": legacy_error})
                rows.append(row)
                continue
            shadow_rows, bad_rows = _read_jsonl(shadow_path)
            if bad_rows:
                row.update({"status": "FAIL", "reason": "shadow_has_invalid_json_rows", "bad_rows": bad_rows})
                rows.append(row)
                continue
            legacy_hash = _payload_hash(legacy_payload)
            latest_shadow = shadow_rows[-1] if shadow_rows else None
            shadow_hash = _payload_hash(latest_shadow) if latest_shadow is not None else None
            row.update(
                {
                    "legacy_hash": legacy_hash,
                    "previous_shadow_hash": shadow_hash,
                    "previous_shadow_rows": len(shadow_rows),
                }
            )
            if legacy_hash == shadow_hash:
                row.update({"status": "PASS", "reason": "shadow_already_current"})
                rows.append(row)
                continue
            shadow_path.parent.mkdir(parents=True, exist_ok=True)
            snapshot = dict(legacy_payload)
            snapshot["_shadow_refreshed_at"] = now.isoformat(timespec="seconds")
            snapshot["_shadow_source_path"] = legacy_rel
            with open(shadow_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(snapshot, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")
            row.update(
                {
                    "applied": True,
                    "status": "PASS",
                    "reason": "shadow_snapshot_appended",
                    "new_shadow_rows": len(shadow_rows) + 1,
                    "new_shadow_hash": legacy_hash,
                }
            )
            rows.append(row)

        result = {
            "generated_at_utc": now.isoformat(timespec="seconds"),
            "files_checked": len(rows),
            "files_applied": sum(1 for row in rows if row.get("applied")),
            "files_failed": sum(1 for row in rows if row.get("status") == "FAIL"),
            "rows": rows,
            "live_runtime_paths_changed": False,
            "shadow_mode": True,
        }
        self._append_refresh_log(result)
        return result

    def check_live_state_files(self, now: datetime) -> List[ContinuityCheck]:
        rows: List[ContinuityCheck] = []
        for name, rel_path in self.LIVE_STATE_FILES.items():
            path = self._resolve(rel_path)
            if not path.exists():
                rows.append(
                    ContinuityCheck(
                        name=f"{name}_live_state",
                        status="FAIL",
                        severity="critical",
                        message="Live state file is missing.",
                        path=rel_path,
                        blocks_migration=True,
                        blocks_trading=True,
                    )
                )
                continue
            age = _file_age_minutes(path, now)
            payload, error = _read_json(path)
            if error:
                rows.append(
                    ContinuityCheck(
                        name=f"{name}_live_state",
                        status="FAIL",
                        severity="critical",
                        message="Live state file is not valid JSON.",
                        path=rel_path,
                        age_minutes=age,
                        blocks_migration=True,
                        blocks_trading=True,
                        details={"error": error},
                    )
                )
                continue
            stale = age is not None and age > self.thresholds.live_state_max_age_minutes
            rows.append(
                ContinuityCheck(
                    name=f"{name}_live_state",
                    status="WARN" if stale else "PASS",
                    severity="warning" if stale else "info",
                    message=(
                        f"Live state file is stale by threshold {self.thresholds.live_state_max_age_minutes}m."
                        if stale else "Live state file exists and is readable."
                    ),
                    path=rel_path,
                    age_minutes=age,
                    blocks_migration=stale,
                    blocks_trading=stale,
                    details={"top_level_keys": sorted(str(key) for key in (payload or {}).keys())[:20]},
                )
            )
        return rows

    def check_shadow_pairs(self, now: datetime) -> List[ContinuityCheck]:
        rows: List[ContinuityCheck] = []
        for key, (legacy_rel, shadow_rel) in self.SHADOW_PAIRS.items():
            legacy_path = self._resolve(legacy_rel)
            shadow_path = self._resolve(shadow_rel)
            if not legacy_path.exists():
                rows.append(
                    ContinuityCheck(
                        name=f"{key}_shadow_consistency",
                        status="FAIL",
                        severity="critical",
                        message="Legacy file is missing; cannot verify shadow continuity.",
                        path=legacy_rel,
                        blocks_migration=True,
                        blocks_trading=True,
                    )
                )
                continue
            if not shadow_path.exists():
                rows.append(
                    ContinuityCheck(
                        name=f"{key}_shadow_consistency",
                        status="WARN",
                        severity="warning",
                        message="Shadow file is missing; live legacy path is intact but migration is not ready.",
                        path=shadow_rel,
                        blocks_migration=True,
                        blocks_trading=True,
                    )
                )
                continue

            legacy_payload, legacy_error = _read_json(legacy_path)
            shadow_rows, bad_rows = _read_jsonl(shadow_path)
            latest_shadow = shadow_rows[-1] if shadow_rows else None
            legacy_hash = _payload_hash(legacy_payload) if legacy_payload is not None else None
            shadow_hash = _payload_hash(latest_shadow) if latest_shadow is not None else None
            hash_match = bool(legacy_hash and shadow_hash and legacy_hash == shadow_hash)
            legacy_age = _file_age_minutes(legacy_path, now)
            shadow_age = _file_age_minutes(shadow_path, now)
            lag_hours = None
            if legacy_path.exists() and shadow_path.exists():
                legacy_mtime = datetime.fromtimestamp(legacy_path.stat().st_mtime, timezone.utc)
                shadow_mtime = datetime.fromtimestamp(shadow_path.stat().st_mtime, timezone.utc)
                lag_hours = round(max(0.0, (legacy_mtime - shadow_mtime).total_seconds() / 3600.0), 3)

            failed = bool(legacy_error or bad_rows or not latest_shadow)
            lagged = bool(not hash_match and lag_hours is not None and lag_hours > self.thresholds.shadow_lag_warn_hours)
            # day_state is a continuously written runtime file. It can drift seconds after
            # shadow refresh while the live bot writes fresh observations, so only warn once
            # it is materially stale. More static ledgers still warn on any payload drift.
            runtime_drift_tolerated = bool(key == "day_state" and not hash_match and not failed and not lagged)
            mismatch = bool(not hash_match and not failed and not runtime_drift_tolerated)
            status = "FAIL" if failed else "WARN" if mismatch or lagged else "PASS"
            message = "Legacy and latest shadow payload match."
            if failed:
                message = "Shadow consistency cannot be verified due to parse errors or empty shadow file."
            elif lagged:
                message = "Shadow layout is behind legacy and payloads differ; migration/trading readiness blocked."
            elif runtime_drift_tolerated:
                message = "Shadow payload differs but is inside the live drift tolerance window."

            rows.append(
                ContinuityCheck(
                    name=f"{key}_shadow_consistency",
                    status=status,
                    severity="critical" if failed else "warning" if status == "WARN" else "info",
                    message=message,
                    path=shadow_rel,
                    age_minutes=shadow_age,
                    line_count=len(shadow_rows),
                    blocks_migration=status != "PASS",
                    blocks_trading=status != "PASS",
                    details={
                        "legacy_path": legacy_rel,
                        "legacy_age_minutes": legacy_age,
                        "shadow_age_minutes": shadow_age,
                        "shadow_bad_rows": bad_rows,
                        "hash_match": hash_match,
                        "legacy_hash": legacy_hash,
                        "shadow_hash": shadow_hash,
                        "legacy_shadow_mtime_lag_hours": lag_hours,
                    },
                )
            )
        return rows

    def check_source_verification(self, now: datetime) -> ContinuityCheck:
        rel_path = "data/source_verification.jsonl"
        path = self._resolve(rel_path)
        if not path.exists():
            return ContinuityCheck(
                name="source_verification_history",
                status="FAIL",
                severity="critical",
                message="Source verification ledger is missing.",
                path=rel_path,
                blocks_migration=True,
                blocks_trading=True,
            )
        rows, bad_rows = _read_jsonl(path)
        age = _file_age_minutes(path, now)
        dates = sorted({str(row.get("date_local")) for row in rows if row.get("date_local")})
        latest_date = dates[-1] if dates else None
        stale = age is not None and age > self.thresholds.source_verification_max_age_hours * 60.0
        status = "FAIL" if bad_rows else "WARN" if stale or not rows else "PASS"
        return ContinuityCheck(
            name="source_verification_history",
            status=status,
            severity="critical" if bad_rows else "warning" if status == "WARN" else "info",
            message=(
                "Source verification ledger has invalid JSON rows."
                if bad_rows else "Source verification ledger is stale."
                if stale else "Source verification ledger is readable."
            ),
            path=rel_path,
            age_minutes=age,
            line_count=len(rows),
            blocks_migration=status == "FAIL",
            blocks_trading=status != "PASS",
            details={"bad_rows": bad_rows, "latest_date_local": latest_date, "dates_seen": dates[-7:]},
        )

    def check_backtest_snapshot(self, today: date) -> ContinuityCheck:
        previous = today - timedelta(days=1)
        rel_path = f"data/backtest_snapshots/{previous.isoformat()}.jsonl"
        path = self._resolve(rel_path)
        if not path.exists():
            return ContinuityCheck(
                name="previous_day_backtest_snapshot",
                status="WARN",
                severity="warning",
                message="Previous-day backtest snapshot is missing.",
                path=rel_path,
                blocks_migration=True,
                blocks_trading=True,
            )
        rows, bad_rows = _read_jsonl(path)
        too_small = len(rows) < self.thresholds.previous_backtest_min_rows
        status = "FAIL" if bad_rows else "WARN" if too_small else "PASS"
        return ContinuityCheck(
            name="previous_day_backtest_snapshot",
            status=status,
            severity="critical" if bad_rows else "warning" if too_small else "info",
            message=(
                "Previous-day backtest snapshot has invalid JSON rows."
                if bad_rows else "Previous-day backtest snapshot has fewer rows than expected."
                if too_small else "Previous-day backtest snapshot exists and is readable."
            ),
            path=rel_path,
            line_count=len(rows),
            blocks_migration=status != "PASS",
            blocks_trading=status != "PASS",
            details={"bad_rows": bad_rows, "min_rows": self.thresholds.previous_backtest_min_rows},
        )

    def check_contract_health(self) -> ContinuityCheck:
        rel_path = "data/contract_health_dashboard.json"
        path = self._resolve(rel_path)
        if not path.exists():
            return ContinuityCheck(
                name="contract_health_dashboard",
                status="WARN",
                severity="warning",
                message="Contract health dashboard is missing.",
                path=rel_path,
                blocks_migration=True,
                blocks_trading=True,
            )
        payload, error = _read_json(path)
        if error:
            return ContinuityCheck(
                name="contract_health_dashboard",
                status="FAIL",
                severity="critical",
                message="Contract health dashboard is not valid JSON.",
                path=rel_path,
                blocks_migration=True,
                blocks_trading=True,
                details={"error": error},
            )
        health = str((payload or {}).get("status") or "UNKNOWN").upper()
        score = (payload or {}).get("overall_health_score")
        passing = health == "HEALTHY"
        return ContinuityCheck(
            name="contract_health_dashboard",
            status="PASS" if passing else "WARN",
            severity="info" if passing else "warning",
            message="Contract health dashboard is healthy." if passing else "Contract health dashboard is not HEALTHY.",
            path=rel_path,
            blocks_migration=not passing,
            blocks_trading=not passing,
            details={"dashboard_status": health, "overall_health_score": score},
        )

    def check_runtime_exports(self, now: datetime) -> List[ContinuityCheck]:
        rows: List[ContinuityCheck] = []
        for name, rel_path in self.RUNTIME_EXPORTS.items():
            path = self._resolve(rel_path)
            if not path.exists():
                rows.append(
                    ContinuityCheck(
                        name=f"{name}_runtime_export",
                        status="FAIL",
                        severity="critical",
                        message="Critical runtime export is missing.",
                        path=rel_path,
                        blocks_migration=True,
                        blocks_trading=True,
                    )
                )
                continue
            age = _file_age_minutes(path, now)
            payload, error = _read_json(path)
            stale = age is not None and age > self.thresholds.runtime_export_max_age_minutes
            rows.append(
                ContinuityCheck(
                    name=f"{name}_runtime_export",
                    status="FAIL" if error else "WARN" if stale else "PASS",
                    severity="critical" if error else "warning" if stale else "info",
                    message=(
                        "Runtime export is not valid JSON."
                        if error else "Runtime export is stale."
                        if stale else "Runtime export exists and is readable."
                    ),
                    path=rel_path,
                    age_minutes=age,
                    blocks_migration=bool(error or stale),
                    blocks_trading=bool(error or stale),
                    details={"error": error, "top_level_keys": sorted(str(key) for key in (payload or {}).keys())[:20]},
                )
            )
        return rows

    def check_healthcheck(self, now: datetime) -> ContinuityCheck:
        rel_path = "runtime/polymeteo_healthcheck.txt"
        path = self._resolve(rel_path)
        if not path.exists():
            return ContinuityCheck(
                name="polymeteo_healthcheck",
                status="FAIL",
                severity="critical",
                message="Runtime healthcheck file is missing.",
                path=rel_path,
                blocks_migration=True,
                blocks_trading=True,
            )
        age = _file_age_minutes(path, now)
        stale = age is not None and age > self.thresholds.healthcheck_max_age_minutes
        return ContinuityCheck(
            name="polymeteo_healthcheck",
            status="WARN" if stale else "PASS",
            severity="warning" if stale else "info",
            message="Runtime healthcheck is stale." if stale else "Runtime healthcheck is fresh.",
            path=rel_path,
            age_minutes=age,
            blocks_migration=stale,
            blocks_trading=stale,
        )

    def render_markdown(self, payload: Mapping[str, Any]) -> str:
        checks = payload.get("checks", [])
        lines = [
            "# Data Continuity Guard",
            "",
            f"- Generated: `{payload.get('generated_at_utc')}`",
            f"- Overall status: **{payload.get('overall_status')}**",
            f"- Live data safe: **{payload.get('live_data_safe')}**",
            f"- Consumer migration ready: **{payload.get('consumer_migration_ready')}**",
            f"- Manual trading data ready: **{payload.get('manual_trading_data_ready')}**",
            "",
            "## Checks",
            "",
            "| Check | Status | Blocks migration | Blocks trading | Message |",
            "| --- | --- | --- | --- | --- |",
        ]
        for check in checks:
            lines.append(
                "| {name} | {status} | {migration} | {trading} | {message} |".format(
                    name=check.get("name"),
                    status=check.get("status"),
                    migration=check.get("blocks_migration"),
                    trading=check.get("blocks_trading"),
                    message=str(check.get("message", "")).replace("|", "/"),
                )
            )
        lines.extend(
            [
                "",
                "## Operator Read",
                "",
                payload.get("operator_read", ""),
                "",
            ]
        )
        if payload.get("shadow_refresh"):
            refresh = payload["shadow_refresh"]
            lines.extend(
                [
                    "## Shadow Refresh",
                    "",
                    f"- Files checked: `{refresh.get('files_checked')}`",
                    f"- Files applied: `{refresh.get('files_applied')}`",
                    f"- Files failed: `{refresh.get('files_failed')}`",
                    f"- Live runtime paths changed: `{refresh.get('live_runtime_paths_changed')}`",
                    "",
                ]
            )
        return "\n".join(lines)

    def _build_payload(self, checks: Iterable[ContinuityCheck], now: datetime) -> Dict[str, Any]:
        check_dicts = [check.to_dict() for check in checks]
        has_fail = any(check["status"] == "FAIL" for check in check_dicts)
        has_warn = any(check["status"] == "WARN" for check in check_dicts)
        blocks_migration = any(bool(check["blocks_migration"]) for check in check_dicts)
        blocks_trading = any(bool(check["blocks_trading"]) for check in check_dicts)
        overall_status = "CRITICAL" if has_fail else "WATCH" if has_warn else "HEALTHY"
        live_data_safe = not has_fail
        migration_ready = live_data_safe and not blocks_migration
        trading_ready = live_data_safe and not blocks_trading
        operator_read = self._operator_read(overall_status, migration_ready, trading_ready, check_dicts)
        return {
            "generated_at_utc": now.isoformat(timespec="seconds"),
            "overall_status": overall_status,
            "live_data_safe": live_data_safe,
            "consumer_migration_ready": migration_ready,
            "manual_trading_data_ready": trading_ready,
            "checks_total": len(check_dicts),
            "checks_pass": sum(1 for check in check_dicts if check["status"] == "PASS"),
            "checks_warn": sum(1 for check in check_dicts if check["status"] == "WARN"),
            "checks_fail": sum(1 for check in check_dicts if check["status"] == "FAIL"),
            "checks": check_dicts,
            "operator_read": operator_read,
            "shadow_mode": True,
        }

    def _operator_read(
        self,
        overall_status: str,
        migration_ready: bool,
        trading_ready: bool,
        checks: List[Dict[str, Any]],
    ) -> str:
        if overall_status == "CRITICAL":
            failed = [check["name"] for check in checks if check["status"] == "FAIL"]
            return "Live-critical data continuity has failures: " + ", ".join(failed)
        if not migration_ready or not trading_ready:
            blockers = [check["name"] for check in checks if check.get("blocks_migration") or check.get("blocks_trading")]
            return (
                "Live data appears readable, but migration/trading readiness is blocked by: "
                + ", ".join(blockers)
            )
        return "Data continuity is healthy for live monitoring, migration observation, and manual-watch readiness."

    def _resolve(self, path: Any) -> Path:
        target = Path(path)
        return target if target.is_absolute() else self.base_dir / target

    def _append_refresh_log(self, payload: Mapping[str, Any]) -> None:
        self.shadow_refresh_log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.shadow_refresh_log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")


def main() -> int:
    parser = ArgumentParser(description="Check Polymeteo runtime data continuity.")
    parser.add_argument(
        "--refresh-shadow",
        action="store_true",
        help="Append current legacy root snapshots to shadow JSONL paths when they drift.",
    )
    args = parser.parse_args()
    payload = DataContinuityGuard().run(write_outputs=True, refresh_shadow=args.refresh_shadow)
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if payload["overall_status"] == "CRITICAL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
