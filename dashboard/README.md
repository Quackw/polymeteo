# Polymeteo Weather Edge Dashboard

Read-only operator workspace built over the existing server output files. It combines the city map, prioritized paper candidates, executable prices, weather evidence, strategy cohorts, and runtime health without exposing raw project files.

```bash
python3 dashboard/server.py
```

Open `http://127.0.0.1:8787`. The dashboard never sends Telegram messages or orders.

## Product contract

- `Overview`: global city map, low-price attention queue, and a compact market tape.
- `Markets`: searchable coverage list with a weather and execution inspector.
- `Strategies`: evidence cohorts, staged exits, net paper PnL, and readiness thresholds.
- `System`: observer freshness, execution-proof capture, protection status, and the next research milestone.

The browser polls `GET /api/dashboard` every 30 seconds. The API normalizes current JSON artifacts and never serves secrets, environment variables, raw logs, or write operations.

## Server access

The production service binds to `127.0.0.1:8787`. Use an SSH tunnel rather than exposing research data publicly:

```bash
ssh -NT -L 8787:127.0.0.1:8787 root@68.183.9.4
```

The systemd unit uses `DynamicUser=true`, `NoNewPrivileges=true`, `ProtectSystem=strict`, a 160 MB memory limit, and a 20% CPU quota.
