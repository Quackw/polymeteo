# Server174 collector memory closure — 2026-08-27

## Verdict

`PROVEN` for the narrow runtime repair. Server174 had a real memory failure,
not a false health alarm. The executor was OOM-killed at `2026-08-27T05:40:56Z`
after retaining about `2.6 GiB` anonymous RSS and reaching its `512 MiB` cgroup
swap limit. Before repair, the replacement process again reached about
`2.7 GiB` RSS.

## Root cause

The systemd unit declared:

```text
POLYMETEO_SERVER_SAFE_MODE=collector
```

but `project_config.get_env_bool()` accepts only boolean spellings. The word
`collector` therefore evaluated to false. The service name and its individual
live/Telegram switches looked safe, but the Python runtime did not enter the
canonical `SERVER_SAFE_COLLECTOR_ONLY` and
`SERVER_SAFE_DISABLE_STRATEGY_SURFACES` branches. It loaded and repeatedly
built large non-collector surfaces in a long-lived process.

The executor also builds large temporary snapshots and reports. CPython freed
those objects, but glibc retained significant anonymous allocator arenas. This
was directly observed after repair: periodic maintenance returned roughly
`51–115 MiB` to the OS per pass.

## Repair

- Made the intended role explicit in the Server174 unit:
  - `POLYMETEO_COLLECTOR_ONLY=true`
  - `POLYMETEO_DISABLE_STRATEGY_SURFACES=true`
  - `POLYMETEO_HIDE_CITY_LIST=true`
- Bounded glibc allocator retention with `MALLOC_ARENA_MAX=2` and
  `MALLOC_TRIM_THRESHOLD_=131072`.
- Added `core/runtime_memory_guard.py`:
  - bounded `gc.collect()`;
  - Linux `malloc_trim(0)`;
  - atomic read-only telemetry in
    `runtime/polymeteo_memory_maintenance_latest.json`;
  - a `2200 MiB` graceful recycle signal as a last-resort boundary before the
    `2500M` systemd pressure limit and OOM.
- The graceful recycle can only run in explicit collector-only mode. It does
  not change weather state, decisions, positions, PnL, orders, risk, or
  Telegram.

## Installation and evidence

- Narrow backup:
  `/opt/polymeteo_executor/backups/executor-memory-closure-v1-20260827T061150Z`
- Canary boundary: the final explicit collector process started at approximately
  `2026-08-27T06:16Z`.
- Early canary after the final boundary:
  - RSS stayed near `0.2–0.4 GiB`;
  - memory peak stayed below `0.44 GiB`;
  - swap stayed `0`;
  - executor restarts stayed `0`;
  - telemetry status stayed `ok` and `recycle_required=false`.
- Executor state publishing completed naturally with status `ready`,
  `shadow_only=true`, and `live_trading_allowed=false`.
- Server68 pulled a fresh executor generation naturally.
- Server68 paper evidence health completed with `0 BROKEN` checks
  (`26 PROVEN`, `14 NO_EVIDENCE`); `NO_EVIDENCE` remains the correct research
  status and is not a runtime failure.
- `systemctl --failed` returned zero failed units on both servers during the
  closure checks.

An unrelated Ubuntu unattended-upgrade systemd manager re-exec at
`2026-08-27T06:14:50Z` briefly restarted services system-wide. It was not an
executor OOM or a repair-triggered graceful recycle.

## Tests and identity

- Focused/runtime topology tests: `57 passed`.
- Full suite before final unit-only role correction: `6261 passed`, `29 skipped`,
  `180 subtests passed`.
- Git commit: `ca4e6a46` (`fix executor collector memory closure`).
- Git/runtime SHA256 closure:
  - `polymeteo_unified.py`:
    `330ec12eda0ac5f2ac3698b4b73e7ecea6059d72d7cdb99f31f729b2abff6f58`
  - `core/runtime_memory_guard.py`:
    `63080673ffcbed031cb92350aec15d55ef88841f1de0187d32f9fa04a94b817f`
  - `polymeteo-executor.service`:
    `45d234d61aa0c876aba0c3b87c769d9f4cb0e3f0534d8801b3274721d0178ce2`

## Safety

Trading mutations were `0`. Live trading, auto-bot, Telegram listener,
Telegram outbound, and heavy refresh remained disabled. No existing position,
paper state, owner, settlement, sizing, TP, probability, or Transition V2 rule
was modified.
