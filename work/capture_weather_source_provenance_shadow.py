#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import glob
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def latest(pattern: str) -> Path | None:
    paths = [Path(path) for path in glob.glob(pattern)]
    return max(paths, key=lambda path: path.stat().st_mtime) if paths else None


def load_rows(path: Path | None) -> tuple[str, list[dict[str, Any]]]:
    if path is None or not path.exists():
        return "", []
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("rows", []) if isinstance(payload, dict) else []
    generated = ""
    if isinstance(payload, dict):
        generated = str(payload.get("generated_at_utc") or (payload.get("meta") or {}).get("generated_at_utc") or "")
    return generated, [row for row in rows if isinstance(row, dict)]


def build_snapshot(wu_path: Path, pult_path: Path) -> dict[str, Any]:
    wu_generated, wu_rows = load_rows(wu_path)
    pult_generated, pult_rows = load_rows(pult_path)
    pult = {(str(row.get("station") or ""), str(row.get("date") or "")): row for row in pult_rows}
    rows = []
    for wu in wu_rows:
        key = (str(wu.get("station") or ""), str(wu.get("date") or ""))
        live = pult.get(key, {})
        rows.append({
            "station": key[0],
            "city": wu.get("city") or live.get("city"),
            "date": key[1],
            "market_unit": live.get("market_unit") or ("F" if key[0].startswith("K") else "C"),
            "wu_max_market": wu.get("wu_max"),
            "wu_bucket": wu.get("wu_bucket"),
            "wu_first_max_utc": wu.get("wu_first_max_utc"),
            "wu_observation_count": wu.get("wu_observation_count"),
            "wu_status": wu.get("wu_status"),
            "wu_watch_status": wu.get("wu_watch_status"),
            "wu_generated_at_utc": wu.get("generated_at_utc") or wu_generated,
            "live_max_c": wu.get("live_max_c") if wu.get("live_max_c") not in (None, "") else live.get("observed_max_c"),
            "live_bucket": wu.get("live_bucket") if wu.get("live_bucket") not in (None, "") else live.get("observed_market"),
            "live_freshness": wu.get("live_freshness") or live.get("observed_freshness_corrected"),
            "source_quality_grade": wu.get("source_quality_grade"),
            "source_lag_override_status": live.get("source_lag_override_status"),
            "source_lag_official_max_c": live.get("source_lag_official_max_c"),
            "source_lag_official_bucket": live.get("source_lag_official_bucket"),
            "market_receiver_bucket": wu.get("market_receiver_bucket"),
            "market_receiver_yes": wu.get("market_receiver_yes"),
            "quote_timestamp_utc": wu.get("quote_timestamp_utc"),
        })
    captured = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    content = {"wu_source_mtime_ns": wu_path.stat().st_mtime_ns, "pult_source_mtime_ns": pult_path.stat().st_mtime_ns, "rows": rows}
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return {
        "schema_version": "weather_source_provenance_shadow_v2",
        "captured_at_utc": captured,
        "decision_influence": False,
        "policy": "append-only shadow evidence; never consumed by Telegram or strategy admission",
        "wu_source_path": str(wu_path),
        "wu_source_generated_at_utc": wu_generated,
        "pult_source_path": str(pult_path),
        "pult_source_generated_at_utc": pult_generated,
        "snapshot_hash": digest,
        "rows": rows,
    }


def append_if_changed(path: Path, snapshot: dict[str, Any]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        last_hash = ""
        if path.exists():
            with path.open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                end = handle.tell()
                start = max(0, end - 2_000_000)
                handle.seek(start)
                lines = handle.read().decode("utf-8", errors="replace").splitlines()
                if lines:
                    try:
                        last_hash = str(json.loads(lines[-1]).get("snapshot_hash") or "")
                    except json.JSONDecodeError:
                        pass
        if last_hash == snapshot.get("snapshot_hash"):
            return False
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wu", type=Path)
    parser.add_argument("--pult", type=Path)
    parser.add_argument("--out", type=Path, default=Path("outputs/weather_source_provenance_shadow.jsonl"))
    args = parser.parse_args()
    wu = args.wu or latest("outputs/weather_peak_shift_wu_watch_*.json")
    pult = args.pult or latest("outputs/weather_live_preprint_pult_*.json")
    if wu is None or pult is None:
        raise SystemExit("missing WU watch or live pult")
    snapshot = build_snapshot(wu, pult)
    appended = append_if_changed(args.out, snapshot)
    print(json.dumps({"appended": appended, "captured_at_utc": snapshot["captured_at_utc"], "rows": len(snapshot["rows"]), "decision_influence": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
