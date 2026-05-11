#!/usr/bin/env python3
from __future__ import annotations

"""Audit anti-upper-neighbor guard outcomes from Polymeteo snapshots.

Report-only layer: it does not affect live decisions. It answers whether the
new guard blocked a tempting upper bucket and whether that block later looked
right against the latest WU/market-reference bucket available in snapshots.
"""

import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "anti_upper_neighbor_audit.md"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "anti_upper_neighbor_audit_latest.json"

FINALISH_TOKENS = {
    "market_confirmed",
    "settlement_finalized",
    "settlement_confirmed",
    "finalized",
    "confirmed",
    "resolved",
}


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def fmt_temp(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}C"
    return f"{number:.1f}C"


def fmt_pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number * 100:.1f}%"


def iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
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


def snapshot_paths(snapshot_dir: Path, *, dates: Sequence[str] = ()) -> List[Path]:
    if dates:
        return [snapshot_dir / f"{date}.jsonl" for date in dates]
    return sorted(snapshot_dir.glob("*.jsonl"))


def snapshot_time(snapshot: Mapping[str, Any]) -> str:
    return str(snapshot.get("timestamp_utc") or snapshot.get("timestamp_iso_utc") or "")


def observed(snapshot: Mapping[str, Any]) -> Mapping[str, Any]:
    return snapshot.get("observed") if isinstance(snapshot.get("observed"), dict) else {}


def signals(snapshot: Mapping[str, Any]) -> Mapping[str, Any]:
    return snapshot.get("signals") if isinstance(snapshot.get("signals"), dict) else {}


def market(snapshot: Mapping[str, Any]) -> Mapping[str, Any]:
    return snapshot.get("market") if isinstance(snapshot.get("market"), dict) else {}


def parse_contract_label(label: Any) -> Tuple[str, Optional[float]]:
    text = str(label or "").strip()
    if not text:
        return "unknown", None
    lowered = text.lower()
    if "≥" in text or ">=" in text or "or higher" in lowered or "higher" in lowered:
        operator = "gte"
    elif "≤" in text or "<=" in text or "or lower" in lowered or "lower" in lowered:
        operator = "lte"
    else:
        operator = "exact"
    match = re.search(r"-?\d+(?:[.,]\d+)?", text)
    if not match:
        return operator, None
    return operator, safe_float(match.group(0).replace(",", "."))


def truth_bucket(snapshot: Mapping[str, Any]) -> Optional[float]:
    obs = observed(snapshot)
    wc = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    truth = wc.get("truth") if isinstance(wc.get("truth"), dict) else {}
    for value in (
        truth.get("bucket"),
        obs.get("temperature_truth_bucket"),
        obs.get("market_reference_bucket"),
    ):
        number = safe_float(value)
        if number is not None:
            return number
    return None


def truth_status(snapshot: Mapping[str, Any]) -> str:
    obs = observed(snapshot)
    wc = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    truth = wc.get("truth") if isinstance(wc.get("truth"), dict) else {}
    return str(
        truth.get("status")
        or obs.get("temperature_truth_contract_status")
        or obs.get("temperature_truth_status")
        or obs.get("market_reference_status")
        or ""
    )


def is_finalish(status: str) -> bool:
    lowered = str(status or "").lower()
    return any(token in lowered for token in FINALISH_TOKENS)


