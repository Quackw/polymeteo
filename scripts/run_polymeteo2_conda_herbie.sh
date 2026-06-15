#!/usr/bin/env bash
set -euo pipefail

# Stable Herbie/xarray runtime. Keep caches and config out of the iCloud
# Cyrillic project path so cfgrib/eccodes and matplotlib do not trip on paths.
runtime_tmp="${TMPDIR:-/tmp}"
export HERBIE_CONFIG_PATH="${HERBIE_CONFIG_PATH:-${runtime_tmp%/}/polymeteo2_herbie_config.toml}"
export MPLCONFIGDIR="${MPLCONFIGDIR:-${runtime_tmp%/}/polymeteo2_mpl}"

script_dir="$(cd "$(dirname "$0")" && pwd)"
repo_root="$(cd "${script_dir}/.." && pwd)"

resolve_runtime_python() {
  local candidate
  if [[ -n "${POLYMETEO_HERBIE_PYTHON:-}" && -x "${POLYMETEO_HERBIE_PYTHON}" ]]; then
    printf '%s\n' "${POLYMETEO_HERBIE_PYTHON}"
    return 0
  fi
  for candidate in \
    "${repo_root}/.venv-herbie/bin/python" \
    /Users/mac/.venvs/polymeteo2/bin/python
  do
    if [[ -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

runtime_python="$(resolve_runtime_python || true)"
if [[ -n "${runtime_python}" ]]; then
  exec "${runtime_python}" "$@"
fi

resolve_conda() {
  if [[ -n "${POLYMETEO_HERBIE_CONDA:-}" && -x "${POLYMETEO_HERBIE_CONDA}" ]]; then
    printf '%s\n' "${POLYMETEO_HERBIE_CONDA}"
    return 0
  fi
  if [[ -n "${CONDA_EXE:-}" && -x "${CONDA_EXE}" ]]; then
    printf '%s\n' "${CONDA_EXE}"
    return 0
  fi
  if command -v conda >/dev/null 2>&1; then
    command -v conda
    return 0
  fi
  local candidate
  for candidate in \
    /root/miniforge3/bin/conda \
    /opt/conda/bin/conda \
    /usr/local/miniconda3/bin/conda \
    /Users/mac/miniforge3/bin/conda
  do
    if [[ -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

conda_bin="$(resolve_conda || true)"
if [[ -z "$conda_bin" ]]; then
  echo "run_polymeteo2_conda_herbie: no conda runtime found" >&2
  exit 127
fi

herbie_env_name="${POLYMETEO_HERBIE_ENV_NAME:-herbie}"
exec "$conda_bin" run -n "$herbie_env_name" python "$@"
