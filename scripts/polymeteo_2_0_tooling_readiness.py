#!/usr/bin/env python3
"""Build a Polymeteo 2.0 tooling readiness report.

This report checks local tools around the weather-model stack. It does not
install packages, download weather files, or touch live trading decisions.
"""

from __future__ import annotations

import argparse
import csv
import importlib
import importlib.metadata
import importlib.util
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_tooling_readiness.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_tooling_readiness.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_tooling_readiness.md"

CONDA_FALLBACK_PATHS = (
    Path("/root/miniforge3/bin/conda"),
    Path("/opt/conda/bin/conda"),
    Path("/usr/local/miniconda3/bin/conda"),
    Path("/Users/mac/miniforge3/bin/conda"),
)
MAMBA_FALLBACK_PATHS = (
    Path("/root/miniforge3/bin/mamba"),
    Path("/opt/conda/bin/mamba"),
    Path("/usr/local/miniconda3/bin/mamba"),
    Path("/Users/mac/miniforge3/bin/mamba"),
)
PROJECT_HERBIE_RUNTIME_PYTHON = BASE_DIR / ".venv-herbie" / "bin" / "python"
PROJECT_RUNTIME_PYTHON = BASE_DIR / ".venv" / "bin" / "python"
PROJECT_HERBIE_VENV_PYTHON = Path("/Users/mac/.venvs/polymeteo2/bin/python")
CONDA_HERBIE_RUNNER = BASE_DIR / "scripts" / "run_polymeteo2_conda_herbie.sh"


def env_path(name: str) -> Path | None:
    value = __import__("os").environ.get(name)
    return Path(value) if value else None


def first_existing_path(candidates: Sequence[Path | None]) -> Path | None:
    for path in candidates:
        if path is None:
            continue
        try:
            if path.exists():
                return path
        except PermissionError:
            # An inaccessible optional fallback is not an available tool.
            # Do not require root permissions merely to import this audit.
            continue
    return None


CONDA_PATH = first_existing_path((env_path("POLYMETEO_HERBIE_CONDA"), env_path("CONDA_EXE"), *CONDA_FALLBACK_PATHS)) or CONDA_FALLBACK_PATHS[-1]
MAMBA_PATH = first_existing_path((env_path("POLYMETEO_HERBIE_MAMBA"), *MAMBA_FALLBACK_PATHS)) or MAMBA_FALLBACK_PATHS[-1]
CONDA_HERBIE_ENV = Path(__import__("os").environ.get("POLYMETEO_HERBIE_ENV_PATH", str(CONDA_PATH.parent.parent / "envs" / __import__("os").environ.get("POLYMETEO_HERBIE_ENV_NAME", "herbie"))))
CONDA_HERBIE_BIN = CONDA_HERBIE_ENV / "bin"


@dataclass(frozen=True)
class ToolSpec:
    tool_id: str
    label: str
    category: str
    importance: str
    command: str
    version_args: Tuple[str, ...]
    purpose: str
    install_hint: str
    fallback_paths: Tuple[Path, ...] = ()


@dataclass(frozen=True)
class ModuleSpec:
    module: str
    category: str
    importance: str
    purpose: str
    install_hint: str
    distribution: Optional[str] = None


