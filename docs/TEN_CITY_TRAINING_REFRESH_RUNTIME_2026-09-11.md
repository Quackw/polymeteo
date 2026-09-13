# Regular training preparation

Isolated server68 unit weather-ten-city-training-refresh-v1.service; timer hourly
at minute37 with up to30s jitter. Source journal opened mode=ro and backed up to a
private temporary file before processing. Source is never edited. No network calls.

Produces first_usable hourly rows, source target diagnostics, same-source future
sampled heating labels, and sampled-window coverage. Coverage requires ended local
day and no gap over35min from decision to day end. Sampling does not establish
continuous true maximum; calibration/trading remain disabled.

CPU10%, Memory256M, swap0, Nice19, timeout180s. Source cap128MiB; retained output
cap256MiB. On cap/failure the unit fails and prior latest remains available with its
original timestamp; consumers must check freshness. No source/archive deletion.
Each successful run publishes a versioned artifact directory and atomic latest.

Code: /opt/weather-hunt/state/server68/ten-city-training-refresh-v1/code
Output: /opt/weather-hunt/state/server68/outputs/ten_city_training_refresh_v1
Rollback: disable timer and stop only this preparation unit. Preserve outputs.
No trading/forecast/source gates changed.

Local isolated canary on44MiB database:4.78s wall,349rows,76coverage-pass rows.
11 focused tests passed. Runtime verification appended below.

Server canary successful06:43:15UTC:17.383 CPU seconds,143.4MiB peak,zero swap;
176.31s wall under10% quota. Produced349rows and76coverage-pass rows. Timeout
adjusted to300s for headroom based on this measurement; CPU/memory unchanged.
Hourly timer enabled after successful publication. No calibration promoted.
