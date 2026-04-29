from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow-only source quota guard.

The quota guard tracks source API calls for report/evidence jobs. It does not
alter live truth, thresholds, alerts, Telegram routing, or trading logic.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from project_paths import BASE_DIR


DEFAULT_LEDGER = BASE_DIR / "data" / "source_quota_ledger.jsonl"

QUOTA_POLICIES: Dict[str, Dict[str, Optional[int]]] = {
    "metoffice_sitespecific": {"soft_cap": 300, "hard_cap": 360},
    # These sources are tracked for observability, but not blocked without a
    # verified vendor quota in the project docs.
    "meteoblue_multimodel": {"soft_cap": None, "hard_cap": None},
    "checkwx": {"soft_cap": None, "hard_cap": None},
    "aviationweather": {"soft_cap": None, "hard_cap": None},
}


@dataclass(frozen=True)
class QuotaDecision:
    source: str
    allowed: bool
    status: str
    used_today: int
    projected_today: int
    soft_cap: Optional[int]
    hard_cap: Optional[int]
    remaining_soft: Optional[int]
    reason: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "allowed": self.allowed,
            "status": self.status,
            "used_today": self.used_today,
            "projected_today": self.projected_today,
            "soft_cap": self.soft_cap if self.soft_cap is not None else "n/a",
            "hard_cap": self.hard_cap if self.hard_cap is not None else "n/a",
            "remaining_soft": self.remaining_soft if self.remaining_soft is not None else "n/a",
            "reason": self.reason,
        }


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_date(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).date().isoformat()


def read_ledger(path: Path = DEFAULT_LEDGER) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def rows_for_day(rows: Iterable[Mapping[str, Any]], source: str, now: datetime) -> List[Mapping[str, Any]]:
    today = utc_date(now)
    return [
        row
        for row in rows
        if row.get("source") == source
        and str(row.get("timestamp_utc") or "").startswith(today)
        and row.get("count_against_quota", True) is not False
    ]


def used_today(source: str, now: Optional[datetime] = None, path: Path = DEFAULT_LEDGER) -> int:
    current = now or utc_now()
    return len(rows_for_day(read_ledger(path), source, current))


def quota_decision(
    source: str,
    *,
    planned_calls: int = 1,
    now: Optional[datetime] = None,
    path: Path = DEFAULT_LEDGER,
) -> QuotaDecision:
    current = now or utc_now()
    policy = QUOTA_POLICIES.get(source, {"soft_cap": None, "hard_cap": None})
    soft_cap = policy.get("soft_cap")
    hard_cap = policy.get("hard_cap")
    used = used_today(source, current, path)
    projected = used + planned_calls

    if hard_cap is not None and projected > hard_cap:
        return QuotaDecision(
            source=source,
            allowed=False,
            status="QUOTA_BLOCKED",
            used_today=used,
            projected_today=projected,
            soft_cap=soft_cap,
            hard_cap=hard_cap,
            remaining_soft=max(0, soft_cap - used) if soft_cap is not None else None,
            reason=f"projected calls {projected} exceed hard cap {hard_cap}",
        )
    if soft_cap is not None and projected > soft_cap:
        return QuotaDecision(
            source=source,
            allowed=False,
            status="QUOTA_GUARDED",
            used_today=used,
            projected_today=projected,
            soft_cap=soft_cap,
            hard_cap=hard_cap,
            remaining_soft=max(0, soft_cap - used),
            reason=f"projected calls {projected} exceed soft cap {soft_cap}",
        )
    if soft_cap is None and hard_cap is None:
        return QuotaDecision(
            source=source,
            allowed=True,
            status="NO_CAP_CONFIGURED",
            used_today=used,
            projected_today=projected,
            soft_cap=None,
            hard_cap=None,
            remaining_soft=None,
            reason="source is tracked, but no verified quota cap is configured",
        )
    return QuotaDecision(
        source=source,
        allowed=True,
        status="OK",
        used_today=used,
        projected_today=projected,
        soft_cap=soft_cap,
        hard_cap=hard_cap,
        remaining_soft=max(0, soft_cap - projected) if soft_cap is not None else None,
        reason="within configured quota budget",
    )


def record_source_call(
    *,
    source: str,
    endpoint: str,
    city: str,
    status_code: Any,
    ok: bool,
    now: Optional[datetime] = None,
    path: Path = DEFAULT_LEDGER,
    quota_status: str = "n/a",
    count_against_quota: bool = True,
) -> Dict[str, Any]:
    current = now or utc_now()
    row = {
        "timestamp_utc": iso(current),
        "source": source,
        "endpoint": endpoint,
        "city": city,
        "status_code": str(status_code),
        "ok": bool(ok),
        "quota_status": quota_status,
        "count_against_quota": bool(count_against_quota),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def quota_snapshot(now: Optional[datetime] = None, path: Path = DEFAULT_LEDGER) -> List[Dict[str, Any]]:
    current = now or utc_now()
    rows: List[Dict[str, Any]] = []
    for source in sorted(QUOTA_POLICIES):
        decision = quota_decision(source, planned_calls=0, now=current, path=path)
        rows.append(decision.as_dict())
    return rows