TOOL_SPECS: Tuple[ToolSpec, ...] = (
    ToolSpec(
        tool_id="conda",
        label="conda",
        category="environment",
        importance="recommended",
        command="conda",
        version_args=("--version",),
        purpose="Fallback environment manager for scientific GRIB/Herbie stacks.",
        install_hint="Install Miniforge only when the lightweight runtime is missing or broken.",
        fallback_paths=(CONDA_PATH,),
    ),
    ToolSpec(
        tool_id="mamba",
        label="mamba",
        category="environment",
        importance="recommended",
        command="mamba",
        version_args=("--version",),
        purpose="Fast conda environment solving and package installs.",
        install_hint="Install inside Miniforge base or use micromamba.",
        fallback_paths=(MAMBA_PATH,),
    ),
    ToolSpec(
        tool_id="micromamba",
        label="micromamba",
        category="environment",
        importance="optional",
        command="micromamba",
        version_args=("--version",),
        purpose="Lightweight fallback for isolated conda-style environments.",
        install_hint="Install only if conda/mamba becomes heavy or unstable.",
    ),
    ToolSpec(
        tool_id="uv",
        label="uv",
        category="environment",
        importance="recommended",
        command="uv",
        version_args=("--version",),
        purpose="Fast Python venv/package workflow for non-GRIB project tools.",
        install_hint="brew install uv or pipx install uv.",
        fallback_paths=(CONDA_HERBIE_BIN / "uv",),
    ),
    ToolSpec(
        tool_id="codes_info",
        label="ecCodes CLI",
        category="grib",
        importance="recommended",
        command="codes_info",
        version_args=("-v",),
        purpose="Native ecCodes diagnostics for GRIB decoding.",
        install_hint="conda install -c conda-forge eccodes.",
        fallback_paths=(CONDA_HERBIE_BIN / "codes_info",),
    ),
    ToolSpec(
        tool_id="grib_ls",
        label="grib_ls",
        category="grib",
        importance="recommended",
        command="grib_ls",
        version_args=("-V",),
        purpose="Inspect GRIB files without loading Python/xarray.",
        install_hint="conda install -c conda-forge eccodes.",
        fallback_paths=(CONDA_HERBIE_BIN / "grib_ls",),
    ),
    ToolSpec(
        tool_id="wgrib2",
        label="wgrib2",
        category="grib",
        importance="recommended",
        command="wgrib2",
        version_args=("-version",),
        purpose="Fast GRIB2 inventory/subset diagnostics.",
        install_hint="conda install -c conda-forge wgrib2.",
        fallback_paths=(CONDA_HERBIE_BIN / "wgrib2",),
    ),
    ToolSpec(
        tool_id="cdo",
        label="CDO",
        category="climate_data",
        importance="optional",
        command="cdo",
        version_args=("--version",),
        purpose="Batch climate/NetCDF/GRIB transformations if history grows.",
        install_hint="conda install -c conda-forge cdo.",
    ),
    ToolSpec(
        tool_id="ncks",
        label="NCO",
        category="climate_data",
        importance="optional",
        command="ncks",
        version_args=("--version",),
        purpose="NetCDF inspection and transformations.",
        install_hint="conda install -c conda-forge nco.",
    ),
    ToolSpec(
        tool_id="duckdb_cli",
        label="DuckDB CLI",
        category="data_engine",
        importance="recommended",
        command="duckdb",
        version_args=("--version",),
        purpose="Fast ad-hoc analytics over CSV/JSONL/Parquet history.",
        install_hint="brew install duckdb or conda install -c conda-forge duckdb.",
        fallback_paths=(CONDA_HERBIE_BIN / "duckdb",),
    ),
    ToolSpec(
        tool_id="docker",
        label="Docker",
        category="deployment",
        importance="optional",
        command="docker",
        version_args=("--version",),
        purpose="Later reproducible workers for bot, research, and nightly jobs.",
        install_hint="Install Docker Desktop only when deployment hardening starts.",
    ),
    ToolSpec(
        tool_id="git",
        label="git",
        category="developer",
        importance="critical",
        command="git",
        version_args=("--version",),
        purpose="Version control for code and reports.",
        install_hint="Xcode Command Line Tools or Homebrew git.",
    ),
)


MODULE_SPECS: Tuple[ModuleSpec, ...] = (
    ModuleSpec("pytest", "testing", "critical", "Run project tests normally.", "pip/uv/conda install pytest"),
    ModuleSpec("ruff", "testing", "recommended", "Fast linting and import hygiene.", "pip/uv/conda install ruff"),
    ModuleSpec("mypy", "testing", "optional", "Gradual type checking for stable modules.", "pip/uv/conda install mypy"),
    ModuleSpec("duckdb", "data_engine", "recommended", "In-process SQL over logs and reports.", "pip/conda install duckdb"),
    ModuleSpec("pyarrow", "data_engine", "recommended", "Parquet storage for growing feature logs.", "pip/conda install pyarrow"),
    ModuleSpec("polars", "data_engine", "optional", "Fast dataframe analytics for large logs.", "pip/conda install polars"),
    ModuleSpec("dvc", "data_versioning", "optional", "Dataset versioning if archives become large.", "pip/conda install dvc"),
)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def resolve_command(spec: ToolSpec) -> Optional[str]:
    found = shutil.which(spec.command)
    if found:
        return found
    for path in spec.fallback_paths:
        if path.exists():
            return str(path)
    return None


