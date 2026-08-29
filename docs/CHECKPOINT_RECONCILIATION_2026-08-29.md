# Polymeteo checkpoint reconciliation — 2026-08-29

Режим: `DOCUMENTATION / GIT ONLY`
Checkpoint tag: `checkpoint/polymeteo-2026-08-29-handoff-v2`

## Git lineage

- Repository: `https://github.com/Quackw/polymeteo.git`.
- Canonical continuation branch: `codex/server68-resource-latency-v1`.
- Parent checkpoint: `codex/missed-ledger-projection-v1` at
  `ec17dcf60e6f1563cf244d7d7a930f71b7985261`.
- Installed decouple commit:
  `c5007863409a699e87b5331a2fb7356e6619c30c`.
- The exact reconciliation commit is the commit referenced by the checkpoint
  tag. This avoids storing a commit's impossible cyclic self-hash inside that
  same commit.

## Runtime orientation

Fresh read-only orientation at `2026-08-29T14:46Z` returned `ok=true` for both
surfaces:

- `daily_pnl -> server68`, authority `paper_strategy_state`, PnL authority;
- `executor_health -> server174`, authority `executor_health`, not PnL
  authority.

Server174 executor was active with `NRestarts=0`; its ready executor-state
manifest was fresh at `14:46:38Z`.

## Honest health snapshot

This is not a GREEN checkpoint.

- Extended post-`11:48Z` strict natural latency: `10` measured, `6 <=300s`,
  `4 >300s`, max `443s`, delivery gaps `0`.
- The persistent tail is pre-request: median source-to-request about `232.94s`,
  max `436.505s`. Request-to-event capture remained about `3-12s`.
- Fleet health: `RED / BROKEN` from causal SLA and runtime topology.
- Runtime identity: `PROVEN`; canonical entrypoint mismatches `0`; shared write
  targets `0`.
- Runtime topology: `BROKEN 118/123`, with two failed Edge Lab transfer runs.
- Server68: CPU PSI about `98%`, swap used about `1.4 GiB`, two memory-cgroup
  OOM events, disk projection `92.892%` by UTC rollover.
- Server174 executor stayed active, but its independent deadman still reports
  the separately known disk warning.

The next safe work is a narrow Server68 resource/disk and immutable Edge Lab
transfer repair. Do not activate the next research offload until failed units,
topology and natural latency are proven again.

## Safety

This reconciliation changes documentation and Git references only. It does
not change runtime, paper state, model, Transition V2, reached, exact-next,
sizing, fees, TP, owners, positions or PnL. Live trading, orders, risk and
Telegram actions remain disabled and unchanged.
