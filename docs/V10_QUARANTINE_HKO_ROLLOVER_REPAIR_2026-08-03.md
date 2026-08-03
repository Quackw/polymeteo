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
