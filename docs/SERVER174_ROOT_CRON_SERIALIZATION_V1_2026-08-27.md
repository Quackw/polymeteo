# Server174 Root Cron Serialization V1 — 2026-08-27

Status: `PROVEN` for canonical root-crontab registration and single-writer
delivery of the ten-minute fast-quote radar. The later kernel-level audit
supersedes the preliminary resource attribution below: the main amplification
was local page-cache reading, not network traffic.

Boundary: `SERVER174_ROOT_CRON_SERIALIZATION_V1_20260827T071708Z`.

## Defect

The Server174 root crontab launched both the serialized daytime runner and a
standalone `weather_market_inertia_fast_quote_radar.py` every ten minutes. The
full runner already executed the same radar. Both processes wrote the same
JSON, CSV, Markdown and append-only JSONL targets without a common writer lock.

The standalone job also enabled expensive seed probes and raw-watch replay, so
deleting it without moving those arguments would have reduced observation
coverage.

## Repair

- The full daytime runner now invokes the radar with the former standalone
  coverage: 16 targets, expensive probe limit 9 and raw replay limit 4.
- The single standalone cron line was then removed. No other cron line changed.
- The nine remaining entries are registered in
  `config/server174_root_crontab_manifest_v1.json`.
- `scripts/audit_server174_root_crontab.py` fails if an entry is missing,
  duplicated, unregistered, or reintroduces the direct radar writer.

The executor service was not restarted. Forecasts, Transition V2, model
probabilities, exact-next selection, sizing, fees, owners, TP, positions and
PnL were not changed. Live, orders, risk and Telegram remain disabled.

## Rollback

The exact pre-change runner and root crontab are preserved at:

`/opt/polymeteo_backups/server174-root-cron-v1-20260827T071708Z`

## Proof

- Pre-change audit: 10 active cron entries and two independent writers for the
  fast-quote outputs.
- Installed audit: 9/9 registered jobs, no unregistered entries and no
  prohibited direct writer: `PROVEN`.
- Executor remained active with `NRestarts=0`.
- Profile tests: 34 passed.
- Full suite: 6268 passed, 29 skipped.

- Natural 07:20 UTC cycle completed at 07:21:27 with status `done`; the radar
  artifact was freshly generated at 07:21:09 and remained diagnostic-only with
  `orders_sent_by_quote_fetch=0`.
- The removed standalone log retained its old 07:10:09 timestamp, proving the
  direct cron writer did not run, while the canonical JSON/JSONL advanced.
- The next resource-radar cycle succeeded but still reported about 15.54 MiB/s
  of logical reads (down from the first observed 17.76 MiB/s). A separate
  20-second `/proc` sample had shown only about 0.05 MiB/s of physical reads.
- A focused five-second sample then observed about 92.5 MB added to `rchar`
  while `read_bytes` stayed exactly unchanged. A transient weather socket was
  visible during that first sample, but a subsequent simultaneous packet and
  process measurement disproved it as the main source: only about 58 KB arrived
  over the interface while process `rchar` grew by about 77 MB.
- The superseding kernel file trace attributed the amplification to local
  journals, led by `alignment_metrics_hourly.jsonl`, followed by
  `day_state.json`. See `SERVER174_ALIGNMENT_READ_AMPLIFICATION_V1_2026-08-27.md`.
