# LTAC systemd deployment

1. Copy the unit files from this directory into `/etc/systemd/system/`.
2. Run `sudo systemctl daemon-reload`.
3. Enable timers:
   - `sudo systemctl enable --now ltac-nowcast.timer`
   - `sudo systemctl enable --now ltac-closeout.timer`
   - `sudo systemctl enable --now ltac-healthcheck.timer`
4. Verify:
   - `systemctl list-timers | grep ltac`
   - `systemctl status ltac-nowcast.service`
   - `systemctl status ltac-healthcheck.service`
   - `python /Users/mac/Documents/Погода/scripts/ltac_operational_verification.py`
   - `cat /Users/mac/Documents/Погода/reports/operational/ltac_operational_verification.md`
   - `cat /Users/mac/Documents/Погода/reports/operational/ltac_service_health.md`

Notes:
- These timers use `Europe/Istanbul` explicitly for the checkpoint schedule.
- `ltac-nowcast.service` restarts on failure.
- `ltac-healthcheck.service` does not restart the job itself; it raises a non-zero exit and writes alerts, so systemd or external monitoring can react.
- The canonical published LTAC machine-readable result is `/Users/mac/Documents/Погода/data/live/ltac_published_result.json`.
- `ltac_publish_history.csv` is the append-only operational publish ledger; use it to distinguish fresh publishes from blocked/status-only runs.
