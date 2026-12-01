"""Output write-surface helpers for polymeteo_source_upgrade_package.

This module owns only the package write surface: CSV/markdown emission and the
final nightly integrity/monitoring report write. It does not build package
rows, run optional analysis blocks, or change nightly package control flow.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Mapping, Sequence

from analysis.project_operational_maturity import (
    build_nightly_artifact_integrity_rows,
    render_nightly_package_run_report,
)
from monitoring.project_monitoring import write_nightly_monitoring_outputs
from scripts.polymeteo_backtest_post_analysis import write_csv
from scripts.polymeteo_source_upgrade_package_artifacts import build_expected_artifacts


def _write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_csv_bundle(repo_root: Path, outputs: Sequence[tuple[Path, Sequence[Dict[str, object]]]]) -> None:
    for rel_path, rows in outputs:
        write_csv(repo_root / rel_path, rows)


def write_markdown_bundle(repo_root: Path, outputs: Sequence[tuple[Path, str]]) -> Dict[str, Path]:
    written: Dict[str, Path] = {}
    for rel_path, text in outputs:
        written[str(rel_path)] = _write_text(repo_root / rel_path, text)
    return written


def finalize_nightly_package_outputs(
    *,
    repo_root: Path,
    ctx: Mapping[str, object],
    module_status_rows: Sequence[Dict[str, object]],
    nightly_artifact_integrity_csv_path: Path,
    nightly_package_run_report_path: Path,
) -> Dict[str, object]:
    expected_artifacts = build_expected_artifacts(repo_root, ctx)
    integrity_rows = build_nightly_artifact_integrity_rows(expected_artifacts)
    write_csv(repo_root / nightly_artifact_integrity_csv_path, integrity_rows)
    summary_status = "ok" if all(row["status"] == "ok" for row in integrity_rows) else "incomplete"
    nightly_report_text = render_nightly_package_run_report(
        integrity_rows=integrity_rows,
        generation_time_utc=datetime.now(timezone.utc).isoformat(),
        summary_status=summary_status,
    )
    nightly_report_path = _write_text(repo_root / nightly_package_run_report_path, nightly_report_text)
    nightly_monitoring_outputs = write_nightly_monitoring_outputs(
        repo_root=repo_root,
        module_status_rows=module_status_rows,
        integrity_rows=integrity_rows,
        summary_status=summary_status,
    )
    return {
        "expected_artifacts": expected_artifacts,
        "integrity_rows": integrity_rows,
        "summary_status": summary_status,
        "nightly_report_text": nightly_report_text,
        "nightly_report_path": nightly_report_path,
        "nightly_monitoring_outputs": nightly_monitoring_outputs,
    }
