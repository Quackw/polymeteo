# Server68 CPU relief v1 — 2026-08-11

## Why

Server68 currently exposes one CPU and roughly eighty enabled weather timers. Fresh runtime
sampling showed usable idle CPU, but very high CPU pressure because many paper
and shadow services wait behind low per-service CPU quotas at the same time.
The clearest case was `weather-peak-timing-shadow.service`: almost every cgroup
period was throttled and about eight CPU-seconds expanded into 2.5–3 minutes of
wall time.  This threatens evidence freshness and can make the system miss a
short paper entry window; it does not bypass any safety gate.

## Bounded repair

- Keep every raw ladder, WU, atomic, price and official-source capture cadence.
- Raise the entry-critical peak timing quota from 5% to 10% of one CPU.
- Raise the entry-critical ladder capture quota from 30% to a still-bounded
  45% of one CPU; measured host idle capacity is substantially larger.
- Rebuild derived WeatherBuck v2 hourly instead of twice hourly.
- Rebuild the B06 source-lag replay hourly instead of twice hourly.
- Run EdgeLab twice hourly instead of four times hourly and move it away from
  the `:03/:33` critical burst.
- Rebuild the legacy next-degree limit-entry execution replay hourly instead of
  four times per hour.
- Rebuild the compact compatibility portfolio hourly instead of four times per
  hour and keep the two long jobs in separate parts of the hour.
- Stream ladder JSONL catch-up one row at a time in both legacy executors. A
  fresh production-shaped canary reduced next-degree peak RSS from its 220 MB
  cgroup/OOM boundary to 35 MB and compact execution to 38 MB; both completed
  in about two seconds without a CPU quota.
- Stream the 44 MB WeatherBuck market-first state during settlement discovery
  instead of materializing the full tree. The exact-source canary completed at
  75 MB RSS, below the 250 MB service cap.
- Move next-degree to `:39` and compact execution to `:47`; reduce the legacy
  WeatherBuck early-paper refresh to `:12,:42` so these derived ledgers do not
  start in the same memory burst.

These are paper/research scheduling changes only.  They do not change weather
formulas, entry filters, position sizes, live trading, orders, risk or Telegram.

## Acceptance

1. Installed unit and timer hashes match the frozen runtime manifests.
2. All four timers/services retain their resource limits and paper/shadow mode.
3. Peak timing completes naturally with lower wall time while remaining bounded.
4. Ladder → atomic → downstream capture stays fresh and successful.
5. No new failed units, OOM events, order capability, live capability or
   Telegram route appears.
6. Research outputs continue to advance on the reduced schedules.

## Rollback

Disable only the four changed timer surfaces, restore their backed-up unit
bytes and both runtime manifests, run `systemctl daemon-reload`, and restart the
same timers.  Do not touch data journals or critical source outputs.
