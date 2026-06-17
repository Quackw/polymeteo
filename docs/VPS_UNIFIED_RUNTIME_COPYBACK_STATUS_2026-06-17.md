# VPS Unified Runtime Copyback Status 2026-06-17

Status: verification checkpoint. No server files were changed. No local runtime
code was changed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed active VPS runtime file:

```text
root@174.138.0.113:/opt/polymeteo_executor/polymeteo_unified.py
```

against local file:

```text
polymeteo_unified.py
```

## Verdict

The local and VPS `polymeteo_unified.py` files are byte-identical at this
checkpoint.

Evidence:

```text
28a0d9e59fc180aa0f8f90f962d2503464dff88f5f9499740b2349bdc8ab89e1  polymeteo_unified.py
28a0d9e59fc180aa0f8f90f962d2503464dff88f5f9499740b2349bdc8ab89e1  /private/tmp/vps_polymeteo_unified.py
```

So there is no remaining blind copy-back action for this file.

## Runtime Freshness Group

Already present locally and on the VPS:

- live-monitoring output publication alongside minute runtime snapshots;
- trade-feed heartbeat publishing during long station cycles;
- partial trade-feed export while a full station cycle is still running;
- visible in-flight cycle progress through `update_cycle_progress`;
- gentler heavy-start delays and pauses for thin hosts;
- stale odds tail refresh without re-enabling the heavy odds refresher loop;
- WU current snapshot freshness guard before marking a station fully fresh.

These changes are runtime freshness and monitoring hygiene. They do not enable
live trading or loosen order/risk gates.

## Telegram Safety Group

Already present locally and on the VPS:

- unified signal-only Telegram mode;
- legacy menu/briefing flows are suppressed in signal-only mode;
- startup verification is kept internal instead of sending Telegram cards;
- legacy edge/cheap-market flows are not started in signal-only mode.

These changes reduce operator noise and do not weaken Telegram/live gates.

## Station/Source Topology Group

Already present locally and on the VPS, but still not a cleanup target:

- Qingdao/ZSQD is in the active shadow/watch station map.
- Cape Town/FACT is in the active shadow/watch station map.
- Denver uses KBKF instead of KDEN.
- OMDB, VTBS, LIRF, EDDB, and KDEN are absent from this active runtime map.

This topology must be governed by settlement-source evidence and market/source
contracts, not by repo cleanup. Do not re-add, remove, rename, or normalize
these station entries as part of hygiene work.

## Test Coverage Already Present

Relevant focused local tests include:

- `tests/test_unified_heavy_init.py`
- `tests/test_bot_minute_runtime_partial_trade_feed.py`
- `tests/test_monitoring.py`

These cover the runtime freshness helpers, heartbeat timing defaults, partial
trade-feed export decision, in-flight cycle progress, and live-monitoring
output behavior.

## Cleanup Impact

For the cleanup queue, `polymeteo_unified.py` is not a server copy-back item.
It remains a protected active runtime entrypoint.

Next safe cleanup/reconciliation item:

1. keep station/source topology out of cleanup;
2. review runner/artifact rotation separately;
3. continue dirty-tree reconciliation only by classifying one active runtime
   family at a time.
