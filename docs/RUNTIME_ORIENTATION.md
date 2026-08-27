# Runtime Orientation

This file is the short, canonical orientation for server work.

| Target | Role | SSH host | Code path | State/data path |
| --- | --- | --- | --- | --- |
| Mac | canonical code | local | `/Users/mac/Projects/polymeteo` | local workspace |
| `server68` | weather-hunt runtime and paper/PnL authority | `root@68.183.9.4` | `/opt/weather-hunt/new-chat` | `/opt/weather-hunt/state/server68` and project outputs |
| `server174` | executor and forecast compute; not PnL authority | `root@174.138.0.113` | `/opt/polymeteo_releases/current` | `/opt/polymeteo_executor/data` and `/opt/polymeteo_executor/runtime` |

`/opt/polymeteo_executor` on server174 is the shared state/application support
root, not proof of the active Python code. The active executor must resolve
through `/opt/polymeteo_releases/current` to a child of
`/opt/polymeteo_releases`. Both systemd and the root crontab are scheduler
surfaces on this host and must be included in topology reviews.

`68.183.216.68` is an incorrect legacy address and must not be used for
Polymeteo diagnostics.

Before any server audit or mutation, run:

```bash
python3 -B scripts/verify_runtime_orientation.py --target server68
```

The check is read-only. It confirms the canonical IP, SSH identity, runtime
path, and required deployment directories. A failed check means stop: do not
substitute another IP or infer server health from stale artifacts.

Live, Telegram, orders, and risk are outside the scope of this orientation
check and must not be changed.