def guard_sources(snapshot: Mapping[str, Any]) -> List[Tuple[str, Mapping[str, Any]]]:
    sig = signals(snapshot)
    candidates: List[Tuple[str, Mapping[str, Any]]] = [("signals", sig)]
    for name in ("last_signal", "best_signal"):
        value = sig.get(name)
        if isinstance(value, dict):
            candidates.append((name, value))

    result: List[Tuple[str, Mapping[str, Any]]] = []
    seen = set()
    for name, payload in candidates:
        if not payload.get("anti_upper_neighbor_guard_active"):
            continue
        key = (
            name,
            str(payload.get("contract_label") or sig.get("contract_label") or ""),
            str(payload.get("anti_upper_neighbor_guard_reason") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append((name, payload))
    return result


def market_leader_bucket(snapshot: Mapping[str, Any]) -> Optional[float]:
    leader = market(snapshot).get("market_leader")
    if isinstance(leader, dict):
        return safe_float(leader.get("bucket"))
    return None


def blocked_target(snapshot: Mapping[str, Any], payload: Mapping[str, Any]) -> Tuple[str, Optional[float], str]:
    sig = signals(snapshot)
    label = payload.get("contract_label") or sig.get("contract_label")
    operator, target = parse_contract_label(label)
    source = "contract_label"
    if target is None:
        target = market_leader_bucket(snapshot)
        operator = "exact"
        source = "market_leader"
    return operator, target, source


def contract_would_win(operator: str, final_bucket: float, target_bucket: float) -> bool:
    if operator == "gte":
        return final_bucket >= target_bucket
    if operator == "lte":
        return final_bucket <= target_bucket
    return abs(final_bucket - target_bucket) < 0.01


def build_anti_upper_neighbor_audit(paths: Sequence[Path]) -> Dict[str, Any]:
    latest_by_city_day: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    events: Dict[Tuple[str, str, str, float], Dict[str, Any]] = {}
    snapshot_count = 0

    for path in paths:
        for snapshot in iter_jsonl(path):
            snapshot_count += 1
            icao = str(snapshot.get("icao") or "").upper()
            local_date = str(snapshot.get("local_date") or "")
            if not icao or not local_date:
                continue
            latest_key = (icao, local_date)
            previous = latest_by_city_day.get(latest_key)
            if previous is None or snapshot_time(snapshot) >= snapshot_time(previous):
                latest_by_city_day[latest_key] = snapshot

            for source_name, payload in guard_sources(snapshot):
                operator, target, target_source = blocked_target(snapshot, payload)
                if target is None:
                    continue
                key = (icao, local_date, operator, float(target))
                event = events.setdefault(
                    key,
                    {
                        "icao": icao,
                        "city": snapshot.get("city"),
                        "local_date": local_date,
                        "operator": operator,
                        "blocked_target_bucket": float(target),
                        "target_source": target_source,
                        "first_seen_utc": snapshot.get("timestamp_utc"),
                        "first_seen_local": snapshot.get("local_time"),
                        "last_seen_utc": snapshot.get("timestamp_utc"),
                        "last_seen_local": snapshot.get("local_time"),
                        "guard_count": 0,
                        "levels": set(),
                        "reasons": set(),
                        "sources": set(),
                        "max_edge_pct": None,
                    },
                )
                event["guard_count"] += 1
                event["last_seen_utc"] = snapshot.get("timestamp_utc")
                event["last_seen_local"] = snapshot.get("local_time")
                event["sources"].add(source_name)
                level = str(payload.get("anti_upper_neighbor_guard_level") or "").strip()
                if level:
                    event["levels"].add(level)
                reason = str(payload.get("anti_upper_neighbor_guard_reason") or "").strip()
                if reason:
                    event["reasons"].add(reason)
                edge = safe_float(payload.get("edge_pct") if payload.get("edge_pct") is not None else signals(snapshot).get("edge_pct"))
                if edge is not None:
                    event["max_edge_pct"] = max(event["max_edge_pct"] or edge, edge)

    rows: List[Dict[str, Any]] = []
    for key, event in events.items():
        latest = latest_by_city_day.get((event["icao"], event["local_date"]), {})
        final_bucket = truth_bucket(latest)
        status = truth_status(latest)
        finalish = is_finalish(status)
        target = safe_float(event.get("blocked_target_bucket"))
        operator = str(event.get("operator") or "exact")
        if final_bucket is None or target is None:
            outcome = "pending"
        elif contract_would_win(operator, final_bucket, target):
            outcome = "blocked_would_have_won" if finalish else "pending_would_have_won_so_far"
        elif finalish:
            outcome = "saved_bad_entry"
        else:
            outcome = "pending_saved_so_far"
        row = dict(event)
        row["levels"] = sorted(event["levels"])
        row["reasons"] = sorted(event["reasons"])
        row["sources"] = sorted(event["sources"])
        row["final_bucket"] = final_bucket
        row["final_status"] = status
        row["outcome"] = outcome
        rows.append(row)

    rows.sort(key=lambda item: (str(item.get("local_date") or ""), str(item.get("icao") or ""), float(item.get("blocked_target_bucket") or -999)))
    counts: Dict[str, int] = {}
    city_counts: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        outcome = str(row.get("outcome") or "unknown")
        counts[outcome] = counts.get(outcome, 0) + 1
        city = city_counts.setdefault(str(row.get("icao") or ""), {"event_count": 0, "saved_bad_entry": 0, "blocked_would_have_won": 0, "pending": 0})
        city["event_count"] += 1
        if outcome in city:
            city[outcome] += 1
        elif outcome.startswith("pending"):
            city["pending"] += 1

    resolved = [row for row in rows if row.get("outcome") in {"saved_bad_entry", "blocked_would_have_won"}]
    saved = [row for row in resolved if row.get("outcome") == "saved_bad_entry"]
    save_rate = (len(saved) / len(resolved)) if resolved else None
    return {
        "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "snapshot_count": snapshot_count,
        "event_count": len(rows),
        "resolved_count": len(resolved),
        "saved_bad_entry_count": len(saved),
        "blocked_would_have_won_count": len(resolved) - len(saved),
        "resolved_save_rate": save_rate,
        "outcome_counts": counts,
        "city_counts": city_counts,
        "events": rows,
    }


def render_report(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Anti Upper Neighbor Audit",
        "",
        "Проверяем новый фильтр: когда он блокировал верхний соседний бакет и чем это закончилось.",
        "",
        f"- Events: `{payload.get('event_count')}`",
        f"- Resolved: `{payload.get('resolved_count')}`",
        f"- Saved bad entries: `{payload.get('saved_bad_entry_count')}`",
        f"- Blocked would-have-won: `{payload.get('blocked_would_have_won_count')}`",
        f"- Resolved save rate: `{fmt_pct(payload.get('resolved_save_rate'))}`",
        "",
        "## City Summary",
        "",
        "| City | Events | Saved | Would-have-won | Pending |",
        "|---|---:|---:|---:|---:|",
    ]
    for icao, row in sorted((payload.get("city_counts") or {}).items()):
        lines.append(
            f"| `{icao}` | {row.get('event_count')} | {row.get('saved_bad_entry')} | "
            f"{row.get('blocked_would_have_won')} | {row.get('pending')} |"
        )

    lines.extend(
        [
            "",
            "## Events",
            "",
            "| Date | City | Blocked target | Final | Outcome | First | Last | Level | Reason |",
            "|---|---:|---:|---:|---|---:|---:|---|---|",
        ]
    )
    for row in list(payload.get("events") or [])[-80:]:
        reason = "; ".join(row.get("reasons") or [])[:90]
        levels = ",".join(row.get("levels") or [])
        lines.append(
            "| "
            f"{row.get('local_date')} | "
            f"{row.get('icao')} | "
            f"{fmt_temp(row.get('blocked_target_bucket'))} | "
            f"{fmt_temp(row.get('final_bucket'))} | "
            f"{row.get('outcome')} | "
            f"{row.get('first_seen_local') or ''} | "
            f"{row.get('last_seen_local') or ''} | "
            f"{levels} | "
            f"{reason} |"
        )
    return "\n".join(lines) + "\n"


def run_anti_upper_neighbor_audit(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    report_path: Path = DEFAULT_REPORT_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    dates: Sequence[str] = (),
) -> Dict[str, Any]:
    paths = [path for path in snapshot_paths(snapshot_dir, dates=dates) if path.exists()]
    payload = build_anti_upper_neighbor_audit(paths)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(payload), encoding="utf-8")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "status": "ok",
        "snapshot_count": payload.get("snapshot_count"),
        "event_count": payload.get("event_count"),
        "resolved_count": payload.get("resolved_count"),
        "saved_bad_entry_count": payload.get("saved_bad_entry_count"),
        "blocked_would_have_won_count": payload.get("blocked_would_have_won_count"),
        "resolved_save_rate": payload.get("resolved_save_rate"),
        "report_path": str(report_path),
        "json_path": str(json_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--date", action="append", default=[])
    args = parser.parse_args()
    result = run_anti_upper_neighbor_audit(
        snapshot_dir=args.snapshot_dir,
        report_path=args.report,
        json_path=args.json,
        dates=args.date,
    )
    print(
        "anti_upper_neighbor_audit "
        f"events={result.get('event_count')} resolved={result.get('resolved_count')} "
        f"saved={result.get('saved_bad_entry_count')} report={result.get('report_path')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
