#!/usr/bin/env bash
set -euo pipefail

# Stable Herbie/xarray runtime. Keep caches and config out of the iCloud
# Cyrillic project path so cfgrib/eccodes and matplotlib do not trip on paths.
export HERBIE_CONFIG_PATH="${HERBIE_CONFIG_PATH:-/private/tmp/polymeteo2_herbie_config.toml}"
export MPLCONFIGDIR="${MPLCONFIGDIR:-/private/tmp/polymeteo2_mpl}"

exec /Users/mac/miniforge3/bin/conda run -n herbie python "$@"
