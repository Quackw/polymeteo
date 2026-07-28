# Runtime Orientation

This file is the short, canonical orientation for server work.

| Target | Role | SSH host | Runtime path |
| --- | --- | --- | --- |
| Mac | canonical code | local | `/Users/mac/Projects/polymeteo` |
| `server68` | weather-hunt runtime | `root@68.183.9.4` | `/opt/weather-hunt/new-chat` |
| `server174` | Polymeteo executor | `root@174.138.0.113` | `/opt/polymeteo_executor` |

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
