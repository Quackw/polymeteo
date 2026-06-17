# VPS Active Runtime Diff Review 2026-06-17

Status: read-only review of highest-risk VPS diffs. No server files were
deleted, moved, renamed, staged, committed, copied, or overwritten.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Fresh Baseline

- Local branch: `codex/paper-brain-quality-frontier`
- Local state: clean and synced with origin before this report was written.
- VPS path: `root@174.138.0.113:/opt/polymeteo_executor`
- VPS branch: `codex/server-autopower-checkpoint-2026-05-28`
- VPS head: `e6b0d96c8d5eacc9b8c5e06c8df3b15e341d4c15`
- VPS dirty status rows: `360`
- VPS health during review: `OK`
- Runtime process: running
- Telegram listener: fresh and healthy
- METAR source: fresh and healthy
- Preview gate: `47` rows, all `block_preview`

The server is alive and currently safe-gated, but its checkout is still not
clean.

## Files Reviewed

Reviewed the highest-risk active runtime/gate diffs first:

```text
polymeteo_unified.py
project_auto_trading_bot.py
project_thermal_core.py
runtime_preview_gate.py
scripts/thermal_core_live_micro_runner.sh
```

Server diff size for these five paths:

```text
5 files changed, 1570 insertions(+), 231 deletions(-)
```

## Safety Findings

### `scripts/thermal_core_live_micro_runner.sh`

Classification: protective runtime orchestration, not a live enablement.

Key evidence:

- Forces `POLYMETEO_AUTO_BOT_ENABLED=false`.
- Forces `POLYMETEO_AUTO_BOT_MODE=shadow`.
- Forces `POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false`.
- Forces `POLYMETEO_LIVE_TRADING_ENABLED=false`.
- Clears `POLYMETEO_LIVE_TRADING_CONFIRM`.
- Defaults `POLYMETEO_LIVE_TOTAL_BUDGET_USD` to `0`.
- Defaults auto bot execution to skipped unless explicitly allowed.
- Defaults combined/live-fill alert paths to skipped unless explicitly allowed.
- Runs strict/preflip/weather-brain boards after quote/source refreshes.

Follow-up verification found the local and VPS runner files are byte-identical;
see `docs/VPS_THERMAL_RUNNER_ROTATION_STATUS_2026-06-17.md`.

Review note: the script now runs `rotate_polymeteo_runtime_artifacts.py --apply`
when due. That is not trading risk, but it is data mutation: it copy-compresses
oversized journals into `archive/runtime_artifacts/` and truncates originals in
place. The latest VPS apply-mode report had `oversized_files=0`,
`rotated_files=0`, and `errors=0`. Keep this as governed retention control, not
as casual cleanup.

### `project_auto_trading_bot.py`

Classification: protective live blocker expansion and notification hygiene.

Key evidence:

- Live still requires `POLYMETEO_LIVE_TRADING_ENABLED=true`.
- Live still requires `POLYMETEO_LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_MONEY_RISK`.
- Upper-NO live still requires its own confirmation phrase.
- Live pool guard is enabled by default.
- Settlement-source mismatch can block live.
- Total live budget can default to `0`, making the default stricter.
- Live-blocked Telegram messages are deduplicated with a TTL.
- Fill-alert watcher skips external order status calls when live credentials are
  not ready.

Review note: these server changes look like valuable safety work. They should
not be discarded, but they need focused tests before being copied into the local
paper-brain branch.

### `project_thermal_core.py`

Classification: source/settlement safety and current-observation fallback.

Key evidence:

- Adds settlement-source audit context.
- Blocks candidates on settlement source mismatch, missing event, or unclean
  source status.
- Adds `settlement_source_mismatch_block` to source block labels.
- Uses fresh `day_state` METAR as a fallback thermal point when feature log rows
  are absent.
- Reads only feature-log rows for wanted city/date keys to reduce unnecessary
  scanning.

