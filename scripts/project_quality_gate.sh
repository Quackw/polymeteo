#!/bin/zsh
# ARCH_TAG: quality
# ARCH_ROLE: reviewer-facing quality gate for local/staging/server checks.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="${POLYMETEO_PYTHON_BIN:-python3}"
PYCACHE_DIR="${PYTHONPYCACHEPREFIX:-/tmp/polymeteo_pycache}"
MODE="${1:-quick}"

cd "$ROOT_DIR"
export PYTHONPYCACHEPREFIX="$PYCACHE_DIR"

echo "[quality-gate] root: $ROOT_DIR"
echo "[quality-gate] python: $PYTHON_BIN"
echo "[quality-gate] mode: $MODE"

if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo "[quality-gate] ERROR: .env is tracked by git."
  exit 1
fi

tracked_cache="$(
  git ls-files | grep -E '(^|/)(__pycache__|[^/]+\.(pyc|pyo))$' || true
)"
if [[ -n "$tracked_cache" ]]; then
  echo "[quality-gate] ERROR: generated Python cache files are tracked:"
  echo "$tracked_cache"
  exit 1
fi

git diff --check

"$PYTHON_BIN" - <<'PY'
import py_compile
import subprocess
import sys

files = subprocess.run(
    ["git", "ls-files", "*.py"],
    check=True,
    text=True,
    capture_output=True,
).stdout.splitlines()

failed = []
for path in files:
    try:
        py_compile.compile(path, doraise=True)
    except py_compile.PyCompileError as exc:
        failed.append((path, str(exc)))

if failed:
    for path, error in failed:
        print(f"[quality-gate] compile failed: {path}\n{error}", file=sys.stderr)
    raise SystemExit(1)

print(f"[quality-gate] compiled_python_files={len(files)}")
PY

"$PYTHON_BIN" scripts/project_structure_guard.py
"$PYTHON_BIN" scripts/local_project_structure_audit.py --fail-on-action-needed
"$PYTHON_BIN" scripts/root_module_usage_audit.py --no-write --fail-on-missing-status
"$PYTHON_BIN" scripts/root_module_relocation_plan.py --no-write --fail-on-broken-wrapper-targets
"$PYTHON_BIN" scripts/root_module_dependency_migration_plan.py --no-write
"$PYTHON_BIN" scripts/root_module_wrapper_lifecycle_plan.py --no-write --fail-on-missing-guard
"$PYTHON_BIN" scripts/repo_hygiene_audit.py --fail-on-issues
"$PYTHON_BIN" scripts/docs_inventory.py --no-write --fail-on-governance-gap
"$PYTHON_BIN" scripts/tests_inventory.py --no-write --fail-on-governance-gap
"$PYTHON_BIN" scripts/script_catalog_inventory.py --no-write --fail-on-uncataloged --fail-on-stale-catalog --fail-on-pattern-direct-review
"$PYTHON_BIN" scripts/script_bloat_review_plan.py --no-write
"$PYTHON_BIN" scripts/script_split_review.py scripts/weather_brain_source_reliability_drilldown_board.py --no-write
"$PYTHON_BIN" scripts/package_cleanup_review_plan.py --no-write --fail-on-review-rows
"$PYTHON_BIN" scripts/reports_analysis_inventory.py --no-write --fail-on-governance-gap
"$PYTHON_BIN" scripts/reports_analysis_archive_plan.py --no-write --fail-on-move-ready
"$PYTHON_BIN" scripts/repo_hygiene_status_board.py --no-write --fail-on-blocker

bash scripts/polymeteo_deploy_smoke.sh

if [[ "$MODE" == "--full" || "$MODE" == "full" ]]; then
  "$PYTHON_BIN" -m pytest -p no:cacheprovider
fi

echo "[quality-gate] OK"
