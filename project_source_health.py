# ARCH_TAG: canonical-analysis
# ARCH_ROLE: source-health table builder that is wired into the canonical nightly contour.

import csv
from pathlib import Path
from typing import Dict, Iterable, List, Optional


DEFAULT_SOURCE_ORDER = [
    "metar_pipeline",
    "metar_noaa",
    "metar_avwx",
    "metar_checkwx",
    "taf_fetch",
    "forecast",
    "models",
    "satellite",
    "pws",
    "odds",
    "telegram_listener",
    "ltac_published_surface",
]


def _health_label(status: str) -> str:
    if status in {"fresh", "standby"}:
        return "healthy"
    if status in {"partial", "stale", "blocked"}:
        return "degraded"
    return "down"


def build_source_health_rows(snapshot: Dict, source_order: Optional[Iterable[str]] = None) -> List[Dict]:
    source_rows = dict((snapshot or {}).get("sources") or {})
    metar_pipeline_status = str((source_rows.get("metar_pipeline") or {}).get("status") or "")
    ordered = []
    seen = set()
    for name in list(source_order or DEFAULT_SOURCE_ORDER) + sorted(source_rows.keys()):
        if name in seen:
            continue
        seen.add(name)
        row = dict(source_rows.get(name) or {})
        status = str(row.get("status") or "missing")
        if name not in source_rows and name in {"metar_avwx", "metar_checkwx"} and metar_pipeline_status == "fresh":
            health = "healthy"
            status = "standby"
            current_mode = "standby"
        else:
            health = _health_label(status) if name in source_rows else "down"
            current_mode = row.get("current_mode") or ("missing" if name not in source_rows else "unknown")
        ordered.append(
            {
                "source": name,
                "health": health,
                "status": status,
                "current_mode": current_mode,
                "last_success_at": row.get("last_success_at"),
                "last_error": row.get("last_error"),
                "last_detail": row.get("last_detail"),
            }
        )
    return ordered


def render_source_health_markdown(rows: List[Dict], title: str = "Source Health Table") -> str:
    lines = [
        f"# {title}",
        "",
        "| source | health | status | current_mode | last_success_at | last_error | last_detail |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {source} | {health} | {status} | {current_mode} | {last_success_at} | {last_error} | {last_detail} |".format(
                source=row.get("source") or "-",
                health=row.get("health") or "-",
                status=row.get("status") or "-",
                current_mode=row.get("current_mode") or "-",
                last_success_at=row.get("last_success_at") or "-",
                last_error=row.get("last_error") or "-",
                last_detail=row.get("last_detail") or "-",
            )
        )
    return "\n".join(lines) + "\n"


def write_source_health_reports(snapshot: Dict, markdown_path: Path, csv_path: Path) -> List[Dict]:
    rows = build_source_health_rows(snapshot)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_source_health_markdown(rows), encoding="utf-8")
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["source", "health", "status", "current_mode", "last_success_at", "last_error", "last_detail"],
        )
        writer.writeheader()
        writer.writerows(rows)
    return rows
