#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

if [[ -x "$ROOT_DIR/.venv-ltac/bin/python3" ]]; then
  PYTHON_BIN="$ROOT_DIR/.venv-ltac/bin/python3"
elif [[ -x "$ROOT_DIR/.venv_ltac/bin/python3" ]]; then
  PYTHON_BIN="$ROOT_DIR/.venv_ltac/bin/python3"
elif [[ -x "$ROOT_DIR/.venv_ltac/bin/python" ]]; then
  PYTHON_BIN="$ROOT_DIR/.venv_ltac/bin/python"
else
  echo "LTAC virtual environment not found. Expected .venv-ltac or .venv_ltac under $ROOT_DIR" >&2
  exit 1
fi

exec "$PYTHON_BIN" "$@"
