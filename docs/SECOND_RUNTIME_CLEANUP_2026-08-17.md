# Second runtime cleanup — 2026-08-17

## Scope

Paper/shadow runtime only. Live trading, orders, risk and Telegram delivery
remain disabled. No Cycle 6 formula or activation boundary was changed.

## Retired or reduced

- `weather-paper-operator-digest.timer` was disabled. It sent a frozen v12
  digest and had no Cycle 6 dependency.
- `weather-flip-paper-shadow` is now `--closeout-only` and hourly. Its retained
  55 paper exposures continue to receive marks and official settlement, but no
  new flip event, entry or replacement may be created.
- `weather-missed-opportunity-shadow` remains research-only and was reduced
  from every 15 minutes to hourly. Its latest aggregate remains available to
  the operator portfolio, while four full scans of a roughly 591 MB cumulative
  ledger per hour are no longer performed.
- `weather-reprice-strategy-lab-v1.timer` and
  `weather-reprice-selector-v2.timer` were disabled. The lab was already
  `CLOSEOUT_ONLY_CYCLE5_CUTOFF`, had zero active positions, and reported that
  profit was not proven. The selector produced zero new selections in the
  current cycle.

## Preserved evidence and storage

- Reprice history for 2026-08-10 through 2026-08-16, its evaluation SQLite
  archive and action journal were packed into a verified archive:
  `/opt/weather-hunt/new-chat/archive/reprice/reprice_legacy_20260810_20260816.tar.gz`.
  SHA-256: `33e7c49b15dc9c4dc858fb5267c6e4cf1dfaa741fa6bb68a6f2ff9de21d1f3b2`.
- The peak-timing journal was rotated into a verified gzip archive. SHA-256:
  `69919d3b46e3d2bde9c3fa8d789ee954d3507be64ae29b0b2faf606caabbd9a2`.
- The aviation decision journal was rotated with a 16 MiB causal tail retained
  online. Archive SHA-256:
  `f205591fbb186d9d0e873fd4c22f50ac02d071c99704bd7cd3ae4c6d14dd93b0`.
- Peak and aviation canaries completed successfully after rotation. Both
  timers remain active because they provide current Cycle 6 context.
- Server 68 disk use fell from 71% before this batch to 68% after verified
  archive/rotation.

## Executor generation latency

The authoritative split remains intact: executor state is published on
server174 and imported on server68 through an allow-listed manifest with file
size and SHA-256 verification. A fresh observed generation completed at
`2026-08-17T08:47:10Z` and was installed on server68 at
`2026-08-17T08:48:18Z`, an end-to-end generation-to-install delay of about
68 seconds. This is acceptable as confirmation context but must not be treated
as the sole trigger for a sub-minute rotation entry.

## Economic meaning

This cleanup does not create profit and is not a positive Cycle 6 result. It
removes disproven or terminal background work, preserves open-position
closeout integrity, and returns CPU/disk headroom to the current causal
rotation experiment. Official settlement, realized paper TP and open mark
remain separate.
