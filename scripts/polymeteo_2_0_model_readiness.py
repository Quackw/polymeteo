#!/usr/bin/env python3
from __future__ import annotations

"""Build a Polymeteo 2.0 model expansion readiness report.

This is a shadow-only planning/probe report. It does not download gridded
weather data, install packages, or affect live trading decisions.
"""

import argparse
import csv
import importlib
import importlib.metadata
import importlib.util
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.ensemble_registry import (  # noqa: E402
    CANDIDATE_MODELS,
    expected_active_models,
    model_display_name,
    observed_model_values,
)
from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_model_readiness.csv"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_model_readiness.json"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_model_readiness.md"

DEPENDENCY_MODULES = (
    ("numpy", "numeric arrays", "required"),
    ("pandas", "tabular model/probability data", "required"),
    ("xarray", "gridded NWP data handling", "required"),
    ("cfgrib", "GRIB reader for xarray", "required"),
    ("eccodes", "GRIB decoding backend", "required"),
    ("herbie", "NWP file discovery/download", "required_for_herbie"),
    ("urllib3", "HTTP compatibility for Herbie/requests on macOS", "required_for_herbie"),
    ("properscoring", "probability scoring", "required_for_scoring"),
    ("metpy", "meteorological calculations", "optional_physics"),
    ("wetterdienst", "station/historical data access", "optional_facts"),
)

MODULE_DISTRIBUTIONS = {
    "herbie": "herbie-data",
}


@dataclass(frozen=True)
class CandidateModelPlan:
    model_id: str
    priority: int
    pilot_cities: str
    dependency_group: str
    purpose: str
    expected_gain: str
    risk: str


CANDIDATE_MODEL_PLANS = (
    CandidateModelPlan(
        model_id="gefs",
        priority=1,
        pilot_cities="all cities, first London/Amsterdam/Shanghai",
        dependency_group="herbie_xarray_grib",
        purpose="ensemble spread for bucket probabilities",
        expected_gain="turn one-point forecasts into distribution tails",
        risk="coarse resolution; must be scored before trust",
    ),
    CandidateModelPlan(
        model_id="ecmwf_aifs_single",
        priority=2,
        pilot_cities="London, Amsterdam, Tel Aviv, Istanbul",
        dependency_group="existing_aifs_shadow_or_herbie",
        purpose="independent AI forecast challenger",
        expected_gain="catch regime shifts and ECMWF peak gaps",
        risk="availability/cache path must be verified",
    ),
    CandidateModelPlan(
        model_id="ecmwf_aifs_ens",
        priority=3,
        pilot_cities="same as AIFS single after single is stable",
        dependency_group="existing_aifs_shadow_or_herbie",
        purpose="AI ensemble spread",
        expected_gain="better uncertainty around nearby buckets",
        risk="heavier data and weaker local history",
    ),
    CandidateModelPlan(
        model_id="meteoblue_multimodel",
        priority=4,
        pilot_cities="all configured cities",
        dependency_group="api_key_existing_or_manual",
        purpose="commercial multimodel cross-check",
        expected_gain="fast independent consensus where API is available",
        risk="quota/API reliability; should remain shadow until scored",
    ),
    CandidateModelPlan(
        model_id="hrrr",
        priority=8,
        pilot_cities="not useful for current non-US city set",
        dependency_group="herbie_xarray_grib",
        purpose="high-resolution US nowcast model",
        expected_gain="none for current cities",
        risk="wrong geography for our current markets",
    ),
    CandidateModelPlan(
        model_id="rap",
        priority=9,
        pilot_cities="not useful for current non-US city set",
        dependency_group="herbie_xarray_grib",
        purpose="US rapid-update model",
        expected_gain="none for current cities",
        risk="wrong geography for our current markets",
    ),
)


def module_status(module_name: str) -> Dict[str, Any]:
    """Return both discovery and runtime import status for a dependency.

    `find_spec` alone is not enough for GRIB tooling: cfgrib/eccodes/pygrib can
    be installed but still fail at import time if native libraries or paths are
    wrong.
    """
    available = importlib.util.find_spec(module_name) is not None
    status: Dict[str, Any] = {
        "available": available,
        "import_ok": False,
        "version": "",
        "error": "",
    }
    if not available:
        return status

    try:
        module = importlib.import_module(module_name)
        status["import_ok"] = True
        distribution = MODULE_DISTRIBUTIONS.get(module_name, module_name)
        try:
            status["version"] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            status["version"] = str(getattr(module, "__version__", ""))
    except Exception as exc:  # noqa: BLE001 - report import blockers verbatim.
        message = str(exc).splitlines()[0] if str(exc) else repr(exc)
        status["error"] = f"{type(exc).__name__}: {message}"
    return status


