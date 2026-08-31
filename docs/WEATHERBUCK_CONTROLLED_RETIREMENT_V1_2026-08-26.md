# WEATHERBUCK_CONTROLLED_RETIREMENT_V1

Decision date: `2026-08-26`.

## Decision

Legacy WeatherBuck is fully retired.  It must never create a new position and
its Server68 timer is disabled.  The user explicitly preferred eliminating
runtime cost and operational noise over continuing official-settlement
accounting for the remaining paper-only positions.  Their frozen state and
journal remain available for offline forensic work.

This decision follows `WEATHERBUCK_DEEP_DIVE_V1`: on the common 842-position
cohort, HOLD returned `-$394.40` (`-44.61%`), Quick `-$348.85` (`-39.46%`),
TP25 `-$346.17` (`-39.15%`) and TP75 `-$338.02` (`-38.23%`).  Early resale
reduced losses but did not establish a profitable portfolio-level edge.

## Current runtime proof

Read-only check at `2026-08-26T13:09:15Z` resolved `server68` to
`68.183.9.4:/opt/weather-hunt/new-chat`, hostname
`ubuntu-s-1vcpu-1gb-ams3`, role `weather_hunt_runtime`.

Read-only service/state check immediately afterwards found:

- timer `weather-weatherbuck-early-paper.timer`: `active`, `enabled`;
- service result: `success`, exit status `0`;
- exact command: `run_weatherbuck_early_paper.py --closeout-only`;
- ledger: `1146` rows: `884 open`, `237 closed_replaced`,
  `25 closed_official`;
- state entry mode: `CLOSEOUT_ONLY_MARGINAL_VALUE_UNPROVEN`;
- latest journal cycle: `entry_mutations=0`, `new_entry_evaluations=0`,
  `live_order_mutations=0`.

The pre-retirement readiness verdict was `WAIT_FOR_CLOSEOUT` because 884
paper positions remained open.  A later read-only check showed the service had
again timed out at 180 seconds, its append-only journal had reached 377 MB and
the unit was visible in failed services.  On explicit user direction to remove
the load/noise, the paper ledger was frozen and archived instead of spending
more runtime on closeout.

## Historical mechanical readiness gate

Run the read-only gate against a fresh copy of
`outputs/weatherbuck_early_paper_state.json`:

```bash
python3 -B scripts/check_weatherbuck_retirement_readiness.py \
  outputs/weatherbuck_early_paper_state.json
```

- exit `3`, `WAIT_FOR_CLOSEOUT`: the ledger still contains open paper rows;
- exit `2`, `INVALID`: fail closed and investigate the state;
- exit `0`, `READY_TO_RETIRE`: proceed with the controlled stop below.

An empty ledger, malformed row or unknown status never authorizes retirement.

## Completed controlled stop

Server68 identity was re-proved at `2026-08-26T13:59:07Z`.  A timestamped
narrow backup of state, journal, JSON/Markdown reports and installed unit files
was written to:

`/opt/weather-hunt/backups/weatherbuck-retirement-v1-20260826T135907Z`

All six backup files passed `sha256sum -c`; the corresponding source evidence
hashes remained unchanged.  The operator then ran:

```bash
systemctl disable --now weather-weatherbuck-early-paper.timer
```

Post-state at `2026-08-26T14:00:03Z`: timer `disabled/inactive`, service
`inactive`, service result `success`, no WeatherBuck Python process, and the
WeatherBuck failed flag is cleared.  The unit is recorded in
`config/runtime_retired_units_manifest.json`.  State, journal, reports, unit
files and audit evidence were not deleted.

Two unrelated pre-existing failed units remain:
`weather-hunt-healthcheck.service` and
`weather-reprice-strategy-lab-v1.service`; this retirement did not touch them.

## Permanent safety boundary

- no new WeatherBuck positions;
- no TP, sizing, model, Transition V2, live, order, risk or Telegram changes;
- no forward TP25 project unless separately authorized as a new isolated
  research hypothesis;
- WeatherBuck evidence remains available for historical learning only.

This change is documentation plus a read-only readiness gate.  It performs no
runtime, position, order, live, risk or strategy mutation.

## Verification

- focused readiness tests: `4 passed`;
- retirement/topology/identity tests after the stop: `61 passed`;
- full repository suite after the stop: `6247 passed, 29 skipped, 180 subtests passed`;
- pre-stop Server68 state canary: exit `3`, `WAIT_FOR_CLOSEOUT`, sole blocker
  `open_positions=884`, malformed positions `0`, unknown statuses `0`;
- post-stop: exact timer `disabled/inactive`, service `inactive`, preserved
  evidence hashes unchanged and all six backup checks `OK`;
- Server68 manifest hashes exactly match the repository, and WeatherBuck is
  absent from the active timer list.
