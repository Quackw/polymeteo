#!/usr/bin/env python3
"""Classify root-level Python modules by domain and migration risk."""

from __future__ import annotations

import ast
import csv
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports/analysis"
CSV_PATH = REPORT_DIR / "root_module_domain_audit.csv"
MD_PATH = REPORT_DIR / "root_module_domain_audit.md"

RUNTIME_CRITICAL = {
    "polymeteo_unified",
    "project_config",
    "project_paths",
    "project_runtime",
    "project_day_state",
    "project_temperature_truth",
    "project_weather",
    "project_forecast_engine",
    "project_forecast_data",
    "project_nowcast",
    "project_airport_live",
    "project_airport_truth",
    "project_trading",
    "project_polymarket_client",
    "telegram_weather_card",
    "card_renderers",
    "city_reply_payload",
    "city_reply_presenter",
    "city_reply_detailed_presenter",
    "city_reply_semantic_adapter",
    "city_reply_context",
    "station_provider",
    "market_provider",
    "project_source_qc",
    "project_source_health",
    "project_upstream_metar",
    "project_taf",
    "project_wu_history_confirm",
}


def _run(args: list[str]) -> str:
    result = subprocess.run(args, cwd=ROOT, check=True, text=True, capture_output=True)
    return result.stdout


def _root_python_files() -> list[Path]:
    files = []
    for line in _run(["git", "ls-files", "*.py"]).splitlines():
        path = Path(line.strip())
        if path and len(path.parts) == 1:
            files.append(ROOT / path)
    return sorted(files)


