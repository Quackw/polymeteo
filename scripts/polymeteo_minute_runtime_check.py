#!/usr/bin/env python3
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.bot_minute_runtime import read_minute_runtime_snapshot  # noqa: E402


def main() -> int:
    snapshot = read_minute_runtime_snapshot()
    if not snapshot:
        print("Minute runtime snapshot not found.")
        return 1

    cycle = snapshot.get("cycle", {})
    issues = snapshot.get("issues", {})
    counts = snapshot.get("counts", {})

    print(f"overall_status={snapshot.get('overall_status')}")
    print(f"last_successful_cycle_at={cycle.get('last_successful_cycle_at')}")
    print(f"cycle_status={cycle.get('cycle_status')}")
    print(f"cycle_duration_sec={cycle.get('cycle_duration_sec')}")
    print(f"cycle_age_seconds={cycle.get('cycle_age_seconds')}")
    print(f"cities_fresh={counts.get('cities_fresh')}/{counts.get('cities_total')}")
    print(f"cities_stale={','.join(issues.get('stale_cities') or []) or '-'}")
    print(f"cities_partial={','.join(issues.get('partial_cities') or []) or '-'}")
    print(f"cities_publish_blocked={','.join(issues.get('publish_blocked_cities') or []) or '-'}")
    print(f"sources_stale={','.join(issues.get('stale_sources') or []) or '-'}")
    print(f"sources_failed={','.join(issues.get('failed_sources') or []) or '-'}")
    print(f"sources_partial={','.join(issues.get('partial_sources') or []) or '-'}")
    print("")
    print(json.dumps(snapshot, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
