#!/usr/bin/env bash
# Portable quality gate for fresh clones and GitHub Actions.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="${POLYMETEO_PYTHON_BIN:-python3}"
MODE="${1:-quick}"
PYCACHE_DIR="${PYTHONPYCACHEPREFIX:-/tmp/polymeteo_developer_pycache}"

cd "$ROOT_DIR"
export PYTHONPYCACHEPREFIX="$PYCACHE_DIR"

echo "[developer-gate] root=$ROOT_DIR"
echo "[developer-gate] python=$PYTHON_BIN"
echo "[developer-gate] mode=$MODE"

if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo "[developer-gate] ERROR: .env is tracked"
  exit 1
fi

if git ls-files | grep -Eq '(^|/)(__pycache__|[^/]+\.(pyc|pyo))$'; then
  echo "[developer-gate] ERROR: generated Python cache is tracked"
  exit 1
fi

git diff --check
git diff --cached --check

"$PYTHON_BIN" - <<'PY'
import py_compile
import subprocess

files = subprocess.run(
    ["git", "ls-files", "*.py"],
    check=True,
    text=True,
    capture_output=True,
).stdout.splitlines()
for path in files:
    py_compile.compile(path, doraise=True)
print(f"[developer-gate] compiled_python_files={len(files)}")
PY

"$PYTHON_BIN" scripts/project_structure_guard.py
"$PYTHON_BIN" scripts/repo_hygiene_audit.py --fail-on-issues
"$PYTHON_BIN" scripts/docs_inventory.py --no-write --fail-on-governance-gap
"$PYTHON_BIN" scripts/tests_inventory.py --no-write --fail-on-governance-gap
"$PYTHON_BIN" scripts/script_catalog_inventory.py \
  --no-write \
  --fail-on-uncataloged \
  --fail-on-stale-catalog \
  --fail-on-pattern-direct-review
"$PYTHON_BIN" scripts/root_module_wrapper_lifecycle_plan.py \
  --no-write \
  --fail-on-missing-guard

if [[ "$MODE" == "full" || "$MODE" == "--full" ]]; then
  "$PYTHON_BIN" -m pytest -p no:cacheprovider
else
  "$PYTHON_BIN" -m pytest -q -p no:cacheprovider \
    tests/test_project_structure_guard.py \
    tests/test_developer_quality_gate.py \
    tests/test_repo_hygiene_audit.py \
    tests/test_docs_inventory.py \
    tests/test_tests_inventory.py \
    tests/test_script_catalog_inventory.py \
    tests/test_root_module_wrapper_lifecycle_plan.py
fi

echo "[developer-gate] OK"
