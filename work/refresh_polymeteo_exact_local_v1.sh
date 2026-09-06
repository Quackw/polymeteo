#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
MIRROR="$ROOT/outputs/polymeteo_exact_local_v1/mirror"
REMOTE=${POLYMETEO_EXACT_REMOTE:-root@68.183.9.4}
REMOTE_ROOT=${POLYMETEO_EXACT_REMOTE_ROOT:-/opt/weather-hunt/new-chat}

mkdir -p "$MIRROR"
scp -q "$REMOTE:$REMOTE_ROOT/outputs/atomic_probability_passport/latest.json" "$MIRROR/atomic.latest.incoming.json"
mv "$MIRROR/atomic.latest.incoming.json" "$MIRROR/atomic.latest.json"
scp -q "$REMOTE:$REMOTE_ROOT/outputs/pair_market_settlement_cache.json" "$MIRROR/settlements.incoming.json"
mv "$MIRROR/settlements.incoming.json" "$MIRROR/settlements.json"

python3 -B "$ROOT/work/capture_polymeteo_exact_local_v1.py" \
  --atomic "$MIRROR/atomic.latest.json" \
  --settlement-cache "$MIRROR/settlements.json"
python3 -B "$ROOT/work/build_polymeteo_exact_local_v1.py" \
  --snapshots "$ROOT/outputs/polymeteo_exact_local_v1/snapshots.json"