Review note: this appears aligned with safer paper/live selection because source
mismatch becomes a blocker rather than a silent assumption.

### `runtime_preview_gate.py`

Classification: preview gate hardening.

Key evidence:

- Blocks preview when city base/config/data contract is not ready.
- Merges maturity rows with promotion-review rows so a focus subset does not
  create false policy gaps.
- Can recover the latest non-empty preview rows when a current calculation emits
  zero rows.

Review note: this is likely the reason the current health board shows fresh
preview rows rather than an empty artifact. It does not open live or weaken
policy gates.

### `polymeteo_unified.py`

Classification: mixed runtime stabilization plus station/source topology
changes.

Protective/runtime evidence:

- Moves legacy modules behind compatibility imports.
- Adds live-monitoring output publication alongside minute runtime snapshots.
- Adds runtime heartbeat trade-feed publishing during long station cycles.
- Delays heavy startup work and adds pauses on thin hosts.
- Disables legacy Telegram menus/briefings in signal-only mode.
- Keeps startup verification internal instead of sending Telegram cards.
- Avoids edge scanner / old cheap-market flows in signal-only mode.

Station/source evidence that needs separate review:

- Adds Qingdao/ZSQD and Cape Town/FACT as shadow/watch cities.
- Switches Denver from KDEN to KBKF.
- Removes several shadow city definitions from the active station list in this
  server branch diff.

Review note: the runtime stabilization parts look useful and safety-aligned.
The station/source topology changes must be reviewed against Polymarket
settlement-source evidence before copying or discarding.

## Current Classification

Safe to keep on server for now:

- Runtime safety guards already running on the VPS.
- Shadow-only board/diagnostic expansion.
- Live-blocking additions.
- Telegram noise reduction in signal-only mode.

Needs local copy-back consideration:

- `runtime_preview_gate.py` hardening. Follow-up verification found this is
  already present locally in `gates/project_runtime_preview_gate.py`; see
  `docs/VPS_PREVIEW_GATE_COPYBACK_STATUS_2026-06-17.md`.
- `project_thermal_core.py` settlement-source blockers. Follow-up verification
  found this is already present locally in `core/project_thermal_core.py`; see
  `docs/VPS_THERMAL_CORE_COPYBACK_STATUS_2026-06-17.md`.
- `project_auto_trading_bot.py` live-pool and settlement-source blockers.
  Follow-up verification found this is already present locally in
  `trading/project_auto_trading_bot.py`; see
  `docs/VPS_AUTO_BOT_COPYBACK_STATUS_2026-06-17.md`.
- `polymeteo_unified.py` runtime heartbeat and monitoring freshness changes.
  Follow-up verification found the local and VPS files are byte-identical; see
  `docs/VPS_UNIFIED_RUNTIME_COPYBACK_STATUS_2026-06-17.md`.

Needs separate review before adoption:

- Station/source topology changes in `polymeteo_unified.py`, but as a source
  governance decision, not as a copy-back action.
- `scripts/thermal_core_live_micro_runner.sh` artifact rotation with `--apply`.
  Follow-up verification found the local and VPS runner files are
  byte-identical and the latest VPS rotation report rotated no files; see
  `docs/VPS_THERMAL_RUNNER_ROTATION_STATUS_2026-06-17.md`.
- Any change that affects active production entrypoints or shell runner
  defaults.

Do not clean/reset:

- The five reviewed files.
- Any active runtime/gate file from the VPS dirty tree.
- Any server-only backup or archive until retention rules are applied.

## Next Safe Step

Start a focused copy-back branch or patch review for the smallest protective
unit first:

1. Treat `polymeteo_unified.py` copy-back as closed: local and VPS files are
   byte-identical at the verification checkpoint.
2. Leave station/source topology and runtime archive retention for separate
   decisions.

No server cleanup should happen before those protective diffs are either copied
back, explicitly rejected, or archived with reasons.
