# PSF Cycle 4 readiness v1

The fourth-cycle boundary separates collection readiness from profitability.

## Allowed before the boundary

- Continue paper/shadow collection with the frozen Cycle 2 family partition.
- Keep `PEAK_TRANSITION` primary and four families on probation.
- Keep the six losing families in observation-only quarantine.
- Collect independent reached-vs-next predictions and official closeouts.

## Not allowed

- No formula change derived from a screenshot or incomplete Cycle 3 results.
- No promotion while Cycle 3 official HOLD rows remain pending.
- No promotion before at least 20 independent station-days show improved Brier
  and log-loss after calibration.
- No live trading, orders, Telegram trading messages, or risk change.

`work/build_cycle4_readiness_v1.py` fails closed on stale runtime artifacts,
runtime-identity drift, safety-contract drift, missing settlement authority,
coherent-exposure drift, or changes to the frozen family partition.  A
`TECHNICALLY_READY` receipt authorizes only the next clean paper collection
cycle; it never claims that profit is proven.

## Deployment proof

Server68 was checked at `2026-08-13T21:27Z` after a recoverable backup and
narrow installation of the readiness builder plus its two identity manifests.

- runtime identity: `PROVEN`, manifest
  `server68-cycle4-readiness-v1-20260814`, 176 frozen entries;
- two natural atomic generations observed:
  `b2884104-18bd-4c70-b2cb-a65299cc7a35` and
  `5a7ea98e-d148-4a02-a42c-9b0eddbe15a7`;
- readiness after the second generation: `TECHNICALLY_READY`, collection
  allowed, zero blockers, model promotion blocked;
- Cycle 3 HOLD at that observation: 202 entries, 4 official closes, 198
  pending, realized official PnL `-$4.18352`;
- August 13 official closeout set: 23 finalized, 26 pending;
- reached-vs-next calibration: 7 frozen station-days, 0 resolved, promotion
  threshold 20;
- safety receipt: paper/shadow only, no orders, Telegram, live, or risk change;
- server health: no failed systemd units, about 12 GiB free disk, 2.8 GiB
  available memory; archive timer active.

This proves technical readiness for another clean paper cycle.  It does not
prove profitability or authorize a formula change.
