# Screenshot-18 causal replay recovery — 2026-08-07

## Scope

This recovery is paper/shadow only. It did not change live trading, Telegram,
risk, orders, or the monetary formula. All negative and incomplete cases remain
in the result.

## Recovered inputs

The four previously non-reproducible operational-diagnostic cases were traced
to these exact cold archives on server 68:

- `archive/cold/temperature_ladder_books/2026/07/books_2026-07-30.jsonl.gz`
  - SHA-256: `ca9f61b83a3f9a61a0885b5e4b3d15bfb1106f690db267cb311ebf89565bec6a`
- `archive/cold/temperature_ladder_books/2026/07/books_2026-07-31.jsonl.gz`
  - SHA-256: `667e8e9d2191dedec25d03badc9ac1a11d9d164beefe807a6af946697da60a1d`

The cases are `OPKC`, `RCSS`, `RKPK`, and `ZSPD` for 2026-07-31.
Re-exporting both archives produced the same evidence census as the previous
recovery: 340 exported generations, 1,239 retained `NO_EVIDENCE`
generations, and 0 `BROKEN` generations.

The old and current recovery sets are retained separately because the current
exporter has a different generation-grouping contract. Equal counts do not
mean byte-identical snapshots.

Persistent server paths:

- `outputs/screenshot18_recovered_evidence/2026-07-31/legacy_v5`
- `outputs/screenshot18_recovered_evidence/2026-07-31/current_v3`
- `outputs/screenshot18_recovered_evidence/2026-07-31/current_v3_timing.json`
- `outputs/screenshot18_recovered_evidence/2026-07-31/current_v3_replay.json`

The current v3 manifest now records path, size, mtime, and SHA-256 for every
readiness, archive, WU, and model-history input. This closes the missing-input-
provenance gap that made the earlier run hard to reproduce.

## Replay result

The 18 cases now have an explicit three-way classification:

- 5 strict settlement-aligned causal cases: `KATL`, `KLAX`, `KSFO`, `LIMC`,
  and `RJTT`;
- 4 operational-diagnostic-only cases: `OPKC`, `RCSS`, `RKPK`, and `ZSPD`;
- 9 cases with no recoverable causal decision evidence.

The strict current replay contains 234 causal snapshots. The diagnostic replay
contains 340 snapshots. Both retained all cases and produced zero monetary
movements under the current frozen contract. Therefore wins, losses, and PnL
remain `NO_EVIDENCE`; this replay does not prove or disprove profitability.

The root health artifact is:

- `outputs/screenshot18_causal_replay_v36_recovered_input_provenance.json`

`PAPER_EVIDENCE_HEALTH` now reports the same honest result: 5/18 causal input
cases, 18/18 official weather finals, 18/18 official market settlements, and
13/18 causal input gaps.

## Fahrenheit labels

US market labels such as `88` represent the native `88-89F` range. They are
not inconsistent with an official rounded source value of `89F`. Replay output
now exposes `official_market_bucket_contract` so this representation cannot be
mistaken for a source/market mismatch.

## Acceptance

- Local focused tests: 114 passed after the final replay-label change.
- Exporter hash matches local/server:
  `f886eca1f331caab860aa791a93195d92f11d864b5ab04a814fcdd6b10028bb3`.
- Replay hash matches local/server:
  `387582950664f783640d3e01ac4b8b14a3714fa49c5f4675bb120de0d1978f81`.
- Server 68 retained both recovery generations and rebuilt health.
- Server 174 remained healthy; Telegram stayed disabled.

Profitability is still not accepted. The forward gate still requires the
frozen strategy to be observed over at least three independent local dates and
to produce causally scored official closures without changing the formula.
