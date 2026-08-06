#!/usr/bin/env python3
"""Bounded integrity audit for the active paper/watch workspace.

The fast observer must never deserialize the multi-gigabyte historical archive.
Large or old artifacts are reported as outside the fast-audit scope rather
than silently treated as valid.
"""

from __future__ import annotations

import csv
import json
import os
import py_compile
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
WORK = ROOT / "work"
DEPLOY = ROOT / "deploy"
MAX_FAST_JSON_BYTES = 25 * 1024 * 1024
MAX_FAST_JSON_TOTAL_BYTES = 512 * 1024 * 1024
MAX_FAST_JSON_FILES = 2000
MAX_FAST_CSV_BYTES = 50 * 1024 * 1024
ACTIVE_AGE_HOURS = 48


def run_date() -> str:
    return datetime.now().astimezone().date().isoformat()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return now_utc().replace(microsecond=0).isoformat()


def age_minutes(path: Path) -> float | None:
    if not path.exists():
        return None
    return round((now_utc().timestamp() - path.stat().st_mtime) / 60.0, 1)


def core_today_files(date: str) -> list[str]:
    return [
        f"weather_live_preprint_pult_{date}.csv",
        f"weather_money_hunt_board_{date}.csv",
        f"weather_hot_city_watchlist_{date}.csv",
        f"weather_profit_ops_board_{date}.csv",
        f"weather_execution_proof_capture_{date}.csv",
        f"weather_paper_harvest_board_{date}.csv",
        f"weather_hardening_guard_{date}.json",
        f"weather_micro_live_readiness_{date}.json",
    ]


def active_files(out: Path, suffix: str, *, reference: datetime | None = None) -> Iterable[Path]:
    cutoff = (reference or now_utc()).timestamp() - ACTIVE_AGE_HOURS * 3600
    for path in out.rglob(f"*{suffix}"):
        try:
            if path.stat().st_mtime >= cutoff:
                yield path
        except OSError:
            yield path


def relative(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def check_json_files(out: Path = OUT, root: Path = ROOT) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bad: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    checked_files = 0
    checked_bytes = 0
    candidates: list[tuple[float, Path]] = []
    for path in active_files(out, ".json"):
        try:
            candidates.append((path.stat().st_mtime, path))
        except FileNotFoundError:
            skipped.append({
                "path": relative(path, root),
                "reason": "transient_file_disappeared",
            })
        except OSError as exc:
            bad.append({
                "path": relative(path, root),
                "error": f"{type(exc).__name__}: {exc}",
            })
    candidates.sort(key=lambda item: (-item[0], str(item[1])))
    for _, path in candidates:
        try:
            size = path.stat().st_size
            if size > MAX_FAST_JSON_BYTES:
                skipped.append({"path": relative(path, root), "size": size, "reason": "large_json_deferred"})
                continue
            if (
                checked_files >= MAX_FAST_JSON_FILES
                or checked_bytes + size > MAX_FAST_JSON_TOTAL_BYTES
            ):
                skipped.append({
                    "path": relative(path, root),
                    "size": size,
                    "reason": "fast_json_budget_deferred",
                })
                continue
            with path.open("r", encoding="utf-8") as handle:
                json.load(handle)
            checked_files += 1
            checked_bytes += size
        except FileNotFoundError:
            skipped.append({
                "path": relative(path, root),
                "reason": "transient_file_disappeared",
            })
        except Exception as exc:
            bad.append({"path": relative(path, root), "error": f"{type(exc).__name__}: {exc}"})
    return bad, skipped


def check_csv_files(out: Path = OUT, root: Path = ROOT) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bad: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for path in sorted(active_files(out, ".csv")):
        try:
            size = path.stat().st_size
            if size > MAX_FAST_CSV_BYTES:
                skipped.append({"path": relative(path, root), "size": size, "reason": "large_csv_deferred"})
                continue
            with path.open("r", encoding="utf-8", newline="") as handle:
                header = next(csv.reader(handle), [])
            if size and not header:
                bad.append({"path": relative(path, root), "error": "empty_or_missing_header"})
        except Exception as exc:
            bad.append({"path": relative(path, root), "error": f"{type(exc).__name__}: {exc}"})
    return bad, skipped


def check_python_compile(root: Path = ROOT) -> list[dict[str, Any]]:
    bad: list[dict[str, Any]] = []
    for base in (root / "work", root / "deploy" / "bin"):
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            try:
                py_compile.compile(str(path), doraise=True)
            except Exception as exc:
                bad.append({"path": relative(path, root), "error": f"{type(exc).__name__}: {exc}"})
    return bad


def read_current_csv(path: Path) -> tuple[list[dict[str, str]], str]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle)), ""
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"


