# Server68 NOAA source fast path V1 — 2026-08-29

## Verdict

The pre-request latency repair is `PROVEN` on two independent natural NOAA/WRH
transitions after the evidence boundary
`SERVER68_NOAA_SOURCE_FAST_PATH_V1_20260829T191600Z`.

- KATL: source-first-seen → request `19.776461s`; request → book
  `3.548522s`; source-first-seen → book/decision `23.324983s`.
- KAUS: source-first-seen → request `21.120125s`; request → book
  `3.608761s`; source-first-seen → book `24.728886s`, decision `25.0s`.
- Post-boundary canary: `2/2 <=300s`, `0 >300s`, max `25.0s`, delivery gaps
  `0`, trading mutations `0`.

The prior KSFO `331.142239s` source → request breach and all other historical
breaches remain preserved before the new evidence boundary.

## Repair

`capture_temperature_ladder_source_fast_path_v1.py` runs after the existing
two-minute official US source collector. It reuses the canonical ladder's
market roster, weather enrichment, source contract, monotonic aviation
high-water logic, evidence builder hash and compact weather projection. It:

- reads the canonical ladder high-water state as a baseline;
- writes only a separate source projection under
  `/opt/weather-hunt/state/server68/outputs/temperature_ladder_source_fast_path_v1`;
- performs `0` CLOB book fetches;
- never modifies canonical ladder state;
- feeds the existing source bridge through the same
  `/run/weather-station-max-jump-source-bridge-v1/run.lock`;
- retains the existing bridge as the only request writer and the existing
  atomic worker as the only exact-book writer.

The five-minute full ladder remains the canonical audit snapshot and confirms
the same state later. No adjacent token fallback or missing-baseline bypass was
introduced.

## Equivalence and resource proof

- Isolated pre-deploy projection: `4.439951s`, `1694` active market rows,
  `77` station-days, `0` CLOB fetches; canonical state SHA256 unchanged.
- All `77/77` market interval rosters matched the full-ladder projection.
  `74/77` evidence rows were identical; the three differences were newer
  source facts that arrived after the previous full snapshot, including a new
  KBKF high-water. This is the intended causal lead, not semantic divergence.
- First installed source cycle: `11.834984s` wall, `5.063203s` CPU, success.
  The bridge completed under its existing lock; a simultaneous natural source
  cycle serialized without duplicate requests.
- The canary added exactly two requests (`7481 → 7483`), KATL and KAUS. Both
  atomic captures and cards were `PROVEN`.
- No kernel OOM was recorded after `19:00Z`; Server68 had about `2.5 GiB`
  available RAM and the source/bridge/atomic units ended with `Result=success`,
  `NRestarts=0`.

## Validation and identity

- Focused implementation tests: `105 passed`.
- Full suite before the evidence-only boundary: `6491 passed, 29 skipped,
  182 subtests passed`.
- Boundary/fleet focused tests: `30 passed`.
- Runtime identity after deployment: `500/500 PROVEN`.
- Source identities/routes: `102/102`; bridge and delivery gaps: `0`.
- Runtime orientation passed for Server68 `daily_pnl` and Server174
  `executor_health`.
- Both deadmen are `PROVEN`: Server68 `48` consecutive successes; Server174
  `94`; Server174 executor is active with `NRestarts=0`.

Two installation precondition errors were caught fail-closed before Python or
the bridge ran: the output namespace did not yet exist, then tmpfiles refused
an ownership-changing release symlink. The durable fix provisions the direct
canonical state path. In both attempts the request journal stayed at `7481`.

## Remaining fleet status

The latency repair is green, but the aggregate fleet remains honestly
`BROKEN`: runtime topology is not `PROVEN` while the 24-hour window still
contains three older kernel OOM events, and unrelated failed units include the
legacy live-preprint freshness check and restricted storm-context pull. These
were not bypassed or relabelled. Current latency is not a fleet blocker.

## Safety and rollback

Model, Transition semantics, exact-next behavior, filters, sizing, fees, TP,
owners, positions, PnL, live trading, orders, risk and Telegram were not
changed. All new artifacts are paper/shadow and `decision_influence=false`.

Rollback backup:
`/opt/weather-hunt/backups/20260829T1918Z_source_fast_path_v1`.

Implementation commits on `codex/server68-resource-latency-v1`:
`750660ef`, `cedb9b06`, `c1df129b`, `115606a0`.
