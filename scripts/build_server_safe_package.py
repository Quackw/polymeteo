#!/usr/bin/env python3
from __future__ import annotations

"""Build a server-safe collector bundle.

The bundle is intentionally not a full repository clone.  It keeps the runtime
collector and shared plumbing, while excluding local research, readiness
passports, strategy notebooks/reports, tests, git history, logs, and secrets.
"""

import argparse
import fnmatch
import os
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "dist" / "server_safe_collector"
DEFAULT_TARBALL = REPO_ROOT / "dist" / "server_safe_collector.tar.gz"

ALLOWLIST: tuple[str, ...] = (
    "polymeteo_unified.py",
    "project_config.py",
    "project_paths.py",
    "project_runtime.py",
    "project_dry_run_recorder.py",
    "project_micro_live_entries.py",
    "project_trade_tickets.py",
    "project_trade_feed.py",
    "project_resolution_guard.py",
    "project_hot_market_alerts.py",
    "project_source_reliability.py",
    "project_support_layer_rollout.py",
    "project_temperature_truth.py",
    "project_wu_history_confirm.py",
    "project_backtest_verification.py",
    "project_evidence_reports.py",
    "project_fix_next_cities.py",
    "project_source_verification.py",
    "project_moscow_live_archive.py",
    "legacy/project_moscow_live_archive.py",
    "project_monitoring.py",
    "project_post_analysis.py",
    "project_performance.py",
    "project_explanations.py",
    "project_station_consensus.py",
    "project_parallel_consensus.py",
    "trading/project_micro_live_entries.py",
    "trading/project_trade_tickets.py",
    "trading/project_trade_feed.py",
    "trading/project_hot_market_alerts.py",
    "evidence/project_source_reliability.py",
    "evidence/project_backtest_verification.py",
    "evidence/project_temperature_truth.py",
    "evidence/project_evidence_reports.py",
    "evidence/project_source_verification.py",
    "evidence/project_station_consensus.py",
    "evidence/project_parallel_consensus.py",
    "sources/project_wu_history_confirm.py",
    "evidence/project_model_performance_analyzer.py",
    "evidence/project_model_weighting_engine.py",
    "evidence/project_source_qc.py",
    "evidence/source_qc_reliability.py",
    "evidence/source_qc_utils.py",
    "bot_*.py",
    "bot_minute_runtime.py",
    "card_*.py",
    "city_reply_*.py",
    "telegram_weather_card.py",
    "text_formatters.py",
    "runtime_preview_gate.py",
    "ltac_*.py",
    "requirements.txt",
    "requirements-live-trading.txt",
    "requirements-polymeteo2.txt",
    "project_paths.py",
    "project_config.py",
    "forecast",
    "core",
    "db",
    "market",
    "gates",
    "monitoring",
    "compatibility",
    "schemas",
    "config",
    # All deployable units have one canonical source.  The ops tree contains
    # only the legacy prod/staging deployment examples and must never shadow
    # Server68 units from deploy/systemd.
    "deploy/systemd",
    "scripts/monte_carlo_lite.py",
    "scripts/quant_memory_core.py",
    "scripts/trade_ledger.py",
)

EXCLUDE_DIR_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    ".venv-ltac",
    ".venv_ltac",
    ".venv_ecmwf_ai",
    "analysis",
    "archive",
    "backups",
    "dist",
    "docs",
    "evidence",
    "external",
    "local_artifacts",
    "logs",
    "logs-passive",
    "models",
    "reports",
    "runtime",
    "runtime-passive",
    "tests",
    "trader",
    "trading",
}

EXCLUDE_FILE_PATTERNS = (
    ".env",
    ".env.*",
    "*.log",
    "*.pyc",
    "*.pyo",
    "*.jsonl",
    "forecast_history.json",
    "day_state.json",
    "day_state_floor.json",
    "stations_db.json",
    "backtest_results.json",
    "nearby_stations_result.json",
)

