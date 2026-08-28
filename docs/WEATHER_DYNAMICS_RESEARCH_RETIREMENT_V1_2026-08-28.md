# Weather Dynamics Research Retirement V1 — 2026-08-28

## Result

The machine-consumer audit found no runtime reader of
`outputs/research/weather_dynamics`. The producer was therefore retired as a
reversible resource-cleanup change; no files were deleted.

- Timer: `weather-dynamics-research.timer` — `disabled/inactive`.
- Service: `weather-dynamics-research.service` — `inactive` after its natural
  final run completed successfully.
- Archive:
  `/opt/weather-hunt/state/server68/archive/research_retirement/20260828T090200Z_weather_dynamics_archive_v1`.
- Archived files: `6`.
- Archived bytes: `77,018,637`.
- SHA256SUMS tree hash:
  `25e87e847ba6b45b898b0399b8172e158bccf05a4b9f8416b204f87a870e6722`.
- `sha256sum -c SHA256SUMS`: all six files `OK`.

The final natural run used `33.275 CPU seconds` and peaked at `379,363,328`
bytes of memory. At two scheduled runs per hour, retirement removes roughly
`66.6 CPU seconds/hour` plus repeated input reads and a long low-priority
run-queue participant.

## Pre-existing health state

This repair did not begin from an all-GREEN project state. Before the timer was
disabled:

- paper evidence health intermittently alternated `BROKEN` and
  `NEEDS_EVIDENCE` under the existing load;
- stabilization already had `delivery_gaps=1` while freeze integrity was
  `17/17 PROVEN`;
- transition source fleet health already reported causal latency over five
  minutes;
- live/order mutations and paper-state mutations were `0`.

These defects are preserved as separate evidence and were not hidden or reset
as part of Dynamics retirement.

## Safety

Only the Dynamics timer enablement state changed. Its code, unit files and
outputs remain recoverable. Transition V2, reached, atomic, exact bucket,
model, sizing, TP, owners, paper positions, PnL and activation boundaries were
not changed. Live, orders, risk and Telegram remain disabled.

## Rollback

Rollback requires a separate decision and fresh consumer review. The archived
unit files and outputs must first pass `sha256sum -c`; only then may the timer
be re-enabled. Do not restore by copying the archive over a newer runtime.

