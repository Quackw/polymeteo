# Architecture Cleanup Quarantine V1 — 2026-08-27

Status: `QUARANTINED — 24H PROOF PENDING`

## Scope

The cleanup changed no weather formula, probability, Transition V2 decision,
exact-next rule, sizing, TP, owner, position, PnL, live, order, risk or Telegram
setting.  Exact inactive releases and byte-identical duplicate evidence files
were moved to same-host quarantine; no permanent deletion was performed.

## Server68

- Active release after the repair:
  `/opt/weather-hunt/releases/20260827T1025Z_truth_audit_cooldown_v1`.
- Retained rollback releases include architecture closure v7, v3 and the older
  `20260817T2022Z` checkpoint.
- Quarantine:
  `/opt/weather-hunt/quarantine/20260827T100712Z_cleanup_v1`.
- Quarantined: five unused intermediate releases and two 323 MB files whose
  SHA256 exactly equals the retained source copy.
- Quarantine size at capture: `1,065,392,161` bytes.
- Manifest:
  `/opt/weather-hunt/quarantine/20260827T100712Z_cleanup_v1/manifest.json`.

Final canary:

- runtime identity: `441/441 PROVEN`;
- topology: `PROVEN`, canonical entrypoints `130/130`, recursive supervisor
  entrypoints `62/62`, broken graphs `0`, shared writers `0`;
- paper evidence health: `NEEDS_EVIDENCE`, `BROKEN=0`;
- `weather-hunt.service`: active, `NRestarts=0`;
- failed systemd units: `0`.

## Server174

- Active release remained
  `/opt/polymeteo_releases/20260827T0739Z_alignment_read_v1`.
- Quarantine:
  `/opt/polymeteo_executor/quarantine/20260827T100713Z_cleanup_v1`.
- Quarantined: one `640,624,401` byte gzip file whose SHA256 exactly equals
  the retained off-host copy.
- Manifest:
  `/opt/polymeteo_executor/quarantine/20260827T100713Z_cleanup_v1/manifest.json`.
- Executor: active, `NRestarts=0`; failed units `0`.

## Truth audit rewrite repair

The resource radar exposed two genuine critical alerts: the 177 MB JSON and
90 MB CSV truth projections were being fully rewritten after nearly every
decision-journal update.  The input gate now preserves pending changes but
limits the full historical projection to at most one rewrite per hour.

Forward proof on Server174:

- a natural changed input returned `changed_deferred`;
- neither large output was rewritten during that cycle;
- the next resource radar reported `ok`, alerts `0`;
- the executor remained active with `NRestarts=0`.

Git commit: `dd44d3bd` (`Bound heavy truth audit rewrites`), pushed to
`codex/missed-ledger-projection-v1`.

Tests:

- focused architecture/resource suite: `66 passed`;
- full suite: `6289 passed, 29 skipped, 180 subtests passed`.

## Permanent deletion boundary

Nothing may be permanently removed before:

- Server68: `2026-08-28T10:07:12Z`;
- Server174: `2026-08-28T10:07:13Z`.

At the first scheduled heartbeat after the boundary, deletion is allowed only
if every manifest hash is unchanged, retained copies still match, no runtime
reference exists and all health checks remain green.  Otherwise quarantine is
retained and the result is `PARTIAL`.

The old approximately 9 GB Server174 release, active journals, state, ledgers,
positions and backups not proven duplicate are explicitly outside this cleanup.