def _imports(path: Path) -> set[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return set()

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    return imported


def _domain(name: str) -> str:
    if name in {"polymeteo_unified", "night_runner", "bot_minute_runtime", "bot_runtime_helpers", "bot_route_maps"}:
        return "runtime"
    if name.startswith("city_reply_") or name in {"telegram_weather_card", "card_renderers", "text_formatters"}:
        return "cards"
    if name.startswith("project_london"):
        return "city_london"
    if name.startswith("project_paris"):
        return "city_paris"
    if name.startswith("project_ankara") or name.startswith("ltac_") or name.startswith("project_istanbul"):
        return "city_turkey"
    if name.startswith("project_llbg"):
        return "city_llbg"
    if name.startswith("project_moscow"):
        return "city_moscow"
    if name.startswith("project_source") or name in {"station_provider", "nearby_stations", "project_upstream_metar", "project_taf", "project_wu_history_confirm"}:
        return "sources"
    if name.startswith("project_market") or name.startswith("polymarket") or name in {"market_provider", "project_polymarket_client"}:
        return "markets"
    if "backtest" in name or "calibration" in name or name in {"weather_market_backtest", "weather_market_research", "weather_market_model_join", "analyze_bias", "edge_finder"}:
        return "backtest_research"
    if "readiness" in name or "settlement" in name or "evidence" in name:
        return "evidence_readiness"
    if name.startswith("project_operator") or name.endswith("_console") or name == "project_product_control_layer":
        return "operator_product"
    if name.startswith("project_model") or name.startswith("project_ecmwf"):
        return "models"
    if name.startswith("monitor_") or name in {"multi_monitor", "project_monitoring"}:
        return "monitoring"
    if name.startswith("project_"):
        return "domain_misc"
    return "legacy_misc"


def _risk(name: str, domain: str, imported_by_count: int, imports_runtime_critical: bool) -> str:
    if name in RUNTIME_CRITICAL:
        return "high"
    if domain in {"runtime", "cards", "sources", "markets"} and imported_by_count > 0:
        return "high"
    if imported_by_count >= 5:
        return "high"
    if imported_by_count > 0 or imports_runtime_critical:
        return "medium"
    return "low"


@dataclass(frozen=True)
class ModuleRow:
    module: str
    path: str
    domain: str
    risk: str
    imported_by_count: int
    imports_root_count: int
    imports_runtime_critical: bool
    proposed_target: str
    note: str


def build_rows() -> list[ModuleRow]:
    files = _root_python_files()
    module_names = {path.stem for path in files}
    imports_by_module = {path.stem: _imports(path) for path in files}
    reverse: dict[str, set[str]] = defaultdict(set)
    for module, imports in imports_by_module.items():
        for imported in imports:
            if imported in module_names:
                reverse[imported].add(module)

    rows: list[ModuleRow] = []
    for path in files:
        name = path.stem
        domain = _domain(name)
        root_imports = imports_by_module[name] & module_names
        imports_runtime_critical = bool(root_imports & RUNTIME_CRITICAL)
        imported_by_count = len(reverse.get(name, set()))
        risk = _risk(name, domain, imported_by_count, imports_runtime_critical)
        proposed_target = {
            "runtime": "polymeteo/runtime/",
            "cards": "polymeteo/cards/",
            "sources": "polymeteo/sources/",
            "markets": "polymeteo/markets/",
            "city_london": "polymeteo/cities/london/",
            "city_paris": "polymeteo/cities/paris/",
            "city_turkey": "polymeteo/cities/turkey/",
            "city_llbg": "polymeteo/cities/llbg/",
            "city_moscow": "polymeteo/cities/moscow/",
            "backtest_research": "polymeteo/research/",
            "evidence_readiness": "polymeteo/evidence/",
            "operator_product": "polymeteo/operator/",
            "models": "polymeteo/models/",
            "monitoring": "polymeteo/monitoring/",
        }.get(domain, "polymeteo/legacy/")
        note = "candidate for early migration" if risk == "low" else "requires compatibility shim/tests"
        rows.append(
            ModuleRow(
                module=name,
                path=path.name,
                domain=domain,
                risk=risk,
                imported_by_count=imported_by_count,
                imports_root_count=len(root_imports),
                imports_runtime_critical=imports_runtime_critical,
                proposed_target=proposed_target,
                note=note,
            )
        )
    return rows


def write_outputs(rows: list[ModuleRow]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ModuleRow.__annotations__.keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)

    domain_counts = Counter(row.domain for row in rows)
    risk_counts = Counter(row.risk for row in rows)
    low_risk = [row for row in rows if row.risk == "low"]
    medium_risk = [row for row in rows if row.risk == "medium"]
    high_risk = [row for row in rows if row.risk == "high"]

    lines = [
        "# Root Module Domain Audit",
        "",
        f"- Generated UTC: `{datetime.now(timezone.utc).isoformat()}`",
        f"- Root Python modules: `{len(rows)}`",
        f"- Low-risk migration candidates: `{len(low_risk)}`",
        f"- Medium-risk modules: `{len(medium_risk)}`",
        f"- High-risk/runtime-coupled modules: `{len(high_risk)}`",
        "",
        "## Verdict",
        "",
        "- Do not mass-move root Python modules.",
        "- Start with low-risk report/research/operator modules that are not imported by runtime.",
        "- Keep root compatibility shims for any moved module until imports are migrated.",
        "",
        "## Domain Counts",
        "",
    ]
    for domain, count in sorted(domain_counts.items()):
        lines.append(f"- `{domain}`: `{count}`")

    lines.extend(["", "## Risk Counts", ""])
    for risk in ["low", "medium", "high"]:
        lines.append(f"- `{risk}`: `{risk_counts.get(risk, 0)}`")

    lines.extend(["", "## First Migration Batch Candidates", ""])
    preferred_domains = {"backtest_research", "operator_product", "monitoring", "models", "evidence_readiness"}
    first_batch = [row for row in low_risk if row.domain in preferred_domains][:20]
    if not first_batch:
        first_batch = low_risk[:20]
    for row in first_batch:
        lines.append(f"- `{row.module}` → `{row.proposed_target}` ({row.domain})")

    lines.extend(["", "## High-Risk Modules To Leave In Root For Now", ""])
    for row in high_risk[:80]:
        lines.append(
            f"- `{row.module}` ({row.domain}) imported_by={row.imported_by_count}, root_imports={row.imports_root_count}"
        )

    lines.extend([
        "",
        "## Migration Rules",
        "",
        "- One domain per PR/commit.",
        "- Add package target and compatibility shim.",
        "- Update direct imports only when tests cover the module.",
        "- Run `py_compile`, targeted tests, structure guard, and bot healthcheck.",
        "- Never move `polymeteo_unified.py` or truth/alert modules in the first phase.",
    ])

    MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    rows = build_rows()
    write_outputs(rows)
    print(f"modules={len(rows)}")
    print(f"report={MD_PATH}")
    print(f"csv={CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
