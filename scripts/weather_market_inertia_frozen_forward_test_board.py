#!/usr/bin/env python3
"""Freeze a forward-only market-inertia evaluation plan.

This read-only board creates a timestamped contract for the next evaluation
window so future paper results cannot quietly reuse post-fact rules or stale
historical rows.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SELF_DECEPTION_JSON = ANALYSIS_DIR / "weather_market_inertia_self_deception_guard_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_frozen_forward_test_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_frozen_forward_test_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_frozen_forward_test_board.csv"

FREEZE_FILES = (
    "scripts/weather_market_inertia_daytime_runner.py",
    "scripts/weather_market_inertia_early_capture_loop.sh",
    "scripts/weather_market_inertia_fast_quote_radar.py",
    "scripts/weather_market_inertia_quote_capture_board.py",
    "scripts/weather_market_inertia_raw_watch_closeout_board.py",
    "scripts/weather_market_inertia_realistic_fill_board.py",
    "scripts/weather_market_inertia_execution_readiness_board.py",
    "scripts/weather_market_inertia_deal_passport_board.py",
    "scripts/weather_market_inertia_self_deception_guard_board.py",
)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def sha256_file(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git_output(args: Sequence[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def file_manifest(files: Sequence[str]) -> list[dict[str, Any]]:
    return [
        {
            "path": rel,
            "exists": (BASE_DIR / rel).exists(),
            "sha256": sha256_file(BASE_DIR / rel),
        }
        for rel in files
    ]


def build_payload(
    *,
    self_deception_json: Path = SELF_DECEPTION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    freeze_dt = parse_utc(generated)
    earliest_eval = freeze_dt + timedelta(hours=24)
    final_eval = freeze_dt + timedelta(hours=48)
    dirty_lines = [line for line in (git_output(["status", "--short"]) or "").splitlines() if line.strip()]
    self_deception = read_json(self_deception_json)
    self_summary = self_deception.get("summary") if isinstance(self_deception.get("summary"), Mapping) else {}
    manifest = file_manifest(FREEZE_FILES)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_frozen_forward_test_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "telegram_sent": 0,
        "summary": {
            "freeze_status": "frozen_with_dirty_worktree" if dirty_lines else "frozen_clean",
            "freeze_started_at_utc": generated,
            "earliest_evaluation_at_utc": earliest_eval.isoformat(timespec="seconds"),
            "final_evaluation_at_utc": final_eval.isoformat(timespec="seconds"),
            "git_head": git_output(["rev-parse", "HEAD"]),
            "git_branch": git_output(["branch", "--show-current"]),
            "dirty_file_rows": len(dirty_lines),
            "self_deception_verdict_at_freeze": self_summary.get("verdict"),
            "trusted_paper_pnl_at_freeze": self_summary.get("trusted_paper_pnl_usd"),
            "research_raw_watch_pnl_at_freeze": self_summary.get("research_raw_watch_pnl_usd"),
            "full_passport_rows_at_freeze": self_summary.get("full_passport_rows"),
            "next_action": "evaluate only rows first observed after freeze; keep raw-watch research PnL separate",
        },
        "frozen_rules": {
            "min_signal_time_utc": generated,
            "min_quote_time_utc": generated,
            "count_trusted_pnl_from": "full_deal_passport_only",
            "count_book_proof_from": "proven_direction_and_fill_only",
            "exclude_from_trusted_pnl": [
                "raw_watch_research_only",
                "after_fact_market_moved",
                "cancelled_or_not_active_signal",
                "historical_missing_book_or_depth",
                "local_only_or_stale_reports",
            ],
            "required_trusted_fields": [
                "signal_time_utc",
                "quote_time_utc",
                "entry_no_price",
                "best_no_ask",
                "no_token_id",
                "no_pool_size",
                "truth_detected_at_utc",
            ],
        },
        "file_manifest": manifest,
        "dirty_worktree": dirty_lines,
        "source_paths": {"self_deception_json": str(self_deception_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Frozen Forward Test",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only forward-test freeze**. No orders, no live flags, no risk changes, no Telegram.",
        "",
        f"- Freeze status: **{s.get('freeze_status')}**",
        f"- Freeze started: **{s.get('freeze_started_at_utc')}**",
        f"- Earliest evaluation: **{s.get('earliest_evaluation_at_utc')}**",
        f"- Final evaluation: **{s.get('final_evaluation_at_utc')}**",
        f"- Git branch/head: **{s.get('git_branch')} / {s.get('git_head')}**",
        f"- Dirty files: **{s.get('dirty_file_rows')}**",
        f"- Trusted PnL at freeze: **{s.get('trusted_paper_pnl_at_freeze')}**",
        f"- Research raw PnL at freeze: **{s.get('research_raw_watch_pnl_at_freeze')}**",
        f"- Full-passport rows at freeze: **{s.get('full_passport_rows_at_freeze')}**",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "Trusted future evaluation must count only rows first observed after the freeze and with full deal passports.",
    ]
    return "\n".join(lines).rstrip() + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, manifest: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("path", "exists", "sha256"))
        writer.writeheader()
        for row in manifest:
            writer.writerow(dict(row))


def run_weather_market_inertia_frozen_forward_test_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("file_manifest") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_frozen_forward_test_board()
    s = payload["summary"]
    print(
        "weather_market_inertia_frozen_forward_test_board "
        f"status={s['freeze_status']} earliest_eval={s['earliest_evaluation_at_utc']} "
        f"final_eval={s['final_evaluation_at_utc']} dirty={s['dirty_file_rows']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