SERVER_SAFE_ENV = """# Server-safe collector environment.
# Copy to .env on the server and fill only runtime secrets.
POLYMETEO_SERVER_SAFE_MODE=1
POLYMETEO_HIDE_CITY_LIST=1
POLYMETEO_COLLECTOR_ONLY=1
POLYMETEO_DISABLE_STRATEGY_SURFACES=1
POLYMETEO_ENABLE_TELEGRAM_LISTENER=0
POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=0
POLYMETEO_TELEGRAM_MUTE=1
POLYMETEO_MORNING_SUMMARY_ENABLED=0
POLYMETEO_MORNING_CITY_BRIEFS_ENABLED=0
POLYMETEO_DRY_RUN_SIGNAL_AUDIT_ENABLED=0
POLYMETEO_DRY_RUN_LEDGER_ENABLED=0
POLYMETEO_DRY_RUN_FEATURE_LOG_ENABLED=0
POLYMETEO_DRY_RUN_OPERATOR_REPORT_ENABLED=0
POLYMETEO_PWS_ENABLED=1

# Keep secrets out of git. Set these on the server only if needed.
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
WU_API_KEY=
WU_HISTORY_API_KEY=
CHECKWX_API_KEY=
"""


def should_exclude_file(path: Path) -> bool:
    name = path.name
    return any(fnmatch.fnmatch(name, pattern) for pattern in EXCLUDE_FILE_PATTERNS)


def should_exclude_dir(path: Path) -> bool:
    return path.name in EXCLUDE_DIR_NAMES


def iter_allowlist_sources(patterns: Sequence[str]) -> Iterable[Path]:
    for pattern in patterns:
        matches = sorted(REPO_ROOT.glob(pattern))
        for path in matches:
            if path.exists():
                yield path


def copy_path(src: Path, dst_root: Path) -> int:
    if should_exclude_file(src) or should_exclude_dir(src):
        return 0
    relative = src.relative_to(REPO_ROOT)
    dst = dst_root / relative
    if src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return 1
    copied = 0
    for root, dirs, files in os.walk(src):
        root_path = Path(root)
        dirs[:] = [name for name in dirs if not should_exclude_dir(root_path / name)]
        for file_name in files:
            file_path = root_path / file_name
            if should_exclude_file(file_path):
                continue
            target = dst_root / file_path.relative_to(REPO_ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file_path, target)
            copied += 1
    return copied


def write_manifest(output_dir: Path, copied_files: int) -> None:
    manifest = output_dir / "SERVER_SAFE_MANIFEST.md"
    manifest.write_text(
        "\n".join(
            [
                "# Server-Safe Collector Bundle",
                "",
                f"- Built: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
                f"- Source: `{REPO_ROOT}`.",
                f"- Copied files: `{copied_files}`.",
                "- Mode: collector-only, city-list redacted, strategy surfaces disabled.",
                "",
                "Excluded by design:",
                "",
                "- `.env`, logs, runtime state, reports, analysis, tests, docs, models, git history.",
                "- Bulk research stays local; collector includes only the runtime-safe `evidence/`, `sources/`, and `trading/` helper modules that root compatibility wrappers now depend on.",
                "- Strategy/research notebooks and readiness passports stay local.",
                "- Trading/execution secrets must be provided on the server via environment only.",
                "",
                "Run example:",
                "",
                "```bash",
                "cp .env.server-safe.example .env",
                "python3 -u polymeteo_unified.py",
                "```",
                "",
            ]
        ),
        encoding="utf-8",
    )


def build_bundle(output_dir: Path, tarball: Path | None = DEFAULT_TARBALL) -> dict[str, object]:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    copied_files = 0
    seen: set[Path] = set()
    for src in iter_allowlist_sources(ALLOWLIST):
        resolved = src.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        copied_files += copy_path(src, output_dir)

    (output_dir / ".env.server-safe.example").write_text(SERVER_SAFE_ENV, encoding="utf-8")
    copied_files += 1
    write_manifest(output_dir, copied_files)
    copied_files += 1

    if tarball is not None:
        tarball.parent.mkdir(parents=True, exist_ok=True)
        if tarball.exists():
            tarball.unlink()
        with tarfile.open(tarball, "w:gz") as archive:
            archive.add(output_dir, arcname=output_dir.name)

    return {"output_dir": output_dir, "tarball": tarball, "copied_files": copied_files}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a server-safe Polymeteo collector bundle.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--tarball", type=Path, default=DEFAULT_TARBALL)
    parser.add_argument("--no-tarball", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    summary = build_bundle(args.output_dir, None if args.no_tarball else args.tarball)
    print(
        "server-safe bundle built: "
        f"files={summary['copied_files']} "
        f"dir={summary['output_dir']} "
        f"tarball={summary['tarball'] or ''}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
