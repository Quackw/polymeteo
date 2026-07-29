# Polymeteo lightweight observability

This folder contains the minimal VPS observability setup for the small
Polymeteo executor host.

It intentionally avoids a heavy local Grafana/Loki/Sentry/Netdata stack.

## Files

- `polymeteo-vps-health.service` runs `scripts/vps_health_board.py`.
- `polymeteo-vps-health.timer` schedules the board every 5 minutes.
- `polymeteo-executor.logrotate` caps local Polymeteo log growth.
- `weather-hunt-shadow.logrotate` caps ordinary server log files without
  rotating research JSONL journals that are part of paper accounting.
- `90-polymeteo-cap.conf` caps journald storage.

Research JSONL journals must be archived only by a checksum-verified journal
archiver. `logrotate` must not truncate them because historical paper results
and settlement reconciliation read those files.

## Safety

The health board is read-only. It does not restart services, change live flags,
change risk limits, send orders, or enable trading.
