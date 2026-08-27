# Server174 Runtime Ownership Guard V1 — 2026-08-27

Status: `PROVEN` for code-root orientation and resource-radar ownership;
`ACTIVE_RESOURCE_WARNING` for sustained logical reads observed by the first
natural timer cycle; root-crontab ownership was subsequently made `PROVEN`
under boundary `SERVER174_ROOT_CRON_SERIALIZATION_V1_20260827T071708Z`.

Boundary: `SERVER174_RUNTIME_OWNERSHIP_GUARD_V1_20260827T065600Z`.

## Scope

This repair changes only runtime orientation, documentation and a read-only
resource observer. It does not change forecasts, Transition V2, probability,
exact-next, sizing, fees, owners, TP, lifecycle, positions or PnL. Live,
orders, risk and Telegram remain disabled.

## Root causes

1. The registry named `/opt/polymeteo_executor` as the Server174 runtime but
   the active executor actually runs code through
   `/opt/polymeteo_releases/current`. The shared executor tree also contained
   a different inactive copy of `polymeteo_unified.py`, creating a deployment
   ambiguity even though the active release matched Git.
2. The active runtime map still described masked legacy services as active and
   omitted the two scheduler surfaces: systemd and the root crontab.
3. `polymeteo-resource-growth-radar` ran on Server68 from an external executor
   tree while the monitored Server174 did not have the observer installed.

## Repair

- `config/runtime_hosts.json` now separates Server174 active code,
  shared state/data and scheduler surfaces, and records that Server174 is not
  the current paper/PnL authority.
- `verify_runtime_orientation.py` fails closed unless the active release
  resolves below `/opt/polymeteo_releases` and the shared data/runtime paths
  resolve exactly to their registered destinations.
- The active runtime documentation now reflects current services, masked
  legacy surfaces and the split scheduler ownership.
- The exact previously registered resource radar was returned to Git with SHA256
  `50dd2f9b0761fd1dc90a4c5a0f0167f47279c5eabc2e512269a7decdb0bdfd84`.
- Its resource-limited service/timer was installed on Server174. The misplaced
  Server68 timer was disabled without deleting its unit or retained reports.

Pre-install Server174 targets were absent. A narrow rollback directory was
created at:

`/opt/polymeteo_backups/resource-growth-radar-owner-v1-20260827T0655Z`

No existing runtime file was overwritten.

## Proof

- Orientation at `2026-08-27T06:53:29Z`: Server174 resolved to
  `174.138.0.113:/opt/polymeteo_executor`, active code resolved to
  `/opt/polymeteo_releases/20260812T1012Z`, and both shared paths matched.
- Active `polymeteo_unified.py` SHA256 matched local Git:
  `330ec12eda0ac5f2ac3698b4b73e7ecea6059d72d7cdb99f31f729b2abff6f58`.
- First Server174 radar canary: exit `0/SUCCESS`, report status `ok`, alerts
  `0`; executor active, restarts `0`, memory about `444 MiB`.
- First natural timer cycle at `2026-08-27T07:02:19Z`: service still
  `0/SUCCESS`, executor active with restarts `0`, but the radar correctly
  reported `logical_read_rate_above_15MiB_per_sec` at about `17.76 MiB/s`.
  This warning is not suppressed or reclassified as green. Memory remained
  bounded at about `475 MiB`, and the runtime memory-maintenance pass released
  about `63 MiB` normally.
- Installed script/service/timer hashes exactly matched Git.
- Server68 radar timer: `disabled/inactive`; refreshed topology:
  `120/120 PROVEN`, shared writers `0`, retired reactivations `0`, failed-last-run
  units `0`.
- Both servers: `systemctl --failed = 0`.
- Server68 paper health: `26 PROVEN / 14 NO_EVIDENCE / 0 BROKEN`; overall
  `NEEDS_EVIDENCE` remains the expected evidence-gathering state.
- Executor-state pull on Server68 remained `ok`; executor service was not
  restarted.
- Focused tests: `55 passed`.
- Full suite: `6265 passed, 29 skipped`.

## Remaining architecture debt

- Server174 has systemd plus nine read-only root-crontab entries. The crontab
  surface is now registered and audited under boundary
  `SERVER174_ROOT_CRON_SERIALIZATION_V1_20260827T071708Z`.
- The inactive `/opt/polymeteo_executor/polymeteo_unified.py` differs from the
  active release. It must not be deleted or replaced until consumers are
  enumerated; the new orientation guard prevents treating it as active code.
- Server68 still has three large evidence journals. Their bounded archive
  policy should be handled separately without touching live station-day data.
- Server174's sustained logical-read alert needs a separate file/socket-level
  I/O trace. Do not hide it by raising the radar threshold; identify the read
  source before changing runtime code.
- Splitting the 16,586-line executor monolith is deferred until the frozen
  evidence target reaches 3–5 strict completed trades and 30 independent
  station-days.
