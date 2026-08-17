# Runtime Orientation

This file is the short, canonical orientation for server work.

| Target | Role | SSH host | Runtime path |
| --- | --- | --- | --- |
| Mac | canonical code | local | `/Users/mac/Projects/polymeteo` |
| `server68` | weather-hunt runtime | `root@68.183.9.4` | `/opt/weather-hunt/new-chat` |
| `server174` | Polymeteo executor | `root@174.138.0.113` | `/opt/polymeteo_executor` |

Authority is intentionally split:

- current paper strategy state, official settlement accounting and daily PnL
  are authoritative only on `server68`;
- executor runtime state and forecast-compute artifacts are authoritative on
  `server174` and are imported to `server68` only through generation manifests
  with SHA-256 validation;
- reports already present on `server174` are legacy/executor diagnostics and
  must not be presented as current Cycle 4/5/6 PnL.

`68.183.216.68` is an incorrect legacy address and must not be used for
Polymeteo diagnostics.

Before any server audit or mutation, run:

```bash
python3 -B scripts/verify_runtime_orientation.py --target server68
```

For a PnL review, resolve the authority by surface instead of remembering an
address:

```bash
python3 -B scripts/verify_runtime_orientation.py --surface daily_pnl
```

The command must resolve `daily_pnl` to `server68`. A different target is a
hard failure, not a fallback. After the orientation check, build the report
identity envelope on that server before reading any PnL number.

The check is read-only. It confirms the canonical IP, SSH identity, runtime
path, and required deployment directories. A failed check means stop: do not
substitute another IP or infer server health from stale artifacts.

Live, Telegram, orders, and risk are outside the scope of this orientation
check and must not be changed.
