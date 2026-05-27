#!/usr/bin/env python3
"""Post-mortem diagnostics for losing Polymeteo dry-run trades."""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from project_paths import DATA_DIR, data_file
except ModuleNotFoundError:  # pragma: no cover - direct script execution guard.
    sys.path.insert(0, str(ROOT))
    from project_paths import DATA_DIR, data_file

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    from pnl_grader import LEDGER_PATH, grade_trades, read_ledger
except ModuleNotFoundError:  # pragma: no cover
    from scripts.pnl_grader import LEDGER_PATH, grade_trades, read_ledger


ANCHOR_PATH = data_file("gamma_anchors.json")
DAY_STATE_PATH = data_file("day_state.json", legacy_name="day_state.json")
SNAPSHOTS_DIR = DATA_DIR / "backtest_snapshots"
ANCHOR_FAILURE_THRESHOLD_C = 1.5
SOURCE_CONFLICT_THRESHOLD_C = 1.5
AFTERNOON_START_HOUR = 12.0
AFTERNOON_END_HOUR = 17.0
WIND_SPIKE_THRESHOLD_KT = 15.0
WIND_JUMP_THRESHOLD_KT = 8.0


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result):
        return None
    return result


def _read_json(path: Path, default: Any) -> Any:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default
    return data


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return []
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = None
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("results", "trades", "rows", "ledger"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
        return [payload]

    lines = text.splitlines()
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _parse_hour(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hh, mm, *_ = text.split(":")
        return int(hh) + int(mm) / 60.0
    except Exception:
        return None


def _trade_date_from_timestamp(timestamp: Any) -> Optional[str]:
    text = str(timestamp or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text[:10] if len(text) >= 10 else None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.date().isoformat()


def _is_graded_row(row: Mapping[str, Any]) -> bool:
    status = str(row.get("status") or row.get("result") or row.get("outcome") or "").upper()
    return status in {"WIN", "LOSS", "PENDING", "INVALID"}


def _normalize_graded_row(row: Mapping[str, Any]) -> dict[str, Any]:
    status = str(row.get("status") or row.get("result") or row.get("outcome") or "").upper()
    trade = row.get("trade") if isinstance(row.get("trade"), dict) else dict(row)
    target_date = row.get("target_date") or trade.get("target_date") or _trade_date_from_timestamp(trade.get("timestamp"))
    return {
        "status": status,
        "target_date": target_date,
        "final_tmax": _safe_float(row.get("final_tmax") or row.get("final_tmax_c") or row.get("resolved_tmax")),
        "yes_resolved": row.get("yes_resolved"),
        "net_pnl": row.get("net_pnl"),
        "trade": trade,
        "settlement": row.get("settlement") or {},
    }


def load_results(path: Path, *, target_date: Optional[str] = None) -> list[dict[str, Any]]:
    """Read a graded ledger if present; otherwise grade the raw dry-run ledger."""
    rows = _read_jsonl(path)
    if not rows and path == LEDGER_PATH:
        rows = read_ledger(path)

    if rows and all(_is_graded_row(row) for row in rows):
        results = [_normalize_graded_row(row) for row in rows]
    else:
        results = grade_trades(rows, target_date=target_date)

    if target_date:
        results = [row for row in results if str(row.get("target_date") or "") == target_date]
    return results


def _load_anchor(city: str, target_date: str, anchors: Mapping[str, Any]) -> dict[str, Any]:
    key = f"{city}:{target_date}"
    row = anchors.get(key) if isinstance(anchors, Mapping) else None
    return row if isinstance(row, dict) else {}


def diagnose_anchor_failure(
    city: str,
    target_date: str,
    final_tmax: Optional[float],
    anchors: Mapping[str, Any],
) -> dict[str, Any]:
    anchor = _load_anchor(city, target_date, anchors)
    anchor_tmax = _safe_float(anchor.get("anchor_tmax"))
    if anchor_tmax is None or final_tmax is None:
        return {
            "active": False,
            "label": "N/D",
            "detail": "anchor/final Tmax missing",
            "anchor_tmax": anchor_tmax,
            "anchor_delta_c": None,
        }
    delta = round(float(final_tmax) - float(anchor_tmax), 1)
    active = abs(delta) > ANCHOR_FAILURE_THRESHOLD_C
    return {
        "active": active,
        "label": "YES" if active else "NO",
        "detail": f"anchor {anchor_tmax:.1f}°C vs final {float(final_tmax):.1f}°C, Δ={delta:+.1f}°C",
        "anchor_tmax": anchor_tmax,
        "anchor_delta_c": delta,
    }


def _snapshot_path(target_date: str, snapshots_dir: Path = SNAPSHOTS_DIR) -> Path:
    return snapshots_dir / f"{target_date}.jsonl"


def load_snapshots(city: str, target_date: str, snapshots_dir: Path = SNAPSHOTS_DIR) -> list[dict[str, Any]]:
    rows = _read_jsonl(_snapshot_path(target_date, snapshots_dir=snapshots_dir))
    return [
        row
        for row in rows
        if str(row.get("icao") or "").upper() == city.upper()
        and str(row.get("local_date") or "") == target_date
    ]


def _cloud_severity(sky: Any) -> tuple[int, str]:
    if not sky:
        return 0, "CLR"
    if isinstance(sky, str):
        groups = [part.upper() for part in sky.replace(",", " ").split() if part.strip()]
    elif isinstance(sky, (int, float)):
        pct = float(sky)
        if pct >= 87.5:
            groups = ["OVC"]
        elif pct >= 62.5:
            groups = ["BKN"]
        elif pct >= 37.5:
            groups = ["SCT"]
        elif pct > 0:
            groups = ["FEW"]
        else:
            groups = ["CLR"]
    else:
        groups = [str(item or "").upper() for item in sky if str(item or "").strip()]
    if not groups:
        return 0, "CLR"
    severity = 0
    label = "CLR"
    for group in groups:
        prefix = group[:3]
        if prefix in {"OVC", "VV/"}:
            score = 4
        elif prefix == "BKN":
            score = 3
        elif prefix == "SCT":
            score = 2
        elif prefix == "FEW":
            score = 1
        else:
            score = 0
        if score >= severity:
            severity = score
            label = prefix
    return severity, label


def _trade_assumed_wind_kt(trade: Mapping[str, Any]) -> Optional[float]:
    context = trade.get("entry_context") if isinstance(trade.get("entry_context"), Mapping) else {}
    snapshot = trade.get("snapshot") if isinstance(trade.get("snapshot"), Mapping) else {}
    for source in (context, snapshot, trade):
        for key in ("model_wind_kt", "assumed_wind_kt", "entry_wind_kt", "wind_kt", "wind_speed_kt"):
            value = _safe_float(source.get(key))
            if value is not None:
                return value
        for key in ("model_wind_kmh", "assumed_wind_kmh", "entry_wind_kmh", "wind_speed_kmh"):
            value = _safe_float(source.get(key))
            if value is not None:
                return value / 1.852
    return None


def _trade_assumed_cloud(trade: Mapping[str, Any]) -> tuple[Optional[int], Optional[str]]:
    context = trade.get("entry_context") if isinstance(trade.get("entry_context"), Mapping) else {}
    snapshot = trade.get("snapshot") if isinstance(trade.get("snapshot"), Mapping) else {}
    for source in (context, snapshot, trade):
        for key in ("model_cloud_cover_category", "assumed_cloud_cover_category", "entry_cloud_cover_category", "cloud_cover_category"):
            if source.get(key) not in (None, ""):
                severity, label = _cloud_severity(source.get(key))
                return severity, label
        for key in ("model_cloud_cover_pct", "assumed_cloud_cover_pct", "entry_cloud_cover_pct", "cloud_cover_pct"):
            value = _safe_float(source.get(key))
            if value is not None:
                severity, label = _cloud_severity(value)
                return severity, label
    return None, None


def diagnose_physics_failure(
    snapshots: Iterable[Mapping[str, Any]],
    trade: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    afternoon: list[dict[str, Any]] = []
    for row in snapshots:
        hour = _parse_hour(row.get("local_time"))
        if hour is None or hour < AFTERNOON_START_HOUR or hour > AFTERNOON_END_HOUR:
            continue
        afternoon.append(dict(row))

    if not afternoon:
        return {
            "active": False,
            "label": "N/D",
            "detail": "no afternoon snapshots",
            "max_wind_kt": None,
            "max_cloud": None,
        }

    wind_values: list[tuple[str, float]] = []
    cloud_values: list[tuple[str, int, str]] = []
    for row in afternoon:
        metar = row.get("metar") or {}
        local_time = str(row.get("local_time") or "??:??")
        wind = _safe_float(metar.get("wind_kt"))
        if wind is not None:
            wind_values.append((local_time, wind))
        severity, label = _cloud_severity(metar.get("sky"))
        cloud_values.append((local_time, severity, label))

    max_wind = max((wind for _, wind in wind_values), default=None)
    max_wind_time = next((ts for ts, wind in wind_values if wind == max_wind), None) if max_wind is not None else None
    wind_jump = 0.0
    wind_jump_time = None
    for (prev_time, prev_wind), (cur_time, cur_wind) in zip(wind_values, wind_values[1:]):
        jump = cur_wind - prev_wind
        if jump > wind_jump:
            wind_jump = jump
            wind_jump_time = cur_time

    max_cloud_tuple = max(cloud_values, key=lambda item: item[1]) if cloud_values else ("—", 0, "CLR")
    heavy_cloud = next((item for item in cloud_values if item[1] >= 3), None)
    trade = trade or {}
    assumed_wind_kt = _trade_assumed_wind_kt(trade)
    assumed_cloud_severity, assumed_cloud_label = _trade_assumed_cloud(trade)
    wind_profile_shift = bool(
        assumed_wind_kt is not None
        and max_wind is not None
        and (float(max_wind) - float(assumed_wind_kt)) >= WIND_JUMP_THRESHOLD_KT
    )
    cloud_profile_shift = bool(
        assumed_cloud_severity is not None
        and (int(max_cloud_tuple[1]) - int(assumed_cloud_severity)) >= 2
    )
    wind_active = bool(
        (max_wind is not None and max_wind >= WIND_SPIKE_THRESHOLD_KT)
        or wind_jump >= WIND_JUMP_THRESHOLD_KT
        or wind_profile_shift
    )
    cloud_active = bool(heavy_cloud or cloud_profile_shift)
    active = wind_active or cloud_active

    details = []
    if cloud_profile_shift:
        details.append(
            f"cloud regime shifted {assumed_cloud_label or 'entry'} -> {max_cloud_tuple[2]} by {max_cloud_tuple[0]}"
        )
    if cloud_active and heavy_cloud:
        details.append(f"{heavy_cloud[2]} cloud at {heavy_cloud[0]}")
    if wind_profile_shift and assumed_wind_kt is not None and max_wind is not None:
        details.append(f"wind shifted {assumed_wind_kt:.0f}kt assumed -> {max_wind:.0f}kt actual")
    if max_wind is not None and max_wind >= WIND_SPIKE_THRESHOLD_KT:
        details.append(f"wind peak {max_wind:.0f}kt at {max_wind_time}")
    if wind_jump >= WIND_JUMP_THRESHOLD_KT:
        details.append(f"wind jump +{wind_jump:.0f}kt by {wind_jump_time}")
    if not details:
        details.append(f"no BKN/OVC or wind spike; max cloud {max_cloud_tuple[2]}, max wind {max_wind or 0:.0f}kt")

    return {
        "active": active,
        "label": "YES" if active else "NO",
        "detail": "; ".join(details),
        "max_wind_kt": max_wind,
        "max_cloud": max_cloud_tuple[2],
    }


def diagnose_source_conflict(
    snapshots: Iterable[Mapping[str, Any]],
    city: str,
    target_date: str,
    *,
    day_state_path: Path = DAY_STATE_PATH,
) -> dict[str, Any]:
    max_delta = None
    max_delta_time = None
    for row in snapshots:
        qc = row.get("source_qc") or {}
        delta = _safe_float(qc.get("wu_metar_delta"))
        if delta is None:
            delta = _safe_float((row.get("signals") or {}).get("temperature_source_divergence_c"))
        if delta is None:
            continue
        abs_delta = abs(delta)
        if max_delta is None or abs_delta > max_delta:
            max_delta = abs_delta
            max_delta_time = row.get("local_time")

    if max_delta is None:
        day_state = _read_json(day_state_path, {})
        state_row = day_state.get(city) if isinstance(day_state, dict) else {}
        if isinstance(state_row, dict) and str(state_row.get("date") or "") == target_date:
            qc = state_row.get("last_source_qc_info") or {}
            max_delta = _safe_float(qc.get("wu_metar_delta"))
            max_delta_time = state_row.get("last_signal_snapshot", {}).get("issue_local_time")

    active = bool(max_delta is not None and max_delta >= SOURCE_CONFLICT_THRESHOLD_C)
    if max_delta is None:
        detail = "no WU/NOAA delta evidence"
        label = "N/D"
    else:
        detail = f"max WU/NOAA Δ={max_delta:.1f}°C at {max_delta_time or 'n/a'}"
        label = "YES" if active else "NO"
    return {
        "active": active,
        "label": label,
        "detail": detail,
        "max_delta_c": max_delta,
    }


def _loss_type(result: Mapping[str, Any]) -> str:
    trade = result.get("trade") or {}
    position = str(trade.get("position") or "").upper()
    strike = _safe_float(trade.get("strike"))
    final_tmax = _safe_float(result.get("final_tmax"))
    if strike is None or final_tmax is None:
        return "settlement unknown"
    if position == "YES":
        return f"YES missed by {abs(strike - final_tmax):.1f}°C"
    if position == "NO":
        return f"NO burned by {abs(final_tmax - strike):.1f}°C"
    return "unknown side"


def _primary_diagnosis(anchor: Mapping[str, Any], physics: Mapping[str, Any], source: Mapping[str, Any]) -> str:
    active = []
    if source.get("active"):
        active.append("Source Conflict")
    if anchor.get("active"):
        active.append("Anchor Failure")
    if physics.get("active"):
        active.append("Physics Failure")
    return ", ".join(active) if active else "Unclassified / model edge miss"


def build_autopsy_rows(
    results: Iterable[Mapping[str, Any]],
    *,
    snapshots_dir: Path = SNAPSHOTS_DIR,
    anchors_path: Path = ANCHOR_PATH,
    day_state_path: Path = DAY_STATE_PATH,
) -> list[dict[str, Any]]:
    anchors = _read_json(anchors_path, {})
    rows = []
    for result in results:
        if str(result.get("status") or "").upper() != "LOSS":
            continue
        trade = result.get("trade") or {}
        city = str(trade.get("city") or "").upper()
        target_date = str(result.get("target_date") or trade.get("target_date") or _trade_date_from_timestamp(trade.get("timestamp")) or "")
        final_tmax = _safe_float(result.get("final_tmax"))
        snapshots = load_snapshots(city, target_date, snapshots_dir=snapshots_dir) if city and target_date else []
        anchor = diagnose_anchor_failure(city, target_date, final_tmax, anchors)
        physics = diagnose_physics_failure(snapshots, trade=trade)
        source = diagnose_source_conflict(snapshots, city, target_date, day_state_path=day_state_path)
        rows.append(
            {
                "city": city or "—",
                "date": target_date or "—",
                "position": str(trade.get("position") or "—").upper(),
                "strike": _safe_float(trade.get("strike")),
                "final_tmax": final_tmax,
                "loss_type": _loss_type(result),
                "primary_diagnosis": _primary_diagnosis(anchor, physics, source),
                "anchor": anchor,
                "physics": physics,
                "source": source,
            }
        )
    return rows


def _fmt_float(value: Any, digits: int = 1) -> str:
    number = _safe_float(value)
    return "—" if number is None else f"{number:.{digits}f}"


def _compact(text: Any) -> str:
    return str(text or "—").replace("\n", " ").replace("|", "/")


def render_markdown(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# DRY RUN LOSS POST-MORTEM",
        "",
        f"- Losses analyzed: {len(rows)}",
        f"- Anchor failure threshold: > {ANCHOR_FAILURE_THRESHOLD_C:.1f}°C",
        f"- Source conflict threshold: >= {SOURCE_CONFLICT_THRESHOLD_C:.1f}°C",
        "",
    ]
    if not rows:
        lines.append("No LOSS trades found in the supplied ledger.")
        return "\n".join(lines)

    lines.extend(
        [
            "| City | Date | Trade | Strike | Final Tmax | Loss Type | Diagnosis | Anchor Evidence | Physics Evidence | Source Evidence |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    _compact(row.get("city")),
                    _compact(row.get("date")),
                    _compact(row.get("position")),
                    _fmt_float(row.get("strike")),
                    _fmt_float(row.get("final_tmax")),
                    _compact(row.get("loss_type")),
                    _compact(row.get("primary_diagnosis")),
                    _compact((row.get("anchor") or {}).get("detail")),
                    _compact((row.get("physics") or {}).get("detail")),
                    _compact((row.get("source") or {}).get("detail")),
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def _write_demo_fixture(root: Path) -> tuple[list[dict[str, Any]], Path, Path]:
    target_date = "2026-05-03"
    city = "LEMD"
    anchors_path = root / "gamma_anchors.json"
    snapshots_dir = root / "snapshots"
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    anchors_path.write_text(
        json.dumps(
            {
                f"{city}:{target_date}": {
                    "anchor_tmax": 19.0,
                    "anchor_source": "open_meteo",
                    "anchor_status": "ready",
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    rows = [
        {
            "timestamp_utc": "2026-05-03T10:05:00+00:00",
            "local_date": target_date,
            "local_time": "12:05",
            "icao": city,
            "metar": {"wind_kt": 5, "sky": ["SCT030"]},
            "source_qc": {"wu_metar_delta": 0.2},
        },
        {
            "timestamp_utc": "2026-05-03T12:15:00+00:00",
            "local_date": target_date,
            "local_time": "14:15",
            "icao": city,
            "metar": {"wind_kt": 24, "sky": ["BKN022"]},
            "source_qc": {"wu_metar_delta": 1.8},
        },
    ]
    with (snapshots_dir / f"{target_date}.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    results = [
        {
            "status": "LOSS",
            "target_date": target_date,
            "final_tmax": 21.2,
            "net_pnl": -100.0,
            "trade": {
                "timestamp": "2026-05-03T09:55:00+00:00",
                "city": city,
                "position": "NO",
                "strike": 20.0,
                "implied_prob": 0.42,
                "bot_prob": 0.18,
                "virtual_risk": 100.0,
                "entry_wind_kt": 5,
                "entry_cloud_cover_category": "SCT",
            },
        }
    ]
    return results, snapshots_dir, anchors_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Explain losing Polymeteo dry-run trades.")
    parser.add_argument("--ledger", type=Path, default=LEDGER_PATH, help="Raw or graded JSONL ledger path.")
    parser.add_argument("--date", help="Optional target local trade date YYYY-MM-DD.")
    parser.add_argument("--snapshots-dir", type=Path, default=SNAPSHOTS_DIR)
    parser.add_argument("--anchors", type=Path, default=ANCHOR_PATH, help="Gamma Anchor cache path.")
    parser.add_argument("--day-state", type=Path, default=DAY_STATE_PATH, help="Current day_state fallback path.")
    parser.add_argument("--demo", action="store_true", help="Run a self-contained dummy LOSS autopsy fixture.")
    args = parser.parse_args()

    if args.demo:
        with tempfile.TemporaryDirectory() as tmpdir:
            results, snapshots_dir, anchors_path = _write_demo_fixture(Path(tmpdir))
            rows = build_autopsy_rows(
                results,
                snapshots_dir=snapshots_dir,
                anchors_path=anchors_path,
                day_state_path=args.day_state,
            )
            print(render_markdown(rows))
            return 0

    results = load_results(args.ledger, target_date=args.date)
    rows = build_autopsy_rows(
        results,
        snapshots_dir=args.snapshots_dir,
        anchors_path=args.anchors,
        day_state_path=args.day_state,
    )
    print(render_markdown(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
