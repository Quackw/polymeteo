# Screenshot-18 causal replay schema repair — 2026-08-06

## Scope

Paper/shadow only. Live trading, Telegram, risk and orders were not changed.
The repair reads previously archived evidence without rewriting history.

## Repaired

- Legacy native market intervals are normalized to Celsius for comparison.
- Missing legacy labels fall back to the recorded degree identity.
- YES and NO are paired by the exact interval, not by a display label.
- A legacy collector batch may span adjacent per-book seconds; its decision
  time is the last constituent book.
- Full-day IFS and AIFS forecasts are joined only when they were generated no
  later than the decision time. Partial and future rows are rejected.
- WU station-day snapshots are joined only for contracts whose settlement
  source is Weather Underground. HKO and other source-specific contracts are
  not silently routed through WU.
- Strict causal timing is reconstructed from the frozen source-aligned weather
  snapshot and a peak profile generated before the decision. Official outcome
  data is excluded.

## Reproducible result

- Control set preserved: 18/18 cases, including negative cases.
- Causal replay input: 4 PROVEN, 14 NO_EVIDENCE, 0 BROKEN.
- PROVEN station-days: KATL 2026-07-30, KLAX 2026-07-30,
  KSFO 2026-07-30 and RJTT 2026-07-31.
- Exported complete atomic snapshots: 512.
- Export failures marked BROKEN: 0.
- Replayed money actions: 0. The archived source-aligned snapshots do not
  prove the weather-transition and exit-policy conditions required by the
  current shadow strategy, so they remain observations.
- No historical PnL or profitability claim is made.

## Remaining evidence gaps

The other 14 cases remain NO_EVIDENCE because at least one of the following is
missing: a complete four-role book batch, a settlement-aligned weather snapshot
at decision time, a causal station peak profile, a compatible probability
calibration, or a same-generation combination of those inputs. These fields
must not be inferred from the later screenshot or official outcome.