def run_version(executable: str, args: Sequence[str]) -> Tuple[bool, str]:
    try:
        completed = subprocess.run(
            [executable, *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
            env={
                **__import__("os").environ,
                "HERBIE_CONFIG_PATH": __import__("os").environ.get(
                    "HERBIE_CONFIG_PATH", "/private/tmp/polymeteo2_herbie_config.toml"
                ),
                "MPLCONFIGDIR": __import__("os").environ.get("MPLCONFIGDIR", "/private/tmp/polymeteo2_mpl"),
            },
        )
    except Exception as exc:  # noqa: BLE001 - readiness should report blockers.
        message = str(exc).splitlines()[0] if str(exc) else repr(exc)
        return False, f"{type(exc).__name__}: {message}"

    output = "\n".join(part.strip() for part in (completed.stdout, completed.stderr) if part.strip())
    first_line = output.splitlines()[0] if output.splitlines() else ""
    if completed.returncode == 0:
        return True, first_line
    if first_line and any(str(arg).lower() in {"--version", "-version", "-v", "-v"} for arg in args):
        return True, first_line
    return False, first_line or f"exit_code={completed.returncode}"


def tool_row(spec: ToolSpec) -> Dict[str, Any]:
    executable = resolve_command(spec)
    available = executable is not None
    version_ok = False
    version = ""
    if executable:
        version_ok, version = run_version(executable, spec.version_args)
    return {
        "kind": "tool",
        "id": spec.tool_id,
        "label": spec.label,
        "category": spec.category,
        "importance": spec.importance,
        "available": available,
        "ready": available and (version_ok or not spec.version_args),
        "path": executable or "",
        "version": version,
        "purpose": spec.purpose,
        "install_hint": spec.install_hint,
    }


def module_import_check_with_python(spec: ModuleSpec, python_path: Path) -> Tuple[bool, str]:
    distribution = spec.distribution or spec.module
    code = (
        "import importlib, importlib.metadata; "
        f"module=importlib.import_module({spec.module!r}); "
        "version=''; "
        "\ntry:\n"
        f"    version=importlib.metadata.version({distribution!r})\n"
        "except importlib.metadata.PackageNotFoundError:\n"
        "    version=str(getattr(module, '__version__', ''))\n"
        "print(version)"
    )
    return run_version(str(python_path), ("-c", code))


def module_row(spec: ModuleSpec) -> Dict[str, Any]:
    available = importlib.util.find_spec(spec.module) is not None
    import_ok = False
    version = ""
    error = ""
    path = ""
    if available:
        try:
            module = importlib.import_module(spec.module)
            import_ok = True
            distribution = spec.distribution or spec.module
            try:
                version = importlib.metadata.version(distribution)
            except importlib.metadata.PackageNotFoundError:
                version = str(getattr(module, "__version__", ""))
        except Exception as exc:  # noqa: BLE001
            message = str(exc).splitlines()[0] if str(exc) else repr(exc)
            error = f"{type(exc).__name__}: {message}"
    if not import_ok and PROJECT_RUNTIME_PYTHON.exists():
        fallback_ok, fallback_version = module_import_check_with_python(spec, PROJECT_RUNTIME_PYTHON)
        if fallback_ok:
            available = True
            import_ok = True
            version = fallback_version
            error = ""
            path = str(PROJECT_RUNTIME_PYTHON)
    return {
        "kind": "python_module",
        "id": spec.module,
        "label": spec.module,
        "category": spec.category,
        "importance": spec.importance,
        "available": available,
        "ready": import_ok,
        "path": path,
        "version": version or error,
        "purpose": spec.purpose,
        "install_hint": spec.install_hint,
    }


def check_path(path: Path, *, label: str, category: str, importance: str, purpose: str, install_hint: str) -> Dict[str, Any]:
    return {
        "kind": "path",
        "id": label.lower().replace(" ", "_"),
        "label": label,
        "category": category,
        "importance": importance,
        "available": path.exists(),
        "ready": path.exists(),
        "path": str(path),
        "version": "",
        "purpose": purpose,
        "install_hint": install_hint,
    }


def resolve_herbie_runtime_python() -> Path | None:
    candidate = first_existing_path(
        (
            env_path("POLYMETEO_HERBIE_PYTHON"),
            PROJECT_HERBIE_RUNTIME_PYTHON,
            PROJECT_HERBIE_VENV_PYTHON,
        )
    )
    if candidate and candidate.exists():
        return candidate
    return None


def herbie_runtime_import_check() -> Dict[str, Any]:
    runtime_python = resolve_herbie_runtime_python()
    code = (
        "import herbie, xarray, cfgrib, eccodes, metpy; "
        "print('herbie=' + getattr(herbie, '__version__', 'unknown'))"
    )

    if runtime_python is not None:
        ok, version = run_version(str(runtime_python), ("-c", code))
        return {
            "kind": "runtime_check",
            "id": "herbie_runtime_imports",
            "label": "herbie runtime imports",
            "category": "runtime",
            "importance": "critical",
            "available": True,
            "ready": ok,
            "path": str(runtime_python),
            "version": version,
            "purpose": "Verify Herbie/xarray/cfgrib/eccodes/MetPy import in the active project runtime.",
            "install_hint": "Create .venv-herbie or set POLYMETEO_HERBIE_PYTHON to a working Herbie runtime.",
        }

    if not CONDA_PATH.exists():
        return {
            "kind": "runtime_check",
            "id": "herbie_runtime_imports",
            "label": "herbie runtime imports",
            "category": "runtime",
            "importance": "critical",
            "available": False,
            "ready": False,
            "path": str(PROJECT_HERBIE_RUNTIME_PYTHON),
            "version": "no project runtime or conda fallback found",
            "purpose": "Verify Herbie/xarray/cfgrib/eccodes/MetPy import in the active project runtime.",
            "install_hint": "Create .venv-herbie or install Miniforge and create the herbie environment.",
        }

    ok, version = run_version(str(CONDA_PATH), ("run", "-n", "herbie", "python", "-c", code))
    return {
        "kind": "runtime_check",
        "id": "herbie_runtime_imports",
        "label": "herbie runtime imports",
        "category": "runtime",
        "importance": "critical",
        "available": CONDA_HERBIE_ENV.exists(),
        "ready": ok,
        "path": str(CONDA_HERBIE_ENV),
        "version": version,
        "purpose": "Verify Herbie/xarray/cfgrib/eccodes/MetPy import in the active project runtime.",
        "install_hint": "Create .venv-herbie or use Miniforge/mamba for the herbie env.",
    }


def build_rows() -> List[Dict[str, Any]]:
    rows = [tool_row(spec) for spec in TOOL_SPECS]
    rows.extend(module_row(spec) for spec in MODULE_SPECS)
    rows.extend(
        [
            check_path(
                PROJECT_HERBIE_RUNTIME_PYTHON,
                label="project herbie runtime python",
                category="runtime",
                importance="recommended",
                purpose="Preferred lightweight runtime for VPS Herbie shadow jobs.",
                install_hint="Create .venv-herbie inside the repo when VPS resources are tight.",
            ),
            check_path(
                CONDA_HERBIE_RUNNER,
                label="conda Herbie runner",
                category="runtime",
                importance="critical",
                purpose="Stable project entrypoint for conda Herbie scripts.",
                install_hint="Create scripts/run_polymeteo2_conda_herbie.sh.",
            ),
            check_path(
                PROJECT_HERBIE_VENV_PYTHON,
                label="legacy polymeteo2 venv",
                category="runtime",
                importance="recommended",
                purpose="Fallback ASCII-path Python runtime used by earlier Herbie jobs.",
                install_hint="Create /Users/mac/.venvs/polymeteo2 if fallback is needed.",
            ),
            herbie_runtime_import_check(),
        ]
    )
    return rows


def summarize(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    items = list(rows)
    critical_missing = [
        row for row in items if row.get("importance") == "critical" and not row.get("ready")
    ]
    recommended_missing = [
        row for row in items if row.get("importance") == "recommended" and not row.get("ready")
    ]
    optional_missing = [
        row for row in items if row.get("importance") == "optional" and not row.get("ready")
    ]
    by_category: Dict[str, Dict[str, int]] = {}
    for row in items:
        category = str(row.get("category") or "unknown")
        bucket = by_category.setdefault(category, {"total": 0, "ready": 0, "missing": 0})
        bucket["total"] += 1
        if row.get("ready"):
            bucket["ready"] += 1
        else:
            bucket["missing"] += 1

    if critical_missing:
        verdict = "blocked"
    elif recommended_missing:
        verdict = "usable_with_gaps"
    else:
        verdict = "ready"

    return {
        "verdict": verdict,
        "total": len(items),
        "ready": sum(1 for row in items if row.get("ready")),
        "critical_missing": [row.get("label") for row in critical_missing],
        "recommended_missing": [row.get("label") for row in recommended_missing],
        "optional_missing": [row.get("label") for row in optional_missing],
        "by_category": by_category,
    }


def build_report() -> Dict[str, Any]:
    rows = build_rows()
    return {
        "schema_version": 1,
        "generated_at_utc": now_iso(),
        "mode": "shadow_only",
        "python_executable": sys.executable,
        "python_version": sys.version.split()[0],
        "summary": summarize(rows),
        "rows": rows,
    }


def write_json(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "kind",
        "id",
        "label",
        "category",
        "importance",
        "available",
        "ready",
        "path",
        "version",
        "purpose",
        "install_hint",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _yes_no(value: Any) -> str:
    return "yes" if bool(value) else "no"


def write_markdown(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    summary = payload.get("summary") or {}
    rows = list(payload.get("rows") or [])
    critical = summary.get("critical_missing") or []
    recommended = summary.get("recommended_missing") or []
    optional = summary.get("optional_missing") or []

    lines = [
        "# Polymeteo 2.0 Tooling Readiness",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This report does not install packages, download weather files, or affect BUY/WAIT/NO.",
        "",
        f"Runtime: `{payload.get('python_executable')}` (Python {payload.get('python_version')})",
        "",
        "## Bottom Line",
        "",
        f"- Verdict: **{summary.get('verdict')}**",
        f"- Ready tools/modules: **{summary.get('ready')} / {summary.get('total')}**",
    ]
    if critical:
        lines.append(f"- Critical blockers: `{', '.join(str(item) for item in critical)}`")
    else:
        lines.append("- Critical blockers: **none**")
    if recommended:
        lines.append(f"- Recommended gaps: `{', '.join(str(item) for item in recommended)}`")
    else:
        lines.append("- Recommended gaps: **none**")
    if optional:
        lines.append(f"- Optional gaps: `{', '.join(str(item) for item in optional)}`")

    lines.extend(
        [
            "",
            "## Tooling Matrix",
            "",
            "| Category | Item | Importance | Ready | Version / Error | Path | Purpose |",
            "|---|---|---|---:|---|---|---|",
        ]
    )
    for row in sorted(rows, key=lambda item: (str(item.get("category")), str(item.get("importance")), str(item.get("label")))):
        lines.append(
            "| {category} | `{label}` | {importance} | {ready} | {version} | `{path}` | {purpose} |".format(
                category=row.get("category"),
                label=row.get("label"),
                importance=row.get("importance"),
                ready=_yes_no(row.get("ready")),
                version=row.get("version") or "—",
                path=row.get("path") or "—",
                purpose=row.get("purpose"),
            )
        )

    missing_rows = [row for row in rows if not row.get("ready")]
    lines.extend(["", "## Missing / Next Installs", ""])
    if not missing_rows:
        lines.append("- Nothing missing.")
    else:
        for row in missing_rows:
            lines.append(
                "- `{label}` ({importance}): {hint}".format(
                    label=row.get("label"),
                    importance=row.get("importance"),
                    hint=row.get("install_hint") or "manual review",
                )
            )

    lines.extend(
        [
            "",
            "## Recommended Order",
            "",
            "1. Fix critical blockers first; without them Herbie/GRIB or tests are unreliable.",
            "2. Add DuckDB/pyarrow before the feature log becomes large.",
            "3. Add GRIB CLI tools (`grib_ls`, `wgrib2`) before debugging more model archives.",
            "4. Keep Docker/DVC/CDO/NCO optional until data volume or deployment requires them.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def run_tooling_readiness(
    *,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    markdown_path: Path = DEFAULT_MD_PATH,
) -> Dict[str, Any]:
    payload = build_report()
    rows = list(payload.get("rows") or [])
    write_json(payload, json_path)
    write_csv(rows, csv_path)
    write_markdown(payload, markdown_path)
    return {
        "status": "ok",
        "verdict": (payload.get("summary") or {}).get("verdict"),
        "ready": (payload.get("summary") or {}).get("ready"),
        "total": (payload.get("summary") or {}).get("total"),
        "json_path": str(json_path),
        "csv_path": str(csv_path),
        "markdown_path": str(markdown_path),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    run_tooling_readiness(json_path=args.json, csv_path=args.csv, markdown_path=args.markdown)
    print(args.markdown)
    print(args.csv)
    print(args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
