#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Release deployments keep the executable code and its runtime directory in
# /opt/polymeteo_releases/current while this stable operator wrapper remains
# in /opt/polymeteo_executor.  Select that runtime only when systemd proves
# that the active service is the collector-only profile.  Full runtimes keep
# the historical repo-local contract and may also override every path through
# the documented environment variables.
if [ -z "${POLYMETEO_RUNTIME_DIR:-}" ] && command -v systemctl >/dev/null 2>&1; then
    SERVICE_ENV="$(systemctl show polymeteo-executor.service -p Environment --value 2>/dev/null || true)"
    CURRENT_RELEASE="${POLYMETEO_CURRENT_RELEASE_DIR:-/opt/polymeteo_releases/current}"
    if [[ " $SERVICE_ENV " == *" POLYMETEO_SERVER_SAFE_MODE=collector "* ]] \
        && [ -d "$CURRENT_RELEASE/runtime" ]; then
        export POLYMETEO_RUNTIME_DIR="$CURRENT_RELEASE/runtime"
        export POLYMETEO_HEALTH_REPO_ROOT="$CURRENT_RELEASE"
        export POLYMETEO_HEALTH_PROFILE="${POLYMETEO_HEALTH_PROFILE:-collector}"
        if [ -f "$CURRENT_RELEASE/scripts/bin/check_health.sh" ]; then
            exec bash "$CURRENT_RELEASE/scripts/bin/check_health.sh" "$@"
        fi
    fi
fi

exec bash "$SCRIPT_DIR/scripts/bin/check_health.sh" "$@"
