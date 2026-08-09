# Screenshot repair closure — 2026-08-09

Scope: all city screenshots supplied by the operator during the repair cycle.
Screenshots remain control evidence only. They never provide weather, price,
execution, or decision authority.

## Repair map

| City / case | What the screenshot exposed | Repair status | Remaining proof |
|---|---|---|---|
| Karachi | Entry too early relative to the normal station peak and incomplete causal input reconstruction | Early-time/causal timing guard is retained; OPKC historical causal source recovery exists for the strict control cohort | Forward closes are still required; a profitable result is not proven |
| Hong Kong (Aug 5 and Aug 9) | HKO settlement data had been mixed with VHHH aviation context | PROVEN source separation: HKO chooses the bucket; VHHH/HKA remain context-only and cannot influence selection | Wait for each official HKO Daily Extract close; provider publication can remain pending |
| Shenzhen | Physical airport ZGSZ and settlement source Lau Fau Shan/45035 can differ materially | PROVEN exact settlement identity: only 45035/Lau Fau Shan may confirm the market degree; physical/mixed payloads fail closed | Forward scoring, no formula relaxation |
| Manila (Aug 9) | A 30→31°C station maximum jump occurred between ordinary atomic generations; research captured a useful NO29 flip while the strict lane had no exact in-gap book | Local repair implemented: a same-day max advance now emits a paper-only request for an immediate one-city atomic four-role capture | Server68 install plus two fresh real jump generations; no claim that the historical trade was reproducibly executable until exact books exist |
| Seoul / Incheon (Aug 9) | Maximum advanced after the expected peak window; old research NO33 was exposed to late heating | Local diagnostic implemented: `late_heating_after_expected_peak_window`, causally requiring a later same-day maximum | Forward city sample and calibration before any monetary use |
| Busan (Aug 9) | Peak timing was normal, but forecast centre was about 3°C below the observed maximum; old research NO32 was unsafe | Local diagnostic implemented: forecast-amplitude residual is separated from timing; visible experimental portfolio now rejects NO of the current/already reached bucket | Forward residual distribution and recalibration; no probability or money change yet |

## New event-driven contour

`wu_fast_current` may create `station_max_jump_atomic_request_v1` only when:

- the same station and local market date are aligned;
- a previously observed maximum exists;
- the new finite native maximum is strictly higher;
- source observation time is not after collector receipt;
- the request is paper/shadow and `decision_influence=false`.

The request itself cannot open a position. A separate bounded worker rebuilds
the exact station/date ladder and accepts its evidence only when current YES,
current NO, +1 YES, and +2 YES all belong to one fresh atomic generation and
the independently rebuilt weather passport includes the triggering maximum.

## Safety boundary

- No live trading, orders, risk, or Telegram trade action is enabled.
- City adaptation diagnostics do not alter the probability surface or the
  strict monetary selection.
- The visible experimental portfolio rejects current/already-reached NO even
  when a legacy research calculation reports attractive economics.
- Old research PnL remains historical evidence and is not reclassified as a
  result of the repaired main system.

## Acceptance still required

1. Keep runtime identity exact as the package evolves.
2. Observe at least one additional genuine station-max jump request end to end.
3. Require exact station/date/source identity, one capture generation, four
   required roles, zero source/date/future contradictions, and no orders.
4. Keep Seoul/Busan diagnostics observation-only until a forward sample proves
   that a versioned calibration improves decisions after costs.

## Runtime canary — server68

The first natural post-deploy event occurred at 2026-08-09 11:42 UTC:

- station `LIMC`, market date `2026-08-09`;
- WU fast maximum advanced `33→34°C`;
- source observation `11:34:23Z`, collector receipt `11:42:45Z`;
- the path worker created atomic generation
  `8d07a50b-c635-4c84-a8b1-105b9152aa54`;
- exact station/date event source was `complete`;
- current YES, current NO, +1 YES, and +2 YES were present in that generation;
- result `PROVEN`, zero reasons, `decision_influence=false`;
- orders, Telegram, live, and risk remained unchanged.

Runtime identity after deploy was 97/97 PROVEN. The output footprint after the
first request was about 4.3 MB. Old systemd journals were vacuumed only after a
successful project archive cycle, reducing server68 disk usage from 93% to 89%;
project observation artifacts were not deleted.

The remaining evidence obligation is strategy profitability and forward city
calibration, not the event-driven capture plumbing.
