#!/usr/bin/env bash
set -euo pipefail

export HERBIE_CONFIG_PATH="${HERBIE_CONFIG_PATH:-/private/tmp/polymeteo2_herbie_config.toml}"

exec /Users/mac/.venvs/polymeteo2/bin/python "$@"