def current_board(date: str, out: Path = OUT) -> dict[str, Any]:
    profit, profit_error = read_current_csv(out / f"weather_profit_ops_board_{date}.csv")
    harvest, harvest_error = read_current_csv(out / f"weather_paper_harvest_board_{date}.csv")
    hardening_path = out / f"weather_hardening_guard_{date}.json"
    try:
        hardening = json.loads(hardening_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        hardening = {}
    return {
        "profit_error": profit_error,
        "harvest_error": harvest_error,
        "profit_rows": len(profit),
        "profit_verdicts": dict(Counter(row.get("verdict", "") for row in profit)),
        "harvest_rows": len(harvest),
        "harvest_statuses": dict(Counter(row.get("paper_status", "") for row in harvest)),
        "hardening_status": hardening.get("status", ""),
        "hardening_money": "ON" if hardening.get("money_allowed") else "OFF",
        "hardening_warnings": hardening.get("warnings", []),
    }


def build_payload(root: Path = ROOT, out: Path = OUT) -> dict[str, Any]:
    date = run_date()
    core = [
        {"file": name, "exists": (out / name).exists(), "age_min": age_minutes(out / name), "size": (out / name).stat().st_size if (out / name).exists() else 0}
        for name in core_today_files(date)
    ]
    stale_core = [row for row in core if not row["exists"] or (row["age_min"] is not None and row["age_min"] > 10)]
    bad_json, skipped_json = check_json_files(out, root)
    bad_csv, skipped_csv = check_csv_files(out, root)
    bad_python = check_python_compile(root)
    board = current_board(date, out)
    blockers: list[str] = []
    warnings: list[str] = []
    if bad_python:
        blockers.append(f"python syntax errors: {len(bad_python)}")
    if bad_json:
        blockers.append(f"broken active json files: {len(bad_json)}")
    if bad_csv:
        warnings.append(f"active csv read/header issues: {len(bad_csv)}")
    if stale_core:
        warnings.append(f"stale/missing core files: {len(stale_core)}")
    deferred_reasons = Counter(
        str(row.get("reason") or "unknown")
        for row in (skipped_json + skipped_csv)
    )
    if deferred_reasons:
        warnings.append(
            "active artifacts outside fast verification: "
            + ", ".join(
                f"{reason}={count}"
                for reason, count in sorted(deferred_reasons.items())
            )
        )
    if board.get("hardening_status") == "block":
        blockers.append("hardening guard is block")
    elif board.get("hardening_status") != "warn":
        warnings.append(f"hardening guard status: {board.get('hardening_status')}")
    return {
        "schema_version": 2,
        "generated_at_utc": iso_now(),
        "run_date": date,
        "status": "block" if blockers else "warn" if warnings else "ok",
        "blockers": blockers,
        "warnings": warnings,
        "audit_scope": {
            "active_age_hours": ACTIVE_AGE_HOURS,
            "max_json_bytes": MAX_FAST_JSON_BYTES,
            "max_json_total_bytes": MAX_FAST_JSON_TOTAL_BYTES,
            "max_json_files": MAX_FAST_JSON_FILES,
            "max_csv_bytes": MAX_FAST_CSV_BYTES,
            "historical_archive_fully_scanned": False,
        },
        "core_freshness": core,
        "bad_json": bad_json[:50],
        "bad_csv": bad_csv[:50],
        "bad_python": bad_python,
        "deferred_artifact_count": len(skipped_json) + len(skipped_csv),
        "deferred_artifact_reasons": dict(sorted(deferred_reasons.items())),
        "deferred_large_artifacts": (skipped_json + skipped_csv)[:100],
        "current_board": board,
        "policy": "bounded active-runtime audit only; no deletion, orders, Telegram, risk or live changes",
    }


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def render_md(payload: dict[str, Any]) -> str:
    lines = [
        f"# Weather Project Integrity Audit — {payload['run_date']}", "",
        f"- status: `{payload['status']}`", f"- generated UTC: `{payload['generated_at_utc']}`",
        f"- scope: active `{payload['audit_scope']['active_age_hours']}` hours; historical archive is not fully scanned in this fast cycle", "",
        "## Findings", "",
    ]
    for item in payload["blockers"]:
        lines.append(f"- BLOCK: {item}")
    for item in payload["warnings"]:
        lines.append(f"- WARN: {item}")
    if not payload["blockers"] and not payload["warnings"]:
        lines.append("- Active runtime files passed the bounded audit.")
    lines.extend(["", "Large/old artifacts outside this scope are never labelled verified.", "", "Safety: paper/watch only; no live, Telegram, risk or order changes.", ""])
    return "\n".join(lines)


def main() -> int:
    payload = build_payload()
    date = payload["run_date"]
    report_json = OUT / f"weather_project_integrity_audit_{date}.json"
    report_md = OUT / f"weather_project_integrity_audit_{date}.md"
    atomic_text(report_json, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    atomic_text(report_md, render_md(payload))
    print(json.dumps({"status": payload["status"], "blockers": payload["blockers"], "warnings": payload["warnings"], "deferred": payload["deferred_artifact_count"], "deferred_reasons": payload["deferred_artifact_reasons"]}, ensure_ascii=False))
    return 2 if payload["status"] == "block" else 1 if payload["status"] == "warn" else 0


if __name__ == "__main__":
    raise SystemExit(main())