def dependency_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for module_name, purpose, role in DEPENDENCY_MODULES:
        status = module_status(module_name)
        rows.append(
            {
                "module": module_name,
                "available": status["available"],
                "import_ok": status["import_ok"],
                "version": status["version"],
                "error": status["error"],
                "purpose": purpose,
                "role": role,
            }
        )
    return rows


def _latest_snapshot_path(snapshot_dir: Path) -> Optional[Path]:
    paths = sorted(snapshot_dir.glob("*.jsonl"))
    return paths[-1] if paths else None


def _load_snapshots(path: Path) -> Iterable[Mapping[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                yield payload


def latest_city_model_rows(snapshots: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    latest: Dict[str, Mapping[str, Any]] = {}
    latest_ts: Dict[str, str] = {}
    for snapshot in snapshots:
        icao = str(snapshot.get("icao") or "").upper()
        ts = str(snapshot.get("timestamp_utc") or "")
        if not icao:
            continue
        if ts >= latest_ts.get(icao, ""):
            latest[icao] = snapshot
            latest_ts[icao] = ts

    rows: List[Dict[str, Any]] = []
    for icao, snapshot in sorted(latest.items()):
        values = observed_model_values(snapshot)
        expected = expected_active_models(icao)
        rows.append(
            {
                "icao": icao,
                "city": snapshot.get("city") or icao,
                "timestamp_utc": snapshot.get("timestamp_utc"),
                "active_models": ",".join(expected),
                "observed_models": ",".join(sorted(values)),
                "observed_count": len(values),
                "active_count": len([model for model in values if model in expected]),
                "model_values": values,
            }
        )
    return rows


def dependency_group_ready(group: str, deps: Mapping[str, bool]) -> bool:
    if group == "herbie_xarray_grib":
        return all(
            deps.get(module)
            for module in ("herbie", "urllib3", "xarray", "cfgrib", "eccodes", "numpy", "pandas")
        )
    if group == "existing_aifs_shadow_or_herbie":
        return True
    if group == "api_key_existing_or_manual":
        return True
    return False


def candidate_rows(dependencies: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    deps = {
        str(row.get("module")): bool(row.get("import_ok", row.get("available")))
        for row in dependencies
    }
    rows: List[Dict[str, Any]] = []
    plan_by_model = {plan.model_id: plan for plan in CANDIDATE_MODEL_PLANS}
    for model_id in CANDIDATE_MODELS:
        plan = plan_by_model.get(
            model_id,
            CandidateModelPlan(
                model_id=model_id,
                priority=99,
                pilot_cities="manual review",
                dependency_group="unknown",
                purpose="candidate model",
                expected_gain="unknown until probed",
                risk="not yet specified",
            ),
        )
        ready = dependency_group_ready(plan.dependency_group, deps)
        rows.append(
            {
                "model_id": model_id,
                "display_name": model_display_name(model_id),
                "priority": plan.priority,
                "pilot_cities": plan.pilot_cities,
                "dependency_group": plan.dependency_group,
                "dependency_ready": ready,
                "purpose": plan.purpose,
                "expected_gain": plan.expected_gain,
                "risk": plan.risk,
                "recommendation": "probe_next" if ready and plan.priority <= 4 else "blocked_or_later",
            }
        )
    return sorted(rows, key=lambda row: (int(row["priority"]), str(row["model_id"])))


def build_report(snapshot_path: Path) -> Dict[str, Any]:
    deps = dependency_rows()
    city_models = latest_city_model_rows(_load_snapshots(snapshot_path))
    candidates = candidate_rows(deps)
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": "shadow_only",
        "python_executable": sys.executable,
        "python_version": sys.version.split()[0],
        "snapshot_path": str(snapshot_path),
        "dependencies": deps,
        "city_models": city_models,
        "candidate_models": candidates,
    }


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "model_id",
        "display_name",
        "priority",
        "pilot_cities",
        "dependency_group",
        "dependency_ready",
        "purpose",
        "expected_gain",
        "risk",
        "recommendation",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in payload.get("candidate_models", []):
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _yes_no(value: Any) -> str:
    return "yes" if bool(value) else "no"


def _model_list(csv_value: str) -> str:
    models = [model for model in str(csv_value or "").split(",") if model]
    return ", ".join(model_display_name(model) for model in models) if models else "—"


def write_markdown(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    deps = list(payload.get("dependencies") or [])
    candidates = list(payload.get("candidate_models") or [])
    city_models = list(payload.get("city_models") or [])
    missing_required = [
        row["module"]
        for row in deps
        if row.get("role") in {"required", "required_for_herbie", "required_for_scoring"}
        and not row.get("import_ok", row.get("available"))
    ]
    ready_candidates = [row for row in candidates if row.get("recommendation") == "probe_next"]

    lines = [
        "# Polymeteo 2.0 Model Readiness",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This report does not install packages, download model files, or affect BUY/WAIT/NO.",
        "",
        f"Runtime: `{payload.get('python_executable')}` (Python {payload.get('python_version')})",
        "",
        f"Snapshot: `{payload.get('snapshot_path')}`",
        "",
        "## Bottom Line",
        "",
    ]
    if missing_required:
        lines.append(
            "- Model expansion is **blocked in the current Python environment** until dependencies are installed or a project venv is selected."
        )
        lines.append(f"- Missing required modules: `{', '.join(missing_required)}`")
    else:
        lines.append("- Model expansion dependencies look available for a first shadow probe.")
    lines.append(f"- Probe-ready candidate models right now: **{len(ready_candidates)}**")
    lines.extend(
        [
            "- Current active coverage remains usable: GFS/ECMWF/ICON plus regional JMA for Tokyo and CMA for Shanghai.",
            "",
            "## Dependencies",
            "",
            "| Module | Found | Import OK | Version / Error | Role | Purpose |",
            "|---|---:|---:|---|---|---|",
        ]
    )
    for row in deps:
        version_or_error = row.get("version") or row.get("error") or "—"
        lines.append(
            "| `{module}` | {available} | {import_ok} | {version_or_error} | {role} | {purpose} |".format(
                module=row.get("module"),
                available=_yes_no(row.get("available")),
                import_ok=_yes_no(row.get("import_ok")),
                version_or_error=version_or_error,
                role=row.get("role"),
                purpose=row.get("purpose"),
            )
        )

    lines.extend(
        [
            "",
            "## Candidate Model Plan",
            "",
            "| Priority | Model | Ready | Pilot cities | Purpose | Risk |",
            "|---:|---|---:|---|---|---|",
        ]
    )
    for row in candidates:
        lines.append(
            "| {priority} | {model} | {ready} | {cities} | {purpose} | {risk} |".format(
                priority=row.get("priority"),
                model=row.get("display_name"),
                ready=_yes_no(row.get("dependency_ready")),
                cities=row.get("pilot_cities"),
                purpose=row.get("purpose"),
                risk=row.get("risk"),
            )
        )

    lines.extend(
        [
            "",
            "## Current City Model Coverage",
            "",
            "| City | ICAO | Observed models | Active count |",
            "|---|---:|---|---:|",
        ]
    )
    for row in city_models:
        lines.append(
            "| {city} | `{icao}` | {models} | {active}/{observed} |".format(
                city=row.get("city"),
                icao=row.get("icao"),
                models=_model_list(str(row.get("observed_models") or "")),
                active=row.get("active_count"),
                observed=row.get("observed_count"),
            )
        )

    lines.extend(
        [
            "",
            "## Next Actions",
            "",
            "1. Keep the scientific runtime in an ASCII-only path; GRIB tooling can fail under Cyrillic/iCloud paths.",
            "2. Run the first no-download Herbie metadata probe for London/Amsterdam/Shanghai.",
            "3. Run one tiny shadow download only after the metadata probe is clean.",
            "4. Write new model rows only to shadow artifacts.",
            "5. Score new model rows before they can influence probability surfaces.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    snapshot_path = args.snapshot or _latest_snapshot_path(args.snapshot_dir)
    if snapshot_path is None:
        raise SystemExit(f"No snapshots found in {args.snapshot_dir}")

    payload = build_report(snapshot_path)
    write_csv(payload, args.csv)
    write_json(payload, args.json)
    write_markdown(payload, args.markdown)
    print(args.markdown)
    print(args.csv)
    print(args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
