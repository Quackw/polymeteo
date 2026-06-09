# Polymeteo lightweight observability

This folder contains the minimal VPS observability setup for the small
Polymeteo executor host.

It intentionally avoids a heavy local Grafana/Loki/Sentry/Netdata stack.

## Files

- `polymeteo-vps-health.service` runs `scripts/vps_health_board.py`.
- `polymeteo-vps-health.timer` schedules the board every 5 minutes.
- `polymeteo-executor.logrotate` caps local Polymeteo log growth.
- `90-polymeteo-cap.conf` caps journald storage.

## Safety

The health board is read-only. It does not restart services, change live flags,
change risk limits, send orders, or enable trading.
