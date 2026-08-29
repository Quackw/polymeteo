# Edge Lab generation retention V1 — 2026-08-29

## Result

Server174 held 37 immutable Edge Lab generations consuming 3,046,166,332
bytes.  The remote `ready` manifest, Server68 `sync_status` and Server68
`publish_receipt` all identified the same current generation:
`edge-lab-ddf0b4f788ee9c91494447c9`.

The bounded retention tool generated a receipt with per-directory file count,
byte count and tree SHA256.  It then removed exactly 25 listed obsolete
generation directories and retained the newest 12, including the current
ready/published generation.

- bytes removed: `2,047,509,160`;
- generation count: `37 → 12`;
- Server174 filesystem: approximately `82% → 80%`;
- deadman result after retention: `success`;
- executor remained active with `NRestarts=0`;
- canonical Edge Lab outputs were not changed.

The dry-run and applied receipts were also copied to the canonical Server68
state tree under `outputs/edge_lab_remote_v1/`.

## Safety

No model, Transition V2, paper state, owner, PnL, live, order, risk or Telegram
surface was changed.  The retention tool refuses paths outside the exact
generation root, retains the ready generation and rechecks every tree receipt
immediately before deletion.
