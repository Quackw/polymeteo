#!/usr/bin/env python3
from __future__ import annotations

"""Run the red-city repair batch and summarize remaining blockers.

The batch is deliberately conservative: it refreshes research artifacts and
reports, but never changes live permissions, station configs, alert flags, or
execution settings.
"""

import argparse
import csv
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402
from scripts.run_city_health_repair_audit import build_outputs as build_health_outputs  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "red_city_repair_batch.json"
OUTPUT_CSV = ANALYSIS_DIR / "red_city_repair_batch.csv"
OUTPUT_MD = ANALYSIS_DIR / "red_city_repair_batch.md"
THIN_JSON = ANALYSIS_DIR / "thin_base_onboarding_gap_report.json"
THIN_CSV = ANALYSIS_DIR / "thin_base_onboarding_gap_report.csv"
THIN_MD = ANALYSIS_DIR / "thin_base_onboarding_gap_report.md"

SOURCE_BLOCKED = {
    "RCSS": {
        "city": "Taipei",
        "slug": "taipei",
        "local_commands": [
            ["python3", "scripts/build_taipei_onboarding_pack.py", "--limit", "70"],
            ["python3", "scripts/analyze_taipei_mismatch_rca.py"],
        ],
        "network_commands": [
            ["python3", "scripts/capture_taipei_forward_readiness_snapshot.py", "--date", "2026-05-26", "--timeout-sec", "12"],
        ],
        "artifact_paths": [
            ANALYSIS_DIR / "taipei_readiness_passport.md",
            ANALYSIS_DIR / "taipei_shadow_journal.csv",
            ANALYSIS_DIR / "taipei_mismatch_rca.md",
            ANALYSIS_DIR / "taipei_forward_snapshot_2026-05-26.md",
        ],
        "repair_goal": "Keep shadow-only; add forward days and close WU/market mismatch RCA.",
    },
    "RKSI": {
        "city": "Seoul",
        "slug": "seoul",
        "local_commands": [
            ["python3", "scripts/update_seoul_shadow_journal.py"],
        ],
        "network_commands": [],
        "artifact_paths": [
            ANALYSIS_DIR / "seoul_shadow_journal.md",
            ANALYSIS_DIR / "seoul_shadow_journal.csv",
            ANALYSIS_DIR / "seoul_closeout_rca.md",
        ],
        "repair_goal": "Explain IEM/market closeout mismatches before any promotion review.",
    },
    "ZGSZ": {
        "city": "Shenzhen",
        "slug": "shenzhen",
        "local_commands": [
            ["python3", "scripts/probe_shenzhen_wu_source_conflict.py"],
            ["python3", "scripts/build_shenzhen_readiness.py"],
        ],
        "network_commands": [],
        "artifact_paths": [
            ANALYSIS_DIR / "shenzhen_wu_source_conflict.md",
            ANALYSIS_DIR / "shenzhen_readiness_passport.md",
            ANALYSIS_DIR / "shenzhen_shadow_journal.csv",
        ],
        "repair_goal": "Keep shadow-only until WU endpoint identity conflict is resolved.",
    },
}

THIN_BASE = {
    "KATL": {"city": "Atlanta", "slug": "atlanta"},
    "KHOU": {"city": "Houston", "slug": "houston"},
    "KMIA": {"city": "Miami", "slug": "miami"},
    "KORD": {"city": "Chicago", "slug": "chicago"},
    "ZUUU": {"city": "Chengdu", "slug": "chengdu"},
}

REPAIR_FIELDS = [
    "icao",
    "city",
    "lane",
    "health_before",
    "health_after",
    "commands_ok",
    "commands_failed",
    "artifacts_present",
    "artifacts_missing",
    "remaining_missing_gates",
    "next_action",
]

