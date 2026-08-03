# V10 quarantine and HKO rollover repair — 2026-08-03

## Decision boundary

This repair changes only paper observation/accounting and the HKO evidence
collector. It does not change live trading, orders, risk, or Telegram.
All captured weather, signal, and order-book observations remain append-only.

## Frozen failure evidence

Fresh server-68 evidence before the repair contained 26 complete officially
closed v10 positions from one market date:

- selected portfolio: 0 wins / 26 losses;
- hold PnL after configured entry costs: `-$27.278540`;
- 17 selected positions had no entry bid, no spread, and no usable market
  component in the probability blend;
- the probability used for the monetary paper selection was marked
  `unfitted_shadow_requires_replay` and `decision_influence=false`;
- the selector nevertheless maximized expected PnL calculated from that
  probability.

The failed cohort remains immutable and continues to settle. It is not reused
as evidence for a new model version.

## V10 operational quarantine

The forward accountant now defaults to `new_position_mode=observation_only`.
In that mode it:

- records every new atomic capture generation;
- retains all four current YES/current NO/+1 YES/+2 YES alternatives;
- does not create a new monetary paper position;
- continues official settlement and comparison accounting for positions that
  already existed before quarantine;
- reports the reason and effective time in `operational_control`.

Explicit `new_position_mode=open` remains available only for isolated replay
tests. The production systemd unit pins observation-only mode and the causal
reason `v10_unfitted_probability_forward_failure_0_of_26`.

This is a quarantine of a falsified monetary hypothesis, not a signal filter.
No observation is discarded or hidden.

## HKO rollover defect

The archived 2 August HKO sequence proves a source-day rollover contamination:

- at 00:00 local, the page was already labelled 2 August but still reported
  28.9°C, the 1 August maximum;
- subsequent HKO current observations on 2 August never corroborated 28.9°C;
- the old collector retained the first value monotonically for the entire day;
- HKO Daily Extract later published 26.8°C for 2 August.

The collector now keeps separate fields for:

- the raw maximum reported by the HKO Regional Weather page;
- the maximum derived from current observations inside the local date;
- the final Absolute Daily Max from HKO Daily Extract;
- the rollover baseline and source-day epoch confirmation state.

A raw maximum first seen inside the 30-minute local-midnight guard is retained
but cannot seed the decision-facing running maximum until the raw value changes
or a same-day observation reaches it. Outside the rollover guard, the ordinary
same-date monotonic behavior is preserved. VHHH/HKA receives the same temporal
protection but remains aviation context with no HKO decision influence.

Replaying the real archived 2 August snapshots through the new rollover state
machine yields:

- first derived HKO maximum: 25.8°C, raw retained at 28.9°C;
- last derived HKO maximum: 26.7°C;
- official final maximum: 26.8°C;
- official market bucket: 26°C under `one_decimal_floor`.

The 0.1°C difference between the derived intraday maximum and final source is
preserved as normal official reconciliation rather than rewritten history.

## Acceptance and next model stage

Before server installation this repair requires targeted tests, compilation,
`git diff --check`, and the full local suite. Server 68 then receives a narrow
canary with backups, followed by two complete cycles and verification of:

- observation-only quarantine status;
- no new v10 monetary positions;
- continued settlement of existing positions;
- fresh HKO raw/derived/final fields;
- active timers, hashes, freshness, and logs;
- unchanged live, Telegram, risk, and orders safety fields.

Server 174 is compatibility/read-only verification only. The profitable-model
hypothesis belongs to a separately versioned v11 shadow and cannot inherit the
failed v10 evidence gate.

## Installed canary acceptance

Commits:

- `4bdc01ad` — observation-only quarantine for new v10 paper openings;
- `85a05839` — HKO local-day rollover repair and v3 source fields;
- `f21f945f` — raw/derived/final HKO epoch evidence in every atomic passport.

Local acceptance after the final passport propagation change:

- full suite: `4486 passed, 21 skipped, 178 subtests passed`;
- targeted HKO/atomic/source-contract checks: 30 passed;
- compilation and `git diff --check`: passed;
- live HKO v3 probe: current date aligned, HKO/VHHH separate, final not
  fabricated, safety unchanged.

Server 68 received only the accountant, its systemd unit, the HKO collector,
the HKO overlay, and the source-contract helper. Every replaced file has a
`pre-<commit>` backup. No server worktree pull or cleanup was performed.

Two automatic forward cycles after the quarantine effective time retained the
same 50 historical positions while capture generations advanced. At
2026-08-03T06:57:03Z the report showed:

- `new_position_mode=observation_only`;
- `new_positions_quarantined=true`;
- `all_observations_retained=true`;
- 50 total positions, 35 settled and 15 pre-quarantine active;
- 32 complete officially settled cases, still 0 wins / 32 losses and
  `-$33.570070` hold PnL;
- orders, Telegram, live, and risk changes all false.

The first atomic generation after passport propagation contained 44 HKO rows
under one capture ID. Every HKO row retained `market_station=HKO`,
`nearby_aviation_reference=VHHH`, and the complete `hko_day_epoch` structure.

Server 174 compiled and reproduced both v10 quarantine and HKO v3 from `/tmp`.
Its installed files were not changed. Health was `ok`, Telegram remained
disabled, and go/no-go remained `wait_supported_rows`.

Server 68 still has the separate legacy `weather-city-learning-board` OOM
failure. Memory pressure improved after the heavy legacy cycle finished, but
that reader remains a follow-up reliability repair and is not part of the v10
selection root cause.