THIN_FIELDS = [
    "icao",
    "city",
    "slug",
    "config_ok",
    "daily_rows",
    "forecast_error_rows",
    "runtime_snapshot_days",
    "market_history_ok",
    "shadow_journal_ok",
    "readiness_passport_ok",
    "source_proof_status",
    "missing_artifacts",
    "next_actions",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def bool_text(value: bool) -> str:
    return "true" if value else "false"


def artifact_exists(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def run_command(argv: Sequence[str], *, cwd: Path) -> dict[str, Any]:
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        completed = subprocess.run(
            list(argv),
            cwd=str(cwd),
            text=True,
            capture_output=True,
            check=False,
            timeout=180,
        )
    except Exception as exc:  # pragma: no cover - defensive report path
        return {
            "argv": list(argv),
            "started_at_utc": started,
            "returncode": 999,
            "stdout_tail": "",
            "stderr_tail": str(exc)[-1200:],
            "ok": False,
        }
    return {
        "argv": list(argv),
        "started_at_utc": started,
        "returncode": completed.returncode,
        "stdout_tail": completed.stdout[-1200:],
        "stderr_tail": completed.stderr[-1200:],
        "ok": completed.returncode == 0,
    }


def seoul_closeout_rca_rows(journal_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rca_rows: list[dict[str, Any]] = []
    for row in journal_rows:
        status = str(row.get("closeout_status") or "")
        if status != "closeout_mismatch_review":
            continue
        market_bucket = str(row.get("market_winning_bucket") or "")
        iem_bucket = str(row.get("iem_rksi_bucket") or "")
        rca_rows.append(
            {
                "local_date": row.get("local_date", ""),
                "market_winning_bucket": market_bucket,
                "iem_rksi_bucket": iem_bucket,
                "iem_rksi_max_c": row.get("iem_rksi_max_c", ""),
                "iem_rksi_observation_count": row.get("iem_rksi_observation_count", ""),
                "classification": "market_iem_closeout_mismatch",
                "review_priority": "P0",
                "explanation": "Market settled outside the local RKSI IEM daily-max bucket; settlement source/date/rounding needs manual proof.",
            }
        )
    return rca_rows


def build_seoul_closeout_rca() -> dict[str, Any]:
    journal_rows = read_csv(ANALYSIS_DIR / "seoul_shadow_journal.csv")
    rca_rows = seoul_closeout_rca_rows(journal_rows)
    matched = sum(1 for row in journal_rows if str(row.get("market_matches_iem_rksi") or "") == "true")
    sample = sum(1 for row in journal_rows if str(row.get("market_matches_iem_rksi") or ""))
    rate = round(matched / sample, 3) if sample else 0.0
    summary = {
        "entries": len(journal_rows),
        "market_iem_matches": matched,
        "market_iem_sample": sample,
        "market_iem_match_rate": rate,
        "mismatch_count": len(rca_rows),
        "mismatch_dates": [str(row.get("local_date") or "") for row in rca_rows[:20]],
        "status": "BLOCKED_CLOSEOUT_RCA_REQUIRED" if rca_rows else "SEEDED_NO_RCA_MISMATCHES",
    }
    csv_path = ANALYSIS_DIR / "seoul_closeout_rca.csv"
    json_path = ANALYSIS_DIR / "seoul_closeout_rca.json"
    md_path = ANALYSIS_DIR / "seoul_closeout_rca.md"
    fields = [
        "local_date",
        "market_winning_bucket",
        "iem_rksi_bucket",
        "iem_rksi_max_c",
        "iem_rksi_observation_count",
        "classification",
        "review_priority",
        "explanation",
    ]
    write_csv(csv_path, rca_rows, fields)
    write_json(json_path, {"summary": summary, "rows": rca_rows})
    lines = [
        "# Seoul Closeout RCA",
        "",
        "- Scope: local RCA over `seoul_shadow_journal.csv`; no network fetch and no trade permission changes.",
        f"- Status: `{summary['status']}`.",
        f"- Market vs RKSI IEM: `{matched}/{sample}` (`{rate}`).",
        f"- Mismatches requiring proof: `{len(rca_rows)}`.",
        "",
        "## Next Action",
        "",
        "- For each mismatch, compare the rendered market rule/source, WU page if available, IEM RKSI daily max, and date boundary/rounding.",
        "- Seoul remains `closeout_blocked` until the settlement source is proven or the market/source gap is explained.",
        "",
    ]
    if rca_rows:
        lines.extend(["## First Mismatches", "", "| Date | Market | IEM bucket | IEM max C |", "| --- | --- | --- | --- |"])
        for row in rca_rows[:12]:
            lines.append(
                f"| `{row['local_date']}` | `{row['market_winning_bucket']}` | "
                f"`{row['iem_rksi_bucket']}` | `{row['iem_rksi_max_c']}` |"
            )
        lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return {"summary": summary, "paths": [str(csv_path), str(json_path), str(md_path)]}


def thin_base_gap_rows(audit_rows: Sequence[Mapping[str, Any]], board_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    audit_by = by_icao(audit_rows)
    board_by = by_icao(board_rows)
    rows: list[dict[str, Any]] = []
    for icao, meta in THIN_BASE.items():
        slug = meta["slug"]
        audit = audit_by.get(icao, {})
        board = board_by.get(icao, {})
        artifact_paths = {
            "market_history": ANALYSIS_DIR / f"{slug}_market_history_refresh.csv",
            "shadow_journal": ANALYSIS_DIR / f"{slug}_shadow_journal.csv",
            "readiness_passport": ANALYSIS_DIR / f"{slug}_readiness_passport.md",
        }
        missing = [name for name, path in artifact_paths.items() if not artifact_exists(path)]
        config_ok = (
            str(audit.get("in_station_config")) == "true"
            and str(audit.get("in_ui_active")) == "true"
            and str(audit.get("source_url_has_icao")) == "true"
            and str(audit.get("wu_location_matches_icao") or "true") != "false"
        )
        actions = [
            "refresh_market_history",
            "probe_wu_source_identity",
            "build_closeout_journal",
            "write_readiness_passport",
            "start_forward_snapshot_capture",
        ]
        if as_int(audit.get("daily_rows")) < 30 or as_int(audit.get("forecast_error_rows")) < 30:
            actions.insert(0, "backfill_daily_and_forecast_history_to_30_plus")
        rows.append(
            {
                "icao": icao,
                "city": meta["city"],
                "slug": slug,
                "config_ok": bool_text(config_ok),
                "daily_rows": audit.get("daily_rows", ""),
                "forecast_error_rows": audit.get("forecast_error_rows", ""),
                "runtime_snapshot_days": audit.get("runtime_snapshot_days", ""),
                "market_history_ok": bool_text("market_history" not in missing),
                "shadow_journal_ok": bool_text("shadow_journal" not in missing),
                "readiness_passport_ok": bool_text("readiness_passport" not in missing),
                "source_proof_status": board.get("source_proof_status") or audit.get("closeout_evidence_status") or "",
                "missing_artifacts": "|".join(missing),
                "next_actions": "|".join(actions),
            }
        )
    return rows


def render_thin_report(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    lines = [
        "# Thin-Base Onboarding Gap Report",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: KATL/KHOU/KMIA/KORD/ZUUU red repair inventory; no live flags changed.",
        "",
        "| ICAO | City | History | Runtime days | Missing artifacts | Next actions |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        history = f"{row.get('daily_rows')}/{row.get('forecast_error_rows')}"
        lines.append(
            f"| `{row.get('icao')}` | {row.get('city')} | `{history}` | `{row.get('runtime_snapshot_days')}` | "
            f"`{row.get('missing_artifacts') or '-'}` | `{row.get('next_actions')}` |"
        )
    return "\n".join(lines) + "\n"


def render_batch_report(payload: Mapping[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# Red City Repair Batch",
        "",
        f"- Generated: `{payload['generated_at_utc']}`.",
        "- Scope: RCSS/RKSI/ZGSZ source-blocked repair plus KATL/KHOU/KMIA/KORD/ZUUU thin-base inventory.",
        "- Safety: no runtime config, alert allowlist, execution flag, or trading permission changed.",
        f"- Commands: `{summary['commands_ok']}` ok, `{summary['commands_failed']}` failed.",
        f"- Remaining red cities: `{', '.join(summary['remaining_red_icaos']) or 'none'}`.",
        "",
        "| ICAO | Lane | Before | After | Command result | Missing gates | Next action |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in payload["rows"]:
        command_result = f"{row.get('commands_ok')}/{int(row.get('commands_ok', 0)) + int(row.get('commands_failed', 0))}"
        lines.append(
            f"| `{row.get('icao')}` | `{row.get('lane')}` | `{row.get('health_before')}` | `{row.get('health_after')}` | "
            f"`{command_result}` | `{row.get('remaining_missing_gates') or '-'}` | {row.get('next_action')} |"
        )
    lines.extend(
        [
            "",
            "## Thin-Base Batch",
            "",
            f"- Gap report: `{THIN_MD}`.",
            "- Next implementation work is per-city onboarding scripts for market refresh, source probe, journal, passport, and forward capture.",
            "",
        ]
    )
    return "\n".join(lines)


def build_outputs(*, run_commands: bool = True, refresh_network: bool = False) -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    before_payload = build_health_outputs(refresh=True)
    before_by = by_icao(before_payload["rows"])
    command_results: dict[str, list[dict[str, Any]]] = {}

    if run_commands:
        for icao, meta in SOURCE_BLOCKED.items():
            commands = list(meta["local_commands"])
            if refresh_network:
                commands = list(meta["network_commands"]) + commands
            command_results[icao] = [run_command(command, cwd=BASE_DIR) for command in commands]
            if icao == "RKSI":
                command_results[icao].append({"argv": ["internal", "build_seoul_closeout_rca"], "ok": True, "returncode": 0, **build_seoul_closeout_rca()})
        thin_result = run_command(["python3", "scripts/build_thin_base_onboarding_pack.py", "--all-thin-base"], cwd=BASE_DIR)
        for icao in THIN_BASE:
            command_results[icao] = [thin_result]
    elif artifact_exists(ANALYSIS_DIR / "seoul_shadow_journal.csv"):
        build_seoul_closeout_rca()

    after_payload = build_health_outputs(refresh=True)
    after_by = by_icao(after_payload["rows"])
    audit_rows = read_csv(ANALYSIS_DIR / "city_trade_base_audit.csv")
    board_rows = read_csv(ANALYSIS_DIR / "city_status_board.csv")
    thin_rows = thin_base_gap_rows(audit_rows, board_rows)
    write_csv(THIN_CSV, thin_rows, THIN_FIELDS)
    write_json(THIN_JSON, {"generated_at_utc": generated_at, "rows": thin_rows})
    THIN_MD.write_text(render_thin_report(thin_rows, generated_at=generated_at), encoding="utf-8")

    rows: list[dict[str, Any]] = []
    for icao in [*SOURCE_BLOCKED.keys(), *THIN_BASE.keys()]:
        before = before_by.get(icao, {})
        after = after_by.get(icao, {})
        meta = SOURCE_BLOCKED.get(icao) or THIN_BASE.get(icao) or {}
        artifacts = SOURCE_BLOCKED.get(icao, {}).get("artifact_paths", [])
        present = [str(path) for path in artifacts if artifact_exists(path)] if artifacts else []
        missing = [str(path) for path in artifacts if not artifact_exists(path)] if artifacts else []
        results = command_results.get(icao, [])
        ok_count = sum(1 for result in results if result.get("ok"))
        fail_count = sum(1 for result in results if not result.get("ok"))
        rows.append(
            {
                "icao": icao,
                "city": meta.get("city") or after.get("city") or before.get("city") or icao,
                "lane": after.get("lane") or before.get("lane") or "thin_base",
                "health_before": before.get("health_status", ""),
                "health_after": after.get("health_status", ""),
                "commands_ok": ok_count,
                "commands_failed": fail_count,
                "artifacts_present": "|".join(present),
                "artifacts_missing": "|".join(missing),
                "remaining_missing_gates": after.get("missing_gates", ""),
                "next_action": after.get("next_action") or meta.get("repair_goal", ""),
            }
        )

    summary = {
        "rows": len(rows),
        "commands_ok": sum(as_int(row.get("commands_ok")) for row in rows),
        "commands_failed": sum(as_int(row.get("commands_failed")) for row in rows),
        "health_after_counts": dict(sorted(Counter(str(row.get("health_after")) for row in rows).items())),
        "remaining_red_icaos": [row["icao"] for row in rows if row.get("health_after") == "red"],
    }
    payload = {
        "generated_at_utc": generated_at,
        "mode": "red_city_repair_batch_report_only",
        "schema_version": 1,
        "summary": summary,
        "command_results": command_results,
        "thin_base_gap_report": str(THIN_MD),
        "rows": rows,
    }
    write_json(OUTPUT_JSON, payload)
    write_csv(OUTPUT_CSV, rows, REPAIR_FIELDS)
    OUTPUT_MD.write_text(render_batch_report(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run red city repair batch.")
    parser.add_argument("--no-run", action="store_true", help="Do not run local repair commands; only rebuild reports.")
    parser.add_argument("--refresh-network", action="store_true", help="Also run network-dependent refresh commands.")
    args = parser.parse_args()
    payload = build_outputs(run_commands=not args.no_run, refresh_network=args.refresh_network)
    print(
        "red_city_repair_batch "
        f"rows={payload['summary']['rows']} "
        f"ok={payload['summary']['commands_ok']} "
        f"failed={payload['summary']['commands_failed']} "
        f"remaining_red={payload['summary']['remaining_red_icaos']} "
        f"report={OUTPUT_MD}"
    )
    return 0 if payload["summary"]["commands_failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
